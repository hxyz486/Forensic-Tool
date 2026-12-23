"""Native translation worker. This entry point never initializes the desktop GUI."""
from __future__ import annotations

import json
import os
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

from backend.app.translation_document import validate_translation_input

PROTOCOL = "HXY_TRANSLATE_V1"


def main() -> int:
    # Windowed PyInstaller sets sys.stdout to None even with inherited pipes.
    # Own duplicate descriptors so llama.cpp's temporary redirection is restored
    # before we write each protocol response.
    if sys.stderr is None:
        sys.stderr = os.fdopen(os.dup(2), "w", encoding="utf-8", errors="replace", buffering=1)
    with os.fdopen(os.dup(0), "r", encoding="utf-8") as source, os.fdopen(
        os.dup(1), "w", encoding="utf-8", newline="\n"
    ) as destination:
        def reply(**payload):
            destination.write(json.dumps({"protocol": PROTOCOL, **payload}, ensure_ascii=False) + "\n")
            destination.flush()

        from backend.app.offline_translate import TranslateEngine

        if getattr(sys, "frozen", False):
            executable = Path(sys.executable).resolve()
            resources = executable.parents[1] if executable.name.lower() == "hxy-translate.exe" else Path(sys._MEIPASS)
        else:
            resources = Path(__file__).resolve().parents[2]
        engine = TranslateEngine(resources / "toolbox" / "translate" / "models")
        if sys.stderr is not None:
            print(f"[{datetime.now(timezone.utc).isoformat()}] translation worker started; "
                  f"executable={sys.executable}; resources={resources}; model={engine.model_path}",
                  file=sys.stderr, flush=True)
        reply(ok=True, ready=False)
        try:
            for line in source:
                request_id = None
                try:
                    request = json.loads(line)
                    request_id = request.get("id")
                    if request.get("action") == "close":
                        reply(id=request_id, ok=True)
                        return 0
                    if request.get("action") != "translate":
                        raise ValueError("不支持的翻译进程请求")
                    text = validate_translation_input(request.get("text") or "")
                    output = engine.translate(text, str(request.get("direction") or ""))
                    reply(id=request_id, ok=True, text=output, ready=engine.status()["ready"])
                except Exception as exc:
                    if sys.stderr is not None:
                        traceback.print_exc(file=sys.stderr)
                    reply(id=request_id, ok=False, error=str(exc), validation=isinstance(exc, ValueError),
                          ready=engine.status()["ready"])
        finally:
            if engine._model is not None:
                engine._model.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
