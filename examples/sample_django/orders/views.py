from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Order
from .serializers import OrderSerializer
from .services import InsufficientStock, cancel_order, create_order


class OrderViewSet(APIView):
    """Order creation, detail and cancellation endpoints."""

    def post(self, request):
        serializer = OrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            order = create_order(customer_email=serializer.validated_data["email"], items=request.data.get("items", []), stock=request.data.get("stock", {}))
        except InsufficientStock:
            return Response({"detail": "insufficient stock"}, status=status.HTTP_409_CONFLICT)
        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)

    def get(self, request, order_id: int):
        order = Order.objects.get(id=order_id, customer_email=request.user.email)
        return Response(OrderSerializer(order).data)

    def delete(self, request, order_id: int):
        order = cancel_order(order_id)
        return Response({"status": order.status})


create_order_view = OrderViewSet.as_view()
