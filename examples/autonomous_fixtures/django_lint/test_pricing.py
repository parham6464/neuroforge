from decimal import Decimal

from app.pricing import total


def test_total():
    assert total('2.50', 2) == Decimal('5.00')
