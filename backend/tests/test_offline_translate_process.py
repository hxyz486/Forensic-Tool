import io
import json
import queue
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend.app import offline_translate_process as process_module
from backend.app import translation_worker
from backend.app.translation_document import MAX_DOCUMENT_CHARS


def long_plist():
    return '<plist version="1.0"><dict><key>cache</key><data>' + 'QUJD' * 2500 + '</data></dict></plist>'


class RetainedStream(io.StringIO):
    def close(self):
        if not self.closed:
            self.contents = self.getvalue()
        super().close()


class IsolatedTranslateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.models = self.root / 'models'
        self.models.mkdir()
        self.engine = process_module.IsolatedTranslateEngine(self.models, timeout=0.1)
        self.addCleanup(self.engine.close)
        module_path = self.root / 'backend' / 'app' / 'offline_translate_process.py'
        self.path_patch = patch.object(process_module, '__file__', str(module_path))
        self.path_patch.start()
        self.addCleanup(self.path_patch.stop)

    def process(self, responses, greeting=True):
        messages = ([{'ok': True, 'ready': False}] if greeting else []) + responses
        lines = ''.join(json.dumps({'protocol': process_module.PROTOCOL, **payload}) + '\n'
                        for payload in messages)
        process = Mock()
        process.stdin = RetainedStream()
        process.stdout = io.StringIO(lines)
        process.returncode = None
        process.poll.side_effect = lambda: process.returncode

        def wait(timeout=None):
            process.returncode = 0
            return 0

        process.wait.side_effect = wait
        return process

    def test_status_does_not_start_worker_or_load_model(self):
        with patch.object(process_module.subprocess, 'Popen') as spawn:
            status = self.engine.status()
        spawn.assert_not_called()
        self.assertFalse(status['ready'])
        self.assertTrue(status['isolated'])
        self.assertIsNone(self.engine._process)

    def test_invalid_input_does_not_start_worker(self):
        for text, direction in (('', 'en2zh'), ('  \n ', 'zh2en'), ('x' * 8001, 'en2zh'), ('Hello', 'invalid')):
            with self.subTest(direction=direction, length=len(text)):
                with patch.object(process_module.subprocess, 'Popen') as spawn:
                    with self.assertRaises(ValueError):
                        self.engine.translate(text, direction)
                spawn.assert_not_called()

    def test_success_reuses_worker_with_increasing_request_ids(self):
        worker = self.process([
            {'id': 1, 'ok': True, 'ready': True, 'text': '  你好  '},
            {'id': 2, 'ok': True, 'ready': True, 'text': '  Hello  '},
        ])
        with patch.object(process_module.subprocess, 'Popen', return_value=worker) as spawn:
            self.assertEqual(self.engine.translate('  Hello  ', 'en2zh'), '你好')
            self.assertEqual(self.engine.translate('  你好  ', 'zh2en'), 'Hello')
            status = self.engine.status()
            requests = [json.loads(line) for line in worker.stdin.getvalue().splitlines()]
        spawn.assert_called_once()
        self.assertTrue(status['ready'])
        self.assertIsNone(status['error'])
        self.assertEqual([request['id'] for request in requests], [1, 2])
        self.assertEqual([request['direction'] for request in requests], ['en2zh', 'zh2en'])
        self.assertEqual([request['text'] for request in requests], ['Hello', '你好'])
        worker.kill.assert_not_called()

    def test_large_valid_plist_is_sent_intact_to_worker(self):
        text = long_plist()
        worker = self.process([{'id': 1, 'ok': True, 'ready': True, 'text': text}])
        with patch.object(process_module.subprocess, 'Popen', return_value=worker) as spawn:
            self.assertEqual(self.engine.translate(' \n' + text + '\n ', 'en2zh'), text)
            request = json.loads(worker.stdin.getvalue())
        spawn.assert_called_once()
        self.assertEqual(request['text'], text)

    def test_invalid_or_excessive_large_document_is_rejected_before_worker_spawn(self):
        inputs = ('<root><string>' + 'a' * 8001 + '</string></root>',
                  '<plist><dict><key>short incomplete</key>',
                  '<!DOCTYPE plist [<!ENTITY local SYSTEM "file:///C:/secret.txt">]><plist><string>&local;</string></plist>',
                  '<?xml version="1.0" encoding="UTF-16"?><plist><dict/></plist>',
                  '<plist><dict><key>cache</key><data>' + 'QUJD' * 2500,
                  '<!DOCTYPE plist [<!ENTITY key "name">]><plist><string>' + 'a' * 8001 + '</string></plist>',
                  '<plist><string>' + 'a' * MAX_DOCUMENT_CHARS + '</string></plist>')
        for text in inputs:
            with self.subTest(length=len(text)):
                with patch.object(process_module.subprocess, 'Popen') as spawn:
                    with self.assertRaises(ValueError):
                        self.engine.translate(text, 'en2zh')
                spawn.assert_not_called()

    def test_validation_failure_keeps_loaded_worker_for_next_request(self):
        worker = self.process([
            {'id': 1, 'ok': False, 'ready': True, 'validation': True, 'error': '文本超出模型上下文长度'},
            {'id': 2, 'ok': True, 'ready': True, 'text': '你好'},
        ])
        with patch.object(process_module.subprocess, 'Popen', return_value=worker) as spawn:
            with self.assertRaisesRegex(ValueError, '上下文'):
                self.engine.translate('Long text', 'en2zh')
            self.assertIs(self.engine._process, worker)
            self.assertTrue(self.engine.status()['ready'])
            self.assertFalse(worker.stdin.closed)
            worker.wait.assert_not_called()
            self.assertEqual(self.engine.translate('Hello', 'en2zh'), '你好')
        spawn.assert_called_once()

    def test_native_failure_cleans_worker_and_retry_starts_new_process(self):
        failed = self.process([
            {'id': 1, 'ok': False, 'ready': False, 'validation': False, 'error': 'native failure'},
        ])
        recovered = self.process([
            {'id': 2, 'ok': True, 'ready': True, 'text': '你好'},
        ])
        with patch.object(process_module.subprocess, 'Popen', side_effect=[failed, recovered]) as spawn:
            with self.assertRaisesRegex(RuntimeError, 'native failure'):
                self.engine.translate('Hello', 'en2zh')
            self.assertIsNone(self.engine._process)
            self.assertIsNone(self.engine._stderr)
            self.assertTrue(failed.stdin.closed)
            self.assertTrue(failed.stdout.closed)
            self.assertFalse(self.engine.status()['ready'])
            self.assertIn('native failure', self.engine.status()['error'])
            self.assertEqual(self.engine.translate('Hello', 'en2zh'), '你好')
            self.assertIsNone(self.engine.status()['error'])
        self.assertEqual(spawn.call_count, 2)

    def test_rejected_startup_greeting_reports_reason_and_cleans_handles(self):
        worker = self.process([{'ok': False, 'error': '翻译引擎初始化失败'}], greeting=False)
        with patch.object(process_module.subprocess, 'Popen', return_value=worker):
            with self.assertRaisesRegex(RuntimeError, '翻译引擎初始化失败'):
                self.engine.translate('Hello', 'en2zh')
        self.assertIsNone(self.engine._process)
        self.assertIsNone(self.engine._stderr)
        self.assertTrue(worker.stdin.closed)
        self.assertTrue(worker.stdout.closed)
        self.assertFalse(self.engine.status()['ready'])

    def test_mismatched_response_id_is_not_accepted(self):
        worker = self.process([{'id': 99, 'ok': True, 'ready': True, 'text': 'wrong request'}])
        with patch.object(process_module.subprocess, 'Popen', return_value=worker):
            with self.assertRaisesRegex(RuntimeError, '请求编号'):
                self.engine.translate('Hello', 'en2zh')
        self.assertIsNone(self.engine._process)
        self.assertFalse(self.engine.status()['ready'])

    def test_empty_result_is_failure_and_stops_worker(self):
        worker = self.process([{'id': 1, 'ok': True, 'ready': True, 'text': '  '}])
        with patch.object(process_module.subprocess, 'Popen', return_value=worker):
            with self.assertRaisesRegex(RuntimeError, '未返回翻译结果'):
                self.engine.translate('Hello', 'en2zh')
        self.assertIsNone(self.engine._process)
        self.assertTrue(worker.stdin.closed)

    def test_eof_during_response_reports_worker_exit(self):
        worker = self.process([])
        with patch.object(process_module.subprocess, 'Popen', return_value=worker):
            with self.assertRaisesRegex(RuntimeError, '异常退出'):
                self.engine.translate('Hello', 'en2zh')
        self.assertIsNone(self.engine._process)
        self.assertFalse(self.engine.status()['ready'])

    def test_protocol_reader_ignores_non_protocol_output(self):
        worker = Mock()
        worker.stdout = io.StringIO('native noise\n[1,2]\n{"protocol":"OTHER"}\n' +
                                   json.dumps({'protocol': process_module.PROTOCOL, 'ok': True}) + '\n')
        responses = queue.Queue()
        process_module.IsolatedTranslateEngine._read_responses(worker, responses)
        self.assertEqual(responses.get_nowait(), {'protocol': process_module.PROTOCOL, 'ok': True})
        self.assertIsNone(responses.get_nowait())
        self.assertTrue(responses.empty())

    def test_response_timeout_is_diagnostic(self):
        self.engine._timeout = 0.001
        with self.assertRaisesRegex(RuntimeError, '响应超时'):
            self.engine._receive()

    def test_spawn_failure_closes_log_and_keeps_error(self):
        with patch.object(process_module.subprocess, 'Popen', side_effect=OSError('cannot start executable')):
            with self.assertRaisesRegex(RuntimeError, 'cannot start executable'):
                self.engine.translate('Hello', 'en2zh')
        self.assertIsNone(self.engine._process)
        self.assertIsNone(self.engine._stderr)
        self.assertIn('cannot start executable', self.engine.status()['error'])

    def test_status_detects_unexpected_worker_exit(self):
        worker = self.process([])
        worker.returncode = -1073741819
        self.engine._process = worker
        self.engine._ready = True
        status = self.engine.status()
        self.assertFalse(status['ready'])
        self.assertIn('-1073741819', status['error'])

    def test_close_releases_streams_and_is_idempotent(self):
        worker = self.process([])
        self.engine._process = worker
        self.engine._ready = True
        log = io.StringIO()
        self.engine._stderr = log
        self.engine.close()
        self.engine.close()
        self.assertTrue(worker.stdin.closed)
        self.assertTrue(worker.stdout.closed)
        self.assertTrue(log.closed)
        worker.wait.assert_called_once_with(timeout=3)
        worker.kill.assert_not_called()
        self.assertIsNone(self.engine._process)
        self.assertIsNone(self.engine._stderr)
        self.assertFalse(self.engine._ready)

    def test_close_kills_worker_that_will_not_exit(self):
        worker = self.process([])
        worker.wait.side_effect = [subprocess.TimeoutExpired('worker', 3), 0]
        self.engine._process = worker
        self.engine.close()
        worker.kill.assert_called_once()
        self.assertEqual(worker.wait.call_count, 2)
        self.assertTrue(worker.stdout.closed)

    def test_close_releases_handles_even_if_killed_worker_wait_times_out(self):
        worker = self.process([])
        worker.wait.side_effect = subprocess.TimeoutExpired('worker', 3)
        log = io.StringIO()
        self.engine._process = worker
        self.engine._stderr = log
        self.engine._ready = True
        self.engine.close()
        self.engine.close()
        worker.kill.assert_called_once()
        self.assertEqual(worker.wait.call_count, 2)
        self.assertTrue(worker.stdin.closed)
        self.assertTrue(worker.stdout.closed)
        self.assertTrue(log.closed)
        self.assertIsNone(self.engine._process)
        self.assertIsNone(self.engine._stderr)
        self.assertFalse(self.engine._ready)

    def test_source_worker_command_has_no_gui_entry_and_resets_frozen_environment(self):
        worker = self.process([{'id': 1, 'ok': True, 'ready': True, 'text': '你好'}])
        with (
            patch.object(process_module.sys, 'frozen', False, create=True),
            patch.object(process_module.subprocess, 'Popen', return_value=worker) as spawn,
        ):
            self.engine.translate('Hello', 'en2zh')
        self.assertEqual(spawn.call_args.args[0], [sys.executable, '-m', 'backend.app.translation_worker'])
        self.assertEqual(spawn.call_args.kwargs['env']['PYINSTALLER_RESET_ENVIRONMENT'], '1')
        self.assertEqual(spawn.call_args.kwargs['stdout'], subprocess.PIPE)
        self.assertEqual(spawn.call_args.kwargs['stdin'], subprocess.PIPE)

    def test_frozen_worker_command_uses_dedicated_helper_and_package_directory(self):
        worker = self.process([{'id': 1, 'ok': True, 'ready': True, 'text': '你好'}])
        executable = self.root / 'release' / 'HXY-Tool.exe'
        bundle = executable.parent / 'plugins'
        helper = bundle / 'translation-runtime' / 'HXY-Translate.exe'
        helper.parent.mkdir(parents=True)
        helper.touch()
        with (
            patch.object(process_module.sys, 'frozen', True, create=True),
            patch.object(process_module.sys, 'executable', str(executable)),
            patch.object(process_module.sys, '_MEIPASS', str(bundle), create=True),
            patch.object(process_module.subprocess, 'Popen', return_value=worker) as spawn,
        ):
            self.engine.translate('Hello', 'en2zh')
        self.assertEqual(spawn.call_args.args[0], [str(helper)])
        self.assertEqual(spawn.call_args.kwargs['cwd'], executable.parent)
        self.assertEqual(spawn.call_args.kwargs['env']['PYINSTALLER_RESET_ENVIRONMENT'], '1')


class TranslationWorkerTests(unittest.TestCase):
    def run_worker(self, inputs, engine):
        source = io.StringIO(inputs)
        destination = RetainedStream()
        with (
            patch.object(translation_worker.os, 'dup', side_effect=[10, 11]),
            patch.object(translation_worker.os, 'fdopen', side_effect=[source, destination]),
            patch('backend.app.offline_translate.TranslateEngine', return_value=engine) as factory,
            patch.object(translation_worker.sys, 'stderr', io.StringIO()),
        ):
            result = translation_worker.main()
        responses = [json.loads(line) for line in destination.contents.splitlines()]
        return result, responses, factory

    def test_worker_validation_error_does_not_end_protocol_loop(self):
        engine = Mock()
        engine.translate.return_value = '你好'
        engine.status.return_value = {'ready': True}
        requests = [
            {'action': 'translate', 'id': 1, 'text': '', 'direction': 'en2zh'},
            {'action': 'translate', 'id': 2, 'text': '  Hello  ', 'direction': 'en2zh'},
            {'action': 'close', 'id': 3},
        ]
        result, responses, factory = self.run_worker(
            ''.join(json.dumps(request) + '\n' for request in requests),
            engine,
        )
        self.assertEqual(result, 0)
        factory.assert_called_once()
        self.assertEqual(responses[0], {'protocol': process_module.PROTOCOL, 'ok': True, 'ready': False})
        self.assertFalse(responses[1]['ok'])
        self.assertTrue(responses[1]['validation'])
        self.assertEqual(responses[2]['text'], '你好')
        self.assertTrue(responses[3]['ok'])
        engine.translate.assert_called_once_with('Hello', 'en2zh')
        engine._model.close.assert_called_once()

    def test_large_valid_plist_reaches_worker_engine_with_original_data(self):
        text = long_plist()
        engine = Mock()
        engine.translate.return_value = text
        engine.status.return_value = {'ready': True}
        request = {'action': 'translate', 'id': 1, 'text': ' \n' + text + '\n ', 'direction': 'en2zh'}
        result, responses, _ = self.run_worker(json.dumps(request) + '\n', engine)
        self.assertEqual(result, 0)
        self.assertTrue(responses[1]['ok'])
        self.assertEqual(responses[1]['text'], text)
        engine.translate.assert_called_once_with(text, 'en2zh')

    def test_worker_rejects_large_invalid_inputs_then_keeps_serving(self):
        engine = Mock()
        engine.translate.return_value = '正常译文'
        engine.status.return_value = {'ready': True}
        invalid = ('a' * 8001,
                   '<plist><dict><key>short incomplete</key>',
                   '<!DOCTYPE plist [<!ENTITY local SYSTEM "file:///C:/secret.txt">]><plist><string>&local;</string></plist>',
                   '<?xml version="1.0" encoding="UTF-16"?><plist><dict/></plist>',
                   '<plist><string>' + 'a' * 8001,
                   '<!DOCTYPE plist [<!ENTITY bad "x">]><plist><string>' + 'a' * 8001 + '</string></plist>',
                   '<plist><string>' + 'a' * MAX_DOCUMENT_CHARS + '</string></plist>')
        requests = [{'action': 'translate', 'id': index + 1, 'text': text, 'direction': 'en2zh'}
                    for index, text in enumerate(invalid)]
        requests.append({'action': 'translate', 'id': len(invalid) + 1, 'text': 'Hello', 'direction': 'en2zh'})
        result, responses, _ = self.run_worker(''.join(json.dumps(req) + '\n' for req in requests),
                                               engine)
        self.assertEqual(result, 0)
        for response in responses[1:len(invalid) + 1]:
            self.assertFalse(response['ok'])
            self.assertTrue(response['validation'])
        self.assertEqual(responses[len(invalid) + 1]['text'], '正常译文')
        engine.translate.assert_called_once_with('Hello', 'en2zh')


if __name__ == '__main__':
    unittest.main()
