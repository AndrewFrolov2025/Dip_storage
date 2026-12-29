"""Журнал операций импорта. Содержимое прайса и тексты исключений не храним."""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from .price_yaml import MAX_YAML_SIZE_BYTES
from .states import PriceImportStateError, PriceImportStatus, validate_transition

if TYPE_CHECKING:
    from .price_input import PreparedPrice


_CHECKSUM = r"^[0-9a-f]{64}$"
_ERROR_CODE = r"^[a-z][a-z0-9_]{0,63}$"
_validate_code = RegexValidator(_ERROR_CODE, "Укажите короткий машинный код ошибки.")


class PriceImport(models.Model):
    """Одна попытка загрузки проверенного прайса, в том числе до создания Shop."""

    supplier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="price_imports",
        limit_choices_to={"type": "shop"},
        verbose_name="Поставщик",
    )
    status = models.CharField(
        "Статус", max_length=16, choices=PriceImportStatus.choices,
        default=PriceImportStatus.PENDING, editable=False,
    )
    checksum = models.CharField(
        "SHA-256", max_length=64, validators=[RegexValidator(_CHECKSUM)],
    )
    size_bytes = models.PositiveIntegerField("Размер в байтах", validators=[MinValueValidator(1)])
    categories_count = models.PositiveIntegerField("Категорий в файле")
    goods_count = models.PositiveIntegerField("Товаров в файле")
    error_code = models.CharField("Код ошибки", max_length=64, blank=True, editable=False)
    created_at = models.DateTimeField("Создано", default=timezone.now, editable=False)
    started_at = models.DateTimeField("Запущено", null=True, blank=True, editable=False)
    finished_at = models.DateTimeField("Завершено", null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "Импорт прайс-листа"
        verbose_name_plural = "Импорты прайс-листов"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["supplier", "-created_at"], name="pi_supplier_time_idx"),
            models.Index(fields=["supplier", "checksum"], name="pi_supplier_sha_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["supplier"], condition=Q(status=PriceImportStatus.RUNNING),
                name="pi_one_running_per_supplier",
            ),
            models.CheckConstraint(
                condition=Q(size_bytes__range=(1, MAX_YAML_SIZE_BYTES), checksum__regex=_CHECKSUM),
                name="pi_valid_source",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status=PriceImportStatus.PENDING, started_at__isnull=True,
                      finished_at__isnull=True, error_code="")
                    | Q(status=PriceImportStatus.RUNNING, started_at__isnull=False,
                        finished_at__isnull=True, error_code="")
                    | Q(status=PriceImportStatus.SUCCEEDED, started_at__isnull=False,
                        finished_at__isnull=False, error_code="")
                    | Q(status=PriceImportStatus.FAILED, finished_at__isnull=False,
                        error_code__regex=_ERROR_CODE)
                ),
                name="pi_valid_state",
            ),
            models.CheckConstraint(
                condition=(
                    (Q(started_at__isnull=True) | Q(started_at__gte=F("created_at")))
                    & (Q(finished_at__isnull=True) | Q(finished_at__gte=F("created_at")))
                    & (Q(started_at__isnull=True) | Q(finished_at__isnull=True)
                       | Q(finished_at__gte=F("started_at")))
                ),
                name="pi_ordered_dates",
            ),
        ]

    def __str__(self):
        return f"Импорт №{self.pk} — {self.get_status_display()}"

    @classmethod
    def register(cls, *, supplier, price: PreparedPrice) -> PriceImport:
        """Создать попытку. Одинаковый файл можно повторно загрузить позже."""
        if supplier.pk is None or supplier._state.adding or supplier.type != "shop":
            raise ValidationError({"supplier": "Необходим сохранённый поставщик."})
        return cls.objects.create(
            supplier=supplier,
            checksum=price.checksum,
            size_bytes=price.size_bytes,
            categories_count=len(price.data["categories"]),
            goods_count=len(price.data["goods"]),
        )

    def start(self) -> None:
        self._transition(PriceImportStatus.RUNNING, started_at=timezone.now())

    def succeed(self) -> None:
        self._transition(PriceImportStatus.SUCCEEDED, finished_at=timezone.now())

    def fail(self, *, error_code: str) -> None:
        if not isinstance(error_code, str) or not error_code.isascii() or not error_code.isprintable():
            raise ValidationError("Некорректный код ошибки импорта.")
        _validate_code(error_code)
        self._transition(PriceImportStatus.FAILED, finished_at=timezone.now(), error_code=error_code)

    def _transition(self, target: PriceImportStatus, **changes) -> None:
        """Один условный UPDATE не даёт устаревшему экземпляру затереть переход."""
        if self._state.adding or self.pk is None:
            raise PriceImportStateError("Сначала зарегистрируйте импорт.")
        validate_transition(self.status, target)
        changed = type(self).objects.using(self._state.db).filter(
            pk=self.pk, status=self.status,
        ).update(status=target, **changes)
        if not changed:
            raise PriceImportStateError("Импорт удалён или его статус уже изменился.")
        self.status = target
        for field, value in changes.items():
            setattr(self, field, value)
