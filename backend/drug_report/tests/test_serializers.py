from django.test import TestCase
from drug_report.serializers import DrugReportSerializer


class DrugReportSerializerTest(TestCase):

    def test_valid_data(self):
        data = {
            'drugs': ['Ибупрофен', 'Аспирин'],
            'comment': 'Всё верно'
        }
        serializer = DrugReportSerializer(data=data)
        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data['drugs'], ['Ибупрофен', 'Аспирин'])
        self.assertEqual(serializer.validated_data['comment'], 'Всё верно')

    def test_default_comment_when_missing(self):
        # Если комментарий вообще не передан
        data = {'drugs': ['Парацетамол']}
        serializer = DrugReportSerializer(data=data)
        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data['comment'], 'Корректно')

    def test_default_comment_when_blank(self):
        # Если передан пустой комментарий или пробелы
        data = {'drugs': ['Парацетамол'], 'comment': '   '}
        serializer = DrugReportSerializer(data=data)
        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data['comment'], 'Корректно')

    def test_invalid_empty_drugs(self):
        data = {
            'drugs': [],
            'comment': 'Всё верно'
        }
        serializer = DrugReportSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn('drugs', serializer.errors)


    def test_default_comment_when_none(self):
        # Имитация XML, где тег <Comment> пуст и парсер вернул None
        data = {'drugs': ['Парацетамол'], 'comment': None}
        serializer = DrugReportSerializer(data=data)
        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data['comment'], 'Корректно')