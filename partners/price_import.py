"""Синхронный импорт прайса. Сервис вызывается от имени поставщика.

Вызов из autocommit сохраняет журнал независимо от отката каталога.
Во внешней транзакции судьба журнала зависит и от её результата.
Файл обновляет только перечисленные предложения; quantity — абсолютный остаток.
"""

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.utils import timezone

from products.models import (
    Category, Parameter, Product, ProductInfo, ProductParameter, Shop, ShopCategory,
)

from .models import PriceImport
from .price_input import PreparedPrice, prepare_price, prepare_price_file


class ImportConflict(Exception):
    """Конфликт данных, для которого клиенту можно вернуть короткий код."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _supplier(user, *, lock=False):
    model = get_user_model()
    if not isinstance(user, model) or user.pk is None or user._state.adding:
        raise PermissionDenied
    users = model.objects
    if lock:
        users = users.select_for_update(no_key=True)
    try:
        return users.get(pk=user.pk, type=model.Type.SHOP, is_active=True)
    except model.DoesNotExist as exc:
        raise PermissionDenied from exc


def import_price(*, supplier, content: bytes) -> PriceImport:
    """Проверить исходные байты, выполнить импорт и вернуть успешную операцию."""
    return _run(_supplier(supplier), prepare_price(content))


def import_price_file(*, supplier, stream) -> PriceImport:
    """Импорт из бинарного потока, в том числе из Django UploadedFile."""
    return _run(_supplier(supplier), prepare_price_file(stream))


def _run(supplier, price: PreparedPrice) -> PriceImport:
    job = PriceImport.register(supplier=supplier, price=price)
    owned_status = "pending"
    try:
        try:
            with transaction.atomic():
                job.start()
            owned_status = "running"
        except IntegrityError as exc:
            diag = getattr(exc.__cause__, "diag", None)
            if getattr(diag, "constraint_name", None) == "pi_one_running_per_supplier":
                raise ImportConflict("import_in_progress") from exc
            raise

        with transaction.atomic():
            _supplier(supplier, lock=True)
            _apply(job, price.data)
            job.succeed()
    except Exception as exc:
        # После отката Python-объект мог сохранить несостоявшийся переход.
        job.refresh_from_db()
        if job.status == owned_status:
            if isinstance(exc, ImportConflict):
                code = exc.code
            elif isinstance(exc, PermissionDenied):
                code = "supplier_unavailable"
            elif isinstance(exc, IntegrityError):
                code = "integrity_error"
            else:
                code = "import_error"
            job.fail(error_code=code)
        raise
    return job


def _categories(shop, rows):
    # Общие справочники не переименовываем от имени одного магазина.
    names = sorted(row["name"] for row in rows)
    Category.objects.bulk_create(
        [Category(name=name) for name in names], ignore_conflicts=True, batch_size=500,
    )
    # Сериализуем поиск/создание Product: (category, name) не уникальны в БД.
    categories = {
        c.name: c.pk for c in Category.objects.filter(name__in=names)
        .order_by("pk").select_for_update(no_key=True)
    }
    links = dict(ShopCategory.objects.filter(shop=shop).values_list("external_id", "category_id"))
    bound = set(links.values())
    result = {}
    new = []
    for row in rows:
        key = row["id"]
        pk = categories[row["name"]]
        if links.get(key) != pk:
            if key in links or pk in bound:
                raise ImportConflict("category_conflict")
            new.append(ShopCategory(shop=shop, external_id=key, category_id=pk))
        result[key] = pk
    ShopCategory.objects.bulk_create(new, batch_size=500)
    return result


def _products(goods, categories, offers):
    keys = {(categories[row["category"]], row["name"]) for row in goods}
    matches = {}
    for cat, name, pk in Product.objects.filter(
        category_id__in=categories.values(), name__in={name for _, name in keys},
    ).order_by().values_list("category_id", "name", "pk"):
        matches.setdefault((cat, name), []).append(pk)
    missing = [Product(category_id=c, name=n) for c, n in sorted(keys - matches.keys())]
    for item in Product.objects.bulk_create(missing, batch_size=500):
        matches[item.category_id, item.name] = [item.pk]
    result = {}
    for row in goods:
        key = row["id"]
        ids = matches[categories[row["category"]], row["name"]]
        if key in offers and offers[key].product_id in ids:
            result[key] = offers[key].product_id
        elif len(ids) == 1:
            result[key] = ids[0]
        else:
            raise ImportConflict("ambiguous_product")
    return result


def _parameters(goods, offers):
    names = sorted({name for row in goods for name in row["parameters"]})
    Parameter.objects.bulk_create(
        [Parameter(name=name) for name in names], ignore_conflicts=True, batch_size=500,
    )
    params = Parameter.objects.in_bulk(names, field_name="name")
    existing = {
        (v.product_info_id, v.parameter_id): v for v in ProductParameter.objects.filter(
            product_info_id__in=[o.pk for o in offers.values()],
        )
    }
    new, changed = [], []
    now = timezone.now()
    for row in goods:
        offer = offers[row["id"]]
        for name, value in row["parameters"].items():
            param = params[name]
            obj = existing.pop((offer.pk, param.pk), None)
            if obj is None:
                new.append(ProductParameter(product_info=offer, parameter=param, value=value))
            elif obj.value != value:
                obj.value, obj.updated_at = value, now
                changed.append(obj)
    if existing:
        ProductParameter.objects.filter(pk__in=[v.pk for v in existing.values()]).delete()
    ProductParameter.objects.bulk_create(new, batch_size=500)
    ProductParameter.objects.bulk_update(changed, ["value", "updated_at"], batch_size=500)


def _apply(job, data):
    goods = data["goods"]
    shop, _ = Shop.objects.get_or_create(user_id=job.supplier_id, defaults={"name": data["shop"]})
    # Тот же порядок, что у orders.inventory.lock_offers: предложения по PK, магазин.
    offers = {
        obj.external_id: obj for obj in ProductInfo.objects.filter(
            shop=shop, external_id__in=[row["id"] for row in goods],
        ).order_by("pk").select_for_update(no_key=True)
    }
    if any(obj.updated_at > job.created_at for obj in offers.values()):
        raise ImportConflict("offer_changed")
    shop = Shop.objects.select_for_update(no_key=True).get(pk=shop.pk, user_id=job.supplier_id)
    if shop.name != data["shop"]:
        shop.name = data["shop"]
        shop.save(update_fields=["name", "updated_at"])
    categories = _categories(shop, data["categories"])
    products = _products(goods, categories, offers)
    new, changed = [], []
    fields = ("model", "price", "price_rrc", "quantity")
    now = timezone.now()
    for row in goods:
        key = row["id"]
        values = {field: row[field] for field in fields}
        values["product_id"] = products[key]
        obj = offers.get(key)
        if obj is None:
            obj = ProductInfo(shop=shop, external_id=key, **values)
            offers[key] = obj
            new.append(obj)
        elif any(getattr(obj, name) != val for name, val in values.items()):
            for name, val in values.items():
                setattr(obj, name, val)
            obj.updated_at = now
            changed.append(obj)
    ProductInfo.objects.bulk_create(new, batch_size=500)
    ProductInfo.objects.bulk_update(changed, [*fields, "product", "updated_at"], batch_size=500)
    _parameters(goods, offers)
