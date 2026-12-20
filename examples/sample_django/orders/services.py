from django.db import transaction
from payments.services import create_payment_intent

from .models import Order, OrderItem


class InsufficientStock(Exception):
    pass


def create_order(*, customer_email: str, items: list[dict], stock: dict[int, int]) -> Order:
    with transaction.atomic():
        total = sum(line["unit_price"] * line["quantity"] for line in items)
        for line in items:
            if line["quantity"] > stock.get(line["product_id"], 0):
                raise InsufficientStock(str(line["product_id"]))
        order = Order.objects.create(customer_email=customer_email, status="pending", total_amount=total)
        for line in items:
            OrderItem.objects.create(order=order, product_name=line["name"], unit_price=line["unit_price"], quantity=line["quantity"])
            stock[line["product_id"]] -= line["quantity"]
        create_payment_intent(order_id=order.id, amount=total)
        return order


def cancel_order(order_id: int) -> Order:
    with transaction.atomic():
        order = Order.objects.select_for_update().get(id=order_id)
        if order.status != "pending":
            raise ValueError("only pending orders can be cancelled")
        order.status = "cancelled"
        order.save(update_fields=["status"])
        return order
