from collections.abc import Mapping

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoError
from rest_framework import serializers

from .services import EmailAlreadyUsed, register_buyer

User = get_user_model()
PROFILE_FIELDS = ("first_name", "last_name", "middle_name", "company", "position")


class StrictInputMixin:
    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            allowed = {k for k, field in self.fields.items() if not field.read_only}
            errors = {k: ["Поле недоступно для записи."] for k in data if k not in allowed}
            if errors:
                raise serializers.ValidationError(errors)
        return super().to_internal_value(data)


class RegisterSerializer(StrictInputMixin, serializers.ModelSerializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)
    password_confirm = serializers.CharField(write_only=True, trim_whitespace=False, max_length=1024)

    class Meta:
        model = User
        fields = ("email", *PROFILE_FIELDS, "password", "password_confirm")

    def validate(self, attrs):
        if attrs.pop("password_confirm") != attrs["password"]:
            raise serializers.ValidationError({"password_confirm": "Пароли не совпадают."})
        candidate = User(**{k: v for k, v in attrs.items() if k != "password"})
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        return attrs

    def create(self, validated_data):
        try:
            return register_buyer(**validated_data)
        except EmailAlreadyUsed as exc:
            raise serializers.ValidationError({"email": "Этот email уже зарегистрирован."}) from exc


class LoginSerializer(StrictInputMixin, serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        user = authenticate(request=self.context["request"], **attrs)
        if user is None or not user.is_active:
            raise serializers.ValidationError("Не удалось войти с указанными данными.")
        return {"user": user}


class ProfileSerializer(StrictInputMixin, serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "email", "type", *PROFILE_FIELDS)
        read_only_fields = ("id", "email", "type")

    def update(self, instance, validated_data):
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if validated_data:
            instance.save(update_fields=list(validated_data))
        return instance
