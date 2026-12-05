"""Names shared by the integration's modules."""

DOMAIN = "coop_dk"

# The config entry's data.
CONF_CONFIG_URL = "config_url"
CONF_INSTALLATION_ID = "installation_id"
CONF_ACCESS_TOKEN = "access_token"  # noqa: S105 - a key name
CONF_REFRESH_TOKEN = "refresh_token"  # noqa: S105 - a key name
CONF_EXPIRES_AT = "expires_at"
CONF_LIST_ID = "list_id"

# The config entry's options: the SHA-256 hex digest of the MCP token, when one exists.
OPT_MCP_TOKEN_DIGEST = "mcp_token_sha256"  # noqa: S105 - a key name

MCP_PATH = "/api/coop_dk/mcp"
