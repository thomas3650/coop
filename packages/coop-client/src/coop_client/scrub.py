"""The scrubber: masks secrets and personal data in a capture before it is committed.

By key, where a key is visible: parsed JSON (and JSON held in a string, one or more
levels deep), headers, `application/x-www-form-urlencoded` and `multipart/form-data`
bodies (and a multipart part in text), URL queries and fragments, `key%3Dvalue`
pairs and `%22key%22%3A value` JSON inside an encoded URL, `"key": value`,
`&quot;key&quot;: value` (and `&#34;`, `&#x22;`), `{key: value}` in JavaScript and
`key=value` in text, `<input>` values, and the `value` beside a masked `name` in a
parsed object (an Ory UI node). By shape only, everywhere else: a JWT, a
bearer value, `idsrv*` and `.AspNetCore.*` cookie values, an email address, a
Danish phone number, a CPR number, a UUID, a run of 32 or more base64url
characters, a run of 32 or more standard base64 characters holding `+` or `/` that
reads as random and touches no `_` or `-`, and any secret the caller passes in. A value under a key outside the key set, in a shape
none of these match, comes through unmasked; the result is still read by hand.
"""

import html
import json
import re
from collections.abc import Callable, Iterable
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from itertools import pairwise
from urllib.parse import quote, quote_plus, unquote_plus, urlsplit, urlunsplit

REDACTED = "<redacted>"
ID = "<id>"
UUID = "<uuid>"
LIST = "<list>"
ITEM = "<item>"
BINARY = "<binary>"

# Keys masked whole, compared after `_normalise`; the parts and suffixes below
# catch the rest of the redaction list.
_SECRET_KEYS = frozenset(
    {
        "codeverifier",
        "codechallenge",
        "description",
        "identifier",
        "loginhint",
        "pwd",
        "query",
        "sub",
    }
)
# A key containing any of these is masked whole, so `newPassword`, `otpCode`,
# `client_secret`, `session_state`, `csrfToken`, `X-Unleash-Signature`, `api_key`,
# `Proxy-Authorization`, `cookies`, `given_name`, `streetAddress`, `dateOfBirth`,
# `fornavn`, `kortnummer` and `cprNr` are caught without a row each.
_SECRET_KEY_PARTS = (
    "password",
    "otp",
    "session",
    "secret",
    "token",
    "signature",
    "apikey",
    "authorization",
    "cookie",
    "name",
    "email",
    "phone",
    "address",
    "street",
    "birth",
    "member",
    # Danish: name, address, street, postcode, phone, mobile, member, card number,
    # password, date of birth, civil registration number, customer.
    "navn",
    "adresse",
    "vej",
    "postnr",
    "telefon",
    "tlf",
    "mobil",
    "medlem",
    "kortnummer",
    "kortnr",
    "kodeord",
    "adgangskode",
    "fødselsdato",
    "foedselsdato",
    "cpr",
    "kunde",
)
# A key ending in any of these is masked whole: the login form's `Input.Code`,
# `Input.Login` and `TwoFactorCode`, `engangskode`, `apiKey`, `clientKey`,
# `oauth_state`, `oidc_nonce`. `code_challenge_method`, `keyboard` and `loginUrl`
# do not end in one, and stay visible.
_SECRET_KEY_SUFFIXES = ("code", "key", "keys", "state", "nonce", "login", "kode")
# A key with one of these as a whole word is masked: `by` (Danish: town) and `kort`
# (Danish: card), plus `city`, `pin` and `zip`, not inside `standby`, `capacity`,
# `shopping`, `gzip` or `short`.
_SECRET_KEY_WORDS = frozenset({"by", "city", "kort", "pin", "zip"})
# A key with one of the first parts and one of the second is a member or card
# identifier: `customerNumber`, `contact_no`, `customer_ids.registered`, `cardNum`.
_MEMBER_PARTS = ("customer", "contact", "user", "card")
_MEMBER_ID_PARTS = ("id", "number", "no", "num")
# `token_type` holds the scheme name, not a token.
_NOT_SECRET_KEYS = frozenset({"tokentype"})
# A key ending in one of these holds an id: `listId`, `shoppingListId`, `customer_ids`.
_ID_SUFFIXES = ("id", "ids")
# Values kept under a key that is otherwise masked: a shopping-list item's `state`
# is one of these, where an OAuth `state` is random.
_KEPT_VALUES = {"state": frozenset({"Normal", "Completed"})}


def _is_kept(key: str, value: object) -> bool:
    """True if `value` under `key` is one of the plain values `_KEPT_VALUES` lets through."""
    kept = _KEPT_VALUES.get(_normalise(key))
    return kept is not None and isinstance(value, str) and value in kept


def _normalise(key: str) -> str:
    return re.sub(r"[-_.\s\[\]]", "", unquote_plus(key)).lower()


def _words(key: str) -> list[str]:
    """`key` split at separators and at a lower-to-upper case change, lower-cased."""
    spaced = re.sub(r"(?<=[a-zæøå0-9])(?=[A-ZÆØÅ])", " ", unquote_plus(key))
    return [w.lower() for w in re.split(r"[^A-Za-z0-9æøåÆØÅ]+", spaced) if w]


def is_id_key(key: str) -> bool:
    """True if `key` names an id: it ends in `id` or `ids`."""
    return _normalise(key).endswith(_ID_SUFFIXES)


def is_secret_key(key: str) -> bool:
    """True if the value under `key` is masked whole, in any case or separator style."""
    n = _normalise(key)
    if n in _NOT_SECRET_KEYS:
        return False
    return (
        n in _SECRET_KEYS
        or n.endswith(_SECRET_KEY_SUFFIXES)
        or any(part in n for part in _SECRET_KEY_PARTS)
        or not _SECRET_KEY_WORDS.isdisjoint(_words(key))
        or (
            any(part in n for part in _MEMBER_PARTS) and any(part in n for part in _MEMBER_ID_PARTS)
        )
    )


def _context_of(key: str) -> str | None:
    """`ITEM` or `LIST` if `key` names items or lists (`items`, `shoppingList`)."""
    n = _normalise(key)
    if "item" in n:
        return ITEM
    if "list" in n:
        return LIST
    return None


def _mask_for(key: str, context: str | None = None) -> str | None:
    """The placeholder for the value under `key`, or None to keep it.

    `context` is `ITEM` or `LIST` when the key sits inside an item or a list, so a
    bare `name` or `description` there is list content, not the member's.
    """
    n = _normalise(key)
    if n == "appinstallationid":
        return UUID
    if n.endswith(("name", "description")):
        own = _context_of(key)
        if own is not None:
            return own
        if n in {"name", "description"} and context is not None:
            return context
    if is_id_key(key):
        return ID
    if is_secret_key(key):
        return REDACTED
    return None


def _spellings(secret: str) -> set[str]:
    """`secret` raw, percent-encoded, form-encoded, HTML-escaped and as written inside a
    JSON string."""
    return {
        secret,
        quote(secret, safe=""),
        quote(secret),
        quote_plus(secret),
        html.escape(secret),
        html.escape(secret, quote=False),
        json.dumps(secret)[1:-1],
        json.dumps(secret, ensure_ascii=False)[1:-1],
    }


# Fixed-width lookbehind branches for any percent-encoded byte at encoding depths 1–3
# (`%01`, `%20`, `%3D`, `%253D`, `%E2`, ...) except `%25` (`%`, the outer escape
# prefix) and `%30`–`%39` (ASCII digits, which can be part of the value).
def _encoded_byte_before(second_digit_after_2: str) -> str:
    return "|".join(
        f"(?<=%{prefix}{hex_byte})"
        for prefix in ("", "25", "2525")
        for hex_byte in (
            "[01][0-9A-Fa-f]",
            f"2[{second_digit_after_2}]",
            "3[A-Fa-f]",
            "[4-9A-Fa-f][0-9A-Fa-f]",
        )
    )


_ENCODED_PUNCT_BEFORE = _encoded_byte_before("0-46-9A-Fa-f")
# The same without `%2B` (`+`): an email's local part may hold an encoded `+`, so a
# start after one would rescan the same run once per `+`.
_ENCODED_PUNCT_BEFORE_NOT_PLUS = _encoded_byte_before("0-46-9ACDEFacdef")
# A JWT or JWE: a base64url header starting `eyJ`, then dot-separated segments, any
# of which may be empty. Without a dot, only when no base64url character precedes
# it, since `eyJ` also occurs inside ordinary words.
_JWT = re.compile(
    r"eyJ[A-Za-z0-9_-]{5,}(?:\.[A-Za-z0-9_-]*)+|(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}"
)
# The scheme and its value split by whitespace, or by `+` or encoded space/`+` in a
# form or a URL, stopping before plain or percent-encoded delimiters.
_BEARER = re.compile(
    rf"(?:{_ENCODED_PUNCT_BEFORE}|\b)(Bearer)(?:\s|\+|%(?:25)*(?:20|2B))+"
    r"(?:(?!%(?:25)*(?:26|22|27|3B))[^\s\"',;&<>])+",
    re.IGNORECASE,
)
# The cookie's name, then `=` (`%3D`, `%253D`, ... when encoded), then its value up
# to the end of the cookie or of a query pair, plain or encoded.
_SESSION_COOKIE = re.compile(
    r"((?:idsrv|\.AspNetCore\.)[^=;\s&%]*(?:=|%(?:25)*3D))(?:(?!%(?:25)*26)[^;\s\"'&<>])+",
    re.IGNORECASE,
)
# An `<input>` tag, a `>` inside a quoted attribute value included; if a quote never
# closes, up to the first `>`.
_INPUT_TAG = re.compile(r"""<input\b(?:[^>"']|"[^"]*"|'[^']*')*>|<input\b[^>]*>""", re.IGNORECASE)
# One attribute of a tag: its name, and its value double-quoted, single-quoted or bare.
_TAG_ATTRIBUTE = re.compile(r"""([^\s"'<>/=]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+))?""")


# An input whose value is masked whatever its name.
_MASKED_INPUT_TYPES = frozenset({"password", "hidden"})
# A key in JSON held inside a JSON string. At escape depth d, each quote of that JSON
# is written as 2**d - 1 backslashes and a `"`: `\"key\"` at depth 1, `\\\"key\\\"`
# at depth 2.
_ESCAPED_KEY = re.compile(r'(?<!\\)(\\+)"([^"\\]{1,100})\1"(\s*:\s*)')
_ESCAPED_SCALAR = re.compile(r"[^,}\]\s\\]+")
# `&quot;key&quot;: value` in HTML-attribute JSON, such as Razor `data-*` attributes,
# and the same with the quote written as a numeric character reference.
_QUOTS = ("&quot;", "&#34;", "&#x22;", "&#X22;")
_QUOT_KEYS = {
    quot: re.compile(rf"(?<!\\){re.escape(quot)}([^\"'&\\<]{{1,100}}){re.escape(quot)}(\s*:\s*)")
    for quot in _QUOTS
}
_QUOT_SCALAR = re.compile(r'[^,}\]\s"\'<&]+')
# One part of a `multipart/form-data` body in text: its headers, then its value up to
# the next boundary line.
_MULTIPART_PART = re.compile(
    r'(Content-Disposition:[^\r\n]*?\bname="([^"\r\n]*)"[^\r\n]*\r?\n(?:[^\r\n]+\r?\n)*\r?\n)'
    r"(.*?)(?=\r?\n--|\Z)",
    re.IGNORECASE | re.DOTALL,
)
# `"key": value` in JSON text: a string (escapes included) or a bare scalar.
_JSON_PAIR = re.compile(
    r"([\"'])([^\"'\\]{1,100})\1(\s*:\s*)(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|[^,}\]\s]+)"
)
# `key%3Dvalue` inside a percent-encoded URL (an IdentityServer `ReturnUrl`), single
# or double encoded. The key starts after an encoded `?`, `&`, `#`, `/` or `;`, or after no key
# character; the value stops at the encoded `&`.
_ENCODED_PAIR = re.compile(
    r"(?:(?<=%3F)|(?<=%26)|(?<=%23)|(?<=%2F)|(?<=%3B)"
    r"|(?<=%253F)|(?<=%2526)|(?<=%2523)|(?<=%252F)|(?<=%253B)|(?<![A-Za-z0-9_.%-]))"
    r"([A-Za-z0-9_.-]+)(%3D|%253D)((?:(?!%26|%2526)[^&\s\"'<>#])+)",
    re.IGNORECASE,
)
# `key=value` in a query, a fragment, a form body or a cookie.
_PLAIN_PAIR = re.compile(r"(?<![A-Za-z0-9_.%-])([A-Za-z0-9_.-]+)(=)([^&\s;\"'<>#]+)")
_EMAIL = re.compile(
    rf"(?:{_ENCODED_PUNCT_BEFORE_NOT_PLUS}|(?<![A-Za-z0-9._%+-]))"
    r"(?:[A-Za-z0-9._+-]|%(?:25)*2B)++(?:@|%(?:25)*40)[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    re.IGNORECASE,
)
_UUID = re.compile(
    rf"(?:{_ENCODED_PUNCT_BEFORE}|\b)"
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
# A long hex or base64url run: an API key, an opaque token, a session id.
_LONG_TOKEN = re.compile(rf"(?:{_ENCODED_PUNCT_BEFORE}|(?<![A-Za-z0-9_%-]))[A-Za-z0-9_-]{{32,}}=*")
# A Danish phone number: eight digits, run together, in pairs split by spaces or
# hyphens, or in fours; with or without `+45`, `0045` or `45`. Separators and `+` may
# be plain or percent-encoded, once or more, as in a form or `ReturnUrl`. Not inside
# a longer digit run, so timestamps and EANs survive.
_PHONE_SEP = r"(?:[ +-]|%(?:25)*(?:20|2B|2D))"
_PHONE = re.compile(
    rf"(?:{_ENCODED_PUNCT_BEFORE}|(?<![\d+]))"
    rf"(?:(?:\+|00|%(?:25)*2B)?45{_PHONE_SEP}?)?"
    rf"(?:\d{{8}}|\d{{2}}(?:{_PHONE_SEP}\d{{2}}){{3}}|\d{{4}}{_PHONE_SEP}\d{{4}})(?!\d)",
    re.IGNORECASE,
)
_PHONE_NUMBER = re.compile(r"(?:45)?\d{8}")
# A CPR number: a valid day and month, two year digits, then four digits, with or
# without a hyphen (plain or encoded). Not inside a longer digit run, nor inside an
# encoded byte (`%20` then digits). A Unix time in seconds whose digits read as a day
# and month is masked too; that only hides a value.
_CPR_SHAPE = r"(?:0[1-9]|[12]\d|3[01])(?:0[1-9]|1[0-2])\d{2}(?:-|%(?:25)*2D)?\d{4}"
_CPR = re.compile(rf"(?:{_ENCODED_PUNCT_BEFORE}|(?<![\d+%])){_CPR_SHAPE}(?!\d)", re.IGNORECASE)
# As an integer, a CPR number whose day is 01–09 has lost its leading zero.
_CPR_NUMBER = re.compile(r"(?:0?[1-9]|[12]\d|3[01])(?:0[1-9]|1[0-2])\d{6}")
# Standard base64, whose `+` and `/` split it into runs too short for `_LONG_TOKEN`:
# 32 or more characters, `+` and `/` plain or encoded, then its padding. Not a run
# touching `_` or `-`: that is base64url, whole for `_LONG_TOKEN`, which a piece
# masked here would split. Masked only when it reads as random (`_mask_base64`),
# so a path of words survives.
_BASE64 = re.compile(
    rf"(?:{_ENCODED_PUNCT_BEFORE}|(?<![A-Za-z0-9+/_%-]))"
    r"(?:[A-Za-z0-9+/]|%(?:25)*2[BbFf]){32,}(?![A-Za-z0-9+/_-])(?:=|%(?:25)*3D){0,2}"
)
# `"key": value` in JSON percent-encoded once or more inside a URL or a form value:
# the quote is `%22`, `%2522`, ...; the value a string up to its closing quote, or a
# number, `true`, `false` or `null`. An encoded backslash (`%5C`) and the unit after
# it are one escape, so `\"` does not close the string; a string that never closes
# is masked up to the next delimiter. `'` is allowed, as `encodeURIComponent` leaves
# it plain.
_ENCODED_JSON_PAIR = re.compile(
    r"(%(?:25)*22)([A-Za-z0-9_.-]{1,100})\1((?:%(?:25)*3A|:)(?:%(?:25)*20|\+)*)"
    r"(\1(?:%(?:25)*5C(?:%(?:25)*[0-9A-Fa-f]{2}|[^\s&\"<>%])"
    r"|(?!\1)(?:[^\s&\"<>%]|%(?!(?:25)*5C)))*(?:\1|(?=[\s&\"<>]|$))"
    r"|[A-Za-z0-9.+-]+)",
    re.IGNORECASE,
)
# `{key: value}` in JavaScript: an unquoted key after `{` or `,`, and a string or
# number literal. A value that is code (`{name: e.name}`) is left alone.
_JS_PAIR = re.compile(
    r"([{,]\s*)([A-Za-z_$][A-Za-z0-9_$]{0,99})(\s*:\s*)"
    r"(\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`|-?\d[\d.]*(?![\w$.]))"
)
_CONTAINER_KEY = re.compile(r"([\"'])([^\"'\\]{1,100})\1(\s*:\s*)(?=[{\[])")


def _mask_input_tag(match: re.Match[str]) -> str:
    """Mask every attribute whose name ends in `value` (`value`, `data-value`) of an
    input whose name is a masked key, or whose type is password or hidden. The tag
    is read attribute by attribute, so `value=` inside a quoted attribute is not
    read as another attribute."""
    tag = match.group(0)
    attributes = list(_TAG_ATTRIBUTE.finditer(tag, len("<input"), len(tag) - 1))

    def values_of(attribute: str) -> list[str]:
        values = [f.group(2) for f in attributes if f.group(1).lower() == attribute and f.group(2)]
        return [html.unescape(v[1:-1] if v[0] in "\"'" else v) for v in values]

    # Every `name` and `type`, not only the first, so a repeated attribute masks.
    mask = next((m for n in values_of("name") if (m := _mask_for(n)) is not None), None)
    if mask is None and not _MASKED_INPUT_TYPES.isdisjoint(t.lower() for t in values_of("type")):
        mask = REDACTED
    if mask is None:
        return tag
    out: list[str] = []
    position = 0
    for found in attributes:
        if found.group(2) is not None and found.group(1).lower().endswith("value"):
            out.append(tag[position : found.start(2)] + f'"{mask}"')
            position = found.end(2)
    out.append(tag[position:])
    return "".join(out)


def _mask_multipart_part(match: re.Match[str]) -> str:
    headers, name, _value = match.groups()
    mask = _mask_for(name)
    return match.group(0) if mask is None else headers + mask


def _container_end(text: str, start: int) -> int:
    """The index after the JSON object or array opening at `start`, or the end of
    `text` if it never closes."""
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
            if depth == 0:
                return index + 1
    return len(text)


def _backslashes_before(text: str, index: int) -> int:
    """How many backslashes run up to `index` in `text`."""
    start = index
    while start > 0 and text[start - 1] == "\\":
        start -= 1
    return index - start


def _escaped_string_end(text: str, start: int, run: int) -> int:
    """The index after a string in JSON held inside a JSON string, whose content
    starts at `start` and whose quotes are written as `run` backslashes and a `"`.

    At escape depth d (`run` is 2**d - 1), a `"` after k backslashes closes the
    string when k % 2**(d+1) is `run`, and is a quote inside it when the remainder
    is 2**(d+1) - 1. Any other run belongs to a shallower string, which has closed:
    the string ends before that run.
    """
    period = 2 * (run + 1)
    index = start
    while (quote_at := text.find('"', index)) != -1:
        k = _backslashes_before(text, quote_at)
        if k % period == run:
            return quote_at + 1
        if k % period != period - 1:
            return quote_at - k
        index = quote_at + 1
    return len(text)


def _escaped_container_end(text: str, start: int, run: int) -> int:
    """`_container_end` for JSON held inside a JSON string, its quotes written as
    `run` backslashes and a `"`. A quote of any other depth outside a string means
    the enclosing string has closed, and the container ends before it."""
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char == "\\":
            k = 1
            while text.startswith("\\", index + k):
                k += 1
            if text.startswith('"', index + k):
                if k != run:
                    return index
                index = _escaped_string_end(text, index + k + 1, run)
                continue
            index += k
            continue
        if char == '"':
            return index
        if char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return len(text)


def _escaped_value_end(text: str, start: int, run: int) -> int | None:
    """The index after the value at `start` in JSON held inside a JSON string, or None
    if no value starts there."""
    if text.startswith("\\" * run + '"', start):
        return _escaped_string_end(text, start + run + 1, run)
    if text.startswith(("{", "["), start):
        return _escaped_container_end(text, start, run)
    scalar = _ESCAPED_SCALAR.match(text, start)
    return scalar.end() if scalar is not None else None


def _mask_escaped_json(text: str) -> str:
    """Mask the value, string, scalar or container, under a masked key in JSON held
    inside a JSON string, at escape depth 1 or deeper."""
    out: list[str] = []
    position = 0
    while (found := _ESCAPED_KEY.search(text, position)) is not None:
        quote_run, key, _colon = found.groups()
        run = len(quote_run)
        mask = _mask_for(key)
        end = _escaped_value_end(text, found.end(), run) if mask is not None else None
        if mask is None or end is None:
            out.append(text[position : found.end()])
            position = found.end()
            continue
        delimiter = quote_run + '"'
        out.append(text[position : found.end()] + delimiter + mask + delimiter)
        position = end
    out.append(text[position:])
    return "".join(out)


def _quot_string_end(text: str, start: int, quot: str) -> int:
    """The index after a `quot`-quoted JSON string whose content starts at `start`,
    or before an unescaped raw `"` or `'` if the enclosing HTML attribute closes first."""
    index = start
    while index < len(text):
        if text.startswith(quot, index):
            if _backslashes_before(text, index) % 2 == 0:
                return index + len(quot)
            index += len(quot)
            continue
        if text[index] in "\"'" and _backslashes_before(text, index) % 2 == 0:
            return index
        index += 1
    return len(text)


def _quot_container_end(text: str, start: int, quot: str) -> int:
    """`_container_end` for `quot`-quoted JSON inside an HTML attribute."""
    depth = 0
    index = start
    while index < len(text):
        if text.startswith(quot, index):
            index = _quot_string_end(text, index + len(quot), quot)
            continue
        char = text[index]
        if char in "\"'" and _backslashes_before(text, index) % 2 == 0:
            return index
        if char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return len(text)


def _quot_value_end(text: str, start: int, quot: str) -> int | None:
    if text.startswith(quot, start):
        return _quot_string_end(text, start + len(quot), quot)
    if text.startswith(("{", "["), start):
        return _quot_container_end(text, start, quot)
    scalar = _QUOT_SCALAR.match(text, start)
    return scalar.end() if scalar is not None else None


def _mask_quot_json(text: str, quot: str) -> str:
    """Mask the value, string, scalar or container, under a masked key in `quot`-quoted
    JSON inside an HTML attribute."""
    out: list[str] = []
    position = 0
    while (found := _QUOT_KEYS[quot].search(text, position)) is not None:
        key, _colon = found.groups()
        mask = _mask_for(key)
        end = _quot_value_end(text, found.end(), quot) if mask is not None else None
        if (
            mask is not None
            and end is not None
            and _is_kept(key, _quot_plain(text, found.end(), end, quot))
        ):
            mask = None
        if mask is None or end is None:
            out.append(text[position : found.end()])
            position = found.end()
            continue
        out.append(text[position : found.end()] + f"{quot}{mask}{quot}")
        position = end
    out.append(text[position:])
    return "".join(out)


def _quot_plain(text: str, start: int, end: int, quot: str) -> str:
    """The value between `start` and `end` without its `quot` quotes."""
    value = text[start:end]
    if value.startswith(quot) and value.endswith(quot) and len(value) >= 2 * len(quot):
        return value[len(quot) : -len(quot)]
    return value


def _mask_containers(
    text: str, key: re.Pattern[str], end: Callable[[str, int], int], quote: str
) -> str:
    out: list[str] = []
    position = 0
    while (found := key.search(text, position)) is not None:
        mask = _mask_for(found.group(2))
        if mask is None:
            out.append(text[position : found.end()])
            position = found.end()
            continue
        out.append(text[position : found.end()] + f"{quote}{mask}{quote}")
        position = end(text, found.end())
    out.append(text[position:])
    return "".join(out)


def _mask_keyed_containers(text: str) -> str:
    """Mask an object or array under a masked key in JSON text, balanced to its end."""
    return _mask_containers(text, _CONTAINER_KEY, _container_end, '"')


def _mask_json_pair(match: re.Match[str]) -> str:
    quote_char, key, colon, value = match.groups()
    mask = _mask_for(key)
    if mask is None or _is_kept(key, value[1:-1] if value[:1] in "\"'" else value):
        return match.group(0)
    return f'{quote_char}{key}{quote_char}{colon}"{mask}"'


def _mask_encoded_json_pair(match: re.Match[str]) -> str:
    quote_run, key, colon, value = match.groups()
    mask = _mask_for(key)
    closed = (
        value.startswith(quote_run) and value.endswith(quote_run) and len(value) > len(quote_run)
    )
    plain = value[len(quote_run) : -len(quote_run)] if closed else value
    if mask is None or _is_kept(key, plain):
        return match.group(0)
    return f"{quote_run}{key}{quote_run}{colon}{quote_run}{mask}{quote_run}"


def _mask_js_pair(match: re.Match[str]) -> str:
    before, key, colon, value = match.groups()
    mask = _mask_for(key)
    if mask is None or _is_kept(key, value[1:-1] if value[:1] in "\"'`" else value):
        return match.group(0)
    return f'{before}{key}{colon}"{mask}"'


def _char_class(char: str) -> str:
    if char.isdigit():
        return "digit"
    if char.isupper():
        return "upper"
    return "lower" if char.isalpha() else "other"


# A path segment that reads as a word: `images`, `v1`, `getConfig`, `ChainImages`.
_WORD_SEGMENT = re.compile(r"[A-Za-z][a-z]+(?:[A-Z][a-z]+)*\d{0,2}|[a-z]\d{1,2}")


# A segment `_LONG_TOKEN` masks whole once the base64 rule leaves it.
_LONG_TOKEN_CORE = re.compile(r"[A-Za-z0-9]{32,}=*")


def _is_word_segment(segment: str) -> bool:
    """True for an empty segment (a path's leading `/`) or one that reads as a word."""
    return not segment or _WORD_SEGMENT.fullmatch(segment) is not None


def _looks_random(run: str) -> bool:
    """True if `run` reads as random base64.

    Random base64 changes character class between neighbours far more often than
    words do: a pair other than upper-then-lower (`Sh`) or same-class (`op`) counts,
    upper-then-upper included. A run is random if it holds `+` or `/` and a quarter
    of its length in such pairs, which `/v1/AppConfiguration/GetSettingsForUser`
    does not reach.
    """
    if "+" not in run and "/" not in run:
        return False
    changes = 0
    for left, right in pairwise(run):
        a, b = _char_class(left), _char_class(right)
        if "other" in (a, b) or (a, b) == ("upper", "lower"):
            continue
        if a != b or a == "upper":
            changes += 1
    return changes * 4 >= len(run)


def _mask_base64(match: re.Match[str]) -> str:
    """`<token>` for a run that reads as random. Word-like path segments at either
    end (`images/upload/` before an id) stay visible when what lies between them is
    random on its own, or is one base64url run that `_LONG_TOKEN` masks whole; any
    other run is judged, and masked, whole."""
    text = match.group(0)
    decoded = re.sub(r"%(?:25)*2[Ff]", "/", re.sub(r"%(?:25)*2[Bb]", "+", text))
    if decoded != text:
        return "<token>" if _looks_random(decoded) else text
    segments = text.split("/")
    first, last = 0, len(segments)
    while first < last - 1 and _is_word_segment(segments[first]):
        first += 1
    while last - 1 > first and _is_word_segment(segments[last - 1]):
        last -= 1
    core = "/".join(segments[first:last])
    if core != text:
        if _LONG_TOKEN_CORE.fullmatch(core):
            return text
        if len(core) >= 16 and _looks_random(core):
            prefix = "".join(s + "/" for s in segments[:first])
            suffix = "".join("/" + s for s in segments[last:])
            return f"{prefix}<token>{suffix}"
    return "<token>" if _looks_random(text) else text


def _pair_masker(match: re.Match[str]) -> str:
    key, sep, _value = match.groups()
    mask = _mask_for(key)
    if mask is None:
        return match.group(0)
    return f"{key}{sep}{mask}"


_RULES: list[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]]] = [
    (_JWT, "<JWT>"),
    (_BEARER, r"\1 <token>"),
    (_SESSION_COOKIE, r"\1" + REDACTED),
    (_INPUT_TAG, _mask_input_tag),
    (_MULTIPART_PART, _mask_multipart_part),
    (_JSON_PAIR, _mask_json_pair),
    (_JS_PAIR, _mask_js_pair),
    (_ENCODED_JSON_PAIR, _mask_encoded_json_pair),
    (_ENCODED_PAIR, _pair_masker),
    (_PLAIN_PAIR, _pair_masker),
    (_EMAIL, REDACTED),
    (_UUID, "<uuid>"),
    # Before the long-token rule, so a base64 run is masked whole, not in pieces.
    (_BASE64, _mask_base64),
    # After the JWT and UUID rules, so a JWT reads `<JWT>`, not three `<token>`s.
    (_LONG_TOKEN, "<token>"),
    # After the long-token rule, so digits inside a token do not split it; before the
    # phone rule, which would otherwise take a CPR number's last eight digits.
    (_CPR, REDACTED),
    (_PHONE, REDACTED),
]


def scrub_text(text: str, secrets: Iterable[str] = ()) -> str:
    """Mask every known secret in `text` in each of its spellings, then every shape
    and keyed value the rules recognise."""
    spellings = {s for secret in secrets if secret for s in _spellings(secret)}
    # Longest first, so a secret that contains another is masked whole.
    for spelling in sorted(spellings, key=len, reverse=True):
        text = text.replace(spelling, REDACTED)
    text = _mask_escaped_json(text)
    for quot in _QUOTS:
        text = _mask_quot_json(text, quot)
    text = _mask_keyed_containers(text)
    for pattern, repl in _RULES:
        text = pattern.sub(repl, text)
    return text


def scrub_json(value: object, *, secrets: Iterable[str] = ()) -> object:
    """Mask a parsed JSON value: by key, recursively, and every other string by
    `scrub_text`. A masked key's value is replaced whole, container or not."""
    return _scrub_json(value, tuple(secrets), None)


def _scrub_json(value: object, secrets: tuple[str, ...], context: str | None) -> object:
    if isinstance(value, dict):
        out: dict[object, object] = {}
        node_value_mask = _node_value_mask(value)
        for key, item in value.items():
            if not isinstance(key, str):
                out[key] = _scrub_json(item, secrets, context)
                continue
            mask = _mask_for(key, context)
            if mask is not None and _is_kept(key, item):
                mask = None
            if key == "value" and node_value_mask is not None:
                mask = node_value_mask
            inner = _context_of(key) or context
            out[scrub_text(key, secrets)] = (
                mask if mask is not None else _scrub_json(item, secrets, inner)
            )
        return out
    if isinstance(value, list):
        return [_scrub_json(item, secrets, context) for item in value]
    if isinstance(value, str):
        return _scrub_string(value, secrets, context)
    if isinstance(value, int | float) and not isinstance(value, bool):
        # A known secret held as a number: a member number, say.
        if not _number_spellings(value).isdisjoint(secrets):
            return REDACTED
        if isinstance(value, int) and (
            _PHONE_NUMBER.fullmatch(str(value)) or _CPR_NUMBER.fullmatch(str(value))
        ):
            return REDACTED
    return value


def _node_value_mask(node: dict[object, object]) -> str | None:
    """The mask for `value` in an object that names its field in a sibling, as an Ory
    UI node's attributes do (`{"name": "identifier", "type": "text", "value": ...}`):
    the mask of that name, or `REDACTED` for a password or hidden field."""
    if "value" not in node:
        return None
    name, kind = node.get("name"), node.get("type")
    if isinstance(name, str) and (mask := _mask_for(name)) is not None:
        return mask
    if isinstance(kind, str) and kind.lower() in _MASKED_INPUT_TYPES:
        return REDACTED
    return None


def _number_spellings(value: float) -> set[str]:
    """`value` as an int and as a float would be written: `1234567` and `1234567.0`."""
    spellings = {str(value)}
    if isinstance(value, int) or value.is_integer():
        spellings |= {str(int(value)), str(float(value))}
    return spellings


def _scrub_string(value: str, secrets: tuple[str, ...], context: str | None) -> str:
    """A string scrubbed as text, or, if it holds a JSON object or array, as JSON."""
    if value.lstrip().startswith(("{", "[")):
        try:
            parsed = json.loads(value)
        except ValueError:
            pass
        else:
            scrubbed = _scrub_json(parsed, secrets, context)
            return json.dumps(scrubbed, ensure_ascii=False)
    return scrub_text(value, secrets)


def _scrub_pairs(encoded: str, secrets: tuple[str, ...]) -> str:
    """Mask a `k=v&k=v` string by key, keeping the encoding of what survives."""
    parts = []
    for part in encoded.split("&"):
        key, sep, value = part.partition("=")
        mask = _mask_for(key)
        if mask is not None:
            parts.append(f"{key}{sep}{mask}" if sep else key)
        else:
            parts.append(f"{scrub_text(key, secrets)}{sep}{scrub_text(value, secrets)}")
    return "&".join(parts)


def _mask_path_ids(path: str) -> str:
    """A path with every all-digit segment, a list or item id, as `<id>`."""
    return "/".join(ID if segment.isdigit() else segment for segment in path.split("/"))


def scrub_url(url: str, secrets: Iterable[str] = ()) -> str:
    """Mask a URL: all-digit path segments as `<id>`, its query and fragment by key,
    and all of it by `scrub_text`."""
    secrets = tuple(secrets)
    parts = urlsplit(url)
    return urlunsplit(
        (
            parts.scheme,
            scrub_text(parts.netloc, secrets),
            scrub_text(_mask_path_ids(parts.path), secrets),
            _scrub_pairs(parts.query, secrets) if parts.query else "",
            _scrub_pairs(parts.fragment, secrets) if parts.fragment else "",
        )
    )


def scrub_form(body: str, secrets: Iterable[str] = ()) -> list[list[str]]:
    """Decode an `application/x-www-form-urlencoded` body into `[key, value]` pairs,
    masked by key and by `scrub_text`."""
    secrets = tuple(secrets)
    pairs: list[list[str]] = []
    for part in body.split("&"):
        if not part:
            continue
        raw_key, _, raw_value = part.partition("=")
        key, value = unquote_plus(raw_key), unquote_plus(raw_value)
        mask = _mask_for(key)
        pairs.append(
            [
                scrub_text(key, secrets),
                mask if mask is not None else scrub_text(value, secrets),
            ]
        )
    return pairs


def scrub_headers(
    headers: Iterable[tuple[str, str]], secrets: Iterable[str] = ()
) -> list[list[str]]:
    """Mask headers as `[name, value]` pairs, keeping repeats such as `Set-Cookie`.

    A header named in the key set is masked whole, with its key's placeholder. A value holding a URL (`Location`,
    `Referer`) is masked as a URL, so an authorization code in its query is caught.
    """
    secrets = tuple(secrets)
    out: list[list[str]] = []
    for name, value in headers:
        mask = _mask_for(name)
        if mask is not None:
            out.append([name, mask])
        elif "://" in value or value.startswith("/"):
            out.append([name, scrub_url(value, secrets)])
        else:
            out.append([name, scrub_text(value, secrets)])
    return out


def scrub_multipart(body: bytes, content_type: str, secrets: Iterable[str] = ()) -> list[list[str]]:
    """Parse a `multipart/form-data` body into `[name, value]` pairs, masked by name
    and by `scrub_text`. A part that is not UTF-8 becomes `BINARY`.

    Raises `ValueError` for a body that does not parse as named parts.
    """
    secrets = tuple(secrets)
    if "boundary=" not in content_type.lower():
        raise ValueError("multipart body without a boundary")
    header = b"Content-Type: " + content_type.encode("latin-1") + b"\r\n\r\n"
    message = BytesParser(policy=policy.HTTP).parsebytes(header + body)
    if not isinstance(message, EmailMessage) or not message.is_multipart():
        raise ValueError("not a multipart body")
    pairs: list[list[str]] = []
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not isinstance(name, str):
            raise ValueError("multipart part without a name")  # noqa: TRY004 - a malformed body, as documented
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            raise ValueError("multipart part without a body")  # noqa: TRY004 - a malformed body, as documented
        mask = _mask_for(name)
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            text = BINARY
        pairs.append([scrub_text(name, secrets), mask or scrub_text(text, secrets)])
    if not pairs:
        raise ValueError("multipart body without parts")
    return pairs
