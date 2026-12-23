from unittest.mock import MagicMock, patch

from django.test import TestCase

from drug_report.utils.utils import (
    DrugNotFoundError,
    ValidationError,
    parse_json,
    parse_xml,
    resolve_drug_ids,
    write_log,
)


class ParseUtilsTest(TestCase):

    def test_parse_json_valid(self):
        body = b'{"drugs": ["A"], "decision": "agree", "comment": null}'
        result = parse_json(body)
        self.assertEqual(result['drugs'], ['A'])
        self.assertEqual(result['decision'], 'agree')
        self.assertIsNone(result['comment'])

    def test_parse_json_invalid(self):
        with self.assertRaises(ValidationError):
            parse_json(b'{"invalid": json')

    def test_parse_json_duplicate_keys(self):
        body = b'{"drugs": ["A"], "decision": "agree", "decision": "disagree"}'
        with self.assertRaises(ValidationError) as ctx:
            parse_json(body)
        self.assertIn('Ключ "decision" указан несколько раз', str(ctx.exception))

    def test_parse_xml_valid(self):
        body = '''
        <DrugReport>
            <Drugs>
                <string>A</string>
                <string>B</string>
            </Drugs>
            <Decision>disagree</Decision>
            <Comment>Ранги занижены</Comment>
        </DrugReport>
        '''
        result = parse_xml(body)
        self.assertEqual(result['drugs'], ['A', 'B'])
        self.assertEqual(result['decision'], 'disagree')
        self.assertEqual(result['comment'], 'Ранги занижены')

    def test_parse_xml_empty_comment(self):
        body = b'''
        <DrugReport>
            <Drugs><string>A</string></Drugs>
            <Decision>agree</Decision>
            <Comment></Comment>
        </DrugReport>
        '''
        result = parse_xml(body)
        self.assertEqual(result['decision'], 'agree')
        self.assertIsNone(result['comment'])

    def test_parse_xml_duplicate_decision(self):
        body = b'''
        <DrugReport>
            <Drugs><string>A</string></Drugs>
            <Decision>agree</Decision>
            <Decision>disagree</Decision>
        </DrugReport>
        '''
        with self.assertRaises(ValidationError) as ctx:
            parse_xml(body)
        self.assertIn('Тег <Decision> должен быть указан только один раз', str(ctx.exception))

    def test_parse_xml_invalid(self):
        with self.assertRaises(ValidationError):
            parse_xml(b'<DrugReport><Drugs></DrugReport>')


class ResolveDrugIdsTest(TestCase):

    @patch('drug_report.utils.utils.Drug')
    def test_all_found(self, mock_drug):
        d1 = MagicMock(id=1, drug_name='ибупрофен')
        d2 = MagicMock(id=2, drug_name='аспирин')
        mock_drug.objects.filter.return_value.first.side_effect = [d1, d2]

        result = resolve_drug_ids(['ибупрофен', 'аспирин'])
        self.assertEqual(result, {1: 'ибупрофен', 2: 'аспирин'})

    @patch('drug_report.utils.utils.Drug')
    def test_normalization(self, mock_drug):
        d1 = MagicMock(id=1, drug_name='ибупрофен')
        mock_drug.objects.filter.return_value.first.side_effect = [d1]

        resolve_drug_ids(['  ИбуПрофен  '])
        mock_drug.objects.filter.assert_called_once_with(drug_name__iexact='ибупрофен')

    @patch('drug_report.utils.utils.Drug')
    def test_partial_missing_raises(self, mock_drug):
        d1 = MagicMock(id=1, drug_name='ибупрофен')
        mock_drug.objects.filter.return_value.first.side_effect = [d1, None]

        with self.assertRaises(DrugNotFoundError) as ctx:
            resolve_drug_ids(['ибупрофен', 'Неизвестный'])
        self.assertEqual(ctx.exception.missing, ['Неизвестный'])
        self.assertEqual(ctx.exception.found, {1: 'ибупрофен'})


class WriteLogTest(TestCase):

    @patch('drug_report.utils.utils.SystemState.get_current_state')
    @patch('drug_report.utils.utils.logger.info')
    def test_write_log_success(self, mock_logger_info, mock_get_state):
        mock_state = MagicMock()
        mock_state.drugs_file_name = "drugs.json"
        mock_state.weights_file_name = "weights.xlsx"
        mock_get_state.return_value = mock_state

        mock_user = MagicMock()
        mock_user.is_authenticated = True
        mock_user.username = "test_user"

        line = write_log(
            user=mock_user,
            drugs=["A", "B"],
            decision="agree",
            comment="Корректно",
        )

        self.assertTrue(mock_logger_info.called)
        self.assertIn("User: test_user", line)
        self.assertIn("Drugs: ['A', 'B']", line)
        self.assertIn("Decision: agree", line)
        self.assertIn("Comment: Корректно", line)
        self.assertIn("DrugsFile: drugs.json", line)
        self.assertIn("WeightsFile: weights.xlsx", line)
        self.assertNotIn("\n", line)
        # Проверяем порядок: Decision идёт после Drugs и до Comment
        self.assertLess(line.index("Drugs:"), line.index("Decision:"))
        self.assertLess(line.index("Decision:"), line.index("Comment:"))