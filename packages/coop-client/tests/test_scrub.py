"""The scrubber: every rule masks the original value, in every spelling it is written.

The fake secrets are assembled at runtime so that no literal in this file has the
shape of a real credential.
"""

import base64
import html
import json
import time
from urllib.parse import quote, quote_plus

import pytest
from coop_client.scrub import (
    scrub_form,
    scrub_headers,
    scrub_json,
    scrub_multipart,
    scrub_text,
    scrub_url,
)

_JWT = "eyJ" + "hbGciOiJSUzI1NiJ9" + "." + "eyJ" + "zdWIiOiJ4In0" + "." + "c2lnbmF0dXJl" * 3
_LONG = ("Ab9_" * 10) + "-x"


def _assert_absent(output: str, secret: str) -> None:
    for spelling in {secret, quote(secret, safe=""), quote(secret), quote_plus(secret)}:
        assert spelling not in output


_MASKED_KEYS = [
    "access_token",
    "refresh_token",
    "id_token",
    "code",
    "code_verifier",
    "code_challenge",
    "state",
    "nonce",
    "Authorization",
    "Ocp-Apim-Subscription-Key",
    "subscriptionKey",
    "app_installation_id",
    "name",
    "description",
    "email",
    "phone",
    "memberNumber",
    "address",
]


# The placeholder each key's value becomes, per the redaction list; `<redacted>`
# unless named here.
_PLACEHOLDER_FOR = {"app_installation_id": "<uuid>"}


@pytest.mark.parametrize("key", _MASKED_KEYS)
def test_masks_by_key(key: str) -> None:
    secret = f"v-{key}-s3cr3t"
    out = scrub_json({"outer": [{key: secret, "keep": "visible"}]})
    expected = _PLACEHOLDER_FOR.get(key, "<redacted>")
    assert out == {"outer": [{key: expected, "keep": "visible"}]}
    _assert_absent(json.dumps(out), secret)


def test_app_installation_id_becomes_uuid_in_headers_and_forms() -> None:
    secret = "inst-s3cr3t"  # noqa: S105 -- synthetic test fixture for scrubber
    assert scrub_headers([("App-Installation-Id", secret)]) == [["App-Installation-Id", "<uuid>"]]
    assert scrub_form(f"app_installation_id={secret}") == [["app_installation_id", "<uuid>"]]


def test_list_and_item_names_masked_by_context() -> None:
    value = {
        "member": {"name": "Member Name"},
        "name": "Top Name",
        "lists": [
            {
                "name": "Weekly list",
                "description": "List description",
                "items": [{"name": "Oat milk", "description": "Item note"}],
            }
        ],
        "shoppingList": {"name": "Other list"},
    }
    out = scrub_json(value)
    assert out == {
        "member": "<redacted>",
        "name": "<redacted>",
        "lists": [
            {
                "name": "<list>",
                "description": "<list>",
                "items": [{"name": "<item>", "description": "<item>"}],
            }
        ],
        "shoppingList": {"name": "<list>"},
    }
    flat = json.dumps(out)
    for original in [
        "Member",
        "Top Name",
        "Weekly",
        "List description",
        "Oat",
        "Item note",
        "Other",
    ]:
        assert original not in flat


@pytest.mark.parametrize(
    ("key", "placeholder"),
    [("itemName", "<item>"), ("item_description", "<item>"), ("listName", "<list>")],
)
def test_list_and_item_name_keys(key: str, placeholder: str) -> None:
    assert scrub_json({key: "v-s3cr3t"}) == {key: placeholder}
    assert scrub_form(f"{key}=v-s3cr3t") == [[key, placeholder]]


@pytest.mark.parametrize("key", ["ACCESS_TOKEN", "accessToken", "Refresh-Token"])
def test_masks_by_key_in_any_case_and_separator(key: str) -> None:
    out = scrub_json({key: "v-s3cr3t"})
    assert out == {key: "<redacted>"}


def test_masks_a_keyed_container_whole() -> None:
    out = scrub_json({"address": {"street": "Hidden Way 1", "city": "Town"}})
    assert out == {"address": "<redacted>"}
    assert "Hidden Way" not in json.dumps(out)


def test_masks_jwt() -> None:
    out = scrub_text(f"token is {_JWT} here")
    assert out == "token is <JWT> here"
    _assert_absent(out, _JWT)


def test_masks_jwt_under_an_unknown_json_key() -> None:
    out = scrub_json({"whatever": {"nested": [f"x {_JWT}"]}})
    assert out == {"whatever": {"nested": ["x <JWT>"]}}


def test_masks_email_and_danish_phone() -> None:
    email = "some.one+tag@example.dk"
    for phone in ["12345678", "+4512345678", "+45 12 34 56 78", "12 34 56 78"]:
        out = scrub_text(f"mail {email} call {phone}.")
        _assert_absent(out, email)
        _assert_absent(out, phone)
        assert "12" not in out.replace("<redacted>", "")


def test_phone_rule_leaves_longer_digit_runs() -> None:
    assert scrub_text("ts 1729425600 ean 5701234567890") == "ts 1729425600 ean 5701234567890"


def test_masks_known_secret_anywhere() -> None:
    secret = "pa ss/w@rd+1"  # noqa: S105 -- synthetic test fixture for scrubber
    for url in [
        f"https://example.test/cb?x={quote(secret, safe='')}&y=1",
        f"https://example.test/cb?x={quote_plus(secret)}&y=1",
        f"https://example.test/cb?x={secret}&y=1",
    ]:
        out = scrub_text(url, secrets=[secret])
        _assert_absent(out, secret)
        assert out.endswith("&y=1")


def test_unknown_long_token_is_masked() -> None:
    out = scrub_text(f"opaque {_LONG} end")
    assert out == "opaque <token> end"


def test_short_slugs_survive_the_long_token_rule() -> None:
    assert scrub_text("shopping-list-v2") == "shopping-list-v2"


@pytest.mark.parametrize("key", ["id", "listId", "itemId"])
def test_list_and_item_ids_masked(key: str) -> None:
    out = scrub_json({"items": [{key: 4711, "ok": True}]})
    assert out == {"items": [{key: "<id>", "ok": True}]}
    assert "4711" not in json.dumps(out)


@pytest.mark.parametrize(
    "key",
    ["password", "Password", "pwd", "otp", "one_time_code", "newPassword", "otpCode"],
)
def test_masks_password_and_one_time_code_keys(key: str) -> None:
    out = scrub_json({key: "hunter2-s3cr3t"})
    assert out == {key: "<redacted>"}


@pytest.mark.parametrize(
    "key",
    [
        "Cookie",
        "Set-Cookie",
        "client_secret",
        "session",
        "session_state",
        "__RequestVerificationToken",
    ],
)
def test_masks_cookie_secret_and_session_keys(key: str) -> None:
    out = scrub_json({key: "v-s3cr3t"})
    assert out == {key: "<redacted>"}


def test_masks_request_signature_header() -> None:
    out = scrub_headers([("X-Request-Signature", "sig-s3cr3t"), ("Accept", "*/*")])
    assert out == [["X-Request-Signature", "<redacted>"], ["Accept", "*/*"]]


def test_masks_every_set_cookie_header() -> None:
    headers = [
        ("Set-Cookie", "idsrv.session=abc123s3cr3t; path=/; secure"),
        ("set-cookie", ".AspNetCore.Identity.Application=def456s3cr3t; path=/"),
        ("Content-Type", "text/html"),
    ]
    out = scrub_headers(headers)
    assert out == [
        ["Set-Cookie", "<redacted>"],
        ["set-cookie", "<redacted>"],
        ["Content-Type", "text/html"],
    ]


def test_masks_idsrv_and_aspnetcore_cookie_values_in_text() -> None:
    text = "idsrv.session=abc123s3cr3t; .AspNetCore.Antiforgery.x1=def456s3cr3t; keep=1"
    out = scrub_text(text)
    assert "abc123s3cr3t" not in out
    assert "def456s3cr3t" not in out
    assert "keep=1" in out


def test_masks_bearer_value() -> None:
    out = scrub_text("Authorization: Bearer opaque.s3cr3t-value")
    assert out == "Authorization: Bearer <token>"


def test_masks_bearer_value_inside_json_text() -> None:
    out = scrub_text('{"h": "Bearer abc.s3cr3t", "k": 1}')
    assert out == '{"h": "Bearer <token>", "k": 1}'


def test_masks_form_body_by_key() -> None:
    secret_code = "c0de/s3cr3t+@"  # noqa: S105 -- synthetic test fixture for scrubber
    secret_pw = "pw s3cr3t@"  # noqa: S105 -- synthetic test fixture for scrubber
    body = (
        f"grant_type=authorization_code&code={quote_plus(secret_code)}"
        f"&Password={quote_plus(secret_pw)}&redirect_uri=coop%3A%2F%2Fcb"
    )
    out = scrub_form(body)
    assert out == [
        ["grant_type", "authorization_code"],
        ["code", "<redacted>"],
        ["Password", "<redacted>"],
        ["redirect_uri", "coop://cb"],
    ]
    _assert_absent(json.dumps(out), secret_code)
    _assert_absent(json.dumps(out), secret_pw)


def test_masks_url_query_by_key() -> None:
    secret = "st@te/s3cr3t"  # noqa: S105 -- synthetic test fixture for scrubber
    url = (
        f"https://login.example.test/connect/authorize?scope=openid&state={quote(secret, safe='')}"
    )
    out = scrub_url(url)
    _assert_absent(out, secret)
    assert out.startswith("https://login.example.test/connect/authorize?")
    assert "scope=openid" in out
    assert "state=" in out


def test_masks_url_fragment_by_key() -> None:
    secret = "c0de-s3cr3t"  # noqa: S105 -- synthetic test fixture for scrubber
    out = scrub_url(f"coop://callback#code={secret}&session_state=xyz-s3cr3t")
    _assert_absent(out, secret)
    assert "xyz-s3cr3t" not in out
    assert out.startswith("coop://callback#")


def test_masks_location_and_referer_header_queries() -> None:
    secret = "c0de-s3cr3t"  # noqa: S105 -- synthetic test fixture for scrubber
    out = scrub_headers(
        [
            ("Location", f"coop://callback?code={secret}&state=st-s3cr3t"),
            ("Referer", f"https://login.example.test/x?code={secret}"),
        ]
    )
    flat = json.dumps(out)
    _assert_absent(flat, secret)
    assert "st-s3cr3t" not in flat
    assert out[0][0] == "Location"


def test_masks_form_post_hidden_inputs_in_html() -> None:
    html = (
        '<form method="post" action="coop://cb">'
        '<input type="hidden" name="code" value="c0de-s3cr3t" />'
        "<input type='hidden' name='id_token' value='idt-s3cr3t'/>"
        '<input type="hidden" value="ss-s3cr3t" name="session_state" />'
        "</form>"
    )
    out = scrub_text(html)
    for secret in ["c0de-s3cr3t", "idt-s3cr3t", "ss-s3cr3t"]:
        assert secret not in out


def test_masks_keyed_values_in_json_text_and_form_text() -> None:
    text = '{"refresh_token": "rt s3cr3t", "x": 1} and password=pw-s3cr3t&ok=1'
    out = scrub_text(text)
    assert "rt s3cr3t" not in out
    assert "s3cr3t" not in out
    assert "ok=1" in out


def test_masks_uuid() -> None:
    uuid = "1b4e28ba-2fa1-11d2-883f-0016d3cca427"
    out = scrub_text(f"/installations/{uuid}/x")
    assert out == "/installations/<uuid>/x"


def test_masks_keyed_values_inside_a_percent_encoded_return_url() -> None:
    url = (
        "https://login.example.test/Account/Login?ReturnUrl=%2Fconnect%2Fauthorize"
        "%3Fresponse_type%3Dcode%26code_challenge%3Dcc-s3cr3t%26state%3Dst-s3cr3t"
        "%26nonce%253Dnn-s3cr3t%26scope%3Dopenid"
    )
    out = scrub_text(url)
    assert "s3cr3t" not in out
    assert "response_type%3Dcode" in out
    assert "scope%3Dopenid" in out


@pytest.mark.parametrize(
    "key", ["Input.Code", "TwoFactorCode", "RecoveryCode", "VerificationCode", "postalCode"]
)
def test_masks_keys_ending_in_code(key: str) -> None:
    out = scrub_form(f"{key}=135790&keep=1")
    assert out == [[key, "<redacted>"], ["keep", "1"]]


def test_code_challenge_method_stays_visible() -> None:
    assert scrub_json({"code_challenge_method": "S256"}) == {"code_challenge_method": "S256"}


@pytest.mark.parametrize(
    "key",
    [
        "given_name",
        "family_name",
        "Input.Email",
        "phone_number",
        "homeAddress",
        "member",
    ],
)
def test_masks_keys_containing_personal_data_parts(key: str) -> None:
    out = scrub_json({key: "v-s3cr3t"})
    assert out == {key: "<redacted>"}


def test_masks_subject_claim() -> None:
    assert scrub_json({"sub": "v-s3cr3t"}) == {"sub": "<redacted>"}


def test_masks_numeric_path_segments_as_ids() -> None:
    out = scrub_url("https://api.example.test/lists/12345678/items/42?x=1")
    assert out == "https://api.example.test/lists/<id>/items/<id>?x=1"


def test_masks_numeric_path_segments_in_location_header() -> None:
    out = scrub_headers([("Location", "/lists/4711/items/12")])
    assert out == [["Location", "/lists/<id>/items/<id>"]]


# Fix round 1: wider key set, more shapes, more carriers.


@pytest.mark.parametrize(
    "key",
    [
        "apikey",
        "api_key",
        "api_key_header",
        "apiKey",
        "clientKey",
        "x-api-key",
        "apimKey",
        "publicKeys",
        "key",
        "X-Unleash-Signature",
        "signatureValue",
        "csrfToken",
    ],
)
def test_masks_api_key_signature_and_token_keys(key: str) -> None:
    secret = "k-s3cr3t"  # noqa: S105 -- synthetic test fixture for scrubber
    assert scrub_json({key: secret}) == {key: "<redacted>"}
    assert scrub_headers([(key, secret)]) == [[key, "<redacted>"]]


def test_key_inside_a_word_is_not_a_key_suffix() -> None:
    assert scrub_json({"keyboard": "visible"}) == {"keyboard": "visible"}


@pytest.mark.parametrize(
    "key",
    [
        "shoppingListId",
        "listItemId",
        "list_item_id",
        "userId",
        "customerId",
        "contactId",
        "customer_ids",
        "sessionId",
        "sessionid",
        "memberId",
        "productIds",
    ],
)
def test_keys_ending_in_id_or_ids_become_id(key: str) -> None:
    out = scrub_json({key: 12345})
    assert out == {key: "<id>"}
    assert scrub_form(f"{key}=12345") == [[key, "<id>"]]


@pytest.mark.parametrize(
    "key",
    [
        "customerNumber",
        "contact_no",
        "userNumber",
        "customer_ids.registered",
        "customer_ids[cookie]",
        "remoteAddress",
        "sub",
    ],
)
def test_masks_member_identifier_keys(key: str) -> None:
    out = scrub_json({key: "m-s3cr3t"})
    assert "m-s3cr3t" not in json.dumps(out)
    assert out[key] in {"<redacted>", "<id>"}  # type: ignore[index]


def test_unleash_context_query_is_masked() -> None:
    url = (
        "https://unleash.example.test/api/frontend?appName=coop&userId=u-s3cr3t"
        "&sessionId=s-s3cr3t&remoteAddress=10.1.2.3&properties%5BcustomerNumber%5D=c-s3cr3t"
    )
    out = scrub_url(url)
    for secret in ["u-s3cr3t", "s-s3cr3t", "10.1.2.3", "c-s3cr3t"]:
        assert secret not in out


@pytest.mark.parametrize(
    "key",
    [
        "navn",
        "Fornavn",
        "efternavn",
        "adresse",
        "vej",
        "vejnavn",
        "postnr",
        "by",
        "postnrBy",
        "post_by",
        "telefon",
        "tlf",
        "mobilNummer",
        "medlemsnummer",
        "medlem",
        "kodeord",
        "nytAdgangskode",
        "fødselsdato",
        "foedselsdato",
        "CPR",
        "cprNr",
    ],
)
def test_masks_danish_personal_data_keys(key: str) -> None:
    assert scrub_json({key: "d-s3cr3t"}) == {key: "<redacted>"}


def test_by_inside_a_word_is_not_the_danish_city_key() -> None:
    assert scrub_json({"sortBy": "x", "standby": "y"}) == {"sortBy": "<redacted>", "standby": "y"}


@pytest.mark.parametrize(
    "key",
    ["cookies", "Proxy-Authorization", "X-Authorization", "oauth_state", "oidc_nonce"],
)
def test_masks_cookie_authorization_state_and_nonce_variants(key: str) -> None:
    assert scrub_headers([(key, "v-s3cr3t")]) == [[key, "<redacted>"]]


def test_masks_a_container_under_a_secret_key_in_json_text() -> None:
    text = '{"address": {"street": "Hidden Way 1", "zip": [1, {"x": "y"}]}, "keep": "ok"}'
    out = scrub_text(text)
    assert "Hidden" not in out
    assert '"keep": "ok"' in out
    assert out == '{"address": "<redacted>", "keep": "ok"}'


def test_masks_a_container_with_brackets_inside_strings() -> None:
    text = '{"member": {"note": "a } tricky ] value", "n": "Hidden"}, "keep": 1}'
    out = scrub_text(text)
    assert "Hidden" not in out
    assert "tricky" not in out
    assert out == '{"member": "<redacted>", "keep": 1}'


def test_recurses_into_stringified_json() -> None:
    inner = json.dumps({"items": [{"name": "Oat milk"}], "listId": 4711})
    out = scrub_json({"payload": inner})
    assert isinstance(out, dict)
    assert json.loads(out["payload"]) == {"items": [{"name": "<item>"}], "listId": "<id>"}


@pytest.mark.parametrize("number", [12345678, 4512345678])
def test_masks_phone_shaped_integers_under_any_key(number: int) -> None:
    assert scrub_json({"count": number}) == {"count": "<redacted>"}


def test_other_integers_survive_under_unknown_keys() -> None:
    assert scrub_json({"count": 3, "ts": 1729425600}) == {"count": 3, "ts": 1729425600}


@pytest.mark.parametrize("number", [3, 1729425600])
def test_masks_any_number_under_a_personal_key(number: int) -> None:
    assert scrub_json({"memberNumber": number}) == {"memberNumber": "<redacted>"}


def test_masks_hex_runs_of_32_or_more() -> None:
    hex_run = "0123456789abcdef" * 2
    out = scrub_text(f"key {hex_run} end")
    assert out == "key <token> end"


def test_masks_base64url_runs_of_32_or_more() -> None:
    run = "Ab9_" * 8
    assert scrub_text(f"x {run} y") == "x <token> y"


def test_masks_apim_key_in_json_and_x_api_key_header() -> None:
    hex_run = "fedcba9876543210" * 2
    assert scrub_json({"apimKey": hex_run}) == {"apimKey": "<redacted>"}
    assert scrub_headers([("x-api-key", hex_run)]) == [["x-api-key", "<redacted>"]]
    assert hex_run not in scrub_text(f"config apim={hex_run};")


@pytest.mark.parametrize("phone", ["4512345678", "12-34-56-78", "12 34 56 78", "+45 1234 5678"])
def test_masks_more_danish_phone_shapes(phone: str) -> None:
    out = scrub_text(f"tel {phone} end")
    assert out == "tel <redacted> end"


@pytest.mark.parametrize("sep", ["%23", "%2F", "%3B", "%2523", "%252F", "%253B"])
def test_masks_keyed_values_after_encoded_separators(sep: str) -> None:
    out = scrub_text(f"https://x.test/cb?r=%2Fa{sep}code%3Dc0de-s3cr3t%26k%3D1")
    assert "c0de-s3cr3t" not in out


def test_masks_unquoted_input_values() -> None:
    html = "<input type=text name=Input.Password value=pw-s3cr3t>"
    assert "pw-s3cr3t" not in scrub_text(html)


@pytest.mark.parametrize("input_type", ["password", "hidden", "PASSWORD"])
def test_masks_value_of_password_and_hidden_inputs_whatever_the_name(input_type: str) -> None:
    html = f'<input type="{input_type}" name="harmless" value="v-s3cr3t" />'
    out = scrub_text(html)
    assert "v-s3cr3t" not in out
    html_unquoted = f"<input type={input_type} name=harmless value=v-s3cr3t>"
    assert "v-s3cr3t" not in scrub_text(html_unquoted)


def test_visible_input_with_harmless_name_keeps_its_value() -> None:
    html = '<input type="text" name="scope" value="openid" />'
    assert scrub_text(html) == html


def test_masks_multipart_parts_by_name() -> None:
    boundary = "XyZb0undary"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="Input.Password"\r\n\r\n'
        "pw-s3cr3t\r\n"
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="scope"\r\n\r\n'
        "openid\r\n"
        f"--{boundary}--\r\n"
    ).encode()
    out = scrub_multipart(body, f"multipart/form-data; boundary={boundary}")
    assert out == [["Input.Password", "<redacted>"], ["scope", "openid"]]


def test_multipart_without_a_boundary_raises() -> None:
    with pytest.raises(ValueError, match="boundary"):
        scrub_multipart(b"garbage", "multipart/form-data")


def test_brackets_in_a_key_do_not_hide_its_suffix() -> None:
    assert scrub_form("listIds[]=4711&listIds%5B%5D=4712") == [
        ["listIds[]", "<id>"],
        ["listIds[]", "<id>"],
    ]


def test_known_secret_matches_a_json_number() -> None:
    assert scrub_json({"count": 1234567, "n": 2}, secrets=["1234567"]) == {
        "count": "<redacted>",
        "n": 2,
    }


def test_multipart_part_that_is_not_utf8_becomes_binary() -> None:
    boundary = "XyZb0undary"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="upload"\r\n\r\n'.encode()
        + b"\xff\xfe\x00raw"
        + f"\r\n--{boundary}--\r\n".encode()
    )
    out = scrub_multipart(body, f"multipart/form-data; boundary={boundary}")
    assert out == [["upload", "<binary>"]]


def test_data_attributes_are_not_the_name_or_type_attribute() -> None:
    html = '<input data-name="code" data-type="hidden" name="scope" type="text" value="openid">'
    assert scrub_text(html) == html


def test_masks_escaped_json_pairs_in_text() -> None:
    text = 'payload={\\"refresh_token\\":\\"rt-s3cr3t\\",\\"keep\\":\\"ok\\"}'
    out = scrub_text(text)
    assert "rt-s3cr3t" not in out
    assert '\\"keep\\":\\"ok\\"' in out


@pytest.mark.parametrize("key", ["kunde", "kundenr", "kundenummer", "kundeNavn"])
def test_masks_danish_customer_keys(key: str) -> None:
    assert scrub_json({key: "k-s3cr3t"}) == {key: "<redacted>"}


@pytest.mark.parametrize("attribute", ["value", "data-value", "data-original-value"])
def test_masks_every_value_attribute_of_a_masked_input(attribute: str) -> None:
    html = f'<input type="hidden" name="x" {attribute}="tok-s3cr3t">'
    assert "tok-s3cr3t" not in scrub_text(html)


def test_escaped_json_value_with_an_escaped_quote_inside() -> None:
    text = 'payload={\\"password\\":\\"ab\\\\\\"cd\\",\\"keep\\":\\"ok\\"}'
    out = scrub_text(text)
    assert "cd" not in out
    assert "ab" not in out
    assert '\\"keep\\":\\"ok\\"' in out


def test_masks_a_container_under_a_masked_key_in_escaped_json() -> None:
    text = 'payload={\\"address\\":{\\"street\\":\\"Hidden } Way 1\\",\\"n\\":[1]},\\"keep\\":1}'
    out = scrub_text(text)
    assert "Hidden" not in out
    assert "Way 1" not in out
    assert out == 'payload={\\"address\\":\\"<redacted>\\",\\"keep\\":1}'


@pytest.mark.parametrize(
    ("value", "secret"), [(1234567.0, "1234567"), (1234567, "1234567.0"), (12.5, "12.5")]
)
def test_numeric_secret_matches_int_and_float_spellings(value: float, secret: str) -> None:
    assert scrub_json({"x": value}, secrets=[secret]) == {"x": "<redacted>"}


def test_escaped_container_scan_skips_escaped_inner_quotes() -> None:
    # The inner JSON holds the string `a"} Hidden`, written `a\\\"} Hidden` once escaped.
    text = 'p={\\"member\\":{\\"note\\":\\"a\\\\\\"} Hidden\\"},\\"keep\\":1}'
    out = scrub_text(text)
    assert "Hidden" not in out
    assert out == 'p={\\"member\\":\\"<redacted>\\",\\"keep\\":1}'


def test_escaped_container_scan_closes_after_an_escaped_backslash() -> None:
    # The inner JSON holds the string `a\`, written `a\\\\` once escaped.
    text = 'p={\\"member\\":{\\"note\\":\\"a\\\\\\\\\\"},\\"keep\\":1}'
    assert scrub_text(text) == 'p={\\"member\\":\\"<redacted>\\",\\"keep\\":1}'


def test_input_name_is_read_after_html_unescaping() -> None:
    html = '<input type="text" name="pass&#119;ord" value="pw-s3cr3t">'
    assert "pw-s3cr3t" not in scrub_text(html)


def test_truncated_escaped_string_ends_where_its_enclosing_string_closes() -> None:
    text = json.dumps({"payload": '{"password": "ab-s3cr3t', "keep": "kpvisible"})
    out = scrub_text(text)
    assert "ab-s3cr3t" not in out
    assert out.endswith('"keep": "kpvisible"}')


def test_truncated_escaped_container_ends_where_its_enclosing_string_closes() -> None:
    text = json.dumps({"payload": '{"address": {"street": "Hidden', "keep": "kpvisible"})
    out = scrub_text(text)
    assert "Hidden" not in out
    assert out.endswith('"keep": "kpvisible"}')


def test_escaped_container_ends_where_a_shallower_string_closes() -> None:
    inner = json.dumps({"q": '{"address": {"street": 1', "keep": "kpvisible"})
    out = scrub_text(json.dumps({"p": inner}))
    assert "street" not in out
    assert 'keep\\": \\"kpvisible' in out


@pytest.mark.parametrize(
    "tag",
    [
        '<input type="text" name="note" name="password" value="pw-s3cr3t">',
        '<input type="text" type="hidden" name="note" value="pw-s3cr3t">',
    ],
)
def test_a_repeated_name_or_type_attribute_still_masks(tag: str) -> None:
    assert "pw-s3cr3t" not in scrub_text(tag)


@pytest.mark.parametrize(
    "key",
    [
        "login_hint",
        "loginHint",
        "query",
        "login",
        "Input.Login",
        "userLogin",
        "kode",
        "engangskode",
        "smsKode",
        "pinkode",
        "bekræftelseskode",
        "sikkerhedskode",
        "street",
        "streetAddress",
        "birthdate",
        "birth_date",
        "dateOfBirth",
        "kortnummer",
        "kortnr",
        "pin",
        "Input.Pin",
        "pinCode",
        "city",
        "homeCity",
        "zip",
        "zipCode",
        "kort",
        "bonusKort",
        "medlemsKort",
        "cardNumber",
        "card_no",
        "cardNum",
        "paymentCardNumber",
    ],
)
def test_masks_login_danish_code_address_birth_card_and_query_keys(key: str) -> None:
    assert scrub_json({key: "v-s3cr3t"}) == {key: "<redacted>"}


def test_masks_autocomplete_query_parameter() -> None:
    out = scrub_url("https://api.example.test/v1/auto-complete?query=havregryn&limit=5")
    assert out == "https://api.example.test/v1/auto-complete?query=<redacted>&limit=5"


@pytest.mark.parametrize(
    "key",
    [
        "loginUrl",
        "logoutEndpoint",
        "shopping",
        "capacity",
        "gzip",
        "short",
        "cardType",
        "discard",
    ],
)
def test_non_secret_keys_sharing_substrings_stay_visible(key: str) -> None:
    assert scrub_json({key: "visible"}) == {key: "visible"}


def test_masks_known_secret_when_html_escaped_with_or_without_quotes() -> None:
    secret = 'pa&ss<w>"' + "'1"
    assert scrub_text(f"<p>{html.escape(secret)}</p>", secrets=[secret]) == "<p><redacted></p>"
    assert (
        scrub_text(f"<p>{html.escape(secret, quote=False)}</p>", secrets=[secret])
        == "<p><redacted></p>"
    )


def test_masks_phone_after_percent_encoded_delimiters_and_inside_return_urls() -> None:
    assert scrub_text("?note=ring%2012345678&k=1") == "?note=ring%20<redacted>&k=1"
    assert scrub_text("%2212345678%22") == "%22<redacted>%22"
    assert (
        scrub_text("note%3D12%2B34%2B56%2B78%26keep%3Dkpvisible")
        == "note%3D<redacted>%26keep%3Dkpvisible"
    )
    assert (
        scrub_text("note%253D12%252B34%252B56%252B78%2526keep%253Dkpvisible")
        == "note%253D<redacted>%2526keep%253Dkpvisible"
    )
    assert (
        scrub_text("note%253D%25252B45%252D12%252D34%252D56%252D78%2526keep%253D1")
        == "note%253D<redacted>%2526keep%253D1"
    )
    assert scrub_text("%3112345678") == "%3112345678"


def test_masks_bearer_cookie_uuid_and_long_token_after_percent_encoded_delimiters() -> None:
    assert (
        scrub_text("note%3DBearer%2Bbr7tok%26keep%3Dkpvisible")
        == "note%3DBearer <token>%26keep%3Dkpvisible"
    )
    assert (
        scrub_text("note%253DBearer%252Bbr7tok%2526keep%253Dkpvisible")
        == "note%253DBearer <token>%2526keep%253Dkpvisible"
    )
    assert (
        scrub_text("note%253Didsrv%25253Dck7val%2526keep%253Dkpvisible")
        == "note%253Didsrv%25253D<redacted>%2526keep%253Dkpvisible"
    )
    assert (
        scrub_text("note%3D123e4567-e89b-12d3-a456-426614174000%26keep%3Dkpvisible")
        == "note%3D<uuid>%26keep%3Dkpvisible"
    )
    assert scrub_text(f"note%3D{_LONG}%26keep%3Dkpvisible") == "note%3D<token>%26keep%3Dkpvisible"
    assert (
        scrub_text(f"note%253D{_LONG}%2526keep%253Dkpvisible")
        == "note%253D<token>%2526keep%253Dkpvisible"
    )


def test_masks_uuid_and_long_token_after_percent_encoded_control_bytes() -> None:
    # An analytics id seen in a real capture: a UUID between `%01` separators.
    assert (
        scrub_text("note=DSID_1%01123e4567-e89b-12d3-a456-426614174000%011")
        == "note=DSID_1%01<uuid>%011"
    )
    assert scrub_text(f"x=a%1F{_LONG}%1Fb") == "x=a%1F<token>%1Fb"
    assert scrub_text(f"x=a%2501{_LONG}") == "x=a%2501<token>"


def test_masks_html_quot_json_pairs_scalars_and_containers() -> None:
    assert (
        scrub_text(
            '<div data-cfg="{&quot;password&quot;: &quot;pw-s3cr3t&quot;, &quot;keep&quot;: &quot;kpvisible&quot;}"></div>'
        )
        == '<div data-cfg="{&quot;password&quot;: &quot;<redacted>&quot;, &quot;keep&quot;: &quot;kpvisible&quot;}"></div>'
    )
    assert (
        scrub_text(
            r'<div data-cfg="{&quot;password&quot;: &quot;ab\&quot;cd&quot;, &quot;keep&quot;: &quot;kpvisible&quot;}"></div>'
        )
        == '<div data-cfg="{&quot;password&quot;: &quot;<redacted>&quot;, &quot;keep&quot;: &quot;kpvisible&quot;}"></div>'
    )
    assert (
        scrub_text(
            r'<div data-cfg="{&quot;password&quot;: &quot;ab\\&quot;, &quot;keep&quot;: &quot;kpvisible&quot;}"></div>'
        )
        == '<div data-cfg="{&quot;password&quot;: &quot;<redacted>&quot;, &quot;keep&quot;: &quot;kpvisible&quot;}"></div>'
    )
    assert (
        scrub_text('<div data-cfg="{&quot;memberNumber&quot;: 12345, &quot;keep&quot;: 1}"></div>')
        == '<div data-cfg="{&quot;memberNumber&quot;: &quot;<redacted>&quot;, &quot;keep&quot;: 1}"></div>'
    )
    assert (
        scrub_text(
            r'<div data-cfg="{&quot;member&quot;: {&quot;note&quot;: &quot;a\&quot;} Hidden&quot;}, &quot;keep&quot;: 1}"></div>'
        )
        == '<div data-cfg="{&quot;member&quot;: &quot;<redacted>&quot;, &quot;keep&quot;: 1}"></div>'
    )
    assert (
        scrub_text(
            r'<div data-cfg="{&quot;member&quot;: {&quot;note&quot;: &quot;a\\&quot;}, &quot;keep&quot;: 1}"></div>'
        )
        == '<div data-cfg="{&quot;member&quot;: &quot;<redacted>&quot;, &quot;keep&quot;: 1}"></div>'
    )


def test_truncated_html_quot_json_stops_before_enclosing_attribute_quote() -> None:
    out_double = scrub_text(
        '<div data-cfg="{&quot;password&quot;: &quot;ab-s3cr3t" data-keep="kpvisible"></div>'
    )
    assert "ab-s3cr3t" not in out_double
    assert out_double.endswith('" data-keep="kpvisible"></div>')

    out_single = scrub_text(
        "<div data-cfg='{&quot;password&quot;: &quot;ab-s3cr3t' data-keep='kpvisible'></div>"
    )
    assert "ab-s3cr3t" not in out_single
    assert out_single.endswith("' data-keep='kpvisible'></div>")

    out_container_str = scrub_text(
        '<div data-cfg="{&quot;address&quot;: {&quot;street&quot;: &quot;Hidden" data-keep="kpvisible"></div>'
    )
    assert "Hidden" not in out_container_str
    assert out_container_str.endswith('" data-keep="kpvisible"></div>')

    out_container_scalar = scrub_text(
        '<div data-cfg="{&quot;address&quot;: {&quot;street&quot;: 1" data-keep="kpvisible"></div>'
    )
    assert "street" not in out_container_scalar
    assert out_container_scalar.endswith('" data-keep="kpvisible"></div>')


def test_masks_double_encoded_and_plus_tagged_email() -> None:
    assert (
        scrub_text("note%253Dsome.one%2540example.dk%2526k%253D1")
        == "note%253D<redacted>%2526k%253D1"
    )
    assert scrub_text("note=some.one%2Btag%40example.dk&k=1") == "note=<redacted>&k=1"


def test_email_rule_does_not_backtrack_quadratically_on_encoded_plus() -> None:
    payload = "a%2B" * 25_000
    started = time.perf_counter()
    scrub_text(payload)
    assert time.perf_counter() - started < 0.5


def test_masks_uuid_and_long_token_after_encoded_non_ascii_bytes() -> None:
    assert (
        scrub_text("note=%E2%80%9C123e4567-e89b-12d3-a456-426614174000%E2%80%9D")
        == "note=%E2%80%9C<uuid>%E2%80%9D"
    )
    assert scrub_text(f"note=%E2%80%9C{_LONG}%E2%80%9D") == "note=%E2%80%9C<token>%E2%80%9D"
    assert scrub_text(f"note=%6A{_LONG}") == "note=%6A<token>"


def test_email_rule_does_not_backtrack_quadratically_without_at_sign() -> None:
    payload = "A+" * 25_000
    started = time.perf_counter()
    out = scrub_text(payload)
    elapsed = time.perf_counter() - started
    assert out == payload
    assert elapsed < 0.5


def test_masks_values_under_percent_encoded_json_keys() -> None:
    email = "some.one" + "@example.dk"
    inner = json.dumps({"email": email, "memberNumber": 1234567, "listId": 7, "lang": "da"})
    once = quote(inner, safe="")
    out = scrub_url(f"https://example.test/cb?data={once}")
    _assert_absent(out, email)
    assert "1234567" not in out
    assert "%22lang%22%3A%20%22da%22" in out
    twice = quote(once, safe="")
    out = scrub_url(f"https://example.test/cb?r={twice}")
    _assert_absent(out, email)
    assert "1234567" not in out


def test_masks_unquoted_javascript_object_keys() -> None:
    secret = "s3cret" + "-value"
    out = scrub_text(f'init({{memberNumber: 1234567, password:"{secret}", lang: "da"}})')
    assert "1234567" not in out
    assert secret not in out
    assert 'lang: "da"' in out
    code = "f({name: e.name, password: t.password})"
    assert scrub_text(code) == code


@pytest.mark.parametrize("quot", ["&#34;", "&#x22;", "&#X22;"])
def test_masks_numeric_reference_quoted_attribute_json(quot: str) -> None:
    secret = "s3cret" + "-value"
    attribute = f'<div data-x="{{{quot}password{quot}: {quot}{secret}{quot}, {quot}lang{quot}: {quot}da{quot}}}">'
    out = scrub_text(attribute)
    assert secret not in out
    assert f"{quot}lang{quot}: {quot}da{quot}" in out


def test_masks_the_value_beside_a_masked_name_in_an_ory_ui_node() -> None:
    email = "some.one" + "@example.dk"
    token = "c5rf" + "-value"
    node = {
        "ui": {
            "nodes": [
                {"attributes": {"name": "identifier", "type": "text", "value": email}},
                {"attributes": {"name": "csrf_token", "type": "hidden", "value": token}},
                {"attributes": {"name": "x", "type": "password", "value": "pw" + "-val"}},
                {"attributes": {"name": "method", "type": "submit", "value": "password"}},
            ]
        }
    }
    out = json.dumps(scrub_json(node))
    assert email not in out
    assert token not in out
    assert "pw-val" not in out
    assert '"value": "password"' in out


@pytest.mark.parametrize(
    "cpr", ["0101" + "901234", "3112" + "85-4321", "1503" + "70%2D1111", "1503" + "70%252D1111"]
)
def test_masks_a_cpr_number(cpr: str) -> None:
    assert scrub_text(f"note={cpr}&x=1") == "note=<redacted>&x=1"
    assert scrub_text(f"q=cpr%20{cpr}") == "q=cpr%20<redacted>"


@pytest.mark.parametrize("cpr", ["1203" + "851234", "0501" + "851234"])
def test_masks_a_cpr_number_held_as_a_json_integer(cpr: str) -> None:
    assert scrub_json({"x": int(cpr)}) == {"x": "<redacted>"}


@pytest.mark.parametrize(
    "kept",
    [
        "3201" + "901234",  # day 32
        "0113" + "901234",  # month 13
        "0101" + "9012345",  # eleven digits
        "x 1765" + "432100",  # a 2025 Unix time: month 65
        "2026-12-05",
    ],
)
def test_keeps_digit_runs_that_are_not_a_cpr_number(kept: str) -> None:
    assert scrub_text(kept) == kept


def test_masks_standard_base64_split_by_plus_and_slash() -> None:
    secret = base64.b64encode(bytes(range(200, 248))).decode()
    assert max(len(run) for run in secret.replace("/", "+").split("+")) < 32
    assert scrub_text(f'{{"blob": "x {secret}"}}') == '{"blob": "x <token>"}'
    encoded = quote(secret, safe="")
    assert scrub_text(f"note={encoded}&k=1") == "note=<token>&k=1"


@pytest.mark.parametrize(
    "kept",
    [
        "/shopping/lists/items/categories/units",
        "/v1/Shopping/Lists/Items/Categories",
        "/v1/AppConfiguration/GetSettingsForUser/Default",
        "a+b+c+d+e+f+g+h+i+j+k+l+m+n+o+p+q+r",
    ],
)
def test_keeps_paths_and_sums_that_only_look_like_base64(kept: str) -> None:
    assert scrub_text(kept) == kept


def test_base64_rule_is_linear_on_long_runs() -> None:
    payload = ("Ab3%2B" * 20_000) + " " + ("a/b+" * 20_000)
    started = time.perf_counter()
    scrub_text(payload)
    assert time.perf_counter() - started < 0.5


def test_keeps_a_shopping_list_item_state_and_masks_an_oauth_state() -> None:
    items = [{"id": 1, "name": "Milk", "state": "Normal"}, {"state": "Completed"}]
    assert scrub_json({"items": items})["items"][0]["state"] == "Normal"  # type: ignore[index]
    assert scrub_json(items)[1]["state"] == "Completed"  # type: ignore[index]
    assert scrub_json({"state": "abc" + "123xyz"}) == {"state": "<redacted>"}
    assert scrub_text('{"state": "Completed"}') == '{"state": "Completed"}'
    assert scrub_text('{"state": "rand' + 'om1"}') == '{"state": "<redacted>"}'


def test_base64_rule_keeps_the_path_words_around_a_random_segment() -> None:
    blob = base64.b64encode(bytes(range(200, 248))).decode()
    url_text = f"see https://cdn.example.test/api/images/upload/item/{blob}/thumb"
    assert (
        scrub_text(url_text) == "see https://cdn.example.test/api/images/upload/item/<token>/thumb"
    )


def test_base64_rule_leaves_a_base64url_token_whole_for_the_long_token_rule() -> None:
    token = base64.urlsafe_b64encode(bytes(range(200, 248))).decode()
    assert "_" in token
    out = scrub_url(f"https://cdn.example.test/v1/files/{token}?for=web")
    assert out == "https://cdn.example.test/v1/files/<token>?for=web"


def test_base64_rule_keeps_the_slash_after_a_masked_path_id() -> None:
    blob = base64.b64encode(bytes(range(200, 248))).decode()
    out = scrub_url(f"https://cdn.example.test/media/1234/{blob}(a100).png")
    assert out == "https://cdn.example.test/media/<id>/<token>(a100).png"


def _random_alnum(length: int) -> str:
    """A random-looking base64 run with no `+` or `/`, built from fixed bytes."""
    run = base64.b64encode(bytes((i * 37 + 11) % 256 for i in range(48))).decode()
    run = run.replace("+", "").replace("/", "")
    assert len(run) >= length
    return run[:length]


def test_base64_rule_masks_a_random_run_behind_a_word_like_segment() -> None:
    secret = _random_alnum(31)
    out = scrub_text(f"note ab/{secret} end")
    assert secret not in out
    assert out == "note <token> end"


def test_base64_rule_masks_a_random_run_whose_end_segment_reads_as_a_word() -> None:
    blob = base64.b64encode(bytes(range(200, 248))).decode()
    out = scrub_text(f"x {blob}/Kqz y")
    assert blob not in out
    assert "<token>" in out


@pytest.mark.parametrize("depth", [1, 2])
def test_encoded_json_string_with_an_escaped_quote_is_masked_whole(depth: int) -> None:
    text = json.dumps({"password": 'ab"cdefgh', "lang": "da"})
    for _ in range(depth):
        text = quote(text, safe="")
    out = scrub_text(f"data={text}")
    assert "cdefgh" not in out
    assert "ab" not in out.replace("lang", "").replace("data", "")
    assert "da" in out


def test_encoded_json_string_with_a_raw_apostrophe_is_masked() -> None:
    # As `encodeURIComponent` writes it: `'` stays plain.
    text = quote(json.dumps({"address": "Sankt Hans' Gade 1", "lang": "da"}), safe="'")
    out = scrub_text(f"data={text}")
    assert "Sankt" not in out
    assert "Gade" not in out


def test_encoded_json_string_that_never_closes_is_masked_to_the_delimiter() -> None:
    out = scrub_text("data=%7B%22password%22%3A%22abc%20def&next=1")
    assert "abc" not in out
    assert "def" not in out
    assert out.endswith("&next=1")


@pytest.mark.parametrize(
    "payload",
    [
        ("Ab3%2B" * 20_000) + "_",
        ("Ab3%2F" * 20_000) + "-",
        "{a:`" * 25_000,
        "{a:`" + "x" * 100_000,
        "%2522k%2522%253A%2522" * 5_000,
        "%22password%22%3A%22" + "%5C" * 50_000,
        "%22password%22%3A%22" + "%5c!" * 25_000 + "\x00",
    ],
)
def test_new_rules_are_linear_on_adversarial_input(payload: str) -> None:
    started = time.perf_counter()
    scrub_text(payload)
    assert time.perf_counter() - started < 0.5


def test_item_state_is_kept_on_every_text_carrier() -> None:
    encoded = quote(json.dumps({"state": "Completed"}), safe="")
    assert "Completed" in scrub_text(f"d={encoded}")
    assert scrub_text('f({state: "Normal"})') == 'f({state: "Normal"})'
    quot = '<div data-x="{&quot;state&quot;: &quot;Normal&quot;}">'
    assert scrub_text(quot) == quot
    assert "rand" not in scrub_text('f({state: "rand' + 'om1"})')
