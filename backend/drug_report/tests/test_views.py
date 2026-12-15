import os
import shutil
import tempfile
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from drug_report.utils.utils import DrugNotFoundError
from drug_report.views import DrugReportLogsExportView


# ---------------------------------------------------------------------------
# DrugReportView
# ---------------------------------------------------------------------------

class DrugReportViewTest(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.url = reverse('drug_report:drug-report')

    @patch('drug_report.views.resolve_drug_ids')
    @patch('drug_report.views.write_log')
    def test_post_json_success(self, mock_write_log, mock_resolve):
        mock_resolve.return_value = {1: 'Ибупрофен', 2: 'Аспирин'}
        mock_write_log.return_value = "MOCKED_LOG_STRING"

        payload = {
            "drugs": ["Ибупрофен", "Аспирин"],
            "comment": "Всё верно",
        }
        response = self.client.post(self.url, payload, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        json_data = response.json()
        self.assertEqual(json_data['result']['status'], 200)
        self.assertEqual(json_data['result']['message'], 'Отчёт успешно отправлен')
        self.assertEqual(json_data['data'], {})

        mock_resolve.assert_called_once_with(["Ибупрофен", "Аспирин"])
        mock_write_log.assert_called_once()
        kwargs = mock_write_log.call_args.kwargs
        self.assertEqual(kwargs['drugs'], ["Ибупрофен", "Аспирин"])
        self.assertEqual(kwargs['comment'], "Всё верно")

    @patch('drug_report.views.resolve_drug_ids')
    @patch('drug_report.views.write_log')
    def test_post_xml_success(self, mock_write_log, mock_resolve):
        mock_resolve.return_value = {1: 'Ибупрофен', 2: 'Аспирин'}
        mock_write_log.return_value = "MOCKED_LOG_STRING"

        xml_payload = """
        <DrugReport>
            <Drugs>
                <string>Ибупрофен</string>
                <string>Аспирин</string>
            </Drugs>
            <Comment>Всё верно</Comment>
        </DrugReport>
        """
        response = self.client.post(
            self.url, data=xml_payload, content_type='application/xml'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['result']['status'], 200)
        mock_resolve.assert_called_once()
        mock_write_log.assert_called_once()

    @patch('drug_report.views.resolve_drug_ids')
    @patch('drug_report.views.write_log')
    def test_post_xml_empty_comment(self, mock_write_log, mock_resolve):
        mock_resolve.return_value = {1: 'Ибупрофен'}
        mock_write_log.return_value = "MOCKED_LOG_STRING"

        xml_payload = """
        <DrugReport>
            <Drugs><string>Ибупрофен</string></Drugs>
            <Comment></Comment>
        </DrugReport>
        """
        response = self.client.post(
            self.url, data=xml_payload, content_type='application/xml'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        kwargs = mock_write_log.call_args.kwargs
        self.assertEqual(kwargs['comment'], 'Корректно')

    def test_post_invalid_data(self):
        payload = {"drugs": [], "comment": "Всё верно"}
        response = self.client.post(self.url, payload, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        json_data = response.json()
        self.assertEqual(json_data['result']['status'], 400)
        self.assertEqual(json_data['result']['message'], 'Ошибка валидации')
        self.assertEqual(json_data['data']['errorCode'], 'BAD_REQUEST')
        self.assertIn('drugs', json_data['data']['additionalData'])

    def test_post_broken_json(self):
        broken_payload = '{"drugs": ["A"], "comment": '
        response = self.client.post(
            self.url, data=broken_payload, content_type='application/json'
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.json()['data']['errorCode'], 'BAD_REQUEST')
        self.assertEqual(
            response.json()['result']['message'], 'Некорректный формат запроса'
        )

    @patch('drug_report.views.resolve_drug_ids')
    def test_post_drug_not_found(self, mock_resolve):
        mock_resolve.side_effect = DrugNotFoundError(
            missing=['Неизвестный препарат'],
            found={1: 'Ибупрофен'},
        )
        payload = {
            "drugs": ["Ибупрофен", "Неизвестный препарат"],
            "comment": "Всё верно",
        }
        response = self.client.post(self.url, payload, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        json_data = response.json()
        self.assertEqual(json_data['result']['status'], 400)
        self.assertEqual(json_data['result']['message'], 'Препараты не найдены')
        self.assertEqual(json_data['data']['errorCode'], 'DRUG_NOT_FOUND')
        self.assertIn(
            'Неизвестный препарат',
            json_data['data']['additionalData']['missing'],
        )
        self.assertEqual(
            json_data['data']['additionalData']['found'],
            {'1': 'Ибупрофен'},
        )

    @patch('drug_report.views.resolve_drug_ids')
    @patch('drug_report.views.write_log')
    def test_post_os_error_during_logging(self, mock_write_log, mock_resolve):
        mock_resolve.return_value = {1: 'Ибупрофен'}
        mock_write_log.side_effect = OSError("Permission denied")

        payload = {"drugs": ["Ибупрофен"], "comment": "Всё верно"}
        response = self.client.post(self.url, payload, format='json')

        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        json_data = response.json()
        self.assertEqual(json_data['result']['status'], 500)
        self.assertEqual(json_data['data']['errorCode'], 'INTERNAL_ERROR')


# ---------------------------------------------------------------------------
# DrugReportLogsExportView
# ---------------------------------------------------------------------------

def _unwrap(method):
    """Снимает все @wraps-обёртки, оставляя исходную реализацию."""
    while hasattr(method, '__wrapped__'):
        method = method.__wrapped__
    return method


class DrugReportLogsExportViewTest(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.url = reverse('drug_report:drug-report-logs')

        # Bypass @bearer_token_required
        self._orig_get = DrugReportLogsExportView.get
        DrugReportLogsExportView.get = _unwrap(self._orig_get)

    def tearDown(self):
        DrugReportLogsExportView.get = self._orig_get

    def _make_log_file(self, content: str) -> str:
        """
        Создаёт временную директорию с файлом ровно с именем `drug_report.logs`,
        чтобы Content-Disposition в тестах совпадал с реальным поведением.

        newline='' — отключает CRLF-конвертацию на Windows при записи,
        иначе FileResponse отдаёт \\r\\n, а тесты ожидают \\n.

        Один cleanup через shutil.rmtree(..., ignore_errors=True) — на Windows
        двойной addCleanup срабатывал в LIFO-порядке (rmdir раньше remove)
        и падал с WinError 145.
        """
        tmpdir = tempfile.mkdtemp()
        path = os.path.join(tmpdir, 'drug_report.logs')
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(content)

        self.addCleanup(shutil.rmtree, tmpdir, True)  # True == ignore_errors
        return path

    @staticmethod
    def _read_body(response) -> str:
        """Собирает тело ответа (streaming или обычное) и закрывает response."""
        try:
            if getattr(response, 'streaming', False):
                content = b''.join(response.streaming_content)
            else:
                content = response.content
        finally:
            response.close()
        return content.decode('utf-8')

    def test_export_txt_success(self):
        sample = (
            "2026-12-15 10:41:09 | User: Anonymous | "
            "Drugs: ['Ибупрофен', 'Ацетилсалициловая кислота'] | "
            "Comment: Корректно | DrugsFile: ЛС 04.2026-21_normalized.json | "
            "WeightsFile: Таблица ТОШ НЛ 08.12_13.14_transpose.xlsx\n"
        )
        path = self._make_log_file(sample)

        with patch('drug_report.views.LOG_PATH', path):
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response['Content-Type'].startswith('text/plain'))
        self.assertEqual(
            response['Content-Disposition'],
            'attachment; filename="drug_report.logs"',
        )
        content = self._read_body(response)
        self.assertEqual(content, sample)

    def test_export_csv_success(self):
        sample = (
            "2026-12-15 10:41:09 | User: Anonymous | "
            "Drugs: ['Ибупрофен', 'Ацетилсалициловая кислота'] | "
            "Comment: Корректно | DrugsFile: ЛС 04.2026-21_normalized.json | "
            "WeightsFile: Таблица ТОШ НЛ 08.12_13.14_transpose.xlsx\n"
            "2026-12-15 11:23:33 | User: Anonymous | "
            "Drugs: ['Ибупрофен', 'Каптоприл', 'Амлодипин'] | "
            "Comment: Тест | DrugsFile: ЛС 04.2026-21_normalized.json | "
            "WeightsFile: Таблица ТОШ НЛ 08.12_13.14_transpose.xlsx\n"
        )
        path = self._make_log_file(sample)

        with patch('drug_report.views.LOG_PATH', path):
            response = self.client.get(self.url, {'export': 'csv'})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response['Content-Type'].startswith('text/csv'))
        self.assertEqual(
            response['Content-Disposition'],
            'attachment; filename="drug_report.logs.csv"',
        )

        body = self._read_body(response)
        lines = body.splitlines()
        self.assertTrue(
            lines[0].startswith('\ufefftimestamp;User;Drugs;Comment;DrugsFile;WeightsFile')
        )
        self.assertEqual(
            lines[1],
            "2026-12-15 10:41:09;Anonymous;['Ибупрофен', 'Ацетилсалициловая кислота'];"
            "Корректно;ЛС 04.2026-21_normalized.json;Таблица ТОШ НЛ 08.12_13.14_transpose.xlsx",
        )
        self.assertEqual(
            lines[2],
            "2026-12-15 11:23:33;Anonymous;['Ибупрофен', 'Каптоприл', 'Амлодипин'];"
            "Тест;ЛС 04.2026-21_normalized.json;Таблица ТОШ НЛ 08.12_13.14_transpose.xlsx",
        )

    def test_export_csv_escaping(self):
        sample = (
            "2026-12-15 12:00:00 | User: Anonymous | Drugs: ['A'] | "
            'Comment: Причина; с точкой с запятой и "кавычками" | '
            "DrugsFile: f.json | WeightsFile: w.xlsx\n"
        )
        path = self._make_log_file(sample)

        with patch('drug_report.views.LOG_PATH', path):
            response = self.client.get(self.url, {'export': 'csv'})

        body = self._read_body(response)
        data_line = body.splitlines()[1]
        self.assertIn('"Причина; с точкой с запятой и ""кавычками"""', data_line)

    def test_export_not_found(self):
        with patch(
            'drug_report.views.LOG_PATH',
            '/tmp/definitely-not-exists-drug-report.logs',
        ):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(response.json(), {'error': 'Файл логов не найден'})

    def test_export_forbidden(self):
        path = self._make_log_file("some content\n")
        with patch('drug_report.views.LOG_PATH', path), \
             patch('drug_report.views.os.access', return_value=False):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.json(), {'error': 'Нет доступа к файлу логов'})