"""Names shared by the integration's modules."""

from .coop_client import DEFAULT_URL
from .coop_client import email_login as _email_login

DOMAIN = "coop_dk"

# Where the Coop app's remote configuration is read from. Read through this module when used, so
# tests can point it at the fake Coop.
CONFIG_URL = DEFAULT_URL
# Where Coop's login pages are, which the email login checks each answer against. Read through
# this module when used, so tests can point it at the fake Coop.
LOGIN_PAGE_ORIGIN = _email_login.LOGIN_PAGE_ORIGIN

# The config entry's data. Some entries also hold a "config_url" key; nothing reads it.
CONF_INSTALLATION_ID = "installation_id"
CONF_ACCESS_TOKEN = "access_token"  # noqa: S105 - a key name
CONF_REFRESH_TOKEN = "refresh_token"  # noqa: S105 - a key name
CONF_EXPIRES_AT = "expires_at"
CONF_LIST_ID = "list_id"
# Kept from the last login: the email or phone the owner typed, and, after an email login, its
# id_token and Coop's login session cookie with its expiry in seconds since the epoch. All of them
# are personal or secret, and none of them goes into a log line.
CONF_EMAIL_OR_PHONE = "email_or_phone"
CONF_ID_TOKEN = "id_token"  # noqa: S105 - a key name
CONF_SESSION_COOKIE = "session_cookie"
CONF_SESSION_EXPIRES_AT = "session_expires_at"
# True once Coop has refused the refresh token: from then on nothing is sent to Coop, across
# restarts and reloads, until the owner logs in again, which removes it.
CONF_LOGIN_REFUSED = "login_refused"

# The config entry's options: the SHA-256 hex digest of the MCP token, when one exists.
OPT_MCP_TOKEN_DIGEST = "mcp_token_sha256"  # noqa: S105 - a key name
# Minutes between the coordinator's reads of the list.
OPT_READ_INTERVAL = "read_interval_minutes"
DEFAULT_READ_INTERVAL = 60
MIN_READ_INTERVAL = 15
MAX_READ_INTERVAL = 1440
# Hours between the receipt coordinator's reads of the last receipt.
OPT_RECEIPT_INTERVAL = "receipt_interval_hours"
DEFAULT_RECEIPT_INTERVAL = 3
MIN_RECEIPT_INTERVAL = 1
MAX_RECEIPT_INTERVAL = 24

MCP_PATH = "/api/coop_dk/mcp"
