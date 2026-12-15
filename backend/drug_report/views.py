from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
    inline_serializer,
)
from rest_framework import serializers, status as DRF_status
from rest_framework.views import APIView

from drugs.utils.custom_response import CustomResponse

from drug_report.serializers import DrugReportSerializer
from drug_report.utils.utils import (
                                        DrugNotFoundError,
                                        ValidationError,
                                        parse_json,
                                        parse_xml,
                                        resolve_drug_ids,
                                        write_log,
                                    )


# --- схемы ответов для swagger ------------------------------------------------

CustomResultInline = inline_serializer(
    name='CustomResult',
    fields={
        'status': serializers.IntegerField(help_text='Бизнес-статус (совпадает с HTTP)'),
        'message': serializers.CharField(help_text='Краткое сообщение', allow_blank=True),
    },
)

CustomErrorDataInline = inline_serializer(
    name='CustomErrorData',
    fields={
        'title': serializers.CharField(),
        'message': serializers.CharField(),
        'errorCode': serializers.CharField(),
        'additionalData': serializers.JSONField(required=False),
    },
)

CustomErrorResponseInline = inline_serializer(
    name='CustomErrorResponse',
    fields={
        'result': CustomResultInline,
        'data': CustomErrorDataInline,
    },
)

DrugReportSuccessResponseInline = inline_serializer(
    name='DrugReportSuccessResponse',
    fields={
        'result': CustomResultInline,
        'data': serializers.DictField(help_text='Пустой объект', default={}),
    },
)

# --- примеры для Request body (JSON и XML) -----------------------------------

DRUG_REPORT_EXAMPLES = [
    OpenApiExample(
        name='JSON request',
        value={
            'drugs': ['Ибупрофен', 'Аспирин'],
            'comment': 'Всё верно',
        },
        request_only=True,
        media_type='application/json',
    ),
    OpenApiExample(
        name='XML request',
        value=(
            '<DrugReport>\n'
            '  <Drugs>\n'
            '    <string>Ибупрофен</string>\n'
            '    <string>Аспирин</string>\n'
            '  </Drugs>\n'
            '  <Comment>Всё верно</Comment>\n'
            '</DrugReport>'
        ),
        request_only=True,
        media_type='application/xml',
    ),
]


def _detect_format(request) -> str:
    """Определяем формат: ?format=json|xml, Content-Type или sniff по телу."""
    fmt = (request.query_params.get('format') or '').lower()
    if fmt in ('json', 'xml'):
        return fmt

    content_type = (request.content_type or '').lower()
    if 'json' in content_type:
        return 'json'
    if 'xml' in content_type:
        return 'xml'

    body = (request.body or b'').lstrip()
    if body.startswith(b'<'):
        return 'xml'
    return 'json'


@extend_schema_view(
    post=extend_schema(
        operation_id='create_drug_report',
        tags=['drug_report'],
        request={
            'application/json': DrugReportSerializer,
            'application/xml': DrugReportSerializer,
        },
        examples=DRUG_REPORT_EXAMPLES,
        responses={
            200: OpenApiResponse(
                response=DrugReportSuccessResponseInline,
                description='Отчёт успешно сохранён',
            ),
            400: OpenApiResponse(
                response=CustomErrorResponseInline,
                description='Ошибка валидации входных данных',
            ),
            500: OpenApiResponse(
                response=CustomErrorResponseInline,
                description='Внутренняя ошибка сервера',
            ),
        }
    ),
)
class DrugReportView(APIView):
    """Создание отчёта о лекарственной комбинации."""

    def post(self, request):
        # --- 1. Парсинг ------------------------------------------------------
        try:
            fmt = _detect_format(request)
            if fmt == 'xml':
                data = parse_xml(request.body)
            else:
                data = parse_json(request.body)
        except ValidationError as exc:
            return CustomResponse(
                data={
                    'title': 'Некорректный формат запроса',
                    'message': str(exc),
                    'errorCode': 'BAD_REQUEST',
                    'additionalData': '',
                },
                status=DRF_status.HTTP_400_BAD_REQUEST,
                message='Некорректный формат запроса',
            )

        # --- 2. Валидация ----------------------------------------------------
        serializer = DrugReportSerializer(data=data)
        if not serializer.is_valid():
            return CustomResponse(
                data={
                    'title': 'Ошибка валидации',
                    'message': 'Проверьте входные данные',
                    'errorCode': 'BAD_REQUEST',
                    'additionalData': serializer.errors,
                },
                status=DRF_status.HTTP_400_BAD_REQUEST,
                message='Ошибка валидации',
            )
        
        # --- 2.5. Проверка существования препаратов в БД ---------------------
        validated = serializer.validated_data
        try:
            resolve_drug_ids(validated['drugs'])
        except DrugNotFoundError as exc:
            return CustomResponse(
                data={
                    'title': 'Препараты не найдены',
                    'message': 'Один или несколько препаратов не найдены в БД',
                    'errorCode': 'DRUG_NOT_FOUND',
                    'additionalData': {
                        'missing': exc.missing,
                        'found': {str(k): v for k, v in exc.found.items()},
                    },
                },
                status=DRF_status.HTTP_400_BAD_REQUEST,
                message='Препараты не найдены',
            )

        # --- 3. Запись в лог -------------------------------------------------
        try:
            validated = serializer.validated_data
            line = write_log(
                user=request.user,
                drugs=validated['drugs'],
                comment=validated['comment'],
            )
        except OSError as exc:
            return CustomResponse(
                data={
                    'title': 'Внутренняя ошибка',
                    'message': 'Не удалось записать лог',
                    'errorCode': 'INTERNAL_ERROR',
                    'additionalData': str(exc),
                },
                status=DRF_status.HTTP_500_INTERNAL_SERVER_ERROR,
                message='Внутренняя ошибка сервера',
            )

        # --- 4. Успех --------------------------------------------------------
        return CustomResponse(
            data={},
            status=DRF_status.HTTP_200_OK,
            message='Отчёт успешно отправлен',
        )