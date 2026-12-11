"""Reading a receipt page into fields.

The page is untrusted input: it is read into fields and never rendered or passed on. The app's
view (`#newReceiptView`) is parsed, since it ties each discount to its item; the printed till
receipt (`#oldReceiptView`) gives only its `AT BETALE` total, as a cross-check. If a part is missing,
a row has a shape the parser does not know, or the sums disagree, the receipt is unparsed: no
lines are given and nothing is guessed.

Only the elements named below are read: the total, the VAT, the discount and bonus table and the
item table of the app's view, and the `AT BETALE` line of the till receipt. The payment table is
not read, and the result has no field for the member number, the transaction and receipt numbers,
the payment lines, the store's address or its CVR number.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser

from .receipts import MAX_PAGE_BYTES, ReceiptSummary

# A Danish amount: thousands with `.`, øre after `,`, an optional minus.
_AMOUNT = re.compile(r"(?<![\d.,])(-?)\s?(\d{1,3}(?:\.\d{3})+|\d+),(\d{2})(?![\d,])")
_QUANTITY = re.compile(r"(\d+)\s*x\s+(\S.*)")
_VOID = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
)
_SKIPPED = frozenset({"script", "style", "template"})
# Small line-sum drift tolerated when the till receipt's AT BETALE still matches the total exactly:
# Coop's app view can emit a small phantom discount subitem (observed at -0.01 kr per can on
# discounted items with pant). Within this bound the lines are returned with a warning.
MAX_SUM_DRIFT_ORE = 100


# The result.


@dataclass(frozen=True)
class Discount:
    """A discount on one line; `amount_ore` is negative."""

    label: str
    amount_ore: int


@dataclass(frozen=True)
class ReceiptLine:
    text: str
    quantity: int
    unit_price_ore: int | None
    line_total_ore: int
    discounts: tuple[Discount, ...] = ()


@dataclass(frozen=True)
class TotalRow:
    """A discount or bonus row of the receipt's header; `bonus_detail` marks the bonus breakdown."""

    label: str
    amount_ore: int
    bonus_detail: bool


@dataclass(frozen=True)
class ParsedReceipt:
    receipt_id: str
    purchased_at: datetime
    store_name: str
    total_ore: int
    vat_ore: int
    total_rows: tuple[TotalRow, ...]
    lines: tuple[ReceiptLine, ...]
    warning: str | None = None


@dataclass(frozen=True)
class UnparsedReceipt:
    """A receipt whose page could not be read with confidence: the list's fields and a reason."""

    receipt_id: str
    purchased_at: datetime
    store_name: str
    total_ore: int
    reason: str


class _Unparsed(Exception):
    pass


# A small tree of the page.


@dataclass
class _Node:
    tag: str
    attrs: dict[str, str]
    parent: _Node | None = None
    children: list[_Node | str] = field(default_factory=list)

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def text(self, skip: _Node | None = None) -> str:
        parts: list[str] = []
        self._collect(parts, skip)
        return _normalise(" ".join(parts))

    def _collect(self, parts: list[str], skip: _Node | None) -> None:
        for child in self.children:
            if isinstance(child, str):
                parts.append(child)
            elif child is not skip:
                child._collect(parts, skip)

    def lines(self) -> list[str]:
        """The text, one entry per text node, for line-oriented content."""
        parts: list[str] = []
        self._collect(parts, None)
        return [line for part in parts for line in part.splitlines()]

    def walk(self) -> list[_Node]:
        found: list[_Node] = []
        for child in self.children:
            if isinstance(child, _Node):
                found.append(child)
                found.extend(child.walk())
        return found

    def find(
        self, *, id_: str | None = None, cls: str | None = None, tag: str | None = None
    ) -> list[_Node]:
        return [
            n
            for n in self.walk()
            if (id_ is None or n.attrs.get("id") == id_)
            and (cls is None or cls in n.classes)
            and (tag is None or n.tag == tag)
        ]


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {})
        self._open = self.root
        self._skipping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipping:
            if tag in _SKIPPED:
                self._skipping += 1
            return
        if tag in _SKIPPED:
            self._skipping = 1
            return
        # Cells and rows close an open cell or row of the same table, as HTML's own parsing does.
        if tag in ("td", "th"):
            self._close_up_to({"td", "th"}, stop={"tr", "table"})
        elif tag == "tr":
            self._close_up_to({"tr"}, stop={"table"})
        node = _Node(tag, {k: v or "" for k, v in attrs}, parent=self._open)
        self._open.children.append(node)
        if tag not in _VOID:
            self._open = node

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipping or tag in _SKIPPED:
            return
        self._open.children.append(_Node(tag, {k: v or "" for k, v in attrs}, parent=self._open))

    def handle_endtag(self, tag: str) -> None:
        if self._skipping:
            if tag in _SKIPPED:
                self._skipping -= 1
            return
        node: _Node | None = self._open
        while node is not None and node is not self.root:
            if node.tag == tag:
                self._open = node.parent or self.root
                return
            node = node.parent

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self._open.children.append(data)

    def _close_up_to(self, tags: set[str], stop: set[str]) -> None:
        node: _Node | None = self._open
        while node is not None and node is not self.root and node.tag not in stop:
            if node.tag in tags:
                self._open = node.parent or self.root
                return
            node = node.parent


# Amounts.


def _normalise(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").replace("−", "-").split())


def _amounts(text: str) -> list[int]:
    found = []
    for sign, kroner, ore in _AMOUNT.findall(_normalise(text)):
        value = int(kroner.replace(".", "")) * 100 + int(ore)
        found.append(-value if sign else value)
    return found


def _only_amount(text: str) -> int:
    """The one amount that is the whole of `text`."""
    text = _normalise(text)
    match = _AMOUNT.fullmatch(text)
    if match is None:
        raise _Unparsed("an amount is not in the expected form")
    return _amounts(text)[0]


# The parse.


def parse_receipt(page: str, listed: ReceiptSummary) -> ParsedReceipt | UnparsedReceipt:
    """Read a receipt page; the receipt list's entry gives the id, time and store."""
    try:
        return _parse(page, listed)
    except _Unparsed as reason:
        return UnparsedReceipt(
            receipt_id=listed.receipt_id,
            purchased_at=listed.purchased_at,
            store_name=listed.store_name,
            total_ore=listed.total_ore,
            reason=str(reason),
        )


def _one(nodes: list[_Node], what: str) -> _Node:
    if len(nodes) != 1:
        raise _Unparsed(f"the page has no single {what}")
    return nodes[0]


def _signed_kroner(ore: int) -> str:
    sign = "-" if ore < 0 else "+"
    whole, rest = divmod(abs(ore), 100)
    return f"{sign}{whole}.{rest:02d}"


def _parse(page: str, listed: ReceiptSummary) -> ParsedReceipt:
    if len(page.encode("utf-8")) > MAX_PAGE_BYTES:
        raise _Unparsed("the page is larger than the parser accepts")
    builder = _TreeBuilder()
    builder.feed(page)
    builder.close()
    root = builder.root

    view = _one(root.find(id_="newReceiptView"), "app view")
    total = _total(view)
    vat = _vat(view)
    lines = _lines(_one(view.find(tag="table", cls="receipt-table"), "item table"))
    info = view.find(tag="table", cls="total-info")
    total_rows = _total_rows(info[0]) if len(info) == 1 else ()
    if len(info) > 1:
        raise _Unparsed("the page has more than one discount table")

    line_sum = sum(
        line.line_total_ore + sum(d.amount_ore for d in line.discounts) for line in lines
    )
    diff = line_sum - total
    if abs(diff) > MAX_SUM_DRIFT_ORE:
        raise _Unparsed("the lines do not add up to the total")
    if _till_total(root) != total:
        raise _Unparsed("the till receipt's total differs")
    warning = (
        f"the lines do not add up to the total (off by {_signed_kroner(diff)} kr)"
        if diff != 0
        else None
    )

    return ParsedReceipt(
        receipt_id=listed.receipt_id,
        purchased_at=listed.purchased_at,
        store_name=listed.store_name,
        total_ore=total,
        vat_ore=vat,
        total_rows=total_rows,
        lines=lines,
        warning=warning,
    )


def _total(view: _Node) -> int:
    price = _one(view.find(cls="paid-total-price"), "total")
    coin = _one(view.find(cls="paid-total-price-coin"), "total's øre")
    kroner = re.sub(r"[\s.,]", "", price.text(skip=coin))
    ore = re.sub(r"[\s.,]", "", coin.text())
    if not kroner.isdigit() or not kroner.isascii() or len(ore) != 2 or not ore.isdigit():
        raise _Unparsed("the total is not in the expected form")
    return int(kroner) * 100 + int(ore)


def _vat(view: _Node) -> int:
    label = _one(view.find(cls="tax-label"), "VAT")
    found = _amounts(label.text())
    if not found and label.parent is not None:
        found = _amounts(label.parent.text())
    if len(found) != 1:
        raise _Unparsed("the VAT is not in the expected form")
    return found[0]


def _rows(table: _Node) -> list[_Node]:
    """The table's own rows, not those of a table inside it."""
    rows = []
    for row in table.find(tag="tr"):
        node = row.parent
        while node is not None and node.tag != "table":
            node = node.parent
        if node is table:
            rows.append(row)
    return rows


def _cells(row: _Node) -> list[_Node]:
    return [c for c in row.children if isinstance(c, _Node) and c.tag in ("td", "th")]


@dataclass
class _Line:
    text: str
    quantity: int
    line_total: int
    unit_price: int | None = None
    discounts: list[Discount] = field(default_factory=list)


def _lines(table: _Node) -> tuple[ReceiptLine, ...]:
    lines: list[_Line] = []
    for row in _rows(table):
        cells = _cells(row)
        texts = [c.text() for c in cells]
        if "receipt-table-subitem" in row.classes:
            if not lines or len(cells) != 2:
                raise _Unparsed("a discount row has no item or an unknown shape")
            amount = _only_amount(texts[1])
            if amount >= 0 or not texts[0]:
                raise _Unparsed("a discount row is not a discount")
            lines[-1].discounts.append(Discount(texts[0], amount))
        elif len(cells) == 1 and texts[0].startswith("á"):
            if not lines or lines[-1].unit_price is not None:
                raise _Unparsed("a unit price has no item")
            lines[-1].unit_price = _only_amount(texts[0].removeprefix("á"))
        elif len(cells) == 2:
            if not texts[0]:
                raise _Unparsed("an item has no text")
            quantity = _QUANTITY.fullmatch(texts[0])
            text, count = (quantity[2], int(quantity[1])) if quantity else (texts[0], 1)
            lines.append(_Line(text, count, _only_amount(texts[1])))
        elif not "".join(texts):
            continue
        else:
            raise _Unparsed("the item table has a row of unknown shape")
    if not lines:
        raise _Unparsed("the item table has no items")
    return tuple(
        ReceiptLine(
            line.text, line.quantity, line.unit_price, line.line_total, tuple(line.discounts)
        )
        for line in lines
    )


def _total_rows(table: _Node) -> tuple[TotalRow, ...]:
    rows = []
    for row in _rows(table):
        cells = _cells(row)
        if not cells:
            continue
        found = _amounts(cells[-1].text())
        if not found:
            # A heading or the bonus breakdown's toggle: no amount to keep.
            continue
        if len(cells) < 2 or len(found) != 1 or not cells[0].text():
            raise _Unparsed("a discount or bonus row has an unknown shape")
        rows.append(TotalRow(cells[0].text(), found[0], "expandable-bonus-row" in row.classes))
    return tuple(rows)


def _till_total(root: _Node) -> int:
    till = _one(root.find(id_="oldReceiptView"), "till receipt")
    found = [
        _amounts(line.split("AT BETALE", 1)[1]) for line in till.lines() if "AT BETALE" in line
    ]
    if len(found) != 1 or len(found[0]) != 1:
        raise _Unparsed("the till receipt has no single AT BETALE")
    return found[0][0]
