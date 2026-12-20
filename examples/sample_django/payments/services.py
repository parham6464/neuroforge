from django.db import transaction

from .models import Payment


def create_payment_intent(*, order_id: int, amount: int, idempotency_key: str | None = None) -> Payment:
    key = idempotency_key or f"order-{order_id}"
    payment, _created = Payment.objects.get_or_create(
        idempotency_key=key, defaults={"order_id": order_id, "amount": amount, "status": "pending"}
    )
    return payment


def verify_payment_callback(*, gateway_ref: str, order_id: int, amount: int, signature_valid: bool) -> Payment:
    if not signature_valid:
        raise PermissionError("invalid callback signature")
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(gateway_ref=gateway_ref)
        if payment.order_id != order_id or payment.amount != amount:
            raise ValueError("payment does not match the order")
        if payment.status == "paid":
            return payment
        payment.status = "paid"
        payment.save(update_fields=["status"])
        return payment


def refund_payment(*, payment_id: int, amount: int) -> Payment:
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(id=payment_id)
        if payment.status != "paid":
            raise ValueError("payment is not captured")
        if amount <= 0 or amount > payment.amount:
            raise ValueError("invalid refund amount")
        payment.status = "refunded"
        payment.save(update_fields=["status"])
        return payment
