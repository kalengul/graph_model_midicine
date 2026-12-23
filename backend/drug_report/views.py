import os

from django.http import FileResponse, StreamingHttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
    inline_serializer,
)
from rest_framework import serializers, status as DRF_status
from rest_framework.response import Response
from rest_framework.views import APIView

from drugs.utils.custom_response import CustomResponse
from accounts.auth import bearer_token_required

from drug_report.serializers import DrugReportSerializer
from drug_report.utils.utils import (
    LOG_PATH,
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
        name='JSON agree (comment=null)',
        value={
            'drugs': ['Ибупрофен', 'Аспирин'],
            'decision': 'agree',
            'comment': None,
        },
        request_only=True,
        media_type='application/json',
    ),
    OpenApiExample(
        name='JSON disagree (comment обязателен)',
        value={
            'drugs': ['Ибупрофен', 'Аспирин'],
            'decision': 'disagree',
            'comment': 'Ранги занижены',
        },
        request_only=True,
        media_type='application/json',
    ),
    OpenApiExample(
        name='XML agree (пустой Comment)',
        value=(
            '<DrugReport>\n'
            '  <Drugs>\n'
            '    <string>Ибупрофен</string>\n'
            '    <string>Аспирин</string>\n'
            '  </Drugs>\n'
            '  <Decision>agree</Decision>\n'
            '  <Comment></Comment>\n'
            '</DrugReport>'
        ),
        request_only=True,
        media_type='application/xml',
    ),
    OpenApiExample(
        name='XML disagree',
        value=(
            '<DrugReport>\n'
            '  <Drugs>\n'
            '    <string>Ибупрофен</string>\n'
            '    <string>Аспирин</string>\n'
            '  </Drugs>\n'
            '  <Decision>disagree</Decision>\n'
            '  <Comment>Ранги занижены</Comment>\n'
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
        },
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
            write_log(
                user=request.user,
                drugs=validated['drugs'],
                decision=validated['decision'],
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


# ---------------------------------------------------------------------------
# Экспорт логов
# ---------------------------------------------------------------------------

class DrugReportLogsExportView(APIView):
    """
    Экспорт файла логов `drug_report.logs` для скачивания.

    По умолчанию отдаёт файл как text/plain.
    При `?export=csv` — отдаёт CSV (разделитель `;`, 7 колонок:
    timestamp, User, Drugs, Decision, Comment, DrugsFile, WeightsFile).
    """

    @extend_schema(
        operation_id='drug_report_logs_export',
        tags=['drug_report'],
        responses={200: OpenApiTypes.BINARY},
        description=(
            'Экспорт файла логов отчётов о лекарственных комбинациях '
            '(`drug_report.logs`). Поддерживает `?export=csv` для выгрузки в CSV.'
        ),
    )
    @bearer_token_required
    def get(self, request):
        path = LOG_PATH

        if not os.path.isfile(path):
            return Response(
                {'error': 'Файл логов не найден'},
                status=DRF_status.HTTP_404_NOT_FOUND,
            )
        if not os.access(path, os.R_OK):
            return Response(
                {'error': 'Нет доступа к файлу логов'},
                status=DRF_status.HTTP_403_FORBIDDEN,
            )

        if (request.query_params.get('export') or '').lower() == 'csv':
            response = StreamingHttpResponse(
                self._export_csv(path),
                content_type='text/csv; charset=utf-8',
            )
            response['Content-Disposition'] = (
                f'attachment; filename="{os.path.basename(path)}.csv"'
            )
            return response

        try:
            return FileResponse(
                open(path, 'rb'),
                content_type='text/plain',
                as_attachment=True,
                filename=os.path.basename(path),
            )
        except FileNotFoundError:
            return Response(
                {'error': 'Файл логов не найден'},
                status=DRF_status.HTTP_404_NOT_FOUND,
            )
        except OSError:
            return Response(
                {'error': 'Не удалось прочитать файл логов'},
                status=DRF_status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def _export_csv(self, path: str):
        """
        Генератор CSV-строк.
        Колонки: timestamp;User;Drugs;Decision;Comment;DrugsFile;WeightsFile
        """

        def escape(value: str) -> str:
            if any(ch in value for ch in (';', '"', '\n', '\r')):
                return '"' + value.replace('"', '""') + '"'
            return value

        def parse_line(line: str) -> list[str]:
            parts = [p.strip() for p in line.split('|')]
            if len(parts) >= 7:
                return [
                    parts[0],
                    parts[1].removeprefix('User:').strip(),
                    parts[2].removeprefix('Drugs:').strip(),
                    parts[3].removeprefix('Decision:').strip(),
                    parts[4].removeprefix('Comment:').strip(),
                    parts[5].removeprefix('DrugsFile:').strip(),
                    parts[6].removeprefix('WeightsFile:').strip(),
                ]
            # обратная совместимость со старым форматом (без Decision)
            if len(parts) >= 6:
                return [
                    parts[0],
                    parts[1].removeprefix('User:').strip(),
                    parts[2].removeprefix('Drugs:').strip(),
                    'N/A',
                    parts[3].removeprefix('Comment:').strip(),
                    parts[4].removeprefix('DrugsFile:').strip(),
                    parts[5].removeprefix('WeightsFile:').strip(),
                ]
            return parts

        def generate():
            yield '\ufefftimestamp;User;Drugs;Decision;Comment;DrugsFile;WeightsFile\n'
            with open(path, 'r', encoding='utf-8', errors='replace') as f:
                for line in f:
                    line = line.rstrip('\n')
                    if not line:
                        continue
                    parts = parse_line(line)
                    yield ';'.join(escape(p) for p in parts) + '\n'

        return generate()