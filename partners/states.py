"""Допустимые переходы операции импорта прайс-листа."""

from django.db import models


class PriceImportStatus(models.TextChoices):
    PENDING = "pending", "Ожидает обработки"
    RUNNING = "running", "Выполняется"
    SUCCEEDED = "succeeded", "Завершён успешно"
    FAILED = "failed", "Ошибка"


class PriceImportStateError(ValueError):
    """Переход запрещён или запись уже изменена другим исполнителем."""


_ALLOWED = {
    PriceImportStatus.PENDING: frozenset({PriceImportStatus.RUNNING, PriceImportStatus.FAILED}),
    PriceImportStatus.RUNNING: frozenset({PriceImportStatus.SUCCEEDED, PriceImportStatus.FAILED}),
    PriceImportStatus.SUCCEEDED: frozenset(),
    PriceImportStatus.FAILED: frozenset(),
}


def can_transition(current: str, target: str) -> bool:
    """Неизвестный статус не разрешает переход."""
    try:
        return PriceImportStatus(target) in _ALLOWED[PriceImportStatus(current)]
    except (TypeError, ValueError):
        return False


def validate_transition(current: str, target: str) -> None:
    if not can_transition(current, target):
        raise PriceImportStateError(f"Недопустимый переход импорта: {current} → {target}.")
