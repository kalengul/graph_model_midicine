from django.test import TestCase
from drug_report.serializers import DrugReportSerializer


class DrugReportSerializerTest(TestCase):

    def test_valid_agree_with_null_comment(self):
        data = {
            'drugs': ['Ибупрофен', 'Аспирин'],
            'decision': 'agree',
            'comment': None,
        }
        serializer = DrugReportSerializer(data=data)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data['decision'], 'agree')
        self.assertEqual(serializer.validated_data['comment'], 'Корректно')

    def test_valid_agree_with_blank_comment(self):
        data = {'drugs': ['Парацетамол'], 'decision': 'agree', 'comment': '   '}
        serializer = DrugReportSerializer(data=data)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data['comment'], 'Корректно')

    def test_valid_agree_with_string_comment(self):
        data = {'drugs': ['Парацетамол'], 'decision': 'agree', 'comment': 'Всё верно'}
        serializer = DrugReportSerializer(data=data)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data['comment'], 'Всё верно')

    def test_valid_disagree_with_comment(self):
        data = {
            'drugs': ['Ибупрофен'],
            'decision': 'disagree',
            'comment': 'Ранги занижены',
        }
        serializer = DrugReportSerializer(data=data)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data['comment'], 'Ранги занижены')

    def test_invalid_disagree_without_comment(self):
        data = {'drugs': ['Ибупрофен'], 'decision': 'disagree', 'comment': None}
        serializer = DrugReportSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn('comment', serializer.errors)

    def test_invalid_disagree_with_blank_comment(self):
        data = {'drugs': ['Ибупрофен'], 'decision': 'disagree', 'comment': '   '}
        serializer = DrugReportSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn('comment', serializer.errors)

    def test_invalid_decision_missing(self):
        data = {'drugs': ['Ибупрофен'], 'comment': 'Корректно'}
        serializer = DrugReportSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn('decision', serializer.errors)

    def test_invalid_decision_value(self):
        data = {'drugs': ['Ибупрофен'], 'decision': 'maybe', 'comment': 'Корректно'}
        serializer = DrugReportSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn('decision', serializer.errors)

    def test_invalid_empty_drugs(self):
        data = {'drugs': [], 'decision': 'agree', 'comment': None}
        serializer = DrugReportSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn('drugs', serializer.errors)