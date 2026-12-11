"""The receipt parser, on made-up pages with the app's structure: invented stores, items and
numbers only."""

from dataclasses import replace

import pytest
from coop_client.receipt_parser import (
    Discount,
    ParsedReceipt,
    ReceiptLine,
    TotalRow,
    UnparsedReceipt,
    parse_receipt,
)
from coop_client.receipts import MAX_PAGE_BYTES, ReceiptSummary, purchase_time
from fake_coop import FakeReceiptLine, build_receipt_page

LISTED = ReceiptSummary(
    receipt_id="rcpt-test-1",
    purchased_at=purchase_time("2026-03-10T12:00:00Z"),
    store_name="Opdigtet Butik",
    total_ore=4000,
    currency="DKK",
)

LINES = [
    FakeReceiptLine("2 x TESTMÆLK", "25,90", "12,95", [("Rabat 2 stk", "-5,90")]),
    FakeReceiptLine("OPDIGTET RUGBRØD", "20,00"),
]


def _page(**kwargs: object) -> str:
    args: dict[str, object] = {"lines": LINES, "total": "40,00", "vat": "8,00"}
    args.update(kwargs)
    return build_receipt_page(**args)  # type: ignore[arg-type]


def _parsed(page: str, listed: ReceiptSummary = LISTED) -> ParsedReceipt:
    result = parse_receipt(page, listed)
    assert isinstance(result, ParsedReceipt), result
    return result


def _unparsed(page: str) -> UnparsedReceipt:
    result = parse_receipt(page, LISTED)
    assert isinstance(result, UnparsedReceipt), result
    return result


def test_an_item_with_a_unit_price_and_a_discount() -> None:
    receipt = _parsed(_page())
    assert receipt.lines == (
        ReceiptLine("TESTMÆLK", 2, 1295, 2590, (Discount("Rabat 2 stk", -590),)),
        ReceiptLine("OPDIGTET RUGBRØD", 1, None, 2000, ()),
    )
    assert (receipt.total_ore, receipt.vat_ore) == (4000, 800)
    assert (receipt.receipt_id, receipt.store_name) == ("rcpt-test-1", "Opdigtet Butik")
    assert receipt.warning is None


def test_a_member_discount_and_the_bonus_rows() -> None:
    rows = [
        ("Medlemsrabat", "-5,90", False),
        ("Bonus i alt", "3,20", False),
        ("Opdigtet bonus", "3,20", True),
    ]
    receipt = _parsed(_page(total_rows=rows))
    assert receipt.total_rows == (
        TotalRow("Medlemsrabat", -590, False),
        TotalRow("Bonus i alt", 320, False),
        TotalRow("Opdigtet bonus", 320, True),
    )


def test_thousands_and_odd_spaces_and_minus_signs() -> None:
    lines = [
        FakeReceiptLine("OPDIGTET TV", "1.299,00", None, [("Kampagne", "−100,00")]),
        FakeReceiptLine("TESTKABEL", "1.000,50"),
    ]
    page = _page(lines=lines, total="2.199,50", vat="439,90").replace("439,90", "439,90\xa0kr")
    listed = replace(LISTED, total_ore=219950)
    receipt = _parsed(page, listed)
    assert receipt.total_ore == 219950
    assert receipt.lines[0].discounts == (Discount("Kampagne", -10000),)
    assert receipt.lines[1].line_total_ore == 100050


def test_a_small_line_sum_mismatch_parses_with_a_warning() -> None:
    lines = [
        FakeReceiptLine("2 x TESTØL", "29,90", "14,95", [("Rabat", "-4,90"), ("Rabat", "-0,02")]),
        FakeReceiptLine("2 x PANT", "2,00", "1,00"),
    ]
    listed = replace(LISTED, total_ore=2700)
    receipt = _parsed(_page(lines=lines, total="27,00", vat="5,40"), listed)
    assert receipt.total_ore == 2700
    assert len(receipt.lines) == 2
    assert receipt.warning == "the lines do not add up to the total (off by -0.02 kr)"


def test_a_positive_mismatch_up_to_one_krone_parses_with_a_warning() -> None:
    listed = replace(LISTED, total_ore=3900)
    receipt = _parsed(_page(total="39,00"), listed)
    assert len(receipt.lines) == 2
    assert receipt.warning == "the lines do not add up to the total (off by +1.00 kr)"


def test_lines_that_do_not_add_up_are_unparsed() -> None:
    result = _unparsed(_page(total="41,01"))
    assert result.reason == "the lines do not add up to the total"
    assert (result.receipt_id, result.store_name, result.total_ore) == (
        "rcpt-test-1",
        "Opdigtet Butik",
        4000,
    )


def test_a_till_total_that_differs_is_unparsed() -> None:
    assert _unparsed(_page(till_total="39,00")).reason == "the till receipt's total differs"


@pytest.mark.parametrize(
    "missing",
    ["include_total", "include_vat", "include_items", "include_till"],
)
def test_a_missing_section_is_unparsed(missing: str) -> None:
    _unparsed(_page(**{missing: False}))


def test_a_page_without_the_app_view_is_unparsed() -> None:
    _unparsed(_page().replace('id="newReceiptView"', 'id="somethingElse"'))


def test_an_unparsed_receipt_gives_no_lines() -> None:
    result = _unparsed(_page(total="42,00"))
    assert not hasattr(result, "lines")


@pytest.mark.parametrize(
    "row",
    [
        "<tr><td>a</td><td>b</td><td>c</td></tr>",
        "<tr><td>Ukendt række</td></tr>",
        "<tr><td>TESTVARE</td><td>ti kroner</td></tr>",
    ],
    ids=["three-cells", "one-unknown-cell", "no-amount"],
)
def test_a_row_of_unknown_shape_is_unparsed(row: str) -> None:
    page = _page().replace(
        '</table><table class="payment-info-table"',
        row + '</table><table class="payment-info-table"',
    )
    assert row in page
    _unparsed(page)


def test_a_discount_that_adds_is_unparsed_even_when_the_sums_agree() -> None:
    lines = [FakeReceiptLine("TESTVARE", "10,00", None, [("Rabat", "5,00")])]
    _unparsed(_page(lines=lines, total="15,00"))


def test_a_discount_before_any_item_is_unparsed() -> None:
    lines = [FakeReceiptLine("TESTVARE", "10,00")]
    page = _page(lines=lines, total="5,00").replace(
        '<table class="receipt-table">',
        '<table class="receipt-table"><tr class="receipt-table-subitem"><td>Rabat</td><td>-5,00</td></tr>',
    )
    _unparsed(page)


def test_a_page_over_1_mb_is_unparsed() -> None:
    page = _page().replace("</body>", "<p>" + "x" * MAX_PAGE_BYTES + "</p></body>")
    assert _unparsed(page).reason == "the page is larger than the parser accepts"


def test_a_time_near_midnight_keeps_its_date() -> None:
    listed = replace(LISTED, purchased_at=purchase_time("2026-12-31T23:58:00Z"))
    receipt = _parsed(_page(), listed)
    assert receipt.purchased_at.isoformat() == "2026-12-31T23:58:00+01:00"


def test_the_dropped_fields_are_absent_from_the_answer() -> None:
    page = _page()
    for private in ("9999000011", "12345678", "Testvej 1", "5550001", "777123", "XXXX 0000"):
        assert private in page
    for result in (parse_receipt(page, LISTED), parse_receipt(_page(total="42,00"), LISTED)):
        text = repr(result)
        for private in (
            "9999000011",
            "12345678",
            "Testvej",
            "5550001",
            "777123",
            "XXXX",
            "Betalingskort",
            "Medlemsnummer",
            "CVR",
        ):
            assert private not in text


def test_script_text_is_ignored() -> None:
    page = _page().replace(
        '<div id="oldReceiptView">',
        "<div id=\"oldReceiptView\"><script>document.write('AT BETALE 1,00')</script>",
    )
    assert _parsed(page).total_ore == 4000


def test_the_fake_coop_s_pages_parse() -> None:
    from fake_coop import FakeCoop

    for fake_receipt in FakeCoop().receipts:
        listed = replace(LISTED, receipt_id=fake_receipt.receipt_id)
        assert isinstance(parse_receipt(fake_receipt.page, listed), ParsedReceipt)
