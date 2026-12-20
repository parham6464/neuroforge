from discount import apply_discount


def test_discount_reduces_price():
    assert apply_discount(100.0, 20.0) == 80.0
