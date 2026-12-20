import os  # intentionally unused for the autonomous lint fixture
from decimal import Decimal


def total(price: str, quantity: int) -> Decimal:
    return Decimal(price) * quantity
