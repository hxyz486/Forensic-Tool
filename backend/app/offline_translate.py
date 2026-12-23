from __future__ import annotations

import os
import importlib.util
import re
import sys
import threading
from pathlib import Path
from typing import Optional

from backend.app.translation_document import annotate_plist, is_plist_document, validate_translation_input


MODEL_FILE = "Hy-MT2-1.8B-Q4_K_M.gguf"
MODEL_NAME = "Hy-MT2-1.8B Q4_K_M"
CONTEXT_SIZE = 8192
MODEL_SHA256 = "dc5f44fcf1fa496ee7ad725982c0c8c553a4de00259b53af84c4b89fb0c06699"
WINDOWS_RUNTIME_FILES = ("llama.dll", "ggml.dll", "ggml-base.dll", "ggml-cpu.dll")


def _runtime_library_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "llama_cpp" / "lib"
    spec = importlib.util.find_spec("llama_cpp")
    if spec is None or not spec.origin:
        raise RuntimeError("llama.cpp 运行组件缺失")
    return Path(spec.origin).resolve().parent / "lib"

PROMPTS = {
    "en2zh": "Translate into Chinese. Keep software, product names and abbreviations unchanged (for example Volatility, SQLite, FB, IG, QPL). Only output the translation.\n\nTranslate the following text into Chinese. Note that you should only output the translated result without any additional explanation:\n\n{text}",
    "zh2en": "将以下文本翻译为英语，注意只需要输出翻译后的结果，不要额外解释：\n\n{text}",
}

_FIELD_RULES = (
    "以下文本是软件配置字段标签，不是句子。保留软件/产品名称和缩写（如 Volatility、SQLite、FB、IG、QPL）。"
    "只翻译能明确确认含义的普通词。含义不确定、存在多个可能解释的缩略词（包括小写缩写）保持原样，"
    "不能猜测其完整含义，也不要因此整体照抄标签。"
)
_CRYPTO_WORDS = re.compile(
    r"\b(?:encrypt\w*|decrypt\w*|public|private|secret|password|crypto\w*|rsa|aes|ssh|signing|api|access)\b", re.I
)


def _field_prompt(label: str) -> str:
    references = "background 翻译成 后台"
    if not _CRYPTO_WORDS.search(label):
        references += "\nKey 翻译成 配置字段键"
    # These short forms have several unrelated technical meanings.  Preserve
    # them rather than choosing an expansion without the application's schema.
    for term in ("comp", "mc"):
        if re.search(rf"\b{term}\b", label, re.I):
            references += f"\n{term} 翻译成 {term}"
    return (
        f"{_FIELD_RULES}\n\n参考下面的翻译：\n{references}\n\n"
        f"将以下文本翻译为中文，注意只需要输出翻译后的结果，不要额外解释：\n\n{label}"
    )

_PROTECTED_WORDS = re.compile(
    r"(IPv[46]|iOS|macOS|iPhone|iPad|iCloud|iTunes|iMessage|SQLite|I18N|kHz|kWh|kPa|kB|kW)(?=$|[A-Z0-9_.:-])"
)


def _identifier_parts(value: str) -> list[str]:
    words = []
    for segment in re.split(r"[_.:-]+", value):
        for part in _PROTECTED_WORDS.split(segment):
            if not part:
                continue
            if _PROTECTED_WORDS.fullmatch(part):
                words.append(part)
            else:
                part = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", part)
                part = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", part)
                words.extend(part.split())
    return words


def identifier_words(text: str) -> str | None:
    """Expand a standalone field name, without rewriting prose or opaque values."""
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_:.\-]*", text):
        return None
    if re.match(r"^[A-Za-z]:", text):
        return None
    if re.search(r"\.(?:plist|json|xml|sql|txt|log|csv|pdf|png|jpg|exe|dll)$", text, re.I):
        return None
    segments = re.split(r"([_.:-]+)", text)
    for index in range(0, len(segments), 2):
        value = segments[index]
        if (re.match(r"k[A-Z]", value)
                and not re.match(r"k(?:Hz|Wh|Pa|B|W)(?:[A-Z0-9]|$)", value)
                and len(_identifier_parts(value[1:])) >= 2):
            segments[index] = value[1:]
    words = _identifier_parts(''.join(segments))
    if len(words) < 2 or not any(char.isalpha() for char in ''.join(words)):
        return None
    # A bare domain/package name is not a request to translate a field label.
    if '.' in text and not re.search(r"[_:\-]|[a-z0-9][A-Z]|[A-Z][a-z]+[A-Z]", text):
        return None
    return ' '.join(words)


class TranslateEngine:
    """Lazy, local Hy-MT2 inference through llama.cpp."""

    def __init__(self, model_root: Path):
        self.model_root = Path(model_root)
        self.model_path = self.model_root / MODEL_FILE
        self._lock = threading.RLock()
        self._model: object | None = None
        self._ready = False
        self._error: Optional[str] = None
        self._dll_directory_handles: list[object] = []

    def status(self) -> dict:
        bundled = self.model_path.is_file()
        try:
            library_root = _runtime_library_root()
            runtime_available = library_root.is_dir() and (
                sys.platform != "win32" or all((library_root / name).is_file() for name in WINDOWS_RUNTIME_FILES)
            )
        except Exception:
            runtime_available = False
        with self._lock:
            ready = self._ready
            error = self._error
        if error:
            message = f"翻译引擎异常：{error}"
        elif ready:
            message = "Hy-MT2 离线翻译模型已就绪"
        elif bundled and runtime_available:
            message = "Hy-MT2 已内置，首次翻译会自动加载"
        elif not bundled:
            message = "未找到 Hy-MT2 离线模型"
        else:
            message = "llama.cpp 运行组件缺失"
        return {
            "available": runtime_available,
            "bundled": bundled,
            "ready": ready,
            "model": {
                "name": MODEL_NAME,
                "file": self.model_path.name if bundled else "",
                "size": self.model_path.stat().st_size if bundled else 0,
                "path": str(self.model_path.resolve()) if bundled else "",
            },
            "engine": "llama.cpp",
            "message": message,
            "error": error,
        }

    def _ensure_ready(self) -> None:
        with self._lock:
            if self._ready:
                return
            self._error = None
            try:
                if not self.model_path.is_file():
                    raise RuntimeError(f"未找到模型文件 {MODEL_FILE}")
                with self.model_path.open("rb") as model_file:
                    if model_file.read(4) != b"GGUF":
                        raise RuntimeError("内置模型不是有效的 GGUF 文件，请重新安装完整发布包")
                library_root = _runtime_library_root()
                if sys.platform == "win32":
                    missing = [name for name in WINDOWS_RUNTIME_FILES if not (library_root / name).is_file()]
                    if missing:
                        raise RuntimeError("内置翻译运行组件缺失：" + "、".join(missing))
                    # Keep directory handles alive; closing them removes the DLL search path.
                    if not self._dll_directory_handles:
                        self._dll_directory_handles.append(os.add_dll_directory(str(library_root)))
                    os.environ["LLAMA_CPP_LIB_PATH"] = str(library_root)
                from llama_cpp import Llama

                cpu_count = os.cpu_count() or 2
                threads = max(1, min(8, cpu_count - 1))
                self._model = Llama(
                    model_path=str(self.model_path.resolve()),
                    n_ctx=CONTEXT_SIZE,
                    n_batch=256,
                    n_threads=threads,
                    n_threads_batch=threads,
                    n_gpu_layers=0,
                    # Load weights into owned memory instead of a Windows file mapping.
                    use_mmap=sys.platform != "win32",
                    verbose=False,
                )
                self._ready = True
            except Exception as exc:
                self._model = None
                self._error = str(exc)
                raise RuntimeError(f"加载 Hy-MT2 离线翻译模型失败：{exc}") from exc

    def translate(self, text: str, direction: str) -> str:
        if direction not in PROMPTS:
            raise ValueError("不支持的翻译方向")
        text = validate_translation_input(text)
        if is_plist_document(text):
            if direction != "en2zh":
                raise ValueError("plist 中文字段译注请选择英文→中文")
            return annotate_plist(text, self._translate_label)
        if direction == "en2zh":
            text = identifier_words(text) or text
        return self._translate_text(text, direction)

    def _translate_label(self, key: str) -> str:
        # Only labels are submitted to the model, never their evidence values.
        label = identifier_words(key) or key
        # A known plist key can be a dotted namespace even when the same text
        # would be treated as a domain in the ordinary text input.
        if label == key and re.fullmatch(r"[A-Za-z][A-Za-z0-9_:.\-]*", key):
            label = ' '.join(_identifier_parts(key))
        return self._translate_text(label, "en2zh", prompt=_field_prompt(label))

    def _translate_text(self, text: str, direction: str, *, prompt: str | None = None) -> str:
        self._ensure_ready()
        prompt = prompt or PROMPTS[direction].format(text=text)
        with self._lock:
            model = self._model
            if model is None:
                raise RuntimeError("翻译模型尚未加载")
            token_count = len(model.tokenize(prompt.encode("utf-8"), add_bos=True))
            # Reserve room for the model's chat-role markers and final token.
            available_tokens = CONTEXT_SIZE - token_count - 64
            if available_tokens < 32:
                raise ValueError("文本超出模型上下文长度，请缩短后重试")
            response = model.create_chat_completion(
                messages=[{"role": "user", "content": prompt}],
                max_tokens=min(4096, available_tokens),
                temperature=0.7,
                top_p=0.6,
                top_k=20,
                repeat_penalty=1.05,
            )
        choice = response["choices"][0]
        if choice.get("finish_reason") == "length":
            raise RuntimeError("翻译结果超出模型输出长度，请缩短文本后重试")
        result = str(choice["message"]["content"] or "").strip()
        if not result:
            raise RuntimeError("模型未返回翻译结果")
        return result
