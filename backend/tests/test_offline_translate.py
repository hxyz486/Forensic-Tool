import builtins
import os
import plistlib
import re
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from fastapi import HTTPException

from backend.app import offline_translate


class IdentifierWordsTests(unittest.TestCase):
    def test_standalone_constant_camel_and_snake_fields_become_readable_words(self):
        for text, expected in (
            ('kLastAppTerminatedDate', 'Last App Terminated Date'),
            ('lastAppTerminatedDate', 'last App Terminated Date'),
            ('LastAppTerminatedDate', 'Last App Terminated Date'),
            ('last_app_terminated_date', 'last app terminated date'),
            ('LAST_APP_TERMINATED_DATE', 'LAST APP TERMINATED DATE'),
            ('last-app-terminated-date', 'last app terminated date'),
        ):
            with self.subTest(text=text):
                self.assertEqual(offline_translate.identifier_words(text), expected)

    def test_only_explicit_multiword_lowercase_k_constant_prefix_is_removed(self):
        for text, expected in (
            ('kUserLoginDate', 'User Login Date'),
            ('keepAlive', 'keep Alive'),
            ('keyName', 'key Name'),
            ('KLastAppTerminatedDate', 'K Last App Terminated Date'),
            ('kName', 'k Name'),
        ):
            with self.subTest(text=text):
                self.assertEqual(offline_translate.identifier_words(text), expected)

    def test_units_are_preserved_when_followed_by_field_words(self):
        for text, expected in (
            ('kHzValue', 'kHz Value'),
            ('kWhMeterReading', 'kWh Meter Reading'),
            ('kPaPressure', 'kPa Pressure'),
            ('kBFileSize', 'kB File Size'),
            ('kWPower', 'kW Power'),
        ):
            with self.subTest(text=text):
                self.assertEqual(offline_translate.identifier_words(text), expected)

    def test_acronyms_brands_and_numeric_parts_remain_intact(self):
        for text, expected in (
            ('HTTPResponseCode', 'HTTP Response Code'),
            ('userID2', 'user ID2'),
            ('sha256Hash', 'sha256 Hash'),
            ('IPv6Address', 'IPv6 Address'),
            ('IPv4Address', 'IPv4 Address'),
            ('iOSAppVersion', 'iOS App Version'),
            ('iPhoneModel', 'iPhone Model'),
            ('macOSVersion', 'macOS Version'),
            ('SQLiteDBVersion3', 'SQLite DB Version3'),
            ('I18NKey', 'I18N Key'),
        ):
            with self.subTest(text=text):
                self.assertEqual(offline_translate.identifier_words(text), expected)

    def test_qualified_fields_keep_namespace_brands_and_numbers(self):
        for text, expected in (
            ('com.facebook.sdk:kLastAppTerminatedDate', 'com facebook sdk Last App Terminated Date'),
            ('com.facebook.sdk.LastAppTerminatedDate', 'com facebook sdk Last App Terminated Date'),
            ('com.apple.iOS:kLastAppTerminatedDate', 'com apple iOS Last App Terminated Date'),
            ('com.facebook.sdk2:HTTPResponseCode2', 'com facebook sdk2 HTTP Response Code2'),
        ):
            with self.subTest(text=text):
                self.assertEqual(offline_translate.identifier_words(text), expected)

    def test_prose_and_structured_or_mixed_input_are_not_field_names(self):
        for text in (
            'Use kLastAppTerminatedDate to check the date.',
            'kLastAppTerminatedDate is a property.',
            'lastAppDate anotherField',
            'lastAppDate\nanotherField',
            '`kLastAppTerminatedDate`',
            '"kLastAppTerminatedDate"',
            '{"kLastAppTerminatedDate": 123}',
            '<key>kLastAppTerminatedDate</key>',
            'SELECT userID2 FROM users;',
            '中文lastAppDate',
        ):
            with self.subTest(text=text):
                self.assertIsNone(offline_translate.identifier_words(text))

    def test_opaque_values_paths_domains_and_single_words_are_not_field_names(self):
        for text in (
            '', 'Hello', 'facebook', 'CPU', 'iPhone', 'kHz', 'kWh', 'kPa',
            '1234567890', '769059195.700563', '-123.45', '1.23e-4',
            'com.facebook.sdk', 'example.com', 'Example.COM',
            r'C:\Temp\LastAppDate.plist', '/tmp/LastAppDate.plist',
            'C:LastAppDate',
            'LastAppDate.plist', 'LastAppDate.JSON', 'https://example.com/LastAppDate',
        ):
            with self.subTest(text=text):
                self.assertIsNone(offline_translate.identifier_words(text))


class OfflineTranslateEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.model_root = self.root / 'models'
        self.model_root.mkdir()
        self.library_root = self.root / 'llama_cpp' / 'lib'
        self.library_root.mkdir(parents=True)
        for name in offline_translate.WINDOWS_RUNTIME_FILES:
            (self.library_root / name).write_bytes(b'')
        self.engine = offline_translate.TranslateEngine(self.model_root)

    def valid_model(self):
        self.engine.model_path.write_bytes(b'GGUF' + b'\x00' * 12)

    @contextmanager
    def fake_native(self, *, platform='win32', cpu_count=64):
        model = MagicMock(name='loaded translation model')
        model.tokenize.return_value = [1, 2, 3]
        model.create_chat_completion.return_value = {'choices': [{'message': {'content': '  translated text  '}}]}
        model.side_effect = AssertionError('Translation must use the GGUF chat template')
        factory = Mock(name='Llama constructor', return_value=model)
        handle = Mock(name='DLL directory handle')
        with (
            patch.object(offline_translate, '_runtime_library_root', return_value=self.library_root),
            patch.object(offline_translate.sys, 'platform', platform),
            patch.object(offline_translate.os, 'cpu_count', return_value=cpu_count),
            patch.object(offline_translate.os, 'add_dll_directory', return_value=handle, create=True) as add_dll,
            patch.dict(os.environ, {}, clear=False),
            patch.dict(sys.modules, {'llama_cpp': SimpleNamespace(Llama=factory)}),
        ):
            yield SimpleNamespace(model=model, factory=factory, handle=handle, add_dll=add_dll)

    def test_missing_model_reports_reason_without_native_load(self):
        with self.fake_native() as native:
            with self.assertRaisesRegex(RuntimeError, '未找到模型文件'):
                self.engine.translate('Hello', 'en2zh')
            native.factory.assert_not_called()
            native.add_dll.assert_not_called()
            status = self.engine.status()
        self.assertFalse(status['ready'])
        self.assertFalse(status['bundled'])
        self.assertIn(offline_translate.MODEL_FILE, status['error'])
        self.assertIn(status['error'], status['message'])

    def test_invalid_gguf_reports_reason_without_native_load(self):
        self.engine.model_path.write_bytes(b'not a GGUF model')
        with self.fake_native() as native:
            with self.assertRaisesRegex(RuntimeError, '有效的 GGUF'):
                self.engine.translate('Hello', 'en2zh')
            native.factory.assert_not_called()
            native.add_dll.assert_not_called()
            status = self.engine.status()
        self.assertFalse(status['ready'])
        self.assertIn('GGUF', status['error'])

    def test_each_missing_windows_dll_is_named_in_error(self):
        self.valid_model()
        for name in offline_translate.WINDOWS_RUNTIME_FILES:
            with self.subTest(dll=name):
                dll_path = self.library_root / name
                dll_path.unlink()
                try:
                    with self.fake_native() as native:
                        with self.assertRaisesRegex(RuntimeError, name.replace('.', r'\.')):
                            self.engine.translate('Hello', 'en2zh')
                        native.factory.assert_not_called()
                        native.add_dll.assert_not_called()
                        status = self.engine.status()
                    self.assertFalse(status['available'])
                    self.assertFalse(status['ready'])
                    self.assertIn(name, status['error'])
                finally:
                    dll_path.write_bytes(b'')

    def test_status_checks_files_without_importing_native_package(self):
        self.valid_model()
        package_origin = self.library_root.parent / '__init__.py'
        original_import = builtins.__import__

        def guarded_import(name, *args, **kwargs):
            if name == 'llama_cpp' or name.startswith('llama_cpp.'):
                self.fail('status() must not initialize llama_cpp native libraries')
            return original_import(name, *args, **kwargs)

        with (
            patch.object(offline_translate.sys, 'frozen', False, create=True),
            patch.object(offline_translate.sys, 'platform', 'win32'),
            patch.object(offline_translate.importlib.util, 'find_spec',
                         return_value=SimpleNamespace(origin=str(package_origin))) as find_spec,
            patch('builtins.__import__', side_effect=guarded_import),
        ):
            status = self.engine.status()
        find_spec.assert_called_once_with('llama_cpp')
        self.assertTrue(status['available'])
        self.assertTrue(status['bundled'])
        self.assertFalse(status['ready'])
        self.assertIn('首次翻译', status['message'])

    def test_missing_runtime_status_is_diagnostic(self):
        self.valid_model()
        with (
            patch.object(offline_translate.sys, 'frozen', False, create=True),
            patch.object(offline_translate.importlib.util, 'find_spec', return_value=None),
        ):
            status = self.engine.status()
        self.assertFalse(status['available'])
        self.assertFalse(status['ready'])
        self.assertIn('运行组件缺失', status['message'])

    def test_frozen_library_root_uses_bundle_not_installed_package(self):
        bundle_root = self.root / 'extracted bundle'
        with (
            patch.object(offline_translate.sys, 'frozen', True, create=True),
            patch.object(offline_translate.sys, '_MEIPASS', str(bundle_root), create=True),
            patch.object(offline_translate.importlib.util, 'find_spec',
                         side_effect=AssertionError('frozen runtime must not search installed packages')) as find_spec,
            patch.dict(os.environ, {'LLAMA_CPP_LIB_PATH': str(self.root / 'unrelated library')}),
        ):
            self.assertEqual(offline_translate._runtime_library_root(), bundle_root / 'llama_cpp' / 'lib')
        find_spec.assert_not_called()

    def test_source_library_root_uses_package_metadata(self):
        origin = self.library_root.parent / '__init__.py'
        with (
            patch.object(offline_translate.sys, 'frozen', False, create=True),
            patch.object(offline_translate.importlib.util, 'find_spec',
                         return_value=SimpleNamespace(origin=str(origin))),
        ):
            self.assertEqual(offline_translate._runtime_library_root(), self.library_root.resolve())

    def test_success_keeps_dll_handle_and_reuses_one_model_in_both_directions(self):
        self.valid_model()
        with self.fake_native() as native:
            native.model.create_chat_completion.side_effect = [
                {'choices': [{'message': {'content': '  你好。  '}}]},
                {'choices': [{'message': {'content': '  Hello.  '}}]},
            ]
            self.assertEqual(self.engine.translate('  Hello.  ', 'en2zh'), '你好。')
            self.assertEqual(self.engine.translate('  你好。  ', 'zh2en'), 'Hello.')
            native.factory.assert_called_once()
            native.add_dll.assert_called_once_with(str(self.library_root))
            self.assertEqual(os.environ['LLAMA_CPP_LIB_PATH'], str(self.library_root))
            self.assertEqual(self.engine._dll_directory_handles, [native.handle])
            native.handle.close.assert_not_called()
            self.assertEqual(native.model.create_chat_completion.call_args_list[0].kwargs['messages'],
                             [{'role': 'user', 'content': offline_translate.PROMPTS['en2zh'].format(text='Hello.')}])
            self.assertEqual(native.model.create_chat_completion.call_args_list[1].kwargs['messages'],
                             [{'role': 'user', 'content': offline_translate.PROMPTS['zh2en'].format(text='你好。')}])
            native.model.assert_not_called()
            status = self.engine.status()
        self.assertTrue(status['ready'])
        self.assertIsNone(status['error'])

    def test_first_load_failure_is_reported_and_can_be_retried(self):
        self.valid_model()
        with self.fake_native() as native:
            native.factory.side_effect = [RuntimeError('DLL load failed: WinError 126'), native.model]
            with self.assertRaisesRegex(RuntimeError, 'WinError 126'):
                self.engine.translate('Hello', 'en2zh')
            status = self.engine.status()
            self.assertFalse(status['ready'])
            self.assertIn('WinError 126', status['error'])
            self.assertIn('WinError 126', status['message'])
            self.assertIsNone(self.engine._model)
            self.assertEqual(self.engine.translate('Hello', 'en2zh'), 'translated text')
            self.assertEqual(native.factory.call_count, 2)
            native.add_dll.assert_called_once()
            native.handle.close.assert_not_called()
            recovered = self.engine.status()
        self.assertTrue(recovered['ready'])
        self.assertIsNone(recovered['error'])

    def test_invalid_direction_is_rejected_before_model_load(self):
        with self.fake_native() as native:
            with self.assertRaisesRegex(ValueError, '不支持的翻译方向'):
                self.engine.translate('Hello', 'unsupported')
            native.factory.assert_not_called()
            native.add_dll.assert_not_called()

    def test_context_overflow_is_rejected_before_generation(self):
        self.valid_model()
        with self.fake_native() as native:
            native.model.tokenize.return_value = [0] * (offline_translate.CONTEXT_SIZE - 47)
            with self.assertRaisesRegex(ValueError, '上下文长度'):
                self.engine.translate('Long input', 'en2zh')
            native.model.create_chat_completion.assert_not_called()

    def test_blank_model_output_reports_error(self):
        self.valid_model()
        with self.fake_native() as native:
            for content in ('  \n  ', None):
                with self.subTest(content=content):
                    native.model.create_chat_completion.return_value = {'choices': [{'message': {'content': content}}]}
                    with self.assertRaisesRegex(RuntimeError, '未返回翻译结果'):
                        self.engine.translate('Hello', 'en2zh')

    def test_chat_generation_reserves_context_for_template_and_keeps_model_settings(self):
        self.valid_model()
        with self.fake_native() as native:
            native.model.tokenize.return_value = [0] * (offline_translate.CONTEXT_SIZE - 200)
            self.engine.translate('Hello', 'en2zh')
            options = native.model.create_chat_completion.call_args.kwargs
        self.assertEqual(options['max_tokens'], 136)
        self.assertEqual(options['temperature'], 0.7)
        self.assertEqual(options['top_p'], 0.6)
        self.assertEqual(options['top_k'], 20)
        self.assertEqual(options['repeat_penalty'], 1.05)
        self.assertNotIn('echo', options)

    def test_standalone_field_name_is_expanded_before_translation(self):
        self.valid_model()
        with self.fake_native() as native:
            native.model.create_chat_completion.return_value = {'choices': [{'message': {'content': '上次应用终止日期'}}]}
            self.assertEqual(self.engine.translate('  kLastAppTerminatedDate  ', 'en2zh'), '上次应用终止日期')
            messages = native.model.create_chat_completion.call_args.kwargs['messages']
        self.assertEqual(messages, [{'role': 'user', 'content':
                                    offline_translate.PROMPTS['en2zh'].format(text='Last App Terminated Date')}])

    def test_prose_and_opaque_values_are_sent_without_identifier_rewriting(self):
        self.valid_model()
        with self.fake_native() as native:
            for text in (
                'Use kLastAppTerminatedDate to check the date.',
                '769059195.700563', r'C:\Temp\LastAppDate.plist',
                'C:LastAppDate', 'https://Example.COM/LastAppDate', 'Example.COM',
            ):
                with self.subTest(text=text):
                    self.engine.translate(text, 'en2zh')
                    self.assertEqual(native.model.create_chat_completion.call_args.kwargs['messages'],
                                     [{'role': 'user', 'content': offline_translate.PROMPTS['en2zh'].format(text=text)}])

    def test_dotted_namespace_is_expanded_only_when_it_is_a_known_plist_key(self):
        self.valid_model()
        key = 'com.facebook.sdk.kits.bitmask'
        source = '<plist version="1.0"><dict><key>' + key + '</key><integer>123</integer></dict></plist>'
        self.assertIsNone(offline_translate.identifier_words(key))
        with self.fake_native() as native:
            native.model.create_chat_completion.return_value = {'choices': [{'message': {'content': 'Facebook SDK 工具包位掩码'}}]}
            annotated = self.engine.translate(source, 'en2zh')
            plist_messages = native.model.create_chat_completion.call_args.kwargs['messages']
            self.engine.translate(key, 'en2zh')
            ordinary_messages = native.model.create_chat_completion.call_args.kwargs['messages']
        self.assertEqual(plist_messages, [{'role': 'user', 'content':
                                         offline_translate._field_prompt('com facebook sdk kits bitmask')}])
        self.assertEqual(ordinary_messages, [{'role': 'user', 'content': offline_translate.PROMPTS['en2zh'].format(text=key)}])
        self.assertIn('<key>' + key + '</key><!-- 中文：Facebook SDK 工具包位掩码 -->', annotated)
        self.assertEqual(plistlib.loads(annotated.encode()), {key: 123})

    def test_plist_field_glossary_preserves_crypto_meanings_and_whole_word_abbreviations(self):
        self.valid_model()
        with self.fake_native() as native:
            for key, key_reference, comp_reference, mc_reference in (
                ('backgroundTaskKey', True, False, False),
                ('passwordKey', False, False, False),
                ('publicKey', False, False, False),
                ('privateKey', False, False, False),
                ('encryptionKey', False, False, False),
                ('sshKey', False, False, False),
                ('apiAccessKey', False, False, False),
                ('cryptoKey', False, False, False),
                ('rsaKey', False, False, False),
                ('secretKey', False, False, False),
                ('signingKey', False, False, False),
                ('deferred_comp_Key', True, True, False),
                ('mcBadgeKey', True, False, True),
                ('componentKey', True, False, False),
                ('comparisonKey', True, False, False),
                ('mcsConfigKey', True, False, False),
                ('publicityKey', True, False, False),
                ('secretaryKey', True, False, False),
            ):
                with self.subTest(key=key):
                    source = '<plist version="1.0"><dict><key>' + key + '</key><integer>123</integer></dict></plist>'
                    annotated = self.engine.translate(source, 'en2zh')
                    prompt = native.model.create_chat_completion.call_args.kwargs['messages'][0]['content']
                    self.assertIn('background 翻译成 后台', prompt)
                    self.assertEqual('Key 翻译成 配置字段键' in prompt, key_reference)
                    self.assertEqual('comp 翻译成 comp' in prompt, comp_reference)
                    self.assertEqual('mc 翻译成 mc' in prompt, mc_reference)
                    self.assertEqual(plistlib.loads(annotated.encode()), {key: 123})

    def test_truncated_chat_output_is_rejected_for_text_and_plist_and_can_be_retried(self):
        self.valid_model()
        truncated = {'choices': [{'finish_reason': 'length', 'message': {'content': '非空但不完整的译文'}}]}
        complete = {'choices': [{'finish_reason': 'stop', 'message': {'content': '完整译文'}}]}
        source = ('<plist version="1.0"><dict><key>lastAppDate</key><integer>123</integer>'
                  '<key>userID2</key><integer>456</integer></dict></plist>')
        with self.fake_native() as native:
            native.model.create_chat_completion.return_value = truncated
            for text, direction in (('Hello', 'en2zh'), ('你好', 'zh2en')):
                with self.subTest(direction=direction):
                    with self.assertRaisesRegex(RuntimeError, '输出长度'):
                        self.engine.translate(text, direction)
            native.model.create_chat_completion.side_effect = [complete, truncated]
            with self.assertRaisesRegex(RuntimeError, '输出长度'):
                self.engine.translate(source, 'en2zh')
            native.model.create_chat_completion.side_effect = None
            native.model.create_chat_completion.return_value = complete
            self.assertEqual(self.engine.translate('Hello', 'en2zh'), '完整译文')
            native.factory.assert_called_once()

    def test_reverse_direction_does_not_expand_english_identifier(self):
        self.valid_model()
        with self.fake_native() as native:
            self.engine.translate('kLastAppTerminatedDate', 'zh2en')
            self.assertEqual(native.model.create_chat_completion.call_args.kwargs['messages'],
                             [{'role': 'user', 'content': offline_translate.PROMPTS['zh2en'].format(text='kLastAppTerminatedDate')}])

    def test_large_plist_translates_unique_keys_without_sending_evidence_to_model(self):
        self.valid_model()
        payload = 'QUJD' * 112_000
        source = ('<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict>'
                  '<key>kLastAppTerminatedDate</key><real>769059195.700563</real>'
                  '<key>binaryData</key><data>' + payload + '</data>'
                  '<key>nestedFields</key><dict><key>kLastAppTerminatedDate</key>'
                  '<string>UNCHANGED_EVIDENCE</string></dict></dict></plist>')
        self.assertGreater(len(source), 443_335)
        with self.fake_native() as native:
            native.model.create_chat_completion.side_effect = [
                {'choices': [{'message': {'content': text}}]}
                for text in ('上次应用终止日期', '二进制数据', '嵌套字段')
            ]
            annotated = self.engine.translate(source, 'en2zh')
            calls = native.model.create_chat_completion.call_args_list
            native.factory.assert_called_once()
        self.assertEqual(len(calls), 3)
        self.assertEqual(annotated.count('<!-- 中文：上次应用终止日期 -->'), 2)
        self.assertEqual(re.sub(r'<!-- 中文：.*? -->', '', annotated, flags=re.S), source)
        self.assertEqual(plistlib.loads(annotated.encode()), plistlib.loads(source.encode()))
        prompts = [call.kwargs['messages'][0]['content'] for call in calls]
        self.assertEqual(prompts, [offline_translate._field_prompt(text)
                                  for text in ('Last App Terminated Date', 'binary Data', 'nested Fields')])
        for prompt in prompts:
            self.assertNotIn('QUJD', prompt)
            self.assertNotIn('769059195.700563', prompt)
            self.assertNotIn('UNCHANGED_EVIDENCE', prompt)

    def test_invalid_large_inputs_are_rejected_before_native_load(self):
        truncated = '<plist version="1.0"><dict><key>binaryData</key><data>' + 'QUJD' * 3_000
        with self.fake_native() as native:
            for text in ('  \n  ', 'a' * 8001, truncated):
                with self.subTest(length=len(text)):
                    with self.assertRaises(ValueError):
                        self.engine.translate(text, 'en2zh')
            native.factory.assert_not_called()
            native.model.create_chat_completion.assert_not_called()

    def test_plist_reverse_direction_is_rejected_before_native_load(self):
        source = '<plist version="1.0"><dict><key>lastAppDate</key><integer>123</integer></dict></plist>'
        with self.fake_native() as native:
            with self.assertRaisesRegex(ValueError, '英文.*中文'):
                self.engine.translate(source, 'zh2en')
            native.factory.assert_not_called()
            native.model.create_chat_completion.assert_not_called()

    def test_plist_without_field_labels_preserves_document_without_loading_model(self):
        source = '<plist version="1.0"><array><integer>123</integer><string>UNCHANGED</string></array></plist>'
        with self.fake_native() as native:
            self.assertEqual(self.engine.translate(source, 'en2zh'), source)
            native.factory.assert_not_called()
            native.model.create_chat_completion.assert_not_called()

    def test_windows_disables_mmap_and_caps_cpu_threads(self):
        self.valid_model()
        for cpu_count in (None, 0, 1, 2, 4, 64):
            with self.subTest(cpu_count=cpu_count):
                engine = offline_translate.TranslateEngine(self.model_root)
                with self.fake_native(cpu_count=cpu_count) as native:
                    engine.translate('Hello', 'en2zh')
                    options = native.factory.call_args.kwargs
                self.assertFalse(options['use_mmap'])
                self.assertGreaterEqual(options['n_threads'], 1)
                self.assertLessEqual(options['n_threads'], 8)
                self.assertEqual(options['n_threads_batch'], options['n_threads'])
                self.assertEqual(options['n_gpu_layers'], 0)

    def test_non_windows_keeps_mmap_without_windows_dll_registration(self):
        self.valid_model()
        with self.fake_native(platform='linux') as native:
            self.engine.translate('Hello', 'en2zh')
            self.assertTrue(native.factory.call_args.kwargs['use_mmap'])
            native.add_dll.assert_not_called()


class OfflineTranslateAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from backend.app import main
        cls.main = main

    def test_api_rejects_blank_or_overlong_text_before_engine_call(self):
        for text in ('', '  \n  ', 'a' * 8001):
            with self.subTest(length=len(text)):
                engine = Mock()
                with patch.object(self.main, 'TRANSLATE_ENGINE', engine):
                    with self.assertRaises(HTTPException) as raised:
                        self.main.toolbox_translate(self.main.TranslateRequest(text=text))
                self.assertEqual(raised.exception.status_code, 400)
                engine.translate.assert_not_called()

    def test_api_preserves_both_directions_and_strips_input(self):
        for direction, text in (('en2zh', '  Hello  '), ('zh2en', '  你好  ')):
            with self.subTest(direction=direction):
                engine = Mock()
                engine.translate.return_value = 'translated'
                with patch.object(self.main, 'TRANSLATE_ENGINE', engine):
                    result = self.main.toolbox_translate(self.main.TranslateRequest(text=text, direction=direction))
                engine.translate.assert_called_once_with(text.strip(), direction)
                self.assertEqual(result, {'status': 'completed', 'direction': direction, 'text': 'translated'})

    def test_api_accepts_large_valid_plist_without_truncating_input(self):
        source = '<plist version="1.0"><dict><key>binaryData</key><data>' + 'QUJD' * 112_000 + '</data></dict></plist>'
        engine = Mock()
        engine.translate.return_value = 'annotated plist'
        with patch.object(self.main, 'TRANSLATE_ENGINE', engine):
            result = self.main.toolbox_translate(self.main.TranslateRequest(text='  ' + source + '  ', direction='en2zh'))
        engine.translate.assert_called_once_with(source, 'en2zh')
        self.assertEqual(result, {'status': 'completed', 'direction': 'en2zh', 'text': 'annotated plist'})

    def test_api_rejects_truncated_large_plist_before_engine_call(self):
        source = '<plist version="1.0"><dict><key>binaryData</key><data>' + 'QUJD' * 3_000
        engine = Mock()
        with patch.object(self.main, 'TRANSLATE_ENGINE', engine):
            with self.assertRaises(HTTPException) as raised:
                self.main.toolbox_translate(self.main.TranslateRequest(text=source))
        self.assertEqual(raised.exception.status_code, 400)
        self.assertIn('plist', raised.exception.detail)
        engine.translate.assert_not_called()

    def test_api_returns_validation_and_load_failure_reasons(self):
        for failure, expected_status in (
            (ValueError('不支持的翻译方向'), 400),
            (RuntimeError('加载模型失败：缺少 llama.dll'), 500),
        ):
            with self.subTest(failure=type(failure).__name__):
                engine = Mock()
                engine.translate.side_effect = failure
                with patch.object(self.main, 'TRANSLATE_ENGINE', engine):
                    with self.assertRaises(HTTPException) as raised:
                        self.main.toolbox_translate(self.main.TranslateRequest(text='Hello'))
                self.assertEqual(raised.exception.status_code, expected_status)
                self.assertEqual(raised.exception.detail, str(failure))


if __name__ == '__main__':
    unittest.main()
