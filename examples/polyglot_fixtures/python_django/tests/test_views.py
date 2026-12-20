from django.test import RequestFactory

from app.views import health


def test_health():
    response = health(RequestFactory().get("/health/"))
    assert response.status_code == 200
    assert response.content == b"ok"
