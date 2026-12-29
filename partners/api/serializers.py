"""Контракт загрузки файла и публичное представление записи журнала."""

from rest_framework import serializers, status
from rest_framework.exceptions import APIException

from ..models import PriceImport
from ..price_yaml import MAX_YAML_SIZE_BYTES


class PriceTooLarge(APIException):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_detail = "Превышен допустимый размер прайс-листа."
    default_code = "price_too_large"

    def __init__(self):
        super().__init__({"code": self.default_code, "detail": self.default_detail})


class PriceUploadSerializer(serializers.Serializer):
    file = serializers.FileField(write_only=True, allow_empty_file=False)

    def to_internal_value(self, data):
        # В multipart одинаковые ключи могут повторяться. Не выбираем последний.
        if set(data) - {"file"}:
            raise serializers.ValidationError({
                "non_field_errors": ["Разрешено только поле file."]
            })
        if hasattr(data, "getlist") and len(data.getlist("file")) > 1:
            raise serializers.ValidationError({"file": ["Передайте один файл."]})
        return super().to_internal_value(data)

    def validate_file(self, value):
        if value.size > MAX_YAML_SIZE_BYTES:
            raise PriceTooLarge()
        if not value.name.lower().endswith((".yaml", ".yml")):
            raise serializers.ValidationError("Ожидается файл .yaml или .yml.")
        return value


class PriceImportSerializer(serializers.ModelSerializer):
    class Meta:
        model = PriceImport
        fields = (
            "id", "status", "size_bytes", "categories_count", "goods_count",
            "error_code", "created_at", "started_at", "finished_at",
        )
        read_only_fields = fields
