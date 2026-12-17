"""A client for the Coop app's API: the logins and session, the shared list, and the receipts."""

from .config import DEFAULT_URL, RemoteConfiguration, fetch_remote_configuration
from .email_login import EmailLogin, EmailLoginResult, finish_email_login, start_email_login
from .errors import (
    BadRedirectAddress,
    CoopError,
    EarlierLoginAddress,
    EmailLoginUnavailable,
    NotFound,
    RefreshRefused,
    TemporaryFailure,
)
from .login import (
    Code,
    LoginRequest,
    OpenNext,
    begin_login,
    finish_login,
    new_installation_id,
    read_pasted_address,
)
from .receipt_parser import (
    Discount,
    ParsedReceipt,
    ReceiptLine,
    TotalRow,
    UnparsedReceipt,
    parse_receipt,
)
from .receipts import ReceiptClient, ReceiptSummary, is_receipt_id
from .session import CoopSession
from .shopping import Item, ShoppingList, ShoppingListClient
from .tokens import Tokens

__all__ = [
    "DEFAULT_URL",
    "BadRedirectAddress",
    "Code",
    "CoopError",
    "CoopSession",
    "Discount",
    "EarlierLoginAddress",
    "EmailLogin",
    "EmailLoginResult",
    "EmailLoginUnavailable",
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
    "finish_email_login",
    "finish_login",
    "is_receipt_id",
    "new_installation_id",
    "parse_receipt",
    "read_pasted_address",
    "start_email_login",
]
