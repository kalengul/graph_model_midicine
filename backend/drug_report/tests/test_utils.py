from django.test import TestCase
from unittest.mock import patch, MagicMock, call
import re

from drug_report.utils.utils import (
    parse_json, 
    parse_xml, 
    write_log, 
    ValidationError,
    resolve_drug_ids,
    DrugNotFoundError
)


class ParseUtilsTest(TestCase):

    def test_parse_json_valid(self):
        body = b'{"drugs": ["A"], "comment": "test"}'
        result = parse_json(body)
        self.assertEqual(result['drugs'], ['A'])
        self.assertEqual(result['comment'], 'test')

    def test_parse_json_invalid(self):
        body = b'{"invalid": json'
        with self.assertRaises(ValidationError):
            parse_json(body)

    def test_parse_xml_valid_nested(self):
        body = b'''
        <DrugReport>
            <Drugs>
                <string>A</string>
                <string>B</string>
            </Drugs>
            <Comment>test</Comment>
        </DrugReport>
        '''
        result = parse_xml(body)
        self.assertEqual(result['drugs'], ['A', 'B'])
        self.assertEqual(result['comment'], 'test')

    def test_parse_json_duplicate_keys(self):
        body = b'{"drugs": ["A"], "comment": "test", "comment": "test2"}'
        with self.assertRaises(ValidationError) as context:
            parse_json(body)
        self.assertIn('Ключ "comment" указан несколько раз', str(context.exception))

    def test_parse_xml_duplicate_drugs(self):
        body = b'''
        <DrugReport>
            <Drugs><string>A</string></Drugs>
            <Drugs><string>B</string></Drugs>
            <Comment>test</Comment>
        </DrugReport>
        '''
        with self.assertRaises(ValidationError) as context:
            parse_xml(body)
        self.assertIn('Тег <Drugs> должен быть указан только один раз', str(context.exception))

    def test_parse_xml_duplicate_comment(self):
        body = b'''
        <DrugReport>
            <Drugs><string>A</string></Drugs>
            <Comment>test1</Comment>
            <Comment>test2</Comment>
        </DrugReport>
        '''
        with self.assertRaises(ValidationError) as context:
            parse_xml(body)
        self.assertIn('Тег <Comment> должен быть указан только один раз', str(context.exception))

    def test_parse_xml_invalid(self):
        body = b'<DrugReport><Drugs></DrugReport>'
        with self.assertRaises(ValidationError):
            parse_xml(body)


class WriteLogTest(TestCase):

    @patch('logging_system.models.SystemState.get_current_state')
    @patch('drug_report.utils.utils.logger.info')
    def test_write_log_success(self, mock_logger_info, mock_get_current_state):
        mock_state = MagicMock()
        mock_state.drugs_file_name = "drugs.json"
        mock_state.weights_file_name = "weights.xlsx"
        mock_get_current_state.return_value = mock_state

        mock_user = MagicMock()
        mock_user.is_authenticated = True
        mock_user.username = "test_user"

        line = write_log(
            user=mock_user,
            drugs=["A", "B"],
            comment="Всё верно"
        )

        self.assertTrue(mock_logger_info.called)
        
        # Проверяем, что Rank отсутствует
        self.assertNotIn("Rank", line)
        self.assertIn("User: test_user", line)
        self.assertIn("Drugs: ['A', 'B']", line)
        self.assertIn("Comment: Всё верно", line)
        self.assertIn("DrugsFile: drugs.json", line)
        self.assertIn("WeightsFile: weights.xlsx", line)
        self.assertNotIn("\n", line)

class ResolveDrugIdsTest(TestCase):

    @patch('drug_report.utils.utils.Drug')
    def test_all_found(self, mock_drug):
        d1 = MagicMock(id=1, drug_name='ибупрофен')
        d2 = MagicMock(id=2, drug_name='аспирин')
        mock_drug.objects.filter.return_value.first.side_effect = [d1, d2]

        result = resolve_drug_ids(['ибупрофен', 'аспирин'])
        self.assertEqual(result, {1: 'ибупрофен', 2: 'аспирин'})

        # Проверяем, что в БД ушли нормализованные значения
        assert mock_drug.objects.filter.call_args_list == [
            call(drug_name__iexact='ибупрофен'),
            call(drug_name__iexact='аспирин'),
        ]

    @patch('drug_report.utils.utils.Drug')
    def test_normalization(self, mock_drug):
        """Названия с пробелами и в разном регистре нормализуются."""
        d1 = MagicMock(id=1, drug_name='ибупрофен')
        d2 = MagicMock(id=2, drug_name='аспирин')
        mock_drug.objects.filter.return_value.first.side_effect = [d1, d2]

        result = resolve_drug_ids(['  ИбуПрофен  ', 'АСПИРИН'])
        self.assertEqual(result, {1: 'ибупрофен', 2: 'аспирин'})

        assert mock_drug.objects.filter.call_args_list == [
            call(drug_name__iexact='ибупрофен'),
            call(drug_name__iexact='аспирин'),
        ]

    @patch('drug_report.utils.utils.Drug')
    def test_multiple_internal_spaces(self, mock_drug):
        """Множественные пробелы внутри схлопываются в один."""
        d1 = MagicMock(id=1, drug_name='ацетилсалициловая кислота')
        mock_drug.objects.filter.return_value.first.side_effect = [d1]

        resolve_drug_ids(['  Ацетилсалициловая    кислота  '])
        mock_drug.objects.filter.assert_called_once_with(
            drug_name__iexact='ацетилсалициловая кислота'
        )

    @patch('drug_report.utils.utils.Drug')
    def test_partial_missing_raises(self, mock_drug):
        d1 = MagicMock(id=1, drug_name='ибупрофен')
        mock_drug.objects.filter.return_value.first.side_effect = [d1, None]

        with self.assertRaises(DrugNotFoundError) as ctx:
            resolve_drug_ids(['ибупрофен', 'Неизвестный'])

        # В missing — исходное имя, как передал пользователь
        self.assertEqual(ctx.exception.missing, ['Неизвестный'])
        self.assertEqual(ctx.exception.found, {1: 'ибупрофен'})

    @patch('drug_report.utils.utils.Drug')
    def test_duplicates_are_deduplicated(self, mock_drug):
        """Один и тот же препарат под разными регистрами не дублируется в found."""
        d1 = MagicMock(id=1, drug_name='ибупрофен')
        mock_drug.objects.filter.return_value.first.side_effect = [d1, d1]

        result = resolve_drug_ids(['Ибупрофен', '  ибупрофен '])
        self.assertEqual(result, {1: 'ибупрофен'})

    @patch('drug_report.utils.utils.Drug')
    def test_empty_list(self, mock_drug):
        result = resolve_drug_ids([])
        self.assertEqual(result, {})
        mock_drug.objects.filter.assert_not_called()