from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .services import refund_payment, verify_payment_callback


class PaymentCallbackView(APIView):
    def post(self, request):
        payment = verify_payment_callback(
            gateway_ref=request.data.get("gateway_ref", ""),
            order_id=int(request.data.get("order_id", 0)),
            amount=int(request.data.get("amount", 0)),
            signature_valid=bool(request.headers.get("X-Signature")),
        )
        return Response({"status": payment.status})

    def put(self, request):
        payment = refund_payment(payment_id=int(request.data.get("payment_id", 0)), amount=int(request.data.get("amount", 0)))
        return Response({"status": payment.status}, status=status.HTTP_200_OK)
