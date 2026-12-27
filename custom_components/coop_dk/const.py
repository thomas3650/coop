"""Names shared by the integration's modules."""

from .coop_client import DEFAULT_URL

DOMAIN = "coop_dk"

# Where the Coop app's remote configuration is read from. Read through this module when used, so
# tests can point it at the fake Coop.
CONFIG_URL = DEFAULT_URL

# The config entry's data. Some entries also hold a "config_url" key; nothing reads it.
CONF_INSTALLATION_ID = "installation_id"
CONF_ACCESS_TOKEN = "access_token"  # noqa: S105 - a key name
CONF_REFRESH_TOKEN = "refresh_token"  # noqa: S105 - a key name
CONF_EXPIRES_AT = "expires_at"
# When the next early refresh is due. An entry made before version 0.4.2 has none.
CONF_REFRESH_AT = "refresh_at"
# True once Coop has refused the refresh token, which is then never sent again; the access token
# may still be in use.
CONF_REFRESH_REFUSED = "refresh_refused"
CONF_LIST_ID = "list_id"
# What version 0.4.0's email login kept in the entry: the email or phone, the login's id_token and
# Coop's login session cookie with its expiry. Nothing reads them; a re-login removes them.
EMAIL_LOGIN_KEYS = ("email_or_phone", "id_token", "session_cookie", "session_expires_at")
# True once the login has ended: the refresh token is refused and the access token is no longer
# good. From then on nothing is sent to Coop, across restarts and reloads, until the owner logs in
# again, which removes it.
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
