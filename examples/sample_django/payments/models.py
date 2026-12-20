from django.db import models


class Payment(models.Model):
    STATUS_CHOICES = [("pending", "Pending"), ("paid", "Paid"), ("refunded", "Refunded")]
    order_id = models.PositiveIntegerField(db_index=True)
    amount = models.DecimalField(max_digits=12, decimal_places=0)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    idempotency_key = models.CharField(max_length=80, unique=True)
    gateway_ref = models.CharField(max_length=80, unique=True, null=True, blank=True)
