"""One process per image. EOF on the private input pipe releases the drive."""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def emit(**response):
    print(json.dumps(response, ensure_ascii=True), flush=True)


def main():
    drive = reader = analysis = None
    try:
        from backend.app.image_reader import ImageReader
        from backend.app.image_analysis import Analysis
        reader = ImageReader(Path(sys.argv[1]))
        analysis = Analysis(reader)
        letter = sys.argv[2] if len(sys.argv) > 2 else ""
        if letter:
            from backend.app.dokan_drive import Drive
            drive = Drive(reader, letter)
        emit(volumes=reader.volumes, size=reader.size, format=reader.disk.__type__)
        for raw in sys.stdin.buffer:
            try:
                command = json.loads(raw)
                if command["op"] == "status":
                    emit(active=drive is None or drive.active())
                elif command["op"] == "list":
                    emit(**reader.listing(command["path"], command["offset"]))
                elif command["op"] == "analysis":
                    emit(**analysis.handle(**command["params"]))
                elif command["op"] == "export":
                    emit(**reader.export(command["path"], command["output"]))
                else:
                    emit(error="未知的镜像操作")
            except Exception as exc:
                emit(error=str(exc) or type(exc).__name__)
    except Exception as exc:
        emit(error=str(exc) or type(exc).__name__)
    finally:
        if analysis and analysis.worker:
            analysis.cancel.set()
            analysis.worker.join(timeout=1)
        if drive is not None:
            drive.close()
        if reader and not (analysis and analysis.worker and analysis.worker.is_alive()):
            reader.close()


if __name__ == "__main__":
    main()
