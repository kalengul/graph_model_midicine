from django.test import TestCase
from unittest.mock import patch, MagicMock

from drug_report.utils.utils import (
    parse_json, 
    parse_xml, 
    write_log, 
    ValidationError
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