from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework import status
from unittest.mock import patch

class DrugReportViewTest(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.url = reverse('drug_report:drug-report')

    @patch('drug_report.views.write_log')
    def test_post_json_success(self, mock_write_log):
        mock_write_log.return_value = "MOCKED_LOG_STRING"
        
        payload = {
            "drugs": ["Ибупрофен", "Аспирин"],
            "comment": "Всё верно"
        }
        
        response = self.client.post(self.url, payload, format='json')
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        
        json_data = response.json()
        self.assertEqual(json_data['result']['status'], 200)
        self.assertEqual(json_data['result']['message'], 'Отчёт успешно отправлен')
        self.assertEqual(json_data['data'], {})
        
        mock_write_log.assert_called_once()
        kwargs = mock_write_log.call_args.kwargs
        self.assertEqual(kwargs['drugs'], ["Ибупрофен", "Аспирин"])
        self.assertEqual(kwargs['comment'], "Всё верно")

    @patch('drug_report.views.write_log')
    def test_post_xml_success(self, mock_write_log):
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
            self.url, 
            data=xml_payload, 
            content_type='application/xml'
        )
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['result']['status'], 200)
        mock_write_log.assert_called_once()

    def test_post_invalid_data(self):
        # Отправляем пустой список drugs
        payload = {
            "drugs": [],
            "comment": "Всё верно"
        }
        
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
            self.url, 
            data=broken_payload, 
            content_type='application/json'
        )
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.json()['data']['errorCode'], 'BAD_REQUEST')
        self.assertEqual(response.json()['result']['message'], 'Некорректный формат запроса')

    @patch('drug_report.views.write_log')
    def test_post_os_error_during_logging(self, mock_write_log):
        mock_write_log.side_effect = OSError("Permission denied")
        
        payload = {
            "drugs": ["Ибупрофен"],
            "comment": "Всё верно"
        }
        
        response = self.client.post(self.url, payload, format='json')
        
        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        json_data = response.json()
        self.assertEqual(json_data['result']['status'], 500)
        self.assertEqual(json_data['data']['errorCode'], 'INTERNAL_ERROR')
    

    @patch('drug_report.views.write_log')
    def test_post_xml_empty_comment(self, mock_write_log):
        mock_write_log.return_value = "MOCKED_LOG_STRING"
        
        # Тег <Comment> пуст
        xml_payload = """
        <DrugReport>
            <Drugs>
                <string>Ибупрофен</string>
            </Drugs>
            <Comment></Comment>
        </DrugReport>
        """
        
        response = self.client.post(
            self.url, 
            data=xml_payload, 
            content_type='application/xml'
        )
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        
        # Проверяем, что в write_log ушел дефолтный комментарий
        kwargs = mock_write_log.call_args.kwargs
        self.assertEqual(kwargs['comment'], 'Корректно')