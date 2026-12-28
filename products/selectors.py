from django.db.models import Prefetch, QuerySet

from products.models import ProductInfo, ProductParameter


def with_product_parameters(
    queryset: QuerySet[ProductInfo],
) -> QuerySet[ProductInfo]:
    """Prefetch product parameters and their names."""

    parameters = (
        ProductParameter.objects
        .select_related("parameter")
        .order_by("pk")
    )

    return queryset.prefetch_related(
        Prefetch(
            "parameters",
            queryset=parameters,
        )
    )
