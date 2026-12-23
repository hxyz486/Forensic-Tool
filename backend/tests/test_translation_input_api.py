import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.translation_document import MAX_DOCUMENT_CHARS


class TranslationInputAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from backend.app import main
        cls.main = main

    def test_large_plist_is_accepted_without_changing_data_or_direction(self):
        text = '<plist><dict><key>cache</key><data>' + 'QUJD' * 2500 + '</data></dict></plist>'
        engine = Mock()
        engine.translate.return_value = text
        with patch.object(self.main, 'TRANSLATE_ENGINE', engine):
            result = self.main.toolbox_translate(self.main.TranslateRequest(text=' \n' + text + '\n ', direction='en2zh'))
        engine.translate.assert_called_once_with(text, 'en2zh')
        self.assertEqual(result, {'status': 'completed', 'direction': 'en2zh', 'text': text})

    def test_invalid_or_unsafe_large_inputs_return_400_without_engine_call(self):
        inputs = ('a' * 8001,
                  '<plist><dict><key>short incomplete</key>',
                  '<!DOCTYPE plist [<!ENTITY local SYSTEM "file:///C:/secret.txt">]><plist><string>&local;</string></plist>',
                  '<?xml version="1.0" encoding="UTF-16"?><plist><dict/></plist>',
                  '<plist><string>' + 'a' * 8001,
                  '<root><string>' + 'a' * 8001 + '</string></root>',
                  '<!DOCTYPE plist [<!ENTITY bad "x">]><plist><string>' + 'a' * 8001 + '</string></plist>',
                  '<plist><string>' + 'a' * MAX_DOCUMENT_CHARS + '</string></plist>')
        for text in inputs:
            with self.subTest(length=len(text)):
                engine = Mock()
                with patch.object(self.main, 'TRANSLATE_ENGINE', engine):
                    with self.assertRaises(HTTPException) as raised:
                        self.main.toolbox_translate(self.main.TranslateRequest(text=text, direction='en2zh'))
                self.assertEqual(raised.exception.status_code, 400)
                engine.translate.assert_not_called()

    def test_validation_and_runtime_failures_keep_existing_http_status_mapping(self):
        for failure, expected_status in ((ValueError('文本无效'), 400), (RuntimeError('推理失败'), 500)):
            with self.subTest(expected_status=expected_status):
                engine = Mock()
                engine.translate.side_effect = failure
                with patch.object(self.main, 'TRANSLATE_ENGINE', engine):
                    with self.assertRaises(HTTPException) as raised:
                        self.main.toolbox_translate(self.main.TranslateRequest(text='Hello'))
                self.assertEqual(raised.exception.status_code, expected_status)
                self.assertEqual(raised.exception.detail, str(failure))


    def test_local_request_reaches_translation_on_first_start(self):
        engine = Mock()
        engine.translate.return_value = '你好'
        with patch.object(self.main, 'TRANSLATE_ENGINE', engine):
            response = TestClient(self.main.app).post(
                '/api/toolbox/translate', json={'text': 'Hello', 'direction': 'en2zh'}
            )
        self.assertEqual(response.status_code, 200)
        engine.translate.assert_called_once_with('Hello', 'en2zh')


if __name__ == '__main__':
    unittest.main()
