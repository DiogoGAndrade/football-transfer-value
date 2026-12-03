import pytest

from transfer_value import fees
from transfer_value.fees import parse_fee


@pytest.mark.parametrize(
    ("text", "amount", "currency"),
    [
        ("£10m", 10_000_000, "GBP"),
        ("£1.1 million", 1_100_000, "GBP"),
        ("€4,5M", 4_500_000, "EUR"),
        ("€500K", 500_000, "EUR"),
        ("€750 000", 750_000, "EUR"),
        ("23.000.000 €", 23_000_000, "EUR"),
        ("£420,600", 420_600, "GBP"),
        ("€2,500,000", 2_500_000, "EUR"),
        ("4 million €", 4_000_000, "EUR"),
    ],
)
def test_amount_formats(text, amount, currency):
    record = parse_fee(text)
    assert record.transfer_type == fees.PERMANENT_PAID
    assert record.fee_amount == amount
    assert record.currency == currency
    assert record.qualifier == "exact"


@pytest.mark.parametrize(
    ("text", "kind", "expected"),
    [
        ("Undisclosed", "", fees.PERMANENT_UNDISCLOSED),
        ("Undisclosed fee", "Transfer", fees.PERMANENT_UNDISCLOSED),
        ("Free", "", fees.FREE),
        ("Released", "", fees.FREE),
        ("Loan", "", fees.LOAN),
        ("Loan, €5M", "", fees.LOAN),
        ("€1M", "Loan", fees.LOAN),
        ("Loan return", "Loan return", fees.LOAN_RETURN),
        ("Swap", "", fees.EXCHANGE),
        ("€12M + Mario Invented", "Transfer", fees.EXCHANGE),
        ("Compensation", "", fees.NON_MARKET),
        ("", "", fees.UNKNOWN),
        ("Transfer", "", fees.UNKNOWN),
        ("NA", "", fees.UNKNOWN),
        ("7M", "", fees.UNKNOWN),
    ],
)
def test_non_paid_types_never_carry_an_amount(text, kind, expected):
    record = parse_fee(text, kind)
    assert record.transfer_type == expected
    assert record.fee_amount is None  # in particular, never zero


def test_zero_is_not_a_fee():
    assert parse_fee("€0").transfer_type == fees.UNKNOWN


def test_addons_are_kept_apart_from_the_fixed_part():
    record = parse_fee("€14+5M")
    assert (record.fee_amount, record.fee_addons) == (14_000_000, 5_000_000)
    assert record.itemised_addons
    unknown_size = parse_fee("€7M + add-ons")
    assert unknown_size.fee_amount == 7_000_000
    assert unknown_size.fee_addons is None
    assert unknown_size.itemised_addons


@pytest.mark.parametrize(
    ("text", "qualifier"),
    [
        ("Up to £3m", "upper_bound"),
        ("£10m-plus", "lower_bound"),
        ("€17-18M", "range"),
        ("£5m approx", "approximate"),
    ],
)
def test_bounds_and_ranges_are_not_point_values(text, qualifier):
    record = parse_fee(text)
    if record.transfer_type == fees.PERMANENT_PAID:
        assert record.qualifier == qualifier
    else:
        assert record.fee_amount is None
