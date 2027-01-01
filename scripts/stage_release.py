"""Stage the Windows runtime from explicit project and dependency inputs."""

import argparse
import importlib.metadata as metadata
from pathlib import Path
import shutil
import stat
import sys
import sysconfig

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DEPS = (
    'fastapi', 'uvicorn', 'websockets', 'pillow', 'numpy', 'matplotlib',
    'opencv-python', 'click',
    'dissect.target', 'dissect.fat', 'dissect.extfs', 'dissect.xfs', 'dissect.btrfs',
    'python-multipart', 'llama-cpp-python', 'tzdata',
)
SKIP_FILES = {'.ds_store', 'thumbs.db', '.gitignore'}
SKIP_DIRS = {'__pycache__', '.git', '.github', 'tests', 'test', 'node_modules', '.pytest_cache'}
SKIP_SUFFIXES = {'.pyc', '.pyo', '.log', '.sqlite', '.sqlite3', '.db', '.db-shm', '.db-wal', '.pem', '.pfx', '.key'}
ASSETS = (
    'hxy.ico', 'frontend/src/desktop/smoothCaret.js', 'HXY', '壁纸纪念册', 'backend', 'scripts/desktop_backend.py',
    'main.py', 'mcp_config_helper.py', 'mcp_server.py', 'LICENSE', 'THIRD_PARTY.md',
    'toolbox/everything', 'toolbox/exiftool/exiftool.exe', 'toolbox/exiftool/exiftool_files',
    'toolbox/gaps-main/gaps', 'toolbox/gaps-main/LICENSE',
    'toolbox/ocr_barcode/vendor',
    'toolbox/HXY_Chat/desktop-theme.html', 'toolbox/HXY_Chat/group-chat/client',
    'toolbox/HXY_Chat/group-chat/server/chat_server.py', 'toolbox/HXY_Chat/single-chat/client',
    'toolbox/HXY_Chat/single-chat/server/signaling_server.py',
    'toolbox/translate/models/Hy-MT2-1.8B-Q4_K_M.gguf',
)


def excluded(path):
    return path.name.lower() in SKIP_FILES | SKIP_DIRS or path.suffix.lower() in SKIP_SUFFIXES


def copy_path(source, destination):
    if source.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f'Release input must not be a link: {source}')
    if source.is_dir():
        destination.mkdir(parents=True, exist_ok=True)
        for item in source.iterdir():
            if not excluded(item):
                copy_path(item, destination / item.name)
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def wheel_files(site):
    pending = list(RUNTIME_DEPS)
    versions = {}
    while pending:
        distribution = metadata.distribution(pending.pop())
        name = canonicalize_name(distribution.metadata['Name'])
        if name in versions:
            continue
        versions[name] = distribution.version
        for entry in distribution.files or []:
            relative = Path(entry)
            if relative.is_absolute() or '..' in relative.parts or any(excluded(Path(part)) for part in relative.parts):
                continue
            source = Path(distribution.locate_file(entry))
            if source.is_file():
                destination = site / relative
                if name == 'llama-cpp-python' and source.suffix == '.dll' and 'lib' not in relative.parts:
                    continue
                copy_path(source, destination)
        for value in distribution.requires or []:
            requirement = Requirement(value)
            if requirement.marker is None or requirement.marker.evaluate({'extra': ''}):
                pending.append(requirement.name)
    return versions


def stage(engine):
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 11) or sys.maxsize <= 2**32:
        raise SystemExit('The staging environment requires 64-bit Windows Python 3.11.')
    engine.mkdir(parents=True, exist_ok=False)
    python = engine / 'python'
    base = Path(sys.base_prefix)
    for name in ('python.exe', 'python311.dll', 'python3.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt', 'DLLs'):
        copy_path(base / name, python / name)
    lib = Path(sysconfig.get_path('stdlib'))
    for item in lib.iterdir():
        if item.name not in {'site-packages', 'ensurepip', 'idlelib'} and not excluded(item):
            copy_path(item, python / 'Lib' / item.name)
    versions = wheel_files(python / 'Lib' / 'site-packages')
    for name in ASSETS:
        copy_path(ROOT / name, engine / name)
    notices = engine / 'THIRD_PARTY_NOTICES'
    copy_path(ROOT / 'docs' / 'third_party' / 'Hy-MT2', notices / 'Hy-MT2')
    copy_path(ROOT / 'docs' / 'third_party' / 'frontend.txt', notices / 'frontend.txt')
    (notices / 'Python-packages.txt').write_text('\n'.join(f'{name}=={version}' for name, version in sorted(versions.items())) + '\n', encoding='utf-8')
    print(f'Staged {len(versions)} Python distributions and the tool resources.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('engine', type=Path)
    stage(parser.parse_args().engine.resolve())
