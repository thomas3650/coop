"""The package's published names."""

import importlib

import coop_client

PUBLISHED = {
    "BadRedirectAddress": "coop_client.errors",
    "EarlierLoginAddress": "coop_client.errors",
    "EmailLoginUnavailable": "coop_client.errors",
    "CoopError": "coop_client.errors",
    "NotFound": "coop_client.errors",
    "RefreshRefused": "coop_client.errors",
    "TemporaryFailure": "coop_client.errors",
    "DEFAULT_URL": "coop_client.config",
    "RemoteConfiguration": "coop_client.config",
    "fetch_remote_configuration": "coop_client.config",
    "Tokens": "coop_client.tokens",
    "LoginRequest": "coop_client.login",
    "OpenNext": "coop_client.login",
    "Code": "coop_client.login",
    "begin_login": "coop_client.login",
    "finish_login": "coop_client.login",
    "new_installation_id": "coop_client.login",
    "read_pasted_address": "coop_client.login",
    "EmailLogin": "coop_client.email_login",
    "EmailLoginResult": "coop_client.email_login",
    "start_email_login": "coop_client.email_login",
    "finish_email_login": "coop_client.email_login",
    "CoopSession": "coop_client.session",
    "Item": "coop_client.shopping",
    "ShoppingList": "coop_client.shopping",
    "ShoppingListClient": "coop_client.shopping",
    "ReceiptClient": "coop_client.receipts",
    "ReceiptSummary": "coop_client.receipts",
    "is_receipt_id": "coop_client.receipts",
    "Discount": "coop_client.receipt_parser",
    "ParsedReceipt": "coop_client.receipt_parser",
    "ReceiptLine": "coop_client.receipt_parser",
    "TotalRow": "coop_client.receipt_parser",
    "UnparsedReceipt": "coop_client.receipt_parser",
    "parse_receipt": "coop_client.receipt_parser",
}


def test_every_published_name_is_exported_from_its_module() -> None:
    for name, module in PUBLISHED.items():
        assert getattr(coop_client, name) is getattr(importlib.import_module(module), name)
    assert set(coop_client.__all__) == set(PUBLISHED)
