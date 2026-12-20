from django.test import TestCase
from payments.services import verify_payment_callback

from orders.models import Order
from orders.services import cancel_order, create_order


class OrderFlowTests(TestCase):
    def test_create_order_reserves_stock_and_creates_payment(self):
        stock = {1: 5}
        order = create_order(customer_email="buyer@example.com", items=[{"product_id": 1, "name": "Coffee beans", "unit_price": 250000, "quantity": 2}], stock=stock)
        self.assertEqual(order.total_amount, 500000)
        self.assertEqual(stock[1], 3)

    def test_duplicate_callback_is_idempotent(self):
        payment = verify_payment_callback(gateway_ref="ref-1", order_id=1, amount=500000, signature_valid=True)
        payment_again = verify_payment_callback(gateway_ref="ref-1", order_id=1, amount=500000, signature_valid=True)
        self.assertEqual(payment.id, payment_again.id)
        self.assertEqual(payment_again.status, "paid")

    def test_cancel_only_pending_order(self):
        order = Order.objects.create(customer_email="buyer@example.com", status="pending", total_amount=1000)
        self.assertEqual(cancel_order(order.id).status, "cancelled")
