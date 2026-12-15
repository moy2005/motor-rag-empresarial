from django.conf import settings
from django.http import HttpRequest


def product(_request: HttpRequest) -> dict[str, str]:
    """Nombre visible del producto, definido en un solo lugar (PRODUCT.md)."""
    return {"product_name": settings.PRODUCT_DISPLAY_NAME}
