"""A client for the Coop app's API: the login and session, the shared list, and the receipts."""

from coop_client.config import DEFAULT_URL, RemoteConfiguration, fetch_remote_configuration
from coop_client.errors import (
    BadRedirectAddress,
    CoopError,
    NotFound,
    RefreshRefused,
    TemporaryFailure,
)
from coop_client.login import (
    Code,
    LoginRequest,
    OpenNext,
    begin_login,
    finish_login,
    new_installation_id,
    read_pasted_address,
)
from coop_client.receipt_parser import (
    Discount,
    ParsedReceipt,
    ReceiptLine,
    TotalRow,
    UnparsedReceipt,
    parse_receipt,
)
from coop_client.receipts import ReceiptClient, ReceiptSummary, is_receipt_id
from coop_client.session import CoopSession
from coop_client.shopping import Item, ShoppingList, ShoppingListClient
from coop_client.tokens import Tokens

__all__ = [
    "DEFAULT_URL",
    "BadRedirectAddress",
    "Code",
    "CoopError",
    "CoopSession",
    "Discount",
    "Item",
    "LoginRequest",
    "NotFound",
    "OpenNext",
    "ParsedReceipt",
    "ReceiptClient",
    "ReceiptLine",
    "ReceiptSummary",
    "RefreshRefused",
    "RemoteConfiguration",
    "ShoppingList",
    "ShoppingListClient",
    "TemporaryFailure",
    "Tokens",
    "TotalRow",
    "UnparsedReceipt",
    "begin_login",
    "fetch_remote_configuration",
    "finish_login",
    "is_receipt_id",
    "new_installation_id",
    "parse_receipt",
    "read_pasted_address",
]
