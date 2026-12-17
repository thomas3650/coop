"""Setup: the email login and its fallback, the paste-back login; the choice of list,
re-authentication, and the options: the MCP token, the read interval and the receipt interval.

In the email login the owner types the email or phone; Home Assistant starts Coop's login with it
and shows the MitID link. The owner approves in a browser, which stops at a Coop page that asks to
open the app, and pastes that page's address here; Home Assistant finishes the login.

When the email login is unavailable, the paste-back login takes its place: the browser stops at
addresses only the app can open; the owner pastes each one here and gets the next address to
open, until the last one carries the code.

Home Assistant never logs in on its own: re-authentication is this same flow, started by the
owner. No email or phone, pasted address, code, link, cookie or token is logged; a refused paste
or a stopped email login logs only the client's fixed reason.
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Mapping
from typing import Any

import aiohttp
import probatio
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)
from homeassistant.util.ssl import get_default_context

from . import const, tokens_data
from .const import (
    CONF_EMAIL_OR_PHONE,
    CONF_ID_TOKEN,
    CONF_INSTALLATION_ID,
    CONF_LIST_ID,
    CONF_LOGIN_REFUSED,
    CONF_SESSION_COOKIE,
    CONF_SESSION_EXPIRES_AT,
    DEFAULT_READ_INTERVAL,
    DEFAULT_RECEIPT_INTERVAL,
    DOMAIN,
    MAX_READ_INTERVAL,
    MAX_RECEIPT_INTERVAL,
    MIN_READ_INTERVAL,
    MIN_RECEIPT_INTERVAL,
    OPT_MCP_TOKEN_DIGEST,
    OPT_READ_INTERVAL,
    OPT_RECEIPT_INTERVAL,
)
from .coop_client import (
    BadRedirectAddress,
    CoopError,
    CoopSession,
    EarlierLoginAddress,
    EmailLogin,
    EmailLoginUnavailable,
    LoginRequest,
    OpenNext,
    RemoteConfiguration,
    ShoppingList,
    ShoppingListClient,
    Tokens,
    begin_login,
    fetch_remote_configuration,
    finish_email_login,
    finish_login,
    new_installation_id,
    read_pasted_address,
    start_email_login,
)
from .mcp import token_digest

_LOGGER = logging.getLogger(__name__)

CONF_ADDRESS = "address"
MAX_ADDRESS_LENGTH = 8192
# The longest email address there can be.
MAX_EMAIL_LENGTH = 254
# What only an email login keeps; a paste-back login drops them, so none outlives its login.
_EMAIL_LOGIN_KEYS = (CONF_ID_TOKEN, CONF_SESSION_COOKIE, CONF_SESSION_EXPIRES_AT)
# Characters that would end or break a Markdown link's address.
_MARKDOWN_ESCAPES = str.maketrans(
    {"(": "%28", ")": "%29", " ": "%20", "<": "%3C", ">": "%3E", "[": "%5B", "]": "%5D"}
)


def _link(url: str) -> str:
    return url.translate(_MARKDOWN_ESCAPES)


def _attempt_session() -> aiohttp.ClientSession:
    """A web session for one email login attempt, with a cookie jar of its own.

    Not Home Assistant's shared session, nor one from its helper: those put Home Assistant's own
    User-Agent ahead of the headers the client sends, so the login would not send the headers in
    the order the app's web view sends them; and their redirect check looks up the host of every
    redirect, the login's end address `mobile-app` included. This session adds no header of its
    own, and Coop's login cookies stay in it until it is closed, with its connector.

    It trusts the certificates Home Assistant's own sessions trust: Home Assistant's default
    client SSL context, the one its shared session's verifying connector uses.
    """
    return aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=get_default_context()),
        cookie_jar=aiohttp.CookieJar(),
    )


class CoopConfigFlow(ConfigFlow, domain=DOMAIN):
    """Log in to Coop and pick the shared list."""

    VERSION = 1

    def __init__(self) -> None:
        self._config: RemoteConfiguration | None = None
        self._installation_id = ""
        self._login: LoginRequest | None = None
        self._link = ""
        self._tokens: Tokens | None = None
        self._lists: list[ShoppingList] | None = None
        self._email_or_phone = ""
        self._email_login: EmailLogin | None = None
        self._login_http: aiohttp.ClientSession | None = None
        self._login_data: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> CoopOptionsFlow:
        return CoopOptionsFlow()

    async def _fetch_config(self) -> RemoteConfiguration:
        return await fetch_remote_configuration(
            async_get_clientsession(self.hass), const.CONFIG_URL
        )

    def _begin_login(self) -> None:
        """A new login attempt; local only, nothing is sent."""
        assert self._config is not None  # noqa: S101 - set before any login starts
        self._login = begin_login(self._config, self._installation_id)
        self._link = self._login.url

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Read the app's configuration and go on to the login; if it cannot be read, a form
        with no fields offers to try again. Each try is one request, started by the owner."""
        try:
            self._config = await self._fetch_config()
        except CoopError:
            return self.async_show_form(
                step_id="user",
                data_schema=probatio.Schema({}),
                errors={"base": "cannot_connect"},
            )
        self._installation_id = new_installation_id()
        return await self.async_step_email()

    async def async_step_email(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The email or phone the owner logs in to Coop with; submitting it starts the login."""
        errors: dict[str, str] = {}
        if user_input is not None:
            typed = user_input[CONF_EMAIL_OR_PHONE].strip()
            if not typed or len(typed) > MAX_EMAIL_LENGTH:
                errors[CONF_EMAIL_OR_PHONE] = "bad_email"
            else:
                self._email_or_phone = typed
                return await self._start_email_login()
        return self._email_form(errors)

    def _email_form(self, errors: dict[str, str]) -> ConfigFlowResult:
        if self._email_or_phone:
            field = probatio.Required(CONF_EMAIL_OR_PHONE, default=self._email_or_phone)
        else:
            field = probatio.Required(CONF_EMAIL_OR_PHONE)
        return self.async_show_form(
            step_id="email", data_schema=probatio.Schema({field: str}), errors=errors
        )

    async def _start_email_login(self) -> ConfigFlowResult:
        assert self._config is not None  # noqa: S101 - set before any login starts
        self._login_http = _attempt_session()
        try:
            self._email_login = await start_email_login(
                self._login_http,
                self._config,
                self._installation_id,
                self._email_or_phone,
                login_page_origin=const.LOGIN_PAGE_ORIGIN,
            )
        except EmailLoginUnavailable as err:
            await self._end_email_login()
            return self._fall_back(err)
        except CoopError:
            await self._end_email_login()
            return self._email_form({"base": "cannot_connect"})
        return self._email_login_form({})

    async def async_step_email_login(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The MitID link, and the field for the address the browser stopped at after MitID."""
        assert self._config is not None and self._email_login is not None  # noqa: S101
        assert self._login_http is not None  # noqa: S101
        errors: dict[str, str] = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            try:
                if len(address) > MAX_ADDRESS_LENGTH:
                    raise BadRedirectAddress("the address is too long")
                result = await finish_email_login(
                    self._login_http, self._config, self._email_login, address
                )
            except BadRedirectAddress as err:
                # Nothing was sent: the same attempt waits for the right address. The client's
                # reason is fixed text; the address itself is never logged.
                _LOGGER.debug("The pasted login address was refused: %s", err)
                earlier = isinstance(err, EarlierLoginAddress)
                errors[CONF_ADDRESS] = "earlier_login" if earlier else "bad_address"
            except EmailLoginUnavailable as err:
                await self._end_email_login()
                return self._fall_back(err)
            except CoopError:
                # The attempt is spent; a new one starts from the email.
                await self._end_email_login()
                return self._email_form({"base": "cannot_connect"})
            except Exception:
                # Any other fault ends the attempt too, so a half-run one is never pasted into.
                await self._end_email_login()
                raise
            else:
                await self._end_email_login()
                return await self._logged_in(
                    result.tokens,
                    {
                        CONF_ID_TOKEN: result.id_token,
                        CONF_SESSION_COOKIE: result.session_cookie,
                        CONF_SESSION_EXPIRES_AT: result.session_expires_at,
                    },
                )
        return self._email_login_form(errors)

    def _email_login_form(self, errors: dict[str, str]) -> ConfigFlowResult:
        assert self._email_login is not None  # noqa: S101
        return self.async_show_form(
            step_id="email_login",
            data_schema=probatio.Schema({probatio.Required(CONF_ADDRESS): str}),
            description_placeholders={"link": _link(self._email_login.mitid_url)},
            errors=errors,
        )

    async def _end_email_login(self) -> None:
        """The attempt is over: close its session, with Coop's login cookies in it."""
        http, self._login_http, self._email_login = self._login_http, None, None
        if http is not None:
            await http.close()

    @callback
    def async_remove(self) -> None:
        """A flow that ends or is abandoned with an attempt open closes its session."""
        if self._login_http is not None:
            self.hass.async_create_task(self._end_email_login())

    def _fall_back(self, err: EmailLoginUnavailable) -> ConfigFlowResult:
        """The paste-back login, from a new link; nothing is sent until the owner pastes."""
        # The client's reason is fixed text naming the step.
        _LOGGER.debug("Offering the paste-back login: %s", err)
        self._begin_login()
        return self._login_form("login", {"base": "email_login_unavailable"})

    async def async_step_login(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The first link to open, and the field for the address the browser stopped at."""
        return await self._paste_back("login", user_input)

    async def async_step_login_next(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The next address to open in the same browser."""
        return await self._paste_back("login_next", user_input)

    async def _paste_back(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        assert self._config is not None and self._login is not None  # noqa: S101
        errors: dict[str, str] = {}
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            try:
                if len(address) > MAX_ADDRESS_LENGTH:
                    raise BadRedirectAddress("the address is too long")
                answer = read_pasted_address(self._config, self._login, address)
            except BadRedirectAddress as err:
                # The client's reason is fixed text; the address itself is never logged.
                _LOGGER.debug("The pasted login address was refused: %s", err)
                earlier = isinstance(err, EarlierLoginAddress)
                errors[CONF_ADDRESS] = "earlier_login" if earlier else "bad_address"
            else:
                if isinstance(answer, OpenNext):
                    self._link = answer.url
                    return self._login_form("login_next", {})
                try:
                    tokens = await finish_login(
                        async_get_clientsession(self.hass), self._config, self._login, answer
                    )
                except BadRedirectAddress as err:
                    _LOGGER.debug("Coop refused the login's code: %s", err)
                    # Coop refused the code; the login starts again from a new link.
                    self._begin_login()
                    return self._login_form("login", {"base": "code_refused"})
                except CoopError:
                    errors["base"] = "cannot_connect"
                else:
                    return await self._logged_in(tokens, {})
        return self._login_form(step_id, errors)

    def _login_form(self, step_id: str, errors: dict[str, str]) -> ConfigFlowResult:
        return self.async_show_form(
            step_id=step_id,
            data_schema=probatio.Schema({probatio.Required(CONF_ADDRESS): str}),
            description_placeholders={"link": _link(self._link)},
            errors=errors,
        )

    async def _logged_in(
        self, tokens: Tokens, email_login_data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Keep the tokens, the email or phone, and what an email login adds (none of it after a
        paste-back login)."""
        self._tokens = tokens
        self._login_data = {CONF_EMAIL_OR_PHONE: self._email_or_phone, **email_login_data}
        if self.source == SOURCE_REAUTH:
            # The installation id, the list and the MCP token stay as they were; an earlier email
            # login's keys go, unless this login brought new ones. The mark of a refused login
            # goes in the same update, so the reload that follows reads again.
            entry = self._get_reauth_entry()
            dropped = (*_EMAIL_LOGIN_KEYS, CONF_LOGIN_REFUSED)
            kept = {k: v for k, v in entry.data.items() if k not in dropped}
            return self.async_update_reload_and_abort(
                entry, data={**kept, **tokens_data(tokens), **self._login_data}
            )
        return await self.async_step_pick_list()

    async def _keep_tokens(self, tokens: Tokens) -> None:
        self._tokens = tokens

    async def async_step_pick_list(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """One list is used; of several, the owner picks one."""
        assert self._config is not None and self._tokens is not None  # noqa: S101
        if self._lists is None:
            http = async_get_clientsession(self.hass)
            session = CoopSession(http, self._config, self._tokens, self._keep_tokens)
            try:
                self._lists = await ShoppingListClient(
                    http, self._config, session
                ).list_shopping_lists()
            except CoopError:
                return self.async_abort(reason="cannot_connect")
        if not self._lists:
            return self.async_abort(reason="no_lists")
        if len(self._lists) == 1:
            return self._create(self._lists[0].id)
        errors: dict[str, str] = {}
        if user_input is not None:
            chosen = user_input.get(CONF_LIST_ID)
            for shopping_list in self._lists:
                if str(shopping_list.id) == chosen:
                    return self._create(shopping_list.id)
            errors[CONF_LIST_ID] = "unknown_list"
        options = [SelectOptionDict(value=str(lst.id), label=lst.name) for lst in self._lists]
        return self.async_show_form(
            step_id="pick_list",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_LIST_ID): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
            errors=errors,
        )

    def _create(self, list_id: int) -> ConfigFlowResult:
        assert self._tokens is not None  # noqa: S101
        return self.async_create_entry(
            title="Coop",
            data={
                CONF_INSTALLATION_ID: self._installation_id,
                # The tokens as they are now: reading the lists may have refreshed them.
                **tokens_data(self._tokens),
                **self._login_data,
                CONF_LIST_ID: list_id,
            },
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Nothing is sent until the owner starts the login again here."""
        errors: dict[str, str] = {}
        if user_input is not None:
            entry = self._get_reauth_entry()
            try:
                self._config = await self._fetch_config()
            except CoopError:
                errors["base"] = "cannot_connect"
            else:
                # The same installation id as before: to Coop this is the same app, logging in
                # again.
                self._installation_id = entry.data[CONF_INSTALLATION_ID]
                self._email_or_phone = entry.data.get(CONF_EMAIL_OR_PHONE, "")
                return await self.async_step_email()
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=probatio.Schema({}), errors=errors
        )


class CoopOptionsFlow(OptionsFlow):
    """Create, replace or remove the MCP token; set the read interval and the receipt interval."""

    def __init__(self) -> None:
        self._token = ""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=["create_token", "remove_token", "read_interval", "receipt_interval"],
        )

    async def async_step_create_token(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show a new token once; on submit, keep only its digest, replacing any old one."""
        if user_input is None or not self._token:
            self._token = secrets.token_urlsafe(32)
            return self.async_show_form(
                step_id="create_token",
                data_schema=probatio.Schema({}),
                description_placeholders={"token": self._token},
            )
        digest = token_digest(self._token)
        self._token = ""
        return self.async_create_entry(
            data={**self.config_entry.options, OPT_MCP_TOKEN_DIGEST: digest}
        )

    async def async_step_remove_token(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove the token: the endpoint is off again."""
        return self.async_create_entry(
            data={k: v for k, v in self.config_entry.options.items() if k != OPT_MCP_TOKEN_DIGEST}
        )

    async def async_step_read_interval(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Minutes between the reads of the list; it takes effect without a reload."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    **self.config_entry.options,
                    OPT_READ_INTERVAL: int(user_input[OPT_READ_INTERVAL]),
                }
            )
        current = self.config_entry.options.get(OPT_READ_INTERVAL, DEFAULT_READ_INTERVAL)
        return self.async_show_form(
            step_id="read_interval",
            data_schema=probatio.Schema(
                {
                    probatio.Required(OPT_READ_INTERVAL, default=current): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_READ_INTERVAL,
                            max=MAX_READ_INTERVAL,
                            step=1,
                            mode=NumberSelectorMode.BOX,
                            unit_of_measurement="min",
                        )
                    )
                }
            ),
        )

    async def async_step_receipt_interval(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Hours between the reads of the last receipt; it takes effect without a reload."""
        if user_input is not None:
            return self.async_create_entry(
                data={
                    **self.config_entry.options,
                    OPT_RECEIPT_INTERVAL: int(user_input[OPT_RECEIPT_INTERVAL]),
                }
            )
        current = self.config_entry.options.get(OPT_RECEIPT_INTERVAL, DEFAULT_RECEIPT_INTERVAL)
        return self.async_show_form(
            step_id="receipt_interval",
            data_schema=probatio.Schema(
                {
                    probatio.Required(OPT_RECEIPT_INTERVAL, default=current): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_RECEIPT_INTERVAL,
                            max=MAX_RECEIPT_INTERVAL,
                            step=1,
                            mode=NumberSelectorMode.BOX,
                            unit_of_measurement="h",
                        )
                    )
                }
            ),
        )
