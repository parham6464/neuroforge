from django.urls import path

from .views import OrderViewSet, create_order_view

urlpatterns = [
    path("", create_order_view, name="orders"),
    path("<int:order_id>/", OrderViewSet.as_view(), name="order-detail"),
]
