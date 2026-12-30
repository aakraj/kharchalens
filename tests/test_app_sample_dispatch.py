from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

import app
from kharchalens.models import TransactionType
from kharchalens.parser import HdfcPdfParser, SbiPdfParser

HDFC_PDF = Path(__file__).resolve().parent / "fixtures" / "hdfc_sample.pdf"

SAMPLE_DIR = (
    Path(__file__).resolve().parent.parent
    / "kharchalens"
    / "sample_data"
)


def _parse_sample(filename, password=None):
    data = (SAMPLE_DIR / filename).read_bytes()
    return app._parse_statement(data, ".xlsx", password, "")


@pytest.mark.parametrize(
    "filename, expected_bank",
    [
        ("sample_statement_hdfc.xlsx", "HDFC"),
        ("sample_statement_icici.xlsx", "ICICI"),
    ],
)
def test_sample_dispatch_selects_correct_bank(filename, expected_bank):
    """HDFC must beat SBI in bank detection, or HDFC samples show as SBI."""
    _, bank = _parse_sample(filename)

    assert bank == expected_bank


def _use_pdf_lines(monkeypatch, lines):
    """Make every PDF parser see these lines instead of reading the file."""
    # IciciPdfParser inherits its extraction from SbiPdfParser.
    for parser in (HdfcPdfParser, SbiPdfParser):
        monkeypatch.setattr(
            parser,
            "_extract_word_rows",
            lambda self, path, password=None: lines,
        )


def _mention_icici_on_dated_row(lines):
    """Turn ``NEFT CR-SBIN0014517`` into ``ICICI BANK`` on its own dated row."""
    swaps = {"NEFT": "ICICI", "CR-SBIN0014517": "BANK"}
    return [
        [(*word[:3], swaps.get(word[3], word[3])) for word in line]
        if any(word[3] == "CR-SBIN0014517" for word in line)
        else line
        for line in lines
    ]


def _mention_icici_on_continuation_line(lines):
    """Add an ``ICICI BANK`` narration line below the first transaction."""
    index = next(i for i, line in enumerate(lines) if line[0][3] == "04/01/16")
    top = lines[index][0][2] + 5.0
    extra = [(80.0, 100.0, top, "ICICI"), (102.0, 125.0, top, "BANK")]
    return [*lines[: index + 1], extra, *lines[index + 1 :]]


@pytest.mark.parametrize(
    "mention_icici",
    [_mention_icici_on_dated_row, _mention_icici_on_continuation_line],
)
def test_hdfc_pdf_naming_icici_in_a_narration_is_read_as_hdfc(monkeypatch, mention_icici):
    """Paying an ICICI account must not make an HDFC statement an ICICI one."""
    expected = HdfcPdfParser().parse(str(HDFC_PDF))
    lines = mention_icici(HdfcPdfParser()._extract_word_rows(str(HDFC_PDF)))

    _use_pdf_lines(monkeypatch, lines)

    # Unique bytes per case keep the cached parse of one from serving the other.
    transactions, bank = app._parse_statement(
        mention_icici.__name__.encode(), ".pdf", None, ""
    )

    def _figures(items):
        return [(t.date, t.amount, t.transaction_type, t.balance) for t in items]

    assert bank == "HDFC"
    assert _figures(transactions) == _figures(expected)
    assert any("ICICI BANK" in t.narration for t in transactions)


def _line(*words):
    return [(float(x0), float(x1), 10.0, text) for x0, x1, text in words]


# SBI layout without a header row: the narration sits above its dated row.
_SBI_HEADERLESS = [
    _line((138, 150, "NEFT"), (160, 175, "ICICI"), (180, 190, "BANK")),
    _line((27, 40, "07/05/2025"), (82, 95, "07/05/2025"), (435, 442, "500.00"),
          (512, 530, "76,075.96")),
    _line((138, 150, "UPI"), (160, 175, "ZERODHA")),
    _line((27, 40, "12/05/2025"), (82, 95, "12/05/2025"), (346, 352, "2,000.00"),
          (512, 530, "74,075.96")),
]

# SBI layout with two date columns: the narration wraps below its dated row.
_SBI_TWO_DATES = [
    _line((30, 40, "Value"), (45, 55, "Date"), (95, 110, "Post"), (115, 125, "Date"),
          (130, 170, "Details"), (200, 210, "Ref"), (250, 290, "Debit"),
          (330, 360, "Credit"), (380, 410, "Balance")),
    _line((0, 25, "07/05/2025"), (96, 125, "07/05/2025"), (135, 145, "NEFT"),
          (335, 360, "500.00"), (385, 410, "76,075.96")),
    _line((135, 150, "ICICI"), (155, 170, "BANK")),
    _line((0, 25, "12/05/2025"), (96, 125, "12/05/2025"), (135, 145, "UPI"),
          (255, 290, "2,000.00"), (385, 410, "74,075.96")),
    _line((135, 170, "ZERODHA")),
]

# Classic SBI layout with a single date column.
_SBI_ONE_DATE = [
    _line((30, 60, "State"), (62, 80, "Bank"), (82, 90, "of"), (92, 120, "India")),
    _line((30, 40, "Date"), (100, 150, "Particulars"), (300, 320, "Withdrawal"),
          (360, 380, "Deposit"), (420, 440, "Balance")),
    _line((0, 25, "07/05/2025"), (100, 125, "NEFT"), (370, 390, "500.00"),
          (425, 450, "76,075.96")),
    _line((100, 125, "ICICI"), (130, 145, "BANK")),
    _line((0, 25, "12/05/2025"), (100, 125, "UPI"), (305, 330, "2,000.00"),
          (425, 450, "74,075.96")),
    _line((100, 140, "ZERODHA")),
]


@pytest.mark.parametrize(
    "lines",
    [_SBI_HEADERLESS, _SBI_TWO_DATES, _SBI_ONE_DATE],
    ids=["headerless", "two-dates", "one-date"],
)
def test_sbi_pdf_naming_icici_in_a_narration_is_read_as_sbi(monkeypatch, request, lines):
    """Paying an ICICI account must not make an SBI statement an ICICI one."""
    _use_pdf_lines(monkeypatch, lines)

    transactions, bank = app._parse_statement(
        request.node.name.encode(), ".pdf", None, ""
    )

    assert bank == "SBI"
    assert [
        (t.date, t.amount, t.transaction_type, t.balance, t.narration)
        for t in transactions
    ] == [
        (date(2025, 5, 7), Decimal("500.00"), TransactionType.CREDIT,
         Decimal("76075.96"), "NEFT ICICI BANK"),
        (date(2025, 5, 12), Decimal("2000.00"), TransactionType.DEBIT,
         Decimal("74075.96"), "UPI ZERODHA"),
    ]


def test_icici_pdf_with_two_slash_dates_is_still_read_as_icici(monkeypatch, request):
    """ICICI rows open with a serial number, which sets them apart from SBI's."""
    _use_pdf_lines(monkeypatch, [
        _line((0, 20, "ICICI"), (25, 50, "Bank")),
        _line((10, 15, "1"), (27, 40, "07/05/2025"), (82, 95, "07/05/2025"),
              (346, 352, "2,000.00"), (512, 530, "74,075.96")),
        _line((138, 150, "NEFT"), (155, 170, "STATE"), (172, 185, "BANK"),
              (187, 192, "OF"), (194, 205, "INDIA")),
        _line((138, 150, "RENT")),
        _line((10, 15, "2"), (27, 40, "12/05/2025"), (82, 95, "12/05/2025"),
              (435, 442, "500.00"), (512, 530, "74,575.96")),
        _line((138, 150, "SALARY")),
    ])

    transactions, bank = app._parse_statement(
        request.node.name.encode(), ".pdf", None, ""
    )

    assert bank == "ICICI"
    assert [t.amount for t in transactions] == [Decimal("2000.00"), Decimal("500.00")]
