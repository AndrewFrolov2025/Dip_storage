"""Синхронная загрузка прайса и чтение статуса собственной операции."""

from django.urls import reverse
from rest_framework import status
from rest_framework.generics import RetrieveAPIView
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import PriceImport
from ..price_import import ImportConflict, import_price_file
from ..price_validation import PriceValidationError
from ..price_yaml import PriceYamlError, PriceYamlSizeError
from .permissions import IsActiveSupplier
from .serializers import PriceImportSerializer, PriceTooLarge, PriceUploadSerializer


class PriceImportUploadView(APIView):
    permission_classes = (IsAuthenticated, IsActiveSupplier)
    parser_classes = (MultiPartParser,)

    def post(self, request):
        upload = PriceUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        try:
            job = import_price_file(
                supplier=request.user, stream=upload.validated_data["file"],
            )
        except PriceYamlSizeError as exc:
            # Поток проверяется повторно самим сервисом, независимо от метаданных.
            raise PriceTooLarge() from exc
        except PriceYamlError:
            return Response(
                {"code": "invalid_yaml", "detail": "Не удалось прочитать YAML-прайс."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except PriceValidationError:
            return Response(
                {"code": "invalid_price", "detail": "Проверьте структуру и значения прайса."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ImportConflict as exc:
            return Response(
                {"code": exc.code, "detail": "Конфликт при импорте прайс-листа."},
                status=status.HTTP_409_CONFLICT,
            )

        location = reverse("partners:price-import-detail", kwargs={"pk": job.pk})
        return Response(
            PriceImportSerializer(job).data,
            status=status.HTTP_201_CREATED,
            headers={"Location": location},
        )


class PriceImportDetailView(RetrieveAPIView):
    permission_classes = (IsAuthenticated, IsActiveSupplier)
    serializer_class = PriceImportSerializer
    filter_backends = ()

    def get_queryset(self):
        # Для чужого и отсутствующего pk ответ одинаков: 404.
        return PriceImport.objects.filter(supplier=self.request.user)
