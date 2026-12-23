"""Keep llama.cpp outside the WinForms/CLR desktop process."""
from __future__ import annotations

import atexit
import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import Sequence

from backend.app.offline_translate import PROMPTS, TranslateEngine
from backend.app.translation_document import validate_translation_input

PROTOCOL = "HXY_TRANSLATE_V1"


class IsolatedTranslateEngine:
    def __init__(self, model_root: Path, *, worker_command: Sequence[str] | None = None, timeout: float = 300):
        self._files = TranslateEngine(model_root)
        self._command = list(worker_command) if worker_command is not None else None
        self._timeout = timeout
        self._lock = threading.RLock()
        self._process: subprocess.Popen | None = None
        self._responses: queue.Queue = queue.Queue()
        self._ready = False
        self._error: str | None = None
        self._request_id = 0
        self._stderr = None
        atexit.register(self.close)

    def status(self) -> dict:
        with self._lock:
            status = self._files.status()
            if self._process is not None and self._process.poll() is not None:
                self._ready = False
                self._error = f"翻译进程已退出（代码 {self._process.returncode}），可重新尝试"
            status["ready"] = self._ready
            status["error"] = self._error
            status["isolated"] = True
            if self._error:
                status["message"] = f"翻译引擎异常：{self._error}"
            elif self._ready:
                status["message"] = "Hy-MT2 离线翻译模型已就绪"
            return status

    @staticmethod
    def _read_responses(process: subprocess.Popen, responses: queue.Queue):
        try:
            for line in process.stdout:
                try:
                    payload = json.loads(line)
                    if isinstance(payload, dict) and payload.get("protocol") == PROTOCOL:
                        responses.put(payload)
                except (ValueError, TypeError):
                    continue
        finally:
            responses.put(None)

    def _receive(self) -> dict:
        try:
            response = self._responses.get(timeout=self._timeout)
        except queue.Empty as exc:
            raise RuntimeError("翻译进程响应超时，请缩短文本后重试") from exc
        if response is None:
            process = self._process
            code = process.poll() if process is not None else None
            raise RuntimeError(f"翻译进程异常退出（代码 {code}），可重新尝试；详细日志位于 tmp/translation-worker.log")
        return response

    def _start(self):
        if self._process is not None and self._process.poll() is None:
            return
        self.close()
        frozen = bool(getattr(sys, "frozen", False))
        project = Path(__file__).resolve().parents[2]
        base = Path(sys.executable).resolve().parent if frozen else project
        if self._command is not None:
            command = self._command
        elif frozen:
            helper = Path(sys._MEIPASS) / "translation-runtime" / "HXY-Translate.exe"
            if not helper.is_file():
                raise RuntimeError("内置翻译进程组件缺失，请安装完整修正版")
            command = [str(helper)]
        else:
            command = [sys.executable, "-m", "backend.app.translation_worker"]
        desktop_data = os.environ.get("HXY_DESKTOP_DATA")
        logs = Path(desktop_data) / "tmp" if desktop_data else base / ("tmp" if frozen else "runtime")
        logs.mkdir(parents=True, exist_ok=True)
        self._stderr = (logs / "translation-worker.log").open("a", encoding="utf-8")
        environment = os.environ.copy()
        environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        self._responses = queue.Queue()
        try:
            self._process = subprocess.Popen(
                command, cwd=project if self._command is not None else base, env=environment,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._stderr,
                text=True, encoding="utf-8", bufsize=1,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            threading.Thread(target=self._read_responses, args=(self._process, self._responses),
                             name="hxy-translation-responses", daemon=True).start()
            greeting = self._receive()
            if not greeting.get("ok"):
                raise RuntimeError(greeting.get("error") or "翻译进程启动失败")
        except Exception:
            self.close()
            raise

    def translate(self, text: str, direction: str) -> str:
        if direction not in PROMPTS:
            raise ValueError("不支持的翻译方向")
        text = validate_translation_input(text)
        with self._lock:
            try:
                self._start()
                self._request_id += 1
                self._process.stdin.write(json.dumps({"action": "translate", "id": self._request_id,
                                                      "text": text, "direction": direction}, ensure_ascii=False) + "\n")
                self._process.stdin.flush()
                response = self._receive()
                if response.get("id") != self._request_id:
                    raise RuntimeError("翻译进程返回了不匹配的请求编号")
                self._ready = bool(response.get("ready"))
                if not response.get("ok"):
                    if response.get("validation"):
                        raise ValueError(response.get("error") or "翻译输入有误")
                    raise RuntimeError(response.get("error") or "翻译失败")
                result = str(response.get("text") or "").strip()
                if not result:
                    raise RuntimeError("模型未返回翻译结果")
                self._error = None
                return result
            except ValueError:
                raise
            except Exception as exc:
                self._error = str(exc)
                self._ready = False
                self.close()
                raise RuntimeError(str(exc)) from exc

    def close(self):
        with self._lock:
            process, self._process = self._process, None
            self._ready = False
            try:
                if process is not None:
                    try:
                        if process.stdin is not None:
                            try:
                                process.stdin.close()
                            except OSError:
                                pass
                        try:
                            process.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            try:
                                process.wait(timeout=3)
                            except subprocess.TimeoutExpired:
                                pass
                    finally:
                        if process.stdout is not None:
                            process.stdout.close()
            finally:
                if self._stderr is not None:
                    self._stderr.close()
                    self._stderr = None
