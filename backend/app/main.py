import io
import json
import atexit
import hashlib
import ipaddress
import locale
import mimetypes
import os
import random
import re
import shutil
import socket
import stat as file_stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone, tzinfo
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel
from PIL import Image, ImageChops, ImageOps, ImageSequence
import numpy as np

from backend.app.lsb import extract_bytes as _extract_lsb_bytes, normalize_channels, plane_png
from backend.app.offline_translate_process import IsolatedTranslateEngine
from backend.app.smart_jigsaw import restore_tiles
from backend.app.translation_document import MAX_DOCUMENT_CHARS, is_plist_document, validate_translation_input
from backend.app.timestamp_converter import convert_timestamp, parse_timestamp

def _app_base_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent.parent


def _resource_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", _app_base_root())).resolve()
    return _app_base_root()


APP_BASE_ROOT = _app_base_root()
PROJECT_ROOT = _resource_root()
DESKTOP_DATA_ROOT = Path(value) if (value := os.environ.get("HXY_DESKTOP_DATA")) else None
USER_OUTPUT_ROOT = (DESKTOP_DATA_ROOT or APP_BASE_ROOT) / "output" if DESKTOP_DATA_ROOT or getattr(sys, "frozen", False) else PROJECT_ROOT / "outputs"
USER_TMP_ROOT = (DESKTOP_DATA_ROOT or APP_BASE_ROOT) / "tmp" if DESKTOP_DATA_ROOT or getattr(sys, "frozen", False) else PROJECT_ROOT / "runtime"
CONFIG_FILE = DESKTOP_DATA_ROOT / "config.json" if DESKTOP_DATA_ROOT else PROJECT_ROOT / "config.json"
IMAGE_THUMBNAIL_ROOT = USER_TMP_ROOT / "image_thumbnails"
GAPS_ROOT = PROJECT_ROOT / "toolbox" / "gaps-main"
AIM_ROOT = PROJECT_ROOT / "toolbox" / "ArsenalImageMounter"
NOTEBOOK_ROOT = (DESKTOP_DATA_ROOT or PROJECT_ROOT) / "notebook"
NOTEBOOK_DEFAULT_ROOT = NOTEBOOK_ROOT / "your_notebook"
HXY_CHAT_ROOT = PROJECT_ROOT / "toolbox" / "HXY_Chat"
HXY_GROUP_CHAT_ROOT = HXY_CHAT_ROOT / "group-chat"
HXY_SINGLE_CHAT_ROOT = HXY_CHAT_ROOT / "single-chat"
TRANSLATE_MODELS_ROOT = PROJECT_ROOT / "toolbox" / "translate" / "models"
TRANSLATE_ENGINE = IsolatedTranslateEngine(TRANSLATE_MODELS_ROOT)
OCR_BARCODE_ROOT = PROJECT_ROOT / "toolbox" / "ocr_barcode"
OCR_BARCODE_VENDOR = OCR_BARCODE_ROOT / "vendor"
EXIFTOOL_ROOT = PROJECT_ROOT / "toolbox" / "exiftool"
EVERYTHING_ROOT = PROJECT_ROOT / "toolbox" / "everything"
EVERYTHING_INSTANCE = "HXYTool"
EVERYTHING_DATA_ROOT = USER_OUTPUT_ROOT / "everything"
JIGSAW_OUTPUT = USER_OUTPUT_ROOT / "jigsaw"
TOOLBOX_OUTPUT = USER_OUTPUT_ROOT / "toolbox"
GAPS_RUNTIME = USER_TMP_ROOT / "gaps"
AIM_STAGING_ROOT = USER_TMP_ROOT / "aim_staging"
WALLPAPER_ALBUM_ROOT = PROJECT_ROOT / "壁纸纪念册"
ABOUT_IMAGE_ROOT = PROJECT_ROOT / "HXY"
IMG_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tiff", ".webp", ".ico", ".tif")
WEB_IMAGE_EXTS = IMG_EXTS + (".avif", ".heic", ".heif")
WALLPAPER_EXTS = WEB_IMAGE_EXTS
CREATE_NO_WINDOW = 0x08000000
PYTHON_EXE = sys.executable
if getattr(sys, "frozen", False) or hasattr(sys, "_MEIPASS"):
    PYTHON_EXE = shutil.which("python") or shutil.which("python3") or PYTHON_EXE

DEFAULT_PIECE_SIZE = 64
DEFAULT_GENERATIONS = 20
DEFAULT_POPULATION = 200
DEFAULT_CONFIG = {
    "font_size": 14,
    "theme": "dark",
    "language": "zh-CN",
    "home_background_image": "",
    "home_background_opacity": 50,
}
SUPPORTED_CODE_FORMATS = [
    "Aztec",
    "Codabar",
    "Code128",
    "Code39",
    "Code93",
    "DataBar",
    "DataBarExpanded",
    "DataMatrix",
    "EAN13",
    "EAN8",
    "ITF",
    "LinearCodes",
    "MatrixCodes",
    "MaxiCode",
    "MicroQRCode",
    "PDF417",
    "QRCode",
    "UPCA",
    "UPCE",
]
OCR_IMAGE_EXTS = {".jpg", ".jpe", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff"}
EXIF_LABELS = {
    "SourceFile": "源文件",
    "System:FileName": "文件名",
    "System:Directory": "目录",
    "System:FileSize": "文件大小",
    "System:FileModifyDate": "文件修改时间",
    "System:FileAccessDate": "文件访问时间",
    "System:FileCreateDate": "文件创建时间",
    "File:FileName": "文件名",
    "File:Directory": "目录",
    "File:FileSize": "文件大小",
    "File:FileType": "文件类型",
    "File:FileTypeExtension": "文件扩展类型",
    "File:MIMEType": "MIME 类型",
    "File:ImageWidth": "图像宽度",
    "File:ImageHeight": "图像高度",
    "File:Megapixels": "像素总量",
    "File:BitsPerSample": "每通道位深",
    "File:ColorComponents": "颜色通道数",
    "File:EncodingProcess": "编码方式",
    "File:YCbCrSubSampling": "色度采样",
    "JFIF:JFIFVersion": "JFIF 版本",
    "JFIF:ResolutionUnit": "分辨率单位",
    "JFIF:XResolution": "水平分辨率",
    "JFIF:YResolution": "垂直分辨率",
    "EXIF:Make": "相机厂商",
    "IFD0:Make": "设备厂商",
    "EXIF:Model": "设备名称/型号",
    "IFD0:Model": "设备名称/型号",
    "EXIF:LensMake": "镜头厂商",
    "ExifIFD:LensMake": "镜头厂商",
    "EXIF:LensModel": "镜头名称/型号",
    "ExifIFD:LensModel": "镜头名称/型号",
    "EXIF:LensInfo": "镜头信息",
    "ExifIFD:LensInfo": "镜头信息",
    "EXIF:LensID": "镜头识别",
    "Composite:LensID": "镜头识别",
    "EXIF:DateTimeOriginal": "原始拍摄时间",
    "ExifIFD:DateTimeOriginal": "原始拍摄时间",
    "EXIF:CreateDate": "创建时间",
    "ExifIFD:CreateDate": "创建时间",
    "EXIF:ModifyDate": "修改时间",
    "IFD0:ModifyDate": "修改时间",
    "EXIF:ExposureTime": "曝光时间",
    "ExifIFD:ExposureTime": "曝光时间",
    "EXIF:FNumber": "光圈值",
    "ExifIFD:FNumber": "光圈值",
    "EXIF:ISO": "ISO 感光度",
    "ExifIFD:ISO": "ISO 感光度",
    "EXIF:FocalLength": "焦距",
    "ExifIFD:FocalLength": "焦距",
    "EXIF:FocalLengthIn35mmFormat": "35mm 等效焦距",
    "ExifIFD:FocalLengthIn35mmFormat": "35mm 等效焦距",
    "EXIF:ExposureProgram": "曝光程序",
    "ExifIFD:ExposureProgram": "曝光程序",
    "EXIF:MeteringMode": "测光模式",
    "ExifIFD:MeteringMode": "测光模式",
    "EXIF:Flash": "闪光灯",
    "ExifIFD:Flash": "闪光灯",
    "EXIF:WhiteBalance": "白平衡",
    "ExifIFD:WhiteBalance": "白平衡",
    "EXIF:ExposureCompensation": "曝光补偿",
    "ExifIFD:ExposureCompensation": "曝光补偿",
    "EXIF:Orientation": "图像方向",
    "IFD0:Orientation": "图像方向",
    "EXIF:Software": "处理软件",
    "IFD0:Software": "处理软件",
    "EXIF:Artist": "作者",
    "IFD0:Artist": "作者",
    "Composite:ImageSize": "图像尺寸",
    "Composite:Megapixels": "像素总量",
    "Composite:ShutterSpeed": "快门速度",
    "Composite:Aperture": "光圈",
    "Composite:FocalLength35efl": "等效焦距",
    "Composite:LightValue": "曝光亮度值",
    "Composite:GPSLatitude": "GPS 纬度",
    "Composite:GPSLongitude": "GPS 经度",
    "Composite:GPSPosition": "GPS 坐标",
    "Composite:GPSAltitude": "GPS 海拔",
    "GPS:GPSLatitudeRef": "GPS 纬度方向",
    "GPS:GPSLongitudeRef": "GPS 经度方向",
    "GPS:GPSAltitude": "GPS 海拔",
    "GPS:GPSDateStamp": "GPS 日期",
    "GPS:GPSTimeStamp": "GPS 时间",
}
app = FastAPI(
    title="HXY 工具箱",
    version="1.1.0",
    description="源码 https://github.com/hxyz486/Forensic-Tool/tree/v1.1.0",
    license_info={"name": "AGPL-3.0-only", "identifier": "AGPL-3.0-only"},
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

_task_lock = threading.Lock()
_tasks: Dict[str, Dict[str, Any]] = {}
_latest_task_by_kind: Dict[str, str] = {}
_disk_mounts: List[Dict[str, Any]] = []
_chat_processes: Dict[str, subprocess.Popen] = {}
_everything_process: Optional[subprocess.Popen] = None
_legacy_cancel = False
_rapidocr_engine: Any = None
_rapidocr_lock = threading.Lock()
ANSI_ESCAPE_RE = re.compile(r"(?:\x1b|\ufffd)\[[0-?]*[ -/]*[@-~]")
ANSI_OSC_RE = re.compile(r"(?:\x1b|\ufffd)\][^\a]*(?:\a|\x1b\\)")


def load_config() -> dict:
    config = DEFAULT_CONFIG.copy()
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            config.update(json.load(f))
    return config


def save_config(config: dict):
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


def _active_notebook_root() -> Path:
    configured = str(load_config().get("notebook_root", "")).strip()
    if configured:
        candidate = Path(configured).expanduser()
        if candidate.exists() and candidate.is_dir():
            return candidate.resolve()
    return NOTEBOOK_DEFAULT_ROOT.resolve()


def _ensure_notebook_ready() -> Path:
    NOTEBOOK_DEFAULT_ROOT.mkdir(parents=True, exist_ok=True)
    return _active_notebook_root()


NOTEBOOK_TEXT_SUFFIXES = {".md", ".markdown", ".txt"}


def _notebook_path(relative_path: str = "") -> Path:
    root = _ensure_notebook_ready()
    candidate = (root / relative_path).resolve()
    if candidate != root and root not in candidate.parents:
        raise HTTPException(400, "笔记路径超出当前笔记文件夹")
    return candidate


def _notebook_rel(path: Path) -> str:
    return path.resolve().relative_to(_ensure_notebook_ready()).as_posix()


def _notebook_tree(path: Path, root: Optional[Path] = None) -> Dict[str, Any]:
    root = root or _ensure_notebook_ready()

    def visit(folder: Path, relative: str, modified: int) -> Dict[str, Any]:
        children = []
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                        if not is_dir and os.path.splitext(entry.name)[1].lower() not in NOTEBOOK_TEXT_SUFFIXES:
                            continue
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    # Do not descend through symlinks or Windows junctions.
                    if file_stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == getattr(file_stat, "IO_REPARSE_TAG_MOUNT_POINT", -1):
                        continue
                    child = f"{relative}/{entry.name}" if relative else entry.name
                    if is_dir:
                        children.append(visit(Path(entry.path), child, info.st_mtime_ns))
                    elif file_stat.S_ISREG(info.st_mode):
                        children.append({"name": entry.name, "path": child, "type": "file", "children": [],
                                         "modified_ns": info.st_mtime_ns, "size": info.st_size})
        except OSError:
            pass
        children.sort(key=lambda item: (item["type"] != "folder", item["name"].casefold()))
        return {"name": folder.name, "path": relative, "type": "folder", "children": children,
                "modified_ns": modified, "size": 0}

    return visit(path, "" if path == root else path.relative_to(root).as_posix(), path.stat().st_mtime_ns)


def _read_notebook_text(path: Path) -> tuple[str, str]:
    try:
        payload = path.read_bytes()
    except OSError as exc:
        raise HTTPException(400, f"读取笔记失败：{exc}") from exc
    for encoding in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            return payload.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return payload.decode("utf-8", errors="replace"), "utf-8-replace"


def _note_files(root: Path):
    pending = [_notebook_tree(root, root)]
    while pending:
        node = pending.pop()
        if node["type"] == "folder":
            pending.extend(reversed(node["children"]))
        else:
            yield node


def _note_metadata(text: str):
    links, tags = {}, {}
    fence = ""
    for line in text.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence):
                fence = ""
            continue
        if fence:
            continue
        line = re.sub(r"`[^`]*`", " ", line)
        for match in re.finditer(r"(?<!\\)\[\[([^\[\]|#\n]+)(?:[|#][^\]\n]*)?\]\]", line):
            target = match[1].strip()
            if target and not target.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
                links[target] = None
        for match in re.finditer(r"(?<![\w/])#([\w/-]+)", line):
            if not match[1].isdigit():
                tags[match[1]] = None
    return {"links": list(links), "tags": list(tags)}


@lru_cache(maxsize=8192)
def _indexed_note(path: Path, modified_ns: int, size: int):
    return _note_metadata(_read_notebook_text(path)[0])


_NOTE_SAVE_LOCK = threading.Lock()


def _notebook_clean_name(name: str, default_suffix: str = "") -> str:
    cleaned = name.strip().strip(".")
    if not cleaned:
        raise HTTPException(400, "名称不能为空")
    if any(char in cleaned for char in '<>:"/\\|?*') or any(ord(char) < 32 for char in cleaned):
        raise HTTPException(400, "名称包含 Windows 不允许的字符")
    if cleaned.upper().split(".", 1)[0] in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        raise HTTPException(400, "该名称是 Windows 保留名称")
    if default_suffix and Path(cleaned).suffix.lower() not in NOTEBOOK_TEXT_SUFFIXES:
        cleaned += default_suffix
    return cleaned


def _ensure_gaps_available():
    if not (GAPS_ROOT / "gaps" / "cli.py").is_file():
        raise HTTPException(500, f"拼图引擎不存在：{GAPS_ROOT}")


def _find_aim_cli() -> Optional[Path]:
    configured = load_config().get("aim_cli_path")
    if isinstance(configured, str) and configured:
        candidate = Path(configured)
        if candidate.name.lower() == "aim_cli.exe" and candidate.is_absolute() and candidate.is_file():
            return candidate
    located = shutil.which("aim_cli.exe")
    candidates = [
        AIM_ROOT / "aim_cli.exe",
        PROJECT_ROOT / "toolbox" / "AIM" / "aim_cli.exe",
        PROJECT_ROOT / "toolbox" / "aim_cli.exe",
    ]
    if located:
        candidates.append(Path(located))
    found = next((path for path in candidates if path.is_file()), None)
    if found:
        return found
    toolbox_root = PROJECT_ROOT / "toolbox"
    if toolbox_root.is_dir():
        for path in toolbox_root.rglob("aim_cli.exe"):
            return path
    return None


def _ensure_aim_available() -> Path:
    exe = _find_aim_cli()
    if not exe:
        raise HTTPException(500, "请先安装 Arsenal Image Mounter，并在挂载页面选择 aim_cli.exe。")
    return exe


def _find_exiftool_exe() -> Optional[Path]:
    candidates = [
        EXIFTOOL_ROOT / "exiftool.exe",
        EXIFTOOL_ROOT / "exiftool(-k).exe",
        PROJECT_ROOT / "toolbox" / "exiftool.exe",
    ]
    found = next((path for path in candidates if path.is_file()), None)
    if found:
        return found
    if EXIFTOOL_ROOT.is_dir():
        matches = sorted(
            (path for path in EXIFTOOL_ROOT.rglob("exiftool*.exe") if path.is_file()),
            key=lambda item: (len(item.parts), str(item).lower()),
        )
        if matches:
            return matches[0]
    return None


def _ensure_exiftool_available() -> Path:
    exe = _find_exiftool_exe()
    if not exe:
        raise HTTPException(500, f"ExifTool 不存在：请把 exiftool.exe 和 exiftool_files 放到 {EXIFTOOL_ROOT}")
    return exe


def _add_ocr_vendor_path() -> None:
    if OCR_BARCODE_VENDOR.is_dir():
        vendor = str(OCR_BARCODE_VENDOR)
        if vendor not in sys.path:
            sys.path.insert(0, vendor)


def _check_python_package(import_name: str) -> tuple[bool, str]:
    _add_ocr_vendor_path()
    try:
        module = __import__(import_name)
        return True, getattr(module, "__version__", "")
    except Exception as exc:
        return False, str(exc)


def _ensure_supported_ocr_image(image_path: str) -> str:
    file_path = _resolve_project_path(image_path)
    if not os.path.isfile(file_path):
        raise HTTPException(400, "图片不存在")
    suffix = Path(file_path).suffix.lower()
    if suffix not in OCR_IMAGE_EXTS:
        supported = ", ".join(sorted(ext.lstrip(".") for ext in OCR_IMAGE_EXTS))
        raise HTTPException(400, f"OCR/二维码识别支持格式：{supported}")
    return file_path


def _dedupe_code_results(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    output: List[Dict[str, Any]] = []
    for item in items:
        text = str(item.get("text") or "").strip()
        fmt = str(item.get("format") or "未知格式").strip()
        if not text:
            continue
        key = (fmt.lower(), text)
        if key in seen:
            continue
        seen.add(key)
        output.append({**item, "format": fmt, "text": text})
    return output


def _decode_codes_with_zxing(image_path: str) -> tuple[List[Dict[str, Any]], str]:
    _add_ocr_vendor_path()
    try:
        import zxingcpp  # type: ignore
    except Exception as exc:
        return [], f"ZXing-C++ 不可用：{exc}"
    try:
        with Image.open(image_path) as img:
            image = img.convert("RGB")
            barcodes = zxingcpp.read_barcodes(image)
    except Exception as exc:
        return [], f"ZXing-C++ 识别失败：{exc}"
    results: List[Dict[str, Any]] = []
    for item in barcodes or []:
        fmt = str(getattr(item, "format", "") or "未知格式").split(".")[-1]
        text = str(getattr(item, "text", "") or "")
        content_type = str(getattr(item, "content_type", "") or "")
        position = getattr(item, "position", None)
        results.append(
            {
                "engine": "ZXing-C++",
                "format": fmt,
                "text": text,
                "content_type": content_type,
                "position": repr(position) if position is not None else "",
            }
        )
    return _dedupe_code_results(results), "ZXing-C++"


def _decode_codes_with_opencv(image_path: str) -> tuple[List[Dict[str, Any]], str]:
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception as exc:
        return [], f"OpenCV 不可用：{exc}"
    try:
        raw = np.fromfile(image_path, dtype=np.uint8)
        img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
        if img is None:
            return [], "OpenCV 无法读取图片"
    except Exception as exc:
        return [], f"OpenCV 读取失败：{exc}"
    results: List[Dict[str, Any]] = []
    try:
        detector = cv2.QRCodeDetector()
        ok, decoded, points, _ = detector.detectAndDecodeMulti(img)
        if ok:
            for text in decoded:
                if text:
                    results.append({"engine": "OpenCV", "format": "QRCode", "text": text, "position": ""})
        else:
            text, points, _ = detector.detectAndDecode(img)
            if text:
                results.append({"engine": "OpenCV", "format": "QRCode", "text": text, "position": ""})
    except Exception:
        pass
    if hasattr(cv2, "barcode_BarcodeDetector"):
        try:
            detector = cv2.barcode_BarcodeDetector()
            ok, decoded_info, decoded_type, _ = detector.detectAndDecode(img)
            if ok:
                for text, fmt in zip(decoded_info or [], decoded_type or []):
                    if text:
                        results.append({"engine": "OpenCV", "format": str(fmt or "Barcode"), "text": text, "position": ""})
        except Exception:
            pass
    return _dedupe_code_results(results), "OpenCV"


def _run_rapidocr(image_path: str) -> Dict[str, Any]:
    global _rapidocr_engine
    _add_ocr_vendor_path()
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore
    except Exception as exc:
        return {"available": False, "engine": "RapidOCR ONNXRuntime", "text": "", "lines": [], "error": str(exc)}
    try:
        with _rapidocr_lock:
            if _rapidocr_engine is None:
                _rapidocr_engine = RapidOCR()
            engine = _rapidocr_engine
        result, _ = engine(image_path)
    except Exception as exc:
        return {"available": False, "engine": "RapidOCR ONNXRuntime", "text": "", "lines": [], "error": str(exc)}
    lines: List[Dict[str, Any]] = []
    for item in result or []:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        box = item[0]
        text = str(item[1] or "")
        score = item[2] if len(item) > 2 else None
        if text.strip():
            lines.append({"text": text, "score": score, "box": box})
    return {
        "available": True,
        "engine": "RapidOCR ONNXRuntime",
        "text": "\n".join(line["text"] for line in lines),
        "lines": lines,
        "error": "",
    }


def _exif_label(key: str) -> str:
    if key in EXIF_LABELS:
        return EXIF_LABELS[key]
    group, _, name = key.partition(":")
    fallback_labels = {
        "Make": "厂商",
        "Model": "型号",
        "LensMake": "镜头厂商",
        "LensModel": "镜头型号",
        "LensInfo": "镜头信息",
        "LensID": "镜头识别",
        "DateTimeOriginal": "原始拍摄时间",
        "CreateDate": "创建时间",
        "ModifyDate": "修改时间",
        "FileName": "文件名",
        "Directory": "目录",
        "FileSize": "文件大小",
        "FileType": "文件类型",
        "MIMEType": "MIME 类型",
        "ImageWidth": "图像宽度",
        "ImageHeight": "图像高度",
        "ImageSize": "图像尺寸",
        "ExposureTime": "曝光时间",
        "FNumber": "光圈值",
        "ISO": "ISO 感光度",
        "FocalLength": "焦距",
        "Orientation": "图像方向",
        "Software": "处理软件",
        "Artist": "作者",
        "Copyright": "版权",
        "GPSLatitude": "GPS 纬度",
        "GPSLongitude": "GPS 经度",
        "GPSPosition": "GPS 坐标",
        "GPSAltitude": "GPS 海拔",
    }
    if name in fallback_labels:
        return fallback_labels[name]
    readable = re.sub(r"(?<!^)([A-Z])", r" \1", name or group).strip()
    return readable or key


EXIF_SECTION_PRIORITY = [
    "文件信息",
    "图像信息",
    "拍摄参数",
    "GPS 信息",
    "综合信息",
    "格式信息",
    "XMP 信息",
    "厂商信息",
    "色彩配置",
    "媒体信息",
    "其他信息",
]


def _format_exif_preview_value(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))
    if value is None:
        return ""
    return str(value)


def _exif_section_info(key: str) -> Tuple[str, str]:
    group, _, _name = key.partition(":")
    if group in {"System", "File"}:
        return "文件信息", group or "General"
    if group == "IFD0":
        return "图像信息", "IFD0"
    if group in {"EXIF", "ExifIFD"}:
        return "拍摄参数", group
    if group in {"GPS", "GPSInfo"} or (group == "Composite" and "GPS" in key):
        return "GPS 信息", group
    if group == "Composite":
        return "综合信息", "Composite"
    if group in {"PNG", "JFIF", "Photoshop", "ICC_Profile"}:
        return "格式信息", group
    if group == "XMP":
        return "XMP 信息", "XMP"
    if group in {"MakerNotes", "Canon", "Nikon", "Sony", "Apple"}:
        return "厂商信息", group
    if group in {"QuickTime", "RIFF", "ID3", "ASF", "Matroska"}:
        return "媒体信息", group
    return "其他信息", group or "General"


def _build_exif_sections(metadata: Dict[str, Any]) -> List[Dict[str, Any]]:
    buckets: Dict[str, Dict[str, Any]] = {}
    for key, value in metadata.items():
        title, badge = _exif_section_info(key)
        section = buckets.setdefault(
            title,
            {
                "id": re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "section",
                "title": title,
                "badge": badge,
                "rows": [],
            },
        )
        group, _, tag = key.partition(":")
        section["rows"].append(
            {
                "key": key,
                "label": _exif_label(key),
                "tag": tag or key,
                "group": group or "General",
                "value": _format_exif_preview_value(value),
            }
        )

    priority_index = {name: index for index, name in enumerate(EXIF_SECTION_PRIORITY)}
    ordered = list(buckets.values())
    ordered.sort(key=lambda item: (priority_index.get(item["title"], 999), item["title"]))
    for section in ordered:
        section["count"] = len(section["rows"])
    return ordered


def _safe_toolbox_filename(name: str, fallback: str) -> str:
    raw = (name or fallback).strip().replace("\\", "/").split("/")[-1]
    safe = re.sub(r'[<>:"/\\\\|?*\x00-\x1f]', "_", raw).strip(" .")
    return safe or fallback


def _toolbox_output_path(name: str, fallback: str) -> Path:
    TOOLBOX_OUTPUT.mkdir(parents=True, exist_ok=True)
    return TOOLBOX_OUTPUT / _safe_toolbox_filename(name, fallback)


def _default_toolbox_output(source_path: str, suffix: str) -> str:
    TOOLBOX_OUTPUT.mkdir(parents=True, exist_ok=True)
    source = Path(source_path)
    return str(TOOLBOX_OUTPUT / f"{source.stem}{suffix}{source.suffix or '.bin'}")


def _display_command(parts: List[str]) -> str:
    return " ".join(f'"{part}"' if re.search(r"\s", part) else part for part in parts)


def _decode_bytes_preview(payload: bytes) -> Dict[str, Any]:
    text = ""
    used_encoding = "utf-8"
    for encoding in ("utf-8", "gbk", "latin-1"):
        try:
            text = payload[:16000].decode(encoding, errors="replace")
            used_encoding = encoding
            break
        except Exception:
            continue
    printable = "".join(ch if ch in "\n\r\t" or ord(ch) >= 32 else "." for ch in text[:4000])
    return {
        "bytes": len(payload),
        "encoding": used_encoding,
        "text_preview": printable[:4000],
        "hex_preview": payload[:512].hex(" "),
    }


def _render_lsb_plane_preview(image_path: str, channels: str, bit: int, order: str = "lsb") -> str:
    normalized_channels = normalize_channels(channels)
    display_bit = max(0, min(7, int(bit)))
    effective_bit = 7 - display_bit if order.lower() == "msb" else display_bit
    source = Path(image_path)
    stat = source.stat()
    digest = hashlib.sha1(
        f"{source.resolve()}:{stat.st_mtime_ns}:{stat.st_size}:{normalized_channels}:{effective_bit}".encode("utf-8")
    ).hexdigest()[:16]
    output = _toolbox_output_path(f"{source.stem}_lsb_{normalized_channels}_bit{display_bit}_{digest}.png", "lsb_preview.png")
    if output.exists():
        return str(output)

    payload = plane_png(image_path, normalized_channels, display_bit, order)
    temporary = output.with_name(f"{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_bytes(payload)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return str(output)


def _png_color_channels(color_type: int) -> Optional[int]:
    return {
        0: 1,
        2: 3,
        3: 1,
        4: 2,
        6: 4,
    }.get(color_type)


def _png_row_bytes(width: int, bit_depth: int, color_type: int) -> Optional[int]:
    channels = _png_color_channels(color_type)
    if not channels or width <= 0 or bit_depth <= 0:
        return None
    return (width * channels * bit_depth + 7) // 8


def _jpeg_header_dimensions_from_data(data: bytes) -> Optional[Dict[str, Any]]:
    if len(data) < 4 or not data.startswith(b"\xff\xd8"):
        return None
    sof_markers = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    pos = 2
    while pos < len(data) - 9:
        if data[pos] != 0xFF:
            pos += 1
            continue
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            break
        marker = data[pos]
        pos += 1
        if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
            continue
        if pos + 2 > len(data):
            break
        segment_len = int.from_bytes(data[pos:pos + 2], "big")
        segment_start = pos + 2
        if marker in sof_markers and segment_start + 5 <= len(data):
            return {
                "format": "JPEG",
                "width": int.from_bytes(data[segment_start + 3:segment_start + 5], "big"),
                "height": int.from_bytes(data[segment_start + 1:segment_start + 3], "big"),
                "source": f"sof_0x{marker:02x}",
                "marker": f"0x{marker:02x}",
            }
        pos += segment_len
    return None


def _pillow_dimension_probe(image_path: str) -> Dict[str, Any]:
    try:
        with Image.open(image_path) as img:
            payload: Dict[str, Any] = {
                "ok": True,
                "format": img.format or Path(image_path).suffix.lstrip(".").upper(),
                "width": img.width,
                "height": img.height,
            }
            try:
                img.load()
            except Exception as exc:
                payload["ok"] = False
                payload["error"] = str(exc)
            return payload
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _inspect_png_dimensions(image_path: str, data: bytes) -> Dict[str, Any]:
    header = {
        "format": "PNG",
        "width": int.from_bytes(data[16:20], "big"),
        "height": int.from_bytes(data[20:24], "big"),
        "source": "IHDR",
    }
    bit_depth = data[24]
    color_type = data[25]
    compression = data[26]
    filter_method = data[27]
    interlace = data[28]
    idat = []
    view = memoryview(data)
    pos = 8
    chunk_count = 0
    while pos + 8 <= len(data):
        length = int.from_bytes(data[pos:pos + 4], "big")
        chunk_type = data[pos + 4:pos + 8]
        chunk_data_start = pos + 8
        chunk_data_end = chunk_data_start + length
        if chunk_data_end + 4 > len(data):
            break
        chunk_count += 1
        if chunk_type == b"IDAT":
            idat.append(view[chunk_data_start:chunk_data_end])
        pos = chunk_data_end + 4
        if chunk_type == b"IEND":
            break

    decoded = _pillow_dimension_probe(image_path)
    png_info: Dict[str, Any] = {
        "bit_depth": bit_depth,
        "color_type": color_type,
        "compression": compression,
        "filter_method": filter_method,
        "interlace": interlace,
        "idat_bytes": sum(map(len, idat)),
        "chunk_count": chunk_count,
    }
    result: Dict[str, Any] = {
        "format": "PNG",
        "width": header["width"],
        "height": header["height"],
        "source": "header",
        "header": header,
        "decoded": decoded,
        "png": png_info,
        "issue": False,
        "recommended": None,
        "diagnosis": "PNG 头部尺寸与压缩数据一致，暂不建议修复。",
    }

    if interlace != 0:
        result["diagnosis"] = "PNG 使用隔行扫描，当前只显示头部和解码状态，不自动推断真实宽高。"
        result["issue"] = not decoded.get("ok", False)
        return result

    row_bytes = _png_row_bytes(header["width"], bit_depth, color_type)
    if row_bytes is None:
        result["issue"] = True
        result["diagnosis"] = "PNG 颜色类型或位深异常，无法按扫描行推断。"
        return result

    expected_raw_bytes = header["height"] * (row_bytes + 1)
    png_info["expected_decompressed_bytes"] = expected_raw_bytes
    try:
        # Count scanline bytes without retaining the full decompressed image.
        decoder = zlib.decompressobj()
        raw_len = 0
        for chunk in idat:
            for offset in range(0, len(chunk), 65536):
                pending = chunk[offset:offset + 65536]
                while pending and not decoder.eof:
                    raw_len += len(decoder.decompress(pending, 1024 * 1024))
                    pending = decoder.unconsumed_tail
        if not decoder.eof:
            raise zlib.error("incomplete or truncated stream")
        png_info["decompressed_bytes"] = raw_len
        png_info["matches_header_data"] = raw_len == expected_raw_bytes
    except Exception as exc:
        result["issue"] = True
        result["diagnosis"] = f"IDAT 数据无法正常解压，无法给出可靠推荐：{exc}"
        png_info["decompress_error"] = str(exc)
        return result

    if png_info["matches_header_data"] and decoded.get("ok", False):
        return result

    result["issue"] = True
    candidates: List[Dict[str, Any]] = []
    stride = row_bytes + 1
    if stride > 0 and png_info["decompressed_bytes"] % stride == 0:
        inferred_height = png_info["decompressed_bytes"] // stride
        if inferred_height > 0:
            candidates.append({
                "width": header["width"],
                "height": inferred_height,
                "reason": "保持当前 IHDR 宽度，用 IDAT 扫描行总长度反推出高度。",
            })
    if header["height"] > 0 and png_info["decompressed_bytes"] % header["height"] == 0:
        inferred_stride = png_info["decompressed_bytes"] // header["height"]
        bits_per_pixel = (_png_color_channels(color_type) or 0) * bit_depth
        if inferred_stride > 1 and bits_per_pixel:
            inferred_width_bits = (inferred_stride - 1) * 8
            if inferred_width_bits % bits_per_pixel == 0:
                inferred_width = inferred_width_bits // bits_per_pixel
                if inferred_width > 0:
                    candidates.append({
                        "width": inferred_width,
                        "height": header["height"],
                        "reason": "保持当前 IHDR 高度，用 IDAT 单行长度反推出宽度。",
                    })
    png_info["candidates"] = candidates
    if candidates:
        recommendation = next(
            (
                item for item in candidates
                if item["width"] != header["width"] or item["height"] != header["height"]
            ),
            candidates[0],
        )
        result["recommended"] = recommendation
        result["diagnosis"] = f"PNG 头部尺寸与压缩数据长度不匹配，建议尝试 {recommendation['width']}x{recommendation['height']}。"
    else:
        result["diagnosis"] = "PNG 头部尺寸与压缩数据长度不匹配，但未找到唯一可靠的宽高推荐。"
    return result


def _image_dimensions_inspection(image_path: str) -> Dict[str, Any]:
    data = Path(image_path).read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 33 and data[12:16] == b"IHDR":
        return _inspect_png_dimensions(image_path, data)
    jpeg = _jpeg_header_dimensions_from_data(data)
    decoded = _pillow_dimension_probe(image_path)
    if jpeg:
        issue = not decoded.get("ok", False)
        return {
            "format": "JPEG",
            "width": jpeg["width"],
            "height": jpeg["height"],
            "source": jpeg["source"],
            "header": jpeg,
            "decoded": decoded,
            "issue": issue,
            "recommended": None,
            "diagnosis": "JPG/JPEG 已读取 SOF 宽高字段。" if not issue else "JPG/JPEG 头部可读，但 Pillow 解码失败，文件数据可能还有其它问题。",
        }
    if decoded.get("ok"):
        return {
            "format": decoded.get("format") or Path(image_path).suffix.lstrip(".").upper(),
            "width": decoded["width"],
            "height": decoded["height"],
            "source": "pillow",
            "decoded": decoded,
            "issue": False,
            "recommended": None,
            "diagnosis": "图片可正常解码，未发现需要改写头部宽高的问题。",
        }
    raise HTTPException(400, f"无法识别图片尺寸：{decoded.get('error', '未知错误')}")


def _image_header_dimensions(image_path: str) -> Dict[str, Any]:
    # Repair needs only the dimensions for its before/after summary.
    # Keep full pixel and IDAT validation in the separate inspection endpoint.
    with open(image_path, "rb") as source:
        header = source.read(33)
        if len(header) == 33 and header.startswith(b"\x89PNG\r\n\x1a\n") and header[12:16] == b"IHDR":
            return {"format": "PNG", "source": "header",
                    "width": int.from_bytes(header[16:20], "big"),
                    "height": int.from_bytes(header[20:24], "big")}
        if header.startswith(b"\xff\xd8"):
            jpeg = _jpeg_header_dimensions_from_data(header + source.read(65536))
            if jpeg:
                return {key: jpeg[key] for key in ("format", "width", "height", "source")}
    info = _image_dimensions_inspection(image_path)
    return {
        "format": info.get("format"),
        "width": info.get("width"),
        "height": info.get("height"),
        "source": info.get("source"),
    }


def _patch_png_dimensions(input_path: str, output_path: str, width: int, height: int) -> str:
    destination = Path(output_path)
    with open(input_path, "rb") as source:
        header = bytearray(source.read(33))
        if not header.startswith(b"\x89PNG\r\n\x1a\n") or len(header) < 33 or header[12:16] != b"IHDR":
            raise HTTPException(400, "这不是标准 PNG，无法直接修复 IHDR 宽高")
        header[16:20] = int(width).to_bytes(4, "big")
        header[20:24] = int(height).to_bytes(4, "big")
        header[29:33] = (zlib.crc32(header[12:29]) & 0xFFFFFFFF).to_bytes(4, "big")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists() and destination.samefile(input_path):
            with destination.open("r+b") as out:
                out.write(header)
        else:
            with destination.open("wb") as out:
                out.write(header)
                shutil.copyfileobj(source, out, length=1024 * 1024)
    return "png_ihdr"


def _patch_jpeg_dimensions(input_path: str, output_path: str, width: int, height: int) -> str:
    data = bytearray(Path(input_path).read_bytes())
    if len(data) < 4 or not data.startswith(b"\xff\xd8"):
        raise HTTPException(400, "这不是标准 JPG/JPEG 文件")
    sof_markers = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    pos = 2
    while pos < len(data) - 9:
        if data[pos] != 0xFF:
            pos += 1
            continue
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            break
        marker = data[pos]
        pos += 1
        if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
            continue
        if pos + 2 > len(data):
            break
        segment_len = int.from_bytes(data[pos:pos + 2], "big")
        segment_start = pos + 2
        if marker in sof_markers and segment_start + 5 <= len(data):
            data[segment_start + 1:segment_start + 3] = int(height).to_bytes(2, "big")
            data[segment_start + 3:segment_start + 5] = int(width).to_bytes(2, "big")
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            Path(output_path).write_bytes(data)
            return f"jpeg_sof_0x{marker:02x}"
        pos += segment_len
    raise HTTPException(400, "未找到可修改的 JPG SOF 尺寸字段")


def _parse_rgb_color(value: str, default=(0, 0, 0, 255)) -> tuple[int, int, int, int]:
    raw = (value or "").strip()
    if raw.startswith("#"):
        raw = raw[1:]
    if len(raw) in {3, 4}:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) == 6:
        raw += "ff"
    if len(raw) == 8 and re.fullmatch(r"[0-9a-fA-F]{8}", raw):
        return tuple(int(raw[i:i + 2], 16) for i in range(0, 8, 2))  # type: ignore[return-value]
    return default


def _quote_cmd(value: str) -> str:
    value = str(value)
    return f'"{value}"' if re.search(r"\s", value) else value


def _open_rgba_image(path: str) -> Image.Image:
    if not os.path.isfile(path):
        raise HTTPException(400, f"图片不存在：{path}")
    image = Image.open(path)
    image = ImageOps.exif_transpose(image)
    if image.mode != "RGBA":
        image = image.convert("RGBA")
    return image


def _fit_second_image(base: Image.Image, overlay: Image.Image) -> Image.Image:
    if overlay.size == base.size:
        return overlay
    return overlay.resize(base.size, Image.Resampling.LANCZOS)


def _paste_aligned(canvas: Image.Image, image: Image.Image, x: int, y: int, width: int, height: int, align: str):
    align = (align or "center").lower()
    if align in {"top", "left"}:
        px, py = x, y
    elif align in {"bottom", "right"}:
        px, py = x + max(width - image.width, 0), y + max(height - image.height, 0)
    else:
        px = x + max((width - image.width) // 2, 0)
        py = y + max((height - image.height) // 2, 0)
    canvas.alpha_composite(image, (px, py))


def _old_random_shuffle(values: List[int], rng: random.Random):
    for index in range(len(values) - 1, 0, -1):
        swap_index = int(rng.random() * (index + 1))
        values[index], values[swap_index] = values[swap_index], values[index]


def _blind_watermark_shuffle(rows: int, cols: int, seed: int, old_seed: bool) -> tuple[List[int], List[int]]:
    rng = random.Random()
    rng.seed(int(seed), version=1 if old_seed else 2)
    row_order = list(range(rows))
    col_order = list(range(cols))
    if old_seed:
        _old_random_shuffle(row_order, rng)
        _old_random_shuffle(col_order, rng)
    else:
        rng.shuffle(row_order)
        rng.shuffle(col_order)
    return row_order, col_order


def _image_to_rgb_array(path: str) -> np.ndarray:
    if not os.path.isfile(path):
        raise HTTPException(400, f"图片不存在：{path}")
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        return np.asarray(image, dtype=np.uint8)


def _save_rgb_array(array: np.ndarray, output_path: Path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(array).save(output_path, compress_level=1)


def _blind_watermark_output_path(output: str, default_name: str) -> Path:
    raw = output.strip() or str(TOOLBOX_OUTPUT / "image_combine" / default_name)
    output_path = Path(_resolve_project_path(raw))
    if not output_path.suffix:
        output_path = output_path.with_suffix(".png")
    return output_path


def _blind_watermark_encode(req) -> Dict[str, Any]:
    base = _image_to_rgb_array(req.image_a)
    watermark = _image_to_rgb_array(req.image_b)
    height, width, channels = base.shape
    carrier_height = int(height * 0.5)
    if carrier_height <= 0:
        raise HTTPException(400, "原图高度过小，无法嵌入盲水印")
    if watermark.shape[0] >= carrier_height or watermark.shape[1] >= width:
        raise HTTPException(400, "水印图过大：高度需小于原图一半，宽度需小于原图宽度")

    hidden_plain = np.zeros_like(base[:carrier_height])
    hidden_plain[:watermark.shape[0], :watermark.shape[1]] = watermark
    row_order, col_order = _blind_watermark_shuffle(carrier_height, width, req.seed, req.old_seed)
    repeated = np.zeros_like(base)
    repeated[:carrier_height] = hidden_plain[np.ix_(row_order, col_order)]
    repeated[-carrier_height:] = repeated[:carrier_height][::-1, ::-1]
    del hidden_plain

    alpha = max(0.01, float(req.alpha or 3.0))
    # The original FFT acts on the last two axes (width, RGB). Rows are
    # independent, so bound complex temporaries without changing the transform.
    encoded = np.empty_like(base)
    batch = max(1, 262144 // width)
    for start in range(0, height, batch):
        rows = slice(start, start + batch)
        spectrum = np.fft.fft2(base[rows].astype(np.float64))
        spectrum += alpha * repeated[rows]
        encoded[rows] = np.clip(np.fft.ifft2(spectrum).real, 0, 255)
    output_path = _blind_watermark_output_path(req.output_path, "blind_watermark_encoded.png")
    _save_rgb_array(encoded, output_path)
    return {
        "status": "completed",
        "mode": "blind-encode",
        "output": str(output_path),
        "width": width,
        "height": height,
        "seed": req.seed,
        "old_seed": req.old_seed,
        "alpha": alpha,
        "watermark_size": {"width": int(watermark.shape[1]), "height": int(watermark.shape[0])},
        "note": "已按 BlindWaterMark 傅里叶域算法嵌入盲水印；提取时需要原图、带水印图、相同 seed/alpha。",
        "command": f"内部盲水印嵌入：{req.image_a} + {req.image_b} -> {output_path}",
    }


def _blind_watermark_decode(req) -> Dict[str, Any]:
    base = _image_to_rgb_array(req.image_a)
    encoded = _image_to_rgb_array(req.image_b)
    if base.shape != encoded.shape:
        raise HTTPException(400, "盲水印提取需要原图和带水印图尺寸完全一致")
    height, width, channels = base.shape
    carrier_height = int(height * 0.5)
    row_order, col_order = _blind_watermark_shuffle(carrier_height, width, req.seed, req.old_seed)
    alpha = max(0.01, float(req.alpha or 3.0))
    watermark = np.zeros_like(base)
    batch = max(1, 262144 // width)
    for start in range(0, carrier_height, batch):
        rows = slice(start, min(start + batch, carrier_height))
        spectrum = np.fft.fft2(encoded[rows].astype(np.float64))
        spectrum -= np.fft.fft2(base[rows].astype(np.float64))
        watermark[np.ix_(row_order[rows], col_order)] = np.clip((spectrum / alpha).real, 0, 255)
    if carrier_height:
        watermark[-carrier_height:] = watermark[:carrier_height][::-1, ::-1]

    crop_width = max(0, int(req.watermark_width or 0))
    crop_height = max(0, int(req.watermark_height or 0))
    if crop_width and crop_height:
        watermark = watermark[:min(crop_height, height), :min(crop_width, width), :]
    output_path = _blind_watermark_output_path(req.output_path, "blind_watermark_decoded.png")
    _save_rgb_array(watermark, output_path)
    return {
        "status": "completed",
        "mode": "blind-decode",
        "output": str(output_path),
        "width": int(watermark.shape[1]),
        "height": int(watermark.shape[0]),
        "seed": req.seed,
        "old_seed": req.old_seed,
        "alpha": alpha,
        "note": "已从原图与带水印图中提取盲水印；如果结果过大，可填写水印宽高后重新提取。",
        "command": f"内部盲水印提取：{req.image_a} + {req.image_b} -> {output_path}",
    }


def _dual_bitwise_or_interleave(req, image_a: Image.Image, image_b: Image.Image, mode: str) -> tuple[Image.Image, str]:
    image_b = _fit_second_image(image_a, image_b)
    step = max(1, min(int(req.interleave_size or 1), 512))
    if mode == "bit-add":
        canvas = ImageChops.add(image_a, image_b)
        note = "饱和相加：两图 RGB 相加并截断到 255。"
    elif mode == "bit-subtract":
        canvas = ImageChops.difference(image_a, image_b)
        note = "绝对相减：输出两图 RGB 绝对差值。"
    elif mode == "channel-mix":
        canvas = Image.merge("RGB", (image_a.getchannel(0), image_b.getchannel(1), image_b.getchannel(2))).convert("RGBA")
        note = "通道混合：R 通道取图片 A，G/B 通道取图片 B。"
    else:
        ops = {"bit-xor": (np.bitwise_xor, "按位异或", "XOR"),
               "bit-and": (np.bitwise_and, "按位与", "AND"),
               "bit-or": (np.bitwise_or, "按位或", "OR")}
        a, b = np.asarray(image_a), np.asarray(image_b)
        if mode in ops:
            op, label, symbol = ops[mode]
            mixed = op(a, b)
            note = f"{label}：第二张图缩放到第一张图尺寸后做 RGB {symbol}。"
        else:
            # Broadcast alternating stripes, avoiding two full int64 coordinate grids.
            rows = ((np.arange(image_a.height) // step) % 2 == 1)[:, None]
            cols = ((np.arange(image_a.width) // step) % 2 == 1)[None, :]
            if mode == "interleave-row":
                mask, note = rows, f"行交错：每 {step} 行在图片 A/B 之间交替。"
            elif mode == "interleave-column":
                mask, note = cols, f"列交错：每 {step} 列在图片 A/B 之间交替。"
            elif mode == "interleave-checker":
                mask, note = rows ^ cols, f"棋盘交错：以 {step} 像素块在图片 A/B 之间交替。"
            else:
                raise HTTPException(400, "未知双图组合模式")
            mixed = np.where(mask, b.view(np.uint32)[..., 0], a.view(np.uint32)[..., 0])
            mixed = mixed.view(np.uint8).reshape(a.shape)
        mixed[:, :, 3] = 255
        return Image.fromarray(mixed), note
    canvas.putalpha(255)
    return canvas, note


def _looks_like_fve_sector(sector: bytes) -> bool:
    return len(sector) >= 16 and (sector[3:11] == b"-FVE-FS-" or b"FVE-FS" in sector[:128])


def _is_windows_device_path(path: str) -> bool:
    return path.startswith("\\\\.\\") or path.startswith("\\\\?\\")


def _normalize_physical_drive_path(path: str) -> str:
    raw = (path or "").strip()
    match = re.search(r"PhysicalDrive(\d+)", raw, re.IGNORECASE)
    if match:
        return f"\\\\.\\PhysicalDrive{match.group(1)}"
    return raw


def _read_at(path: str, offset: int, size: int) -> bytes:
    with open(path, "rb", buffering=0) as handle:
        handle.seek(max(offset, 0))
        return handle.read(size)


def _try_file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


FILE_KIND_EXTS = {
    "image": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".ico", ".avif", ".heic", ".heif"},
    "video": {".mp4", ".mkv", ".mov", ".avi", ".wmv", ".flv", ".webm", ".m4v"},
    "audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"},
    "archive": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso", ".e01"},
    "document": {".txt", ".md", ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".csv", ".rtf"},
    "code": {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".xml", ".yml", ".yaml", ".ps1", ".bat", ".cmd", ".c", ".cpp", ".h", ".java", ".go", ".rs"},
    "disk": {".raw", ".dd", ".img", ".vhd", ".vhdx", ".vmdk", ".qcow2", ".vdi"},
    "exe": {".exe", ".dll", ".sys", ".msi", ".com", ".scr"},
}


def _file_kind(path: Path, is_dir: bool) -> str:
    if is_dir:
        return "folder"
    suffix = path.suffix.lower()
    for kind, extensions in FILE_KIND_EXTS.items():
        if suffix in extensions:
            return kind
    return "file"


def _format_size(size: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(max(size, 0))
    unit = 0
    while value >= 1024 and unit < len(units) - 1:
        value /= 1024
        unit += 1
    return f"{value:.0f} {units[unit]}" if unit == 0 else f"{value:.1f} {units[unit]}"


def _search_roots() -> List[Dict[str, str]]:
    roots: List[Dict[str, str]] = []
    if sys.platform == "win32":
        roots.append({"label": "整个电脑", "path": "__ALL_DRIVES__"})
    home = Path.home()
    for label, path in [
        ("用户目录", home),
        ("桌面", home / "Desktop"),
        ("项目目录", PROJECT_ROOT),
    ]:
        if path.exists():
            roots.append({"label": label, "path": str(path)})
    if sys.platform == "win32":
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            drive = Path(f"{letter}:\\")
            if drive.exists():
                roots.append({"label": f"{letter}: 盘", "path": str(drive)})
    else:
        roots.append({"label": "根目录", "path": "/"})
    seen = set()
    unique = []
    for item in roots:
        key = item["path"].lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _search_drive_roots() -> List[Path]:
    if sys.platform == "win32":
        return [Path(f"{letter}:\\") for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{letter}:\\").exists()]
    return [Path("/")]


def _windows_volume_type(root: Path) -> str:
    if sys.platform != "win32":
        return ""
    try:
        import ctypes
        volume_name = ctypes.create_unicode_buffer(261)
        fs_name = ctypes.create_unicode_buffer(261)
        serial = ctypes.c_uint32()
        max_component = ctypes.c_uint32()
        flags = ctypes.c_uint32()
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            str(root),
            volume_name,
            len(volume_name),
            ctypes.byref(serial),
            ctypes.byref(max_component),
            ctypes.byref(flags),
            fs_name,
            len(fs_name),
        )
        return fs_name.value if ok else ""
    except Exception:
        return ""


def _resolve_search_roots(root_raw: str) -> List[Path]:
    raw = (root_raw or "").strip()
    if raw == "__ALL_DRIVES__":
        return _search_drive_roots()
    if not raw:
        return [Path.home()]
    root = Path(_resolve_project_path(raw)).resolve()
    if not root.exists():
        raise HTTPException(400, f"搜索根路径不存在：{root}")
    return [root]


def _find_everything_binary(names: set[str]) -> Optional[Path]:
    if sys.platform != "win32":
        return None
    if EVERYTHING_ROOT.exists():
        for item in EVERYTHING_ROOT.iterdir():
            if item.is_file() and item.name.lower() in names:
                return item
        for item in EVERYTHING_ROOT.rglob("*"):
            if item.is_file() and item.name.lower() in names:
                return item
    for name in names:
        found = shutil.which(name)
        if found:
            return Path(found)
    for base in [Path(os.environ.get("ProgramFiles", "")), Path(os.environ.get("ProgramFiles(x86)", ""))]:
        if not str(base):
            continue
        for name in names:
            candidate = base / "Everything" / name
            if candidate.is_file():
                return candidate
    return None


def _find_everything_cli() -> Optional[Path]:
    return _find_everything_binary({"es.exe"})


def _find_everything_exe() -> Optional[Path]:
    return _find_everything_binary({"everything.exe"})


def _everything_paths() -> Dict[str, str]:
    es = _find_everything_cli()
    exe = _find_everything_exe()
    return {
        "root": str(EVERYTHING_ROOT),
        "es": str(es) if es else "",
        "exe": str(exe) if exe else "",
        "instance": EVERYTHING_INSTANCE,
        "config": str(EVERYTHING_DATA_ROOT / "Everything.ini"),
        "db": str(EVERYTHING_DATA_ROOT / "Everything.db"),
    }


def _everything_quote_ini_list(values: List[str]) -> str:
    return ",".join('"' + value.replace("\\", "\\\\").replace('"', '""') + '"' for value in values)


def _everything_volume_lists() -> Dict[str, List[str]]:
    ntfs_paths: List[str] = []
    refs_paths: List[str] = []
    if sys.platform == "win32":
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            root = Path(f"{letter}:\\")
            if not root.exists():
                continue
            fs_name = _windows_volume_type(root).upper()
            drive_path = f"{letter}:"
            if fs_name == "NTFS":
                ntfs_paths.append(drive_path)
            elif fs_name == "REFS":
                refs_paths.append(drive_path)
    return {"ntfs": ntfs_paths, "refs": refs_paths}


def _everything_expected_config() -> str:
    volumes = _everything_volume_lists()

    def volume_block(prefix: str, paths: List[str]) -> List[str]:
        if not paths:
            return [
                f"{prefix}_volume_paths=",
                f"{prefix}_volume_guids=",
                f"{prefix}_volume_roots=",
                f"{prefix}_volume_includes=",
                f"{prefix}_volume_load_recent_changes=",
                f"{prefix}_volume_include_onlys=",
                f"{prefix}_volume_monitors=",
            ]
        blanks = ['' for _ in paths]
        ones = ["1" for _ in paths]
        return [
            f"{prefix}_volume_paths={_everything_quote_ini_list(paths)}",
            f"{prefix}_volume_guids={_everything_quote_ini_list(blanks)}",
            f"{prefix}_volume_roots={_everything_quote_ini_list(blanks)}",
            f"{prefix}_volume_includes={','.join(ones)}",
            f"{prefix}_volume_load_recent_changes={','.join(ones)}",
            f"{prefix}_volume_include_onlys={_everything_quote_ini_list(blanks)}",
            f"{prefix}_volume_monitors={','.join(ones)}",
        ]

    lines = [
        "[Everything]",
        "hxy_managed=1",
        "app_data=0",
        "run_as_admin=0",
        "run_in_background=1",
        "show_tray_icon=0",
        "check_for_updates_on_startup=0",
        "allow_multiple_windows=0",
        "ipc=1",
        "exclude_list_enabled=0",
        "exclude_hidden_files_and_folders=0",
        "exclude_system_files_and_folders=0",
        "auto_include_fixed_volumes=1",
        "auto_include_removable_volumes=1",
        "auto_remove_offline_ntfs_volumes=0",
        "auto_remove_moved_ntfs_volumes=0",
        "auto_include_fixed_refs_volumes=1",
        "auto_include_removable_refs_volumes=1",
        "auto_remove_offline_refs_volumes=0",
        "auto_remove_moved_refs_volumes=0",
        "index_size=1",
        "index_date_modified=1",
        "index_date_created=0",
        "index_date_accessed=0",
        "index_attributes=0",
        "index_folder_size=0",
        "fast_path_sort=1",
        "fast_extension_sort=1",
        "extended_information_cache_monitor=1",
        *volume_block("ntfs", volumes["ntfs"]),
        *volume_block("refs", volumes["refs"]),
        "",
    ]
    return "\n".join(lines)


def _everything_config_needs_refresh() -> bool:
    config_path = EVERYTHING_DATA_ROOT / "Everything.ini"
    expected = _everything_expected_config()
    try:
        current = config_path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return True
    return current != expected


def _write_everything_config() -> None:
    EVERYTHING_DATA_ROOT.mkdir(parents=True, exist_ok=True)
    config_path = EVERYTHING_DATA_ROOT / "Everything.ini"
    config_path.write_text(_everything_expected_config(), encoding="utf-8")


def _stop_everything_instance(wait_seconds: float = 5) -> None:
    exe = _find_everything_exe()
    if not exe:
        return
    try:
        subprocess.run(
            [str(exe), "-instance", EVERYTHING_INSTANCE, "-exit"],
            cwd=str(exe.parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except Exception:
        return
    deadline = time.perf_counter() + max(0.5, wait_seconds)
    while time.perf_counter() < deadline:
        time.sleep(0.2)
        if not _everything_probe().get("ready"):
            return


def _run_everything_cli(args: List[str], timeout: float = 8) -> subprocess.CompletedProcess[str]:
    es = _find_everything_cli()
    if not es:
        raise RuntimeError("未检测到内置 ES.exe，请检查 toolbox/everything")
    return subprocess.run(
        [str(es), "-instance", EVERYTHING_INSTANCE, *args],
        cwd=str(es.parent),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )


def _everything_probe() -> Dict[str, Any]:
    paths = _everything_paths()
    if not paths["es"]:
        return {
            **paths,
            "available": False,
            "ready": False,
            "everything_running": False,
            "version": "",
            "error": "未检测到内置 ES.exe，请检查 toolbox/everything",
        }
    try:
        result = _run_everything_cli(["-get-everything-version"], timeout=3)
        output = (result.stdout or result.stderr or "").strip()
        if result.returncode == 0 and output:
            return {
                **paths,
                "available": True,
                "ready": True,
                "everything_running": True,
                "version": output.splitlines()[0].strip(),
                "error": "",
            }
        return {
            **paths,
            "available": True,
            "ready": False,
            "everything_running": False,
            "version": "",
            "error": output or "Everything IPC 未就绪",
        }
    except Exception as exc:
        return {
            **paths,
            "available": True,
            "ready": False,
            "everything_running": False,
            "version": "",
            "error": str(exc),
        }


def _ensure_everything_running(wait_seconds: float = 8) -> Dict[str, Any]:
    global _everything_process
    exe = _find_everything_exe()
    if not exe:
        raise RuntimeError("未检测到 Everything.exe，请检查 toolbox/everything")

    if _everything_config_needs_refresh():
        _stop_everything_instance()
        _write_everything_config()
        probe = _everything_probe()
    else:
        probe = _everything_probe()
        if probe.get("ready"):
            return probe

    _everything_process = subprocess.Popen(
        [
            str(exe),
            "-instance",
            EVERYTHING_INSTANCE,
            "-config",
            str(EVERYTHING_DATA_ROOT / "Everything.ini"),
            "-db",
            str(EVERYTHING_DATA_ROOT / "Everything.db"),
            "-startup",
        ],
        cwd=str(exe.parent),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    deadline = time.perf_counter() + max(1.0, wait_seconds)
    last_probe = probe
    while time.perf_counter() < deadline:
        time.sleep(0.35)
        last_probe = _everything_probe()
        if last_probe.get("ready"):
            return last_probe
    error = str(last_probe.get("error") or "Everything 启动超时")
    raise RuntimeError(error)


def _everything_total_count() -> int:
    try:
        result = _run_everything_cli(["-get-result-count", "*"], timeout=5)
        if result.returncode != 0:
            return 0
        match = re.search(r"\d+", result.stdout or "")
        return int(match.group(0)) if match else 0
    except Exception:
        return 0


def _everything_index_stats(ensure: bool = False, probe: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    error = ""
    if ensure:
        try:
            probe = _ensure_everything_running()
        except Exception as exc:
            probe = _everything_probe()
            error = str(exc)
    elif probe is None:
        probe = _everything_probe()
    ready = bool(probe.get("ready"))
    total = _everything_total_count() if ready else 0
    message = "Everything 已就绪" if ready else "Everything 已内置，点击启动/刷新 Everything 后再搜索"
    if ready and total <= 0:
        message = "Everything 已启动，但数据库暂为空；首次索引可能需要几十秒，若一直为 0 请以管理员权限运行本软件"
    if error or probe.get("error"):
        message = f"Everything 未就绪：{error or probe.get('error')}"
    if not _is_process_elevated() and ready and total <= 0:
        message = "Everything 已连接但当前进程不是管理员，NTFS/MFT 索引可能无法读取；请用管理员权限重新打开软件"
    return {
        "running": False,
        "root_path": "__ALL_DRIVES__",
        "scanned": total,
        "indexed": total,
        "total": total,
        "engine": "everything",
        "fts": "everything",
        "started_at": "",
        "finished_at": datetime.now().isoformat(timespec="seconds") if ready else "",
        "error": error,
        "available": bool(probe.get("available")),
        "ready": ready,
        "everything_running": bool(probe.get("everything_running")),
        "admin": _is_process_elevated(),
        "version": str(probe.get("version") or ""),
        "message": message,
        "needs_admin": bool(ready and total <= 0 and not _is_process_elevated()),
        "config_needs_refresh": _everything_config_needs_refresh(),
        **_everything_paths(),
    }


def _everything_search_expression(req) -> str:
    parts = []
    raw_query = (req.query or "").strip()
    if raw_query:
        parts.append(raw_query)
    extensions = [
        item.strip().lower().lstrip(".")
        for item in re.split(r"[,;\s]+", req.extensions or "")
        if item.strip()
    ]
    if extensions:
        parts.append("ext:" + ";".join(sorted(set(extensions))))
    return " ".join(parts) if parts else "*"


def _everything_path_in_root(path_text: str, root_raw: str, roots: List[Path]) -> bool:
    if root_raw == "__ALL_DRIVES__":
        return True
    try:
        path_norm = os.path.normcase(os.path.abspath(path_text)).rstrip("\\/")
        root_norm = os.path.normcase(os.path.abspath(str(roots[0]))).rstrip("\\/")
        return path_norm == root_norm or path_norm.startswith(root_norm + os.sep)
    except Exception:
        return False


def _everything_depth(path: Path, roots: List[Path], root_raw: str) -> int:
    if root_raw == "__ALL_DRIVES__":
        return 0
    try:
        rel = path.relative_to(roots[0])
        return max(0, len(rel.parts) - 1)
    except Exception:
        return 0


def _everything_item_from_path(path_text: str, roots: List[Path], root_raw: str) -> Optional[Dict[str, Any]]:
    text = path_text.strip().strip('"')
    if not text:
        return None
    path = Path(text)
    try:
        stat = path.stat()
        is_dir = file_stat.S_ISDIR(stat.st_mode)
        if not is_dir and not file_stat.S_ISREG(stat.st_mode):
            return None
    except (OSError, PermissionError):
        return None
    size = 0 if is_dir else int(stat.st_size)
    return {
        "name": path.name,
        "path": str(path),
        "parent": str(path.parent),
        "extension": path.suffix.lower(),
        "kind": _file_kind(path, is_dir),
        "is_dir": is_dir,
        "size": size,
        "size_label": "" if is_dir else _format_size(size),
        "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
        "depth": _everything_depth(path, roots, root_raw),
    }


def _everything_file_search(req) -> Optional[Dict[str, Any]]:
    if sys.platform != "win32" or not _find_everything_cli():
        return None
    start = time.perf_counter()
    probe = _ensure_everything_running()
    roots = _resolve_search_roots(req.root_path)
    root_raw = (req.root_path or "").strip() or "__ALL_DRIVES__"
    extensions = {item.strip().lower().lstrip(".") for item in re.split(r"[,;\s]+", req.extensions or "") if item.strip()}
    max_results = max(1, min(int(req.max_results or 1000), 100000))
    max_depth = max(0, int(req.max_depth or 0))
    min_size = max(0, int(req.min_size or 0))
    max_size = max(0, int(req.max_size or 0))
    candidate_limit = min(max(max_results * 12, 2000), 200000)
    if not req.include_files and not req.include_dirs:
        return {
            "status": "completed",
            "mode": "everything",
            "root": "整个电脑" if root_raw == "__ALL_DRIVES__" else str(roots[0]),
            "query": req.query,
            "count": 0,
            "scanned": 0,
            "elapsed_ms": int((time.perf_counter() - start) * 1000),
            "truncated": False,
            "results": [],
            "index": _everything_index_stats(),
        }
    temp_dir = USER_TMP_ROOT / "everything"
    temp_dir.mkdir(parents=True, exist_ok=True)
    output_file = temp_dir / f"es-{uuid.uuid4().hex}.txt"
    args = [
        "-timeout",
        "10000",
        "-n",
        str(candidate_limit),
        "-sort",
        "path",
        "-match-path",
        "-full-path-and-name",
        "-export-txt",
        str(output_file),
        "-utf8-bom",
    ]
    if bool(req.case_sensitive):
        args.append("-case")
    if req.include_files and not req.include_dirs:
        args.append("/a-d")
    elif req.include_dirs and not req.include_files:
        args.append("/ad")
    if root_raw != "__ALL_DRIVES__":
        args.extend(["-path", str(roots[0])])
    args.append(_everything_search_expression(req))
    result = _run_everything_cli(args, timeout=30)
    if result.returncode != 0:
        output = (result.stdout or result.stderr or "").strip()
        raise RuntimeError(output or "Everything 查询失败")
    lines: List[str] = []
    if output_file.exists():
        try:
            lines = output_file.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        finally:
            try:
                output_file.unlink()
            except OSError:
                pass
    results: List[Dict[str, Any]] = []
    for line in lines:
        item = _everything_item_from_path(line, roots, root_raw)
        if not item:
            continue
        if not _everything_path_in_root(item["path"], root_raw, roots):
            continue
        if item["is_dir"] and not req.include_dirs:
            continue
        if not item["is_dir"] and not req.include_files:
            continue
        if extensions and not item["is_dir"] and item["extension"].lstrip(".") not in extensions:
            continue
        if max_depth and root_raw != "__ALL_DRIVES__" and int(item.get("depth") or 0) > max_depth:
            continue
        if not _search_size_matches(item, min_size, max_size):
            continue
        results.append(item)
        if len(results) >= max_results:
            break
    elapsed_ms = int((time.perf_counter() - start) * 1000)
    index = _everything_index_stats(probe=probe)
    status = "empty-index" if len(lines) == 0 and int(index.get("total") or 0) <= 0 else "completed"
    return {
        "status": status,
        "mode": "everything",
        "root": "整个电脑" if root_raw == "__ALL_DRIVES__" else str(roots[0]),
        "query": req.query,
        "count": len(results),
        "scanned": len(lines),
        "elapsed_ms": elapsed_ms,
        "truncated": len(results) >= max_results or len(lines) >= candidate_limit,
        "results": results,
        "index": index,
    }


def _search_size_matches(item: Dict[str, Any], min_size: int, max_size: int) -> bool:
    if item.get("is_dir"):
        return True
    size = int(item.get("size") or 0)
    if min_size and size < min_size:
        return False
    if max_size and size > max_size:
        return False
    return True


def _file_search(req) -> Dict[str, Any]:
    root_raw = (req.root_path or "").strip() or "__ALL_DRIVES__"
    try:
        everything_result = _everything_file_search(req)
        if everything_result is not None:
            return everything_result
        everything_error = "未检测到内置 Everything，请检查 toolbox/everything"
    except Exception as exc:
        everything_error = str(exc)
    index_state = _everything_index_stats()
    index_state["everything_error"] = everything_error
    index_state["message"] = f"Everything 查询失败：{everything_error}"
    return {
        "status": "everything-error",
        "mode": "everything",
        "root": "整个电脑" if root_raw == "__ALL_DRIVES__" else root_raw,
        "query": req.query,
        "count": 0,
        "scanned": 0,
        "elapsed_ms": 0,
        "truncated": False,
        "results": [],
        "index": index_state,
    }


def _parse_timestamp_datetime(value: str, input_type: str) -> datetime:
    return parse_timestamp(value, input_type).utc


def _format_utc_offset(minutes: int) -> str:
    sign = "+" if minutes >= 0 else "-"
    absolute = abs(minutes)
    return f"UTC{sign}{absolute // 60:02d}:{absolute % 60:02d}"


def _parse_timestamp_timezone(value: str) -> tuple[tzinfo, str]:
    raw = (value or "UTC+08:00").strip()
    normalized = raw.upper().replace(" ", "")
    if normalized in {"UTC", "GMT", "Z", "UTC+0", "UTC+00", "UTC+00:00", "GMT+0", "GMT+00", "GMT+00:00"}:
        return timezone.utc, "UTC+00:00"

    match = re.fullmatch(r"(?:UTC|GMT)?([+-])(\d{1,2})(?::?([0-5]\d))?", normalized)
    if match:
        sign, hours_text, minutes_text = match.groups()
        hours = int(hours_text)
        minutes = int(minutes_text or "00")
        total_minutes = hours * 60 + minutes
        if sign == "-":
            total_minutes = -total_minutes
        if total_minutes < -12 * 60 or total_minutes > 14 * 60:
            raise HTTPException(400, "UTC 时区偏移范围应在 UTC-12:00 到 UTC+14:00 之间")
        return timezone(timedelta(minutes=total_minutes)), _format_utc_offset(total_minutes)

    try:
        return ZoneInfo(raw), raw
    except Exception as exc:
        raise HTTPException(400, f"时区无效：{value}，请使用 UTC+08:00 这种格式") from exc


def _aim_provider_for_image(path: str) -> str:
    ext = Path(path).suffix.lower()
    if ext in {".e01", ".ex01", ".s01", ".l01"}:
        return "LibEwf"
    if ext in {".qcow", ".qcow2"}:
        return "LibQcow"
    if ext in {".aff", ".aff4"}:
        return "LibAFF4"
    if ext in {".vmdk", ".vhd", ".vhdx", ".vdi"}:
        return "DiscUtils"
    if ext in {".raw", ".img", ".dd", ".001"}:
        return "None"
    return "DiscUtils"


def _find_aim_disk_number() -> Optional[int]:
    if sys.platform != "win32":
        return None
    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-CimInstance Win32_DiskDrive | Where-Object {$_.Model -like '*Arsenal*'} | Select-Object -ExpandProperty Index | Select-Object -Last 1)",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=CREATE_NO_WINDOW,
        )
        for line in result.stdout.splitlines():
            value = line.strip()
            if value.isdigit():
                return int(value)
    except Exception:
        return None
    return None


def _aim_list_output(exe: Path) -> str:
    try:
        result = subprocess.run(
            [str(exe), "--list"],
            cwd=str(exe.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=CREATE_NO_WINDOW,
        )
        return (result.stdout or "") + (result.stderr or "")
    except Exception as exc:
        return f"AIM 列表读取失败：{exc}"


def _aim_devices_from_list_output(output: str) -> List[str]:
    devices: List[str] = []
    for match in re.findall(r"(?:\\\\\?\\)?PhysicalDrive\d+", output, flags=re.IGNORECASE):
        device = match
        if not device.startswith("\\\\?\\"):
            device = "\\\\?\\" + device
        if device not in devices:
            devices.append(device)
    for match in re.findall(r"\b\d{6}\b", output):
        if match not in devices:
            devices.append(match)
    return devices


def _aim_known_devices(exe: Optional[Path] = None) -> List[str]:
    devices: List[str] = []
    exe = exe or _find_aim_cli()
    if exe:
        for device in _aim_devices_from_list_output(_aim_list_output(exe)):
            if device not in devices:
                devices.append(device)
    if sys.platform == "win32":
        try:
            result = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "(Get-CimInstance Win32_DiskDrive | Where-Object {$_.Model -like '*Arsenal*' -or $_.Caption -like '*Arsenal*'} | Select-Object -ExpandProperty Index)",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                creationflags=CREATE_NO_WINDOW,
            )
            for line in result.stdout.splitlines():
                value = line.strip()
                if value.isdigit():
                    device = f"\\\\?\\PhysicalDrive{value}"
                    if device not in devices:
                        devices.append(device)
        except Exception:
            pass
    return devices


def _volumes_for_disk_number(disk_number: Optional[int]) -> List[Dict[str, Any]]:
    if disk_number is None or sys.platform != "win32":
        return []
    script = (
        f"$parts = Get-Disk -Number {disk_number} -ErrorAction SilentlyContinue | Get-Partition -ErrorAction SilentlyContinue; "
        "if (-not $parts) { @() | ConvertTo-Json -Compress; exit 0 } "
        "$parts | ForEach-Object { "
        "  $vol = $_ | Get-Volume -ErrorAction SilentlyContinue; "
        "  [PSCustomObject]@{ "
        "    DriveLetter = if ($_.DriveLetter) { $_.DriveLetter.ToString() + ':' } else { $null }; "
        "    PartitionNumber = $_.PartitionNumber; "
        "    Size = $_.Size; "
        "    Offset = $_.Offset; "
        "    Type = $_.Type; "
        "    VolumeLabel = if ($vol) { $vol.FileSystemLabel } else { $null }; "
        "    FileSystem = if ($vol) { $vol.FileSystem } else { $null } "
        "  } "
        "} | ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(
            _mountd_command(script),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=CREATE_NO_WINDOW,
        )
        raw = result.stdout.strip()
        if not raw or raw in {"null", "[]"}:
            return []
        data = json.loads(raw)
        return [data] if isinstance(data, dict) else data
    except Exception:
        return []


def _dismount_aim_device(device_path: str = "") -> tuple[bool, str]:
    exe = _find_aim_cli()
    if not exe:
        return False, "AIM 不存在，无法卸载"
    device = device_path
    if not device:
        devices = _aim_known_devices(exe)
        device = devices[-1] if devices else ""
    if not device:
        return True, "未检测到可卸载的 AIM 虚拟磁盘"
    try:
        result = subprocess.run(
            [str(exe), f"--dismount={device}", "--force"],
            cwd=str(exe.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            creationflags=CREATE_NO_WINDOW,
        )
        output = (result.stdout or "") + (result.stderr or "")
        return result.returncode == 0, output.strip() or f"AIM 返回码：{result.returncode}"
    except Exception as exc:
        return False, str(exc)


def _dismount_all_aim_devices() -> List[Dict[str, Any]]:
    exe = _find_aim_cli()
    if not exe:
        return [{"success": False, "device_path": "", "output": "AIM 不存在，无法卸载"}]

    devices: List[str] = []
    for mounted in list(_disk_mounts):
        device = (mounted.get("device_path") or "").strip()
        if device and device not in devices:
            devices.append(device)
    for device in _aim_known_devices(exe):
        if device and device not in devices:
            devices.append(device)

    if not devices:
        _disk_mounts.clear()
        return [{"success": True, "device_path": "", "output": "未检测到可卸载的 AIM 虚拟磁盘"}]

    results: List[Dict[str, Any]] = []
    for device in devices:
        ok, output = _dismount_aim_device(device)
        results.append({"success": ok, "device_path": device, "output": output})
    _disk_mounts.clear()
    return results


def _remove_aim_staging_for(entry: Optional[Dict[str, Any]]):
    if not entry or not entry.get("staged"):
        return
    mounted_source = entry.get("mounted_source_path") or ""
    if not mounted_source:
        return
    try:
        staged_path = Path(mounted_source).resolve()
        staging_root = AIM_STAGING_ROOT.resolve()
        for parent in [staged_path.parent, *staged_path.parents]:
            if parent.parent == staging_root:
                shutil.rmtree(parent, ignore_errors=True)
                return
    except Exception:
        return


def _mountd_command(script: str) -> List[str]:
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script]


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _windows_console_encoding() -> str:
    if sys.platform != "win32":
        return "utf-8"
    return locale.getpreferredencoding(False) or "mbcs"


def _is_process_elevated() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _has_aim_adapter() -> bool:
    if sys.platform != "win32":
        return False
    try:
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "$p = Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -like '*Arsenal*' -or $_.InstanceId -like '*Arsenal*' }; if ($p) { 'yes' }",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            creationflags=CREATE_NO_WINDOW,
        )
        return "yes" in result.stdout.lower()
    except Exception:
        return False


def _available_drive_letters() -> List[str]:
    if sys.platform != "win32":
        return []
    used = {letter.upper() for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{letter}:\\")}
    return [f"{letter}:" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if letter not in used]


def _format_command_for_display(parts: List[str]) -> str:
    return " ".join(f'"{p}"' if any(ch.isspace() for ch in p) else p for p in parts)


def _resolve_project_path(path: str) -> str:
    if not path:
        return ""
    candidate = Path(path)
    return str(candidate if candidate.is_absolute() else PROJECT_ROOT / candidate)


def _split_command_args(raw_args: str) -> List[str]:
    if not raw_args.strip():
        return []
    import shlex
    try:
        return [part.strip("\"'") for part in shlex.split(raw_args, posix=False)]
    except ValueError as exc:
        raise HTTPException(400, f"附加参数解析失败：{exc}") from exc


def _safe_image_ext(path: str, default: str = ".png") -> str:
    ext = os.path.splitext(path)[1].lower()
    return ext if ext in IMG_EXTS else default


def _get_image_dims(path: str):
    with Image.open(path) as img:
        return img.size


def _is_piece_size_valid(image_path: str, piece_size: int) -> bool:
    w, h = _get_image_dims(image_path)
    return w % piece_size == 0 and h % piece_size == 0


def _prepare_gaps_input(src_path: str, piece_size: Optional[int] = None) -> str:
    os.makedirs(GAPS_RUNTIME, exist_ok=True)
    temp_path = GAPS_RUNTIME / f"input_{uuid.uuid4().hex}{_safe_image_ext(src_path)}"
    if piece_size and not _is_piece_size_valid(src_path, piece_size):
        with Image.open(src_path) as img:
            w, h = img.size
            nw, nh = max(piece_size, (w // piece_size) * piece_size), max(piece_size, (h // piece_size) * piece_size)
            img.resize((nw, nh), Image.LANCZOS).save(temp_path)
    else:
        shutil.copyfile(src_path, temp_path)
    return str(temp_path)


def _prepare_gaps_output(output: str, default_ext: str) -> str:
    os.makedirs(GAPS_RUNTIME, exist_ok=True)
    return str(GAPS_RUNTIME / f"output_{uuid.uuid4().hex}{_safe_image_ext(output, default_ext)}")


def _cleanup_paths(*paths: str):
    for path in paths:
        if path and os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass


def _list_images(folder: str) -> List[str]:
    if not os.path.isdir(folder):
        return []
    return sorted(os.path.join(folder, name) for name in os.listdir(folder) if name.lower().endswith(IMG_EXTS))


def _sort_files(files: List[str], sort_mode: str = "name_asc") -> List[str]:
    if "desc" in sort_mode.lower() or "降" in sort_mode:
        return sorted(files, reverse=True)
    if "time" in sort_mode.lower() or "时间" in sort_mode:
        return sorted(files, key=lambda f: os.path.getmtime(f), reverse="desc" in sort_mode.lower() or "降" in sort_mode)
    return sorted(files)


def _fmt_size(size: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    value = float(size or 0)
    unit = 0
    while value >= 1024 and unit < len(units) - 1:
        value /= 1024
        unit += 1
    return f"{value:.0f} {units[unit]}" if unit == 0 else f"{value:.1f} {units[unit]}"


def _task_public(task: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in task.items() if k != "process"}


def _clean_console_output(text: str) -> str:
    if not text:
        return ""
    text = ANSI_OSC_RE.sub("", text)
    text = ANSI_ESCAPE_RE.sub("", text)
    text = text.replace("\x00", "")
    text = text.replace("\r\n", "\n")

    # CLI progress bars often redraw one terminal line with carriage returns.
    # A textarea cannot render that behavior, so keep the newest frame instead
    # of appending every colored redraw fragment.
    if "\r" in text:
        pieces = text.split("\r")
        prefix = ""
        if pieces[0].endswith("\n"):
            prefix = pieces[0]
        elif "\n" in pieces[0]:
            head, tail = pieces[0].rsplit("\n", 1)
            prefix = head + "\n"
            pieces[0] = tail
        latest = next((piece for piece in reversed(pieces) if piece.strip()), "")
        text = prefix + latest
        if latest and not latest.endswith("\n") and re.search(r"\d+(?:\.\d+)?\s*%", latest):
            text += "\n"

    # Handle terminal backspace updates without leaking control characters.
    while "\b" in text:
        text = re.sub(r".?\x08", "", text, count=1)

    simplified_lines: List[str] = []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\n")
        newline = "\n" if line.endswith("\n") else ""
        percent_matches = re.findall(r"\d+(?:\.\d+)?\s*%", body)
        progress_noise = sum(1 for ch in body if ch in "\ufffd█▓▒░▉▊▋▌▍▎▏■□#=-")
        progress_only = bool(re.fullmatch(r"[\s\ufffd█▓▒░▉▊▋▌▍▎▏■□#=\-]*\d+(?:\.\d+)?\s*%", body))
        if percent_matches and (progress_noise >= 6 or progress_only):
            simplified_lines.append(f"进度：{percent_matches[-1]}{newline}")
        else:
            simplified_lines.append(line)
    text = "".join(simplified_lines)
    return text


def _update_task(task_id: str, **patch):
    with _task_lock:
        task = _tasks.get(task_id)
        if task:
            task.update(patch)
            task["updated_at"] = time.time()


def _append_task(task_id: str, stream: str, text: str):
    text = _clean_console_output(text)
    if not text:
        return
    with _task_lock:
        task = _tasks.get(task_id)
        if not task:
            return
        task[stream] = (task.get(stream) or "") + text
        task["log"] = (task.get("log") or "") + ("" if stream == "stdout" else "[错误] ") + text
        task["log"] = task["log"][-200000:]
        task["updated_at"] = time.time()


def _read_stream(task_id: str, stream: str, pipe):
    try:
        for line in iter(pipe.readline, ""):
            _append_task(task_id, stream, line)
    finally:
        try:
            pipe.close()
        except Exception:
            pass


def _terminate_process(proc):
    if not proc or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()


def _run_process_task(task_id: str, cmd: List[str], cwd: str, timeout: int, on_success: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None, cleanup: Optional[Callable[[], None]] = None, env: Optional[Dict[str, str]] = None, output_encoding: str = "utf-8"):
    creationflags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
    proc = None
    readers = []
    try:
        _update_task(task_id, status="running", started_at=time.time())
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding=output_encoding, errors="replace", bufsize=1, creationflags=creationflags, env=env)
        _update_task(task_id, process=proc)
        for stream, pipe in (("stdout", proc.stdout), ("stderr", proc.stderr)):
            if pipe:
                t = threading.Thread(target=_read_stream, args=(task_id, stream, pipe), daemon=True)
                t.start()
                readers.append(t)
        deadline = time.time() + timeout
        while proc.poll() is None:
            with _task_lock:
                cancelled = bool((_tasks.get(task_id) or {}).get("cancel_requested"))
            if cancelled:
                _append_task(task_id, "stderr", "\n任务已停止：收到取消/卸载/关闭软件请求。\n")
                _terminate_process(proc)
                _update_task(task_id, status="cancelled")
                break
            if time.time() > deadline:
                _append_task(task_id, "stderr", f"\n命令执行超过 {timeout} 秒，已超时。\n")
                _terminate_process(proc)
                _update_task(task_id, status="timeout")
                break
            time.sleep(0.2)
        returncode = proc.wait()
        for t in readers:
            t.join(timeout=1)
        with _task_lock:
            status = (_tasks.get(task_id) or {}).get("status")
            task_snapshot = dict(_tasks.get(task_id) or {})
        patch = {"returncode": returncode, "process": None, "finished_at": time.time()}
        if status not in {"cancelled", "timeout"}:
            patch["status"] = "completed" if returncode == 0 else "failed"
            if returncode == 0 and on_success:
                patch.update(on_success(task_snapshot))
        _update_task(task_id, **patch)
    except Exception as exc:
        _append_task(task_id, "stderr", f"\n任务错误：{exc}\n")
        _update_task(task_id, status="failed", returncode=getattr(proc, "returncode", None), process=None, finished_at=time.time())
    finally:
        if cleanup:
            cleanup()


def _start_process_task(kind: str, cmd: List[str], cwd: str, timeout: int, display_command: str = "", output_dir: str = "", on_success: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None, cleanup: Optional[Callable[[], None]] = None, env: Optional[Dict[str, str]] = None, output_encoding: str = "utf-8"):
    task_id = uuid.uuid4().hex
    command = display_command or _format_command_for_display(cmd)
    task = {"task_id": task_id, "kind": kind, "status": "queued", "command": command, "cwd": cwd, "stdout": "", "stderr": "", "log": f"$ {command}\n", "returncode": None, "output_dir": output_dir, "output": "", "cancel_requested": False, "created_at": time.time(), "updated_at": time.time(), "process": None}
    with _task_lock:
        _tasks[task_id] = task
        _latest_task_by_kind[kind] = task_id
    threading.Thread(target=_run_process_task, args=(task_id, cmd, cwd, timeout, on_success, cleanup, env, output_encoding), daemon=True).start()
    return _task_public(task)


def _cancel_task(task_id: str):
    with _task_lock:
        task = _tasks.get(task_id)
        if not task:
            raise HTTPException(404, "任务不存在")
        task["cancel_requested"] = True
        proc = task.get("process")
    _terminate_process(proc)
    _update_task(task_id, cancel_requested=True)
    with _task_lock:
        return _task_public(_tasks[task_id])


def _is_local_port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def _local_lan_ips() -> List[str]:
    return [item["ip"] for item in _local_lan_ip_items()]


def _ip_in_private_lan(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return addr.is_private and not addr.is_link_local and not addr.is_loopback


def _classify_lan_ip(item: Dict[str, Any]) -> Dict[str, Any]:
    ip = str(item.get("ip") or "")
    alias = str(item.get("interface_alias") or "")
    desc = str(item.get("interface_description") or "")
    status = str(item.get("adapter_status") or "")
    gateway = str(item.get("gateway") or "")
    text = f"{alias} {desc}".lower()
    score = 0
    tags: List[str] = []
    category = "other"
    reason = "可作为连接候选，但需要确认两台电脑是否在同一网络。"

    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        item.update({"category": category, "score": -10, "tags": ["异常地址"], "reason": "IP 地址格式异常。", "recommended": False})
        return item

    if addr.is_loopback:
        category = "loopback"
        score = -20
        tags.append("本机回环")
        reason = "127.x 只能本机访问，不能发给其他电脑。"
    elif addr.is_link_local:
        category = "bad"
        score = -8
        tags.append("不推荐")
        reason = "169.254.x.x 是自动私有地址，通常表示没有正常拿到局域网地址。"
    elif "tailscale" in text:
        category = "mesh"
        score = 82
        tags.extend(["Tailscale", "跨局域网"])
        reason = "这是 Tailscale 虚拟组网地址，适合已加入同一 Tailnet 的用户跨局域网连接。"
    elif any(word in text for word in ["zerotier", "wireguard", "openvpn", "vpn"]):
        category = "mesh"
        score = 70
        tags.extend(["虚拟组网", "按需使用"])
        reason = "这是 VPN/虚拟组网地址，只有对方也在同一虚拟网络内才建议使用。"
    elif any(word in text for word in ["vmware", "virtualbox", "hyper-v", "vethernet", "docker", "wsl", "npcap", "loopback"]):
        category = "virtual"
        score = 35
        tags.append("虚拟网卡")
        reason = "这是虚拟网卡地址，一般不适合发给局域网其他电脑，除非你明确需要这个虚拟网络。"
    elif _ip_in_private_lan(ip):
        category = "lan"
        score = 75
        tags.append("局域网")
        reason = "这是私有局域网地址，通常适合发给同一路由器或同一交换网络内的用户。"
        if gateway:
            score += 12
            tags.append("有网关")
        if any(word in text for word in ["wi-fi", "wifi", "wlan", "wireless", "ethernet", "以太网", "无线"]):
            score += 8
            tags.append("物理网卡")
    else:
        category = "public"
        score = 20
        tags.append("公网/特殊地址")
        reason = "这不是常见内网地址，聊天工具通常不建议直接使用公网地址。"

    if status.lower() == "up":
        score += 5
        tags.append("已连接")
    elif status:
        score -= 15
        tags.append(status)

    item.update({
        "category": category,
        "score": score,
        "tags": list(dict.fromkeys(tags)),
        "reason": reason,
        "recommended": score >= 80,
    })
    return item


def _local_lan_ip_items() -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    seen: set[str] = set()

    if os.name == "nt":
        script = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Get-NetIPConfiguration | ForEach-Object {
  $adapter = Get-NetAdapter -InterfaceIndex $_.InterfaceIndex -ErrorAction SilentlyContinue
  foreach ($addr in $_.IPv4Address) {
    [PSCustomObject]@{
      ip = $addr.IPAddress
      prefix_length = $addr.PrefixLength
      interface_alias = $_.InterfaceAlias
      interface_description = $_.InterfaceDescription
      interface_index = $_.InterfaceIndex
      adapter_status = if ($adapter) { $adapter.Status } else { $null }
      gateway = if ($_.IPv4DefaultGateway) { ($_.IPv4DefaultGateway | Select-Object -First 1).NextHop } else { $null }
    }
  }
} | ConvertTo-Json -Compress -Depth 4
"""
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                creationflags=CREATE_NO_WINDOW,
            )
            if result.stdout.strip():
                parsed = json.loads(result.stdout)
                rows = parsed if isinstance(parsed, list) else [parsed]
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    ip = str(row.get("ip") or "")
                    if not ip or ip.startswith("127.") or ip in seen:
                        continue
                    seen.add(ip)
                    items.append(_classify_lan_ip(row))
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            pass

    fallback_ips: List[str] = []
    try:
        hostname = socket.gethostname()
        for item in socket.getaddrinfo(hostname, None, family=socket.AF_INET):
            ip = item[4][0]
            if ip and not ip.startswith("127.") and ip not in fallback_ips:
                fallback_ips.append(ip)
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127.") and ip not in fallback_ips:
                fallback_ips.insert(0, ip)
    except OSError:
        pass
    for ip in fallback_ips:
        if ip in seen:
            continue
        seen.add(ip)
        items.append(_classify_lan_ip({
            "ip": ip,
            "prefix_length": None,
            "interface_alias": "系统解析",
            "interface_description": "由主机名或默认路由检测到",
            "interface_index": None,
            "adapter_status": "",
            "gateway": "",
        }))
    items.sort(key=lambda row: int(row.get("score") or 0), reverse=True)
    if items and not any(item.get("recommended") for item in items):
        for item in items:
            if item.get("category") in {"lan", "mesh"}:
                item["recommended"] = True
                item["tags"] = list(dict.fromkeys([*(item.get("tags") or []), "推荐"]))
                break
    return items


def _chat_service_spec(kind: str) -> Dict[str, Any]:
    specs = {
        "group": {
            "label": "群聊",
            "port": 8765,
            "root": HXY_GROUP_CHAT_ROOT,
            "script": HXY_GROUP_CHAT_ROOT / "server" / "chat_server.py",
            "client": HXY_GROUP_CHAT_ROOT / "client" / "chat_client.html",
            "url": "ws://127.0.0.1:8765/ws",
        },
        "single": {
            "label": "单聊",
            "port": 8766,
            "root": HXY_SINGLE_CHAT_ROOT,
            "script": HXY_SINGLE_CHAT_ROOT / "server" / "signaling_server.py",
            "client": HXY_SINGLE_CHAT_ROOT / "client" / "client.html",
            "url": "ws://127.0.0.1:8766/signal",
        },
    }
    spec = specs.get(kind)
    if not spec:
        raise HTTPException(404, "聊天工具不存在")
    return spec


def _chat_service_status(kind: str) -> Dict[str, Any]:
    spec = _chat_service_spec(kind)
    proc = _chat_processes.get(kind)
    process_running = bool(proc and proc.poll() is None)
    port_running = _is_local_port_open(int(spec["port"]))
    return {
        "kind": kind,
        "label": spec["label"],
        "port": spec["port"],
        "url": spec["url"],
        "root": str(spec["root"]),
        "available": spec["script"].is_file() and spec["client"].is_file(),
        "running": process_running or port_running,
        "owned": process_running,
        "external": port_running and not process_running,
    }


def _start_chat_service(kind: str) -> Dict[str, Any]:
    spec = _chat_service_spec(kind)
    if not spec["script"].is_file():
        raise HTTPException(500, f"{spec['label']}服务不存在：{spec['script']}")
    if not spec["client"].is_file():
        raise HTTPException(500, f"{spec['label']}页面不存在：{spec['client']}")

    proc = _chat_processes.get(kind)
    if proc and proc.poll() is None:
        return {**_chat_service_status(kind), "message": "服务已在运行"}
    if _is_local_port_open(int(spec["port"])):
        return {**_chat_service_status(kind), "message": f"端口 {spec['port']} 已有服务在运行"}

    creationflags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        [PYTHON_EXE, str(spec["script"])],
        cwd=str(spec["script"].parent),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    _chat_processes[kind] = proc

    deadline = time.time() + 8
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        if _is_local_port_open(int(spec["port"])):
            break
        time.sleep(0.2)
    return {**_chat_service_status(kind), "message": "服务启动完成"}


def _stop_chat_services() -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for kind, proc in list(_chat_processes.items()):
        if proc and proc.poll() is None:
            _terminate_process(proc)
            results.append({"kind": kind, "status": "stopped"})
        else:
            results.append({"kind": kind, "status": "not_running"})
        _chat_processes.pop(kind, None)
    if not results:
        return [{"status": "completed", "message": "没有正在运行的 HXY_Chat 服务"}]
    return results


def _cleanup_runtime_resources_sync() -> Dict[str, Any]:
    aim_results = _dismount_all_aim_devices()
    try:
        _stop_everything_instance()
        everything_result = "已关闭"
    except Exception as exc:
        everything_result = f"清理失败：{exc}"
    chat_results = _stop_chat_services()
    return {
        "aim": aim_results,
        "everything": everything_result,
        "hxy_chat": chat_results,
    }


@app.get("/api/tasks/{task_id}")
def task_status(task_id: str):
    with _task_lock:
        task = _tasks.get(task_id)
        if not task:
            raise HTTPException(404, "任务不存在")
        return _task_public(task)


@app.post("/api/tasks/{task_id}/cancel")
def task_cancel(task_id: str):
    return _cancel_task(task_id)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "message": "HXY 后端运行中"}


@app.options("/mcp")
def mcp_http_options():
    return Response(
        status_code=204,
        headers={
            "Allow": "GET, POST, OPTIONS",
            "Cache-Control": "no-store",
        },
    )


@app.get("/mcp")
def mcp_http_info():
    return {
        "name": "hxy-mcp-service",
        "transport": "streamable-http",
        "endpoint": "/mcp",
        "methods": ["POST"],
        "note": "向本端点 POST MCP JSON-RPC 消息；GUI 与 MCP 共用当前 FastAPI 后端。",
    }


@app.post("/mcp")
async def mcp_http_endpoint(request: Request):
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}},
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )

    from mcp_server import handle_jsonrpc_payload

    result = await run_in_threadpool(handle_jsonrpc_payload, payload)
    if result is None:
        return Response(status_code=202, headers={"Cache-Control": "no-store"})
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@app.on_event("shutdown")
def shutdown_cleanup():
    # Both ASGI shutdown and atexit run this hook. Imports and unused tools
    # must not launch external CLIs, enumerate disks or stop another session.
    global _everything_process
    process, _everything_process = _everything_process, None
    if process is not None and process.poll() is None:
        _stop_everything_instance()
    _stop_chat_services()
    while _disk_mounts:
        entry = _disk_mounts.pop()
        device = entry.get("device_path")
        if device:
            _dismount_aim_device(device)


atexit.register(shutdown_cleanup)


@app.get("/api/nav")
def get_nav():
    return [
        {"id": "home", "label": "首页", "icon": "home"},
        {"id": "cat-a", "label": "工具箱", "icon": "folder", "badge": 12},
        {"id": "cat-d", "label": "磁盘与文件系统", "icon": "database", "badge": 1},
        {"id": "global-search", "label": "全局搜索", "icon": "search"},
        {"id": "cat-f", "label": "笔记本", "icon": "notebook", "badge": 1},
        {"id": "cat-g", "label": "HXY_Chat", "icon": "chat", "badge": 2},
        {"id": "cat-ai", "label": "AI", "icon": "sparkles", "badge": 1},
        {"id": "cat-c", "label": "更多项目", "icon": "question"},
    ]


@app.get("/api/tools")
def get_tools(category: str = ""):
    all_tools = [
        {"id": 1, "name": "全流程拼图", "desc": "智能碎块还原、批量拼接、正方形转换与拼图排序。", "icon": "puzzle", "tag": "工具箱", "category": "cat-a"},
        {"id": 9, "name": "LSB 提取", "desc": "从图片 RGB/RGBA 通道低位提取隐写数据，输出预览与文件。", "icon": "binary", "tag": "工具箱", "category": "cat-a"},
        {"id": 25, "name": "零宽字符四进制隐写", "desc": "统计零宽字符，自动识别四进制映射，支持本地加密、解密和结果导出。", "icon": "binary", "tag": "工具箱", "category": "cat-a"},
        {"id": 26, "name": "经纬度定位", "desc": "输入经纬度，本地反查中国省、市，覆盖大陆、香港、澳门、台湾。", "icon": "map-pin", "tag": "工具箱", "category": "cat-a"},
        {"id": 27, "name": "中英翻译", "desc": "内置 Hy-MT2 离线翻译模型，支持中英文双向互译。", "icon": "languages", "tag": "工具箱", "category": "cat-a"},
        {"id": 10, "name": "图片长宽修复", "desc": "PNG 直接修复 IHDR；JPG 可修改 SOF 宽高字段。", "icon": "image", "tag": "工具箱", "category": "cat-a"},
        {"id": 11, "name": "时间戳转换", "desc": "Unix、Windows FILETIME、Chrome/WebKit 与 ISO 时间互转。", "icon": "clock", "tag": "工具箱", "category": "cat-a"},
        {"id": 13, "name": "二维码与OCR识别", "desc": "识别图片中的二维码、条码和文字内容，支持常见图片格式。", "icon": "scan", "tag": "工具箱", "category": "cat-a"},
        {"id": 14, "name": "EXIF 信息查看", "desc": "调用内置 ExifTool 读取图片、文档和媒体文件元数据。", "icon": "metadata", "tag": "工具箱", "category": "cat-a"},
        {"id": 24, "name": "2048 助记词大全与自动补全", "desc": "输入钱包助记词残缺单词，本地 BIP39 2048 英文词表自动补全。", "icon": "key", "tag": "工具箱", "category": "cat-a"},
        {"id": 15, "name": "双图组合", "desc": "两张图片左右/上下拼接、透明叠加或差异对比，输出组合图。", "icon": "image", "tag": "工具箱", "category": "cat-a"},
        {"id": 16, "name": "GIF 动图分解", "desc": "把 GIF 按帧导出为 PNG/WebP/JPG，并生成帧清单报告。", "icon": "image", "tag": "工具箱", "category": "cat-a"},
        {"id": 5, "name": "AIM 镜像挂载", "desc": "调用内置 Arsenal Image Mounter 挂载 E01、RAW、VMDK、VHDX 等镜像。", "icon": "disk", "tag": "磁盘与文件系统", "category": "cat-d"},
        {"id": 6, "name": "做题笔记", "desc": "本地 Markdown 笔记、双向链接和关系图谱。", "icon": "notebook", "tag": "笔记", "category": "cat-f"},
        {"id": 7, "name": "群聊", "desc": "内置 WebSocket 群聊服务，适合局域网多人实时文字交流。", "icon": "chat", "tag": "HXY_Chat", "category": "cat-g"},
        {"id": 8, "name": "单聊", "desc": "内置 WebRTC 单聊工具，通过本地信令服务建立点对点会话。", "icon": "message", "tag": "HXY_Chat", "category": "cat-g"},
        {"id": 22, "name": "MCP 服务", "desc": "自动生成 Codex、Cline、Claude Desktop 可复制的 MCP 配置，并提供 HXY 工具调用桥接说明。", "icon": "plug", "tag": "AI", "category": "cat-ai"},
    ]
    if not category or category == "home":
        return all_tools
    return [t for t in all_tools if t.get("category") == category]


@app.get("/api/mcp-service/config")
def get_mcp_service_config():
    from mcp_config_helper import build_mcp_config, build_mcp_http_config, render_copy_text

    config = build_mcp_config()
    http_config = build_mcp_http_config()
    http_url = http_config["mcpServers"]["hxy-mcp-http"]["url"]
    return {
        "config": config,
        "stdioConfig": config,
        "httpConfig": http_config,
        "httpUrl": http_url,
        "json": json.dumps(config, ensure_ascii=False, indent=2),
        "stdioJson": json.dumps(config, ensure_ascii=False, indent=2),
        "httpJson": json.dumps(http_config, ensure_ascii=False, indent=2),
        "text": render_copy_text(False),
    }


@app.get("/api/mcp/config")
def get_mcp_config_alias():
    return get_mcp_service_config()


class ConfigUpdate(BaseModel):
    font_size: Optional[int] = None
    theme: Optional[str] = None
    language: Optional[str] = None
    home_background_image: Optional[str] = None
    home_background_opacity: Optional[int] = None
    aim_cli_path: Optional[str] = None


class NotebookSaveRequest(BaseModel):
    path: str
    content: str
    expected_modified_ns: int = 0
    force: bool = False


class NotebookCreateRequest(BaseModel):
    parent: str = ""
    name: str
    type: str = "file"


class NotebookOpenFolderRequest(BaseModel):
    path: str


class NotebookDeleteRequest(BaseModel):
    path: str


class NotebookMoveRequest(BaseModel):
    source: str
    target_folder: str = ""


class NotebookRenameRequest(BaseModel):
    path: str
    name: str


class LSBExtractRequest(BaseModel):
    image_path: str
    channels: str = "rgb"
    bit: int = 0
    order: str = "lsb"
    reverse: bool = False
    max_bytes: int = 4096
    output_name: str = "lsb_extract.bin"
    output_dir: str = ""


class LSBPreviewRequest(BaseModel):
    image_path: str
    channels: str = "r"
    bit: int = 0
    order: str = "lsb"


class ImageDimensionInspectRequest(BaseModel):
    image_path: str


class ImageDimensionRepairRequest(BaseModel):
    image_path: str
    width: int
    height: int
    output_path: str = ""


class ImageCombineRequest(BaseModel):
    image_a: str
    image_b: str
    mode: str = "horizontal"
    align: str = "center"
    background: str = "#000000"
    alpha: float = 0.5
    seed: int = 20160930
    old_seed: bool = False
    watermark_width: int = 0
    watermark_height: int = 0
    interleave_size: int = 1
    output_path: str = ""


class GifExtractRequest(BaseModel):
    gif_path: str
    output_dir: str = ""
    prefix: str = "frame"
    format: str = "png"
    every_n: int = 1
    max_frames: int = 0


class GlobalFileSearchRequest(BaseModel):
    root_path: str = ""
    query: str = ""
    extensions: str = ""
    include_files: bool = True
    include_dirs: bool = True
    case_sensitive: bool = False
    max_results: int = 500
    max_depth: int = 0
    min_size: int = 0
    max_size: int = 0


class GlobalEverythingRefreshRequest(BaseModel):
    root_path: str = "__ALL_DRIVES__"


class GlobalFileOpenRequest(BaseModel):
    path: str
    mode: str = "reveal"


class OpenUrlRequest(BaseModel):
    url: str


class TimestampConvertRequest(BaseModel):
    value: str
    input_type: str = "auto"
    timezone_name: str = "UTC+08:00"


class ExifInspectRequest(BaseModel):
    file_path: str


class OcrBarcodeRequest(BaseModel):
    image_path: str
    recognize_codes: bool = True
    recognize_text: bool = True


class TranslateRequest(BaseModel):
    text: str
    direction: str = "en2zh"


class TranslateExportRequest(BaseModel):
    text: str


@app.get("/api/config")
def get_config():
    return load_config()


@app.post("/api/config")
def update_config(data: ConfigUpdate):
    config = load_config()
    patch = data.model_dump(exclude_none=True)
    if "font_size" in patch:
        patch["font_size"] = max(10, min(24, int(patch["font_size"])))
    if "theme" in patch and patch["theme"] not in {"light", "dark"}:
        patch["theme"] = DEFAULT_CONFIG["theme"]
    if "home_background_opacity" in patch:
        patch["home_background_opacity"] = max(0, min(100, int(patch["home_background_opacity"])))
    if "home_background_image" in patch:
        patch["home_background_image"] = str(patch["home_background_image"]).strip()
    if patch.get("aim_cli_path"):
        candidate = Path(patch["aim_cli_path"])
        if candidate.name.lower() != "aim_cli.exe" or not candidate.is_absolute() or not candidate.is_file():
            raise HTTPException(400, "请选择已安装的 aim_cli.exe")
        patch["aim_cli_path"] = str(candidate.resolve())
    config.update(patch)
    save_config(config)
    return {"status": "success", "config": config}


@app.get("/api/notebook/status")
def notebook_status():
    root = _ensure_notebook_ready()
    return {
        "root": str(NOTEBOOK_ROOT),
        "vault": str(root),
        "name": root.name,
        "editor": "markdown",
        "message": "做题笔记已就绪",
    }


@app.post("/api/notebook/open-folder")
def notebook_open_folder(data: NotebookOpenFolderRequest):
    raw_path = data.path.strip().strip('"')
    if not raw_path:
        raise HTTPException(400, "请选择笔记文件夹")
    root = Path(raw_path).expanduser()
    if not root.exists() or not root.is_dir():
        raise HTTPException(400, "笔记文件夹不存在")
    root = root.resolve()
    config = load_config()
    config["notebook_root"] = str(root)
    save_config(config)
    tree = _notebook_tree(root, root)
    return {"status": "success", "vault": str(root), "name": root.name, "tree": tree}


@app.get("/api/notebook/tree")
def notebook_tree():
    root = _ensure_notebook_ready()
    return _notebook_tree(root, root)


@app.get("/api/notebook/read")
def notebook_read(path: str = ""):
    target = _notebook_path(path)
    if not target.is_file() or target.suffix.lower() not in NOTEBOOK_TEXT_SUFFIXES:
        raise HTTPException(404, "笔记文件不存在")
    stat = target.stat()
    content, encoding = _read_notebook_text(target)
    return {
        "path": _notebook_rel(target),
        "content": content,
        "encoding": encoding,
        "modified_ns": stat.st_mtime_ns,
        "revision": str(stat.st_mtime_ns),
        "size": stat.st_size,
    }


@app.get("/api/notebook/index")
def notebook_index():
    root = _ensure_notebook_ready()
    notes = {}
    for node in _note_files(root):
        try:
            notes[node["path"]] = _indexed_note(root / node["path"], node["modified_ns"], node["size"])
        except (HTTPException, OSError):
            continue
    return notes


@app.get("/api/notebook/image")
def notebook_image(path: str):
    if Path(path).drive or path.startswith(("/", "\\")) or ":" in path:
        raise HTTPException(400, "仅支持库内相对路径")
    target = _notebook_path(path)
    if not target.is_file() or target.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        raise HTTPException(404, "找不到图片")
    return FileResponse(target, headers={"X-Content-Type-Options": "nosniff"})


@app.post("/api/notebook/paste")
async def notebook_paste(request: Request, parent: str = ""):
    directory = _notebook_path(parent)
    if not directory.is_dir():
        raise HTTPException(404, "笔记目录不存在")
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > 20 * 1024 * 1024:
            raise HTTPException(413, "粘贴图片不能超过 20 MB")
        payload.extend(chunk)
    try:
        with Image.open(io.BytesIO(payload), formats=["PNG", "JPEG", "GIF", "WEBP"]) as image:
            suffix = image.format.lower()
            image.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, "无效的图片") from exc
    target = directory / f"image-{uuid.uuid4().hex}.{suffix}"
    with target.open("xb") as output:
        output.write(payload)
    return {"name": target.name}


@app.get("/api/notebook/search")
def notebook_search(q: str = ""):
    root = _ensure_notebook_ready()
    keyword = q.strip().lower()
    if not keyword:
        return {"query": q, "results": []}
    results = []
    for node in _note_files(root):
        path = root / node["path"]
        try:
            text, _encoding = _read_notebook_text(path)
        except HTTPException:
            continue
        haystack = f"{path.name}\n{text}".lower()
        if keyword not in haystack:
            continue
        lines = text.splitlines()
        hit_line = next((line.strip() for line in lines if keyword in line.lower()), path.name)
        results.append({"path": node["path"], "name": path.name, "preview": hit_line[:120]})
        if len(results) == 100:
            break
    return {"query": q, "results": results}


@app.post("/api/notebook/save")
def notebook_save(data: NotebookSaveRequest):
    target = _notebook_path(data.path)
    if target.suffix.lower() not in NOTEBOOK_TEXT_SUFFIXES:
        raise HTTPException(400, "只允许保存笔记文本文件")
    if not target.is_file():
        raise HTTPException(404, "笔记文件不存在")
    with _NOTE_SAVE_LOCK:
        temporary = target.with_name(f".{uuid.uuid4().hex}.tmp")
        try:
            temporary.write_text(data.content, encoding="utf-8")
            if data.expected_modified_ns and target.stat().st_mtime_ns != data.expected_modified_ns and not data.force:
                raise HTTPException(409, "文件已被其他程序修改，请重新加载后再保存，或确认覆盖")
            temporary.replace(target)
            stat = target.stat()
        finally:
            temporary.unlink(missing_ok=True)
    return {
        "status": "success",
        "path": _notebook_rel(target),
        "modified_ns": stat.st_mtime_ns,
        "revision": str(stat.st_mtime_ns),
        "size": stat.st_size,
        "metadata": _note_metadata(data.content),
    }


@app.post("/api/notebook/create")
def notebook_create(data: NotebookCreateRequest):
    item_type = "folder" if data.type == "folder" else "file"
    name = _notebook_clean_name(data.name, ".md" if item_type == "file" else "")
    parent = _notebook_path(data.parent)
    if not parent.exists() or not parent.is_dir():
        raise HTTPException(400, "父目录不存在")
    target = _notebook_path(f"{data.parent.rstrip('/')}/{name}" if data.parent else name)
    if target.exists():
        raise HTTPException(400, "同名文件或文件夹已存在")
    if item_type == "folder":
        target.mkdir(parents=False, exist_ok=False)
    else:
        target.touch(exist_ok=False)
    return {"status": "success", "path": _notebook_rel(target)}


@app.post("/api/notebook/rename")
def notebook_rename(data: NotebookRenameRequest):
    source = _notebook_path(data.path)
    if not source.exists() or source == _ensure_notebook_ready():
        raise HTTPException(404, "文件或文件夹不存在")
    default_suffix = "" if source.is_dir() else source.suffix.lower()
    name = _notebook_clean_name(data.name, default_suffix)
    destination = source.parent / name
    if destination == source:
        return {"status": "success", "path": _notebook_rel(source)}
    if destination.exists():
        raise HTTPException(400, "同名文件或文件夹已存在")
    source.rename(destination)
    return {"status": "success", "path": _notebook_rel(destination)}


@app.post("/api/notebook/delete")
def notebook_delete(data: NotebookDeleteRequest):
    target = _notebook_path(data.path)
    if target == _ensure_notebook_ready():
        raise HTTPException(400, "不能删除默认笔记库")
    if not target.exists():
        raise HTTPException(404, "笔记不存在")
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return {"status": "success"}


@app.post("/api/notebook/move")
def notebook_move(data: NotebookMoveRequest):
    source = _notebook_path(data.source)
    target_folder = _notebook_path(data.target_folder)
    if not source.exists():
        raise HTTPException(404, "源文件不存在")
    if not target_folder.exists() or not target_folder.is_dir():
        raise HTTPException(400, "目标文件夹不存在")
    if source == _ensure_notebook_ready():
        raise HTTPException(400, "不能移动默认笔记库")
    if source.is_dir() and (target_folder == source or source in target_folder.parents):
        raise HTTPException(400, "不能把文件夹移动到自身内部")
    destination = target_folder / source.name
    if destination.exists():
        stem, suffix = destination.stem, destination.suffix
        index = 1
        while destination.exists():
            destination = target_folder / f"{stem}_{index}{suffix}"
            index += 1
    shutil.move(str(source), str(destination))
    return {"status": "success", "path": _notebook_rel(destination)}


@app.get("/api/images/list")
def images_list(folder: str = "", limit: int = 0):
    if not folder:
        raise HTTPException(400, "请先选择图片文件夹")
    files = _list_images(folder)
    shown = files[:limit] if limit > 0 else files
    return {"folder": folder, "count": len(files), "files": [os.path.basename(f) for f in shown], "full_paths": shown}


@app.get("/api/wallpapers")
def wallpapers_list():
    wallpapers: List[Dict[str, Any]] = []
    if WALLPAPER_ALBUM_ROOT.exists():
        for path in sorted(WALLPAPER_ALBUM_ROOT.iterdir(), key=lambda item: item.name.lower()):
            if not path.is_file() or path.suffix.lower() not in WALLPAPER_EXTS:
                continue
            wallpapers.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "extension": path.suffix.lower(),
                    "size": path.stat().st_size,
                }
            )
    return {"folder": str(WALLPAPER_ALBUM_ROOT), "count": len(wallpapers), "wallpapers": wallpapers}


@app.get("/api/about/images")
def about_images_list():
    images: List[Dict[str, Any]] = []
    if ABOUT_IMAGE_ROOT.exists():
        for path in sorted(ABOUT_IMAGE_ROOT.iterdir(), key=lambda item: item.name.lower()):
            if not path.is_file() or path.suffix.lower() not in WEB_IMAGE_EXTS:
                continue
            images.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "extension": path.suffix.lower(),
                    "size": path.stat().st_size,
                }
            )
    return {"folder": str(ABOUT_IMAGE_ROOT), "count": len(images), "images": images}


def _image_media_type(path: str) -> Optional[str]:
    ext = Path(path).suffix.lower()
    if ext in {".heic", ".heif"}:
        return "image/heic"
    if ext == ".avif":
        return "image/avif"
    if ext == ".webp":
        return "image/webp"
    if ext == ".ico":
        return "image/x-icon"
    return mimetypes.guess_type(path)[0]


def _iter_builtin_image_paths() -> List[Path]:
    paths: List[Path] = []
    for root, extensions in ((WALLPAPER_ALBUM_ROOT, WALLPAPER_EXTS), (ABOUT_IMAGE_ROOT, WEB_IMAGE_EXTS)):
        if not root.exists():
            continue
        for item in root.iterdir():
            if item.is_file() and item.suffix.lower() in extensions:
                paths.append(item)
    return paths


def _resolve_image_path(path: str) -> Optional[Path]:
    raw = str(path or "").strip()
    if not raw:
        return None
    if os.path.isfile(raw):
        return Path(raw)

    requested = Path(raw)
    requested_name = requested.name.lower()
    candidates = _iter_builtin_image_paths()
    exact = [item for item in candidates if item.name.lower() == requested_name]
    if len(exact) == 1:
        return exact[0]

    requested_suffix = requested.suffix.lower()
    number_tokens = sorted(set(re.findall(r"\d{4}|\d+", raw)))
    if requested_suffix and number_tokens:
        fuzzy = [
            item
            for item in candidates
            if item.suffix.lower() == requested_suffix and all(token in item.name for token in number_tokens)
        ]
        if len(fuzzy) == 1:
            return fuzzy[0]
    return None


@app.get("/api/images/preview")
def image_preview(path: str):
    image_path = _resolve_image_path(path)
    if image_path is None:
        raise HTTPException(404, "图片不存在")
    return FileResponse(image_path, media_type=_image_media_type(str(image_path)))


@app.get("/api/images/thumbnail")
def image_thumbnail(path: str, width: int = 320, height: int = 180):
    image_path = _resolve_image_path(path)
    if image_path is None:
        raise HTTPException(404, "图片不存在")
    width = max(64, min(1200, int(width or 320)))
    height = max(64, min(1200, int(height or 180)))
    source = image_path
    try:
        stat = source.stat()
        digest = hashlib.sha256(
            f"{source.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|{width}x{height}".encode("utf-8")
        ).hexdigest()[:24]
        output = IMAGE_THUMBNAIL_ROOT / f"{digest}.webp"
        if not output.exists():
            IMAGE_THUMBNAIL_ROOT.mkdir(parents=True, exist_ok=True)
            with Image.open(source) as image:
                image = ImageOps.exif_transpose(image)
                image.thumbnail((width, height), Image.Resampling.LANCZOS)
                if image.mode not in {"RGB", "RGBA"}:
                    image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                image.save(output, format="WEBP", quality=78, method=4)
        return FileResponse(output, media_type="image/webp")
    except Exception:
        return FileResponse(path, media_type=_image_media_type(path))


@app.get("/api/files/search/roots")
def file_search_roots():
    return {"roots": _search_roots()}


@app.get("/api/files/search/index/status")
def file_search_index_status():
    return _everything_index_stats()


@app.post("/api/files/search/index/rebuild")
def file_search_index_rebuild(req: GlobalEverythingRefreshRequest):
    return _everything_index_stats(ensure=True)


@app.post("/api/files/search")
def file_search(req: GlobalFileSearchRequest):
    return _file_search(req)


@app.post("/api/files/open")
def file_open(req: GlobalFileOpenRequest):
    target = Path(_resolve_project_path(req.path.strip()))
    if not target.exists():
        raise HTTPException(404, "路径不存在")
    mode = (req.mode or "reveal").lower()
    try:
        if sys.platform == "win32":
            if mode == "open":
                os.startfile(str(target))  # type: ignore[attr-defined]
            elif target.is_dir():
                subprocess.Popen(["explorer.exe", str(target)], creationflags=CREATE_NO_WINDOW)
            else:
                subprocess.Popen(["explorer.exe", f"/select,{target}"], creationflags=CREATE_NO_WINDOW)
        elif sys.platform == "darwin":
            cmd = ["open", str(target if mode == "open" else target.parent)]
            subprocess.Popen(cmd)
        else:
            cmd = ["xdg-open", str(target if mode == "open" or target.is_dir() else target.parent)]
            subprocess.Popen(cmd)
    except Exception as exc:
        raise HTTPException(500, f"打开失败：{exc}") from exc
    return {"status": "opened", "path": str(target), "mode": mode}


@app.post("/api/open-url")
def open_url(req: OpenUrlRequest):
    url = req.url.strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        raise HTTPException(400, "只允许打开 http/https 链接")
    try:
        opened = webbrowser.open(url, new=2)
    except Exception as exc:
        raise HTTPException(500, f"打开浏览器失败：{exc}") from exc
    return {"status": "opened" if opened else "requested", "url": url}


@app.post("/api/toolbox/lsb/extract")
def toolbox_lsb_extract(req: LSBExtractRequest):
    if not os.path.isfile(req.image_path):
        raise HTTPException(400, "图片不存在")
    if req.output_dir.strip():
        output_dir = Path(_resolve_project_path(req.output_dir.strip()))
        output_dir.mkdir(parents=True, exist_ok=True)
        if not output_dir.is_dir():
            raise HTTPException(400, "导出目录无效")
        output = output_dir / _safe_toolbox_filename(req.output_name, "lsb_extract.bin")
    else:
        output = _toolbox_output_path(req.output_name, "lsb_extract.bin")
    bit = 7 - req.bit if req.order.lower() == "msb" else req.bit
    payload = _extract_lsb_bytes(req.image_path, req.channels, bit, req.max_bytes, req.reverse)
    output.write_bytes(payload)
    preview = _decode_bytes_preview(payload)
    return {
        "status": "completed",
        "source": req.image_path,
        "channels": req.channels,
        "bit": bit,
        "order": req.order,
        "reverse": req.reverse,
        "output": str(output),
        **preview,
    }


@app.post("/api/toolbox/lsb/plane")
def toolbox_lsb_plane(req: LSBPreviewRequest):
    if not os.path.isfile(req.image_path):
        raise HTTPException(400, "图片不存在")
    return Response(plane_png(req.image_path, req.channels, req.bit, req.order), media_type="image/png")


@app.post("/api/toolbox/lsb/preview")
def toolbox_lsb_preview(req: LSBPreviewRequest):
    if not os.path.isfile(req.image_path):
        raise HTTPException(400, "图片不存在")
    preview_path = _render_lsb_plane_preview(req.image_path, req.channels, req.bit, req.order)
    return {
        "status": "completed",
        "source": req.image_path,
        "channels": req.channels,
        "bit": req.bit,
        "order": req.order,
        "preview": preview_path,
    }


@app.post("/api/toolbox/image-dimensions/inspect")
def toolbox_image_dimensions_inspect(req: ImageDimensionInspectRequest):
    if not os.path.isfile(req.image_path):
        raise HTTPException(400, "图片不存在")
    info = _image_dimensions_inspection(req.image_path)
    return {
        "status": "completed",
        "path": req.image_path,
        "size": os.path.getsize(req.image_path),
        **info,
    }


@app.post("/api/toolbox/image-dimensions/repair")
def toolbox_image_dimensions_repair(req: ImageDimensionRepairRequest):
    if not os.path.isfile(req.image_path):
        raise HTTPException(400, "图片不存在")
    if req.width <= 0 or req.height <= 0:
        raise HTTPException(400, "宽度和高度必须大于 0")
    before = _image_header_dimensions(req.image_path)
    ext = Path(req.image_path).suffix.lower()
    output = req.output_path.strip() or _default_toolbox_output(req.image_path, "_fixed")
    if ext == ".png":
        method = _patch_png_dimensions(req.image_path, output, req.width, req.height)
        note = "PNG 只修改 IHDR 宽高并重算 CRC，不重编码图片数据。"
    elif ext in {".jpg", ".jpeg"}:
        method = _patch_jpeg_dimensions(req.image_path, output, req.width, req.height)
        note = "JPG/JPEG 只修改 SOF 宽高字段，不重编码图片数据；如果压缩数据本身不匹配，查看器可能仍无法正常解码。"
    else:
        with Image.open(req.image_path) as img:
            Path(output).parent.mkdir(parents=True, exist_ok=True)
            img.resize((req.width, req.height), Image.LANCZOS).save(output)
        method = "pillow_resize"
        note = "非 PNG/JPG 使用 Pillow 重新采样保存，会改变像素数据。"
    after = _image_header_dimensions(output)
    return {
        "status": "completed",
        "input": req.image_path,
        "output": output,
        "method": method,
        "note": note,
        "before": before,
        "after": after,
    }


@app.post("/api/toolbox/image-combine/run")
def toolbox_image_combine_run(req: ImageCombineRequest):
    mode = (req.mode or "horizontal").lower()
    supported_modes = {
        "horizontal", "vertical", "overlay", "difference",
        "bit-xor", "bit-and", "bit-or", "bit-add", "bit-subtract",
        "interleave-row", "interleave-column", "interleave-checker",
        "channel-mix", "blind-encode", "blind-decode",
    }
    if mode not in supported_modes:
        raise HTTPException(400, "组合模式不支持")
    if mode == "blind-encode":
        return _blind_watermark_encode(req)
    if mode == "blind-decode":
        return _blind_watermark_decode(req)
    image_a = _open_rgba_image(req.image_a)
    image_b = _open_rgba_image(req.image_b)
    background = _parse_rgb_color(req.background)
    alpha = max(0.0, min(1.0, float(req.alpha)))
    try:
        if mode == "horizontal":
            width = image_a.width + image_b.width
            height = max(image_a.height, image_b.height)
            canvas = Image.new("RGBA", (width, height), background)
            _paste_aligned(canvas, image_a, 0, 0, image_a.width, height, req.align)
            _paste_aligned(canvas, image_b, image_a.width, 0, image_b.width, height, req.align)
            note = "左右拼接，保留两张图原始尺寸。"
        elif mode == "vertical":
            width = max(image_a.width, image_b.width)
            height = image_a.height + image_b.height
            canvas = Image.new("RGBA", (width, height), background)
            _paste_aligned(canvas, image_a, 0, 0, width, image_a.height, req.align)
            _paste_aligned(canvas, image_b, 0, image_a.height, width, image_b.height, req.align)
            note = "上下拼接，保留两张图原始尺寸。"
        elif mode == "difference":
            image_b_fit = _fit_second_image(image_a, image_b)
            canvas = ImageChops.difference(image_a.convert("RGB"), image_b_fit.convert("RGB")).convert("RGBA")
            note = "差异图：第二张图会缩放到第一张图尺寸后做像素差。"
        elif mode == "overlay":
            image_b_fit = _fit_second_image(image_a, image_b)
            canvas = Image.blend(image_a, image_b_fit, alpha)
            note = "透明叠加：第二张图会缩放到第一张图尺寸后按透明度混合。"
        else:
            canvas, note = _dual_bitwise_or_interleave(req, image_a, image_b, mode)
    finally:
        image_a.close()
        image_b.close()

    output = req.output_path.strip() or str(TOOLBOX_OUTPUT / "image_combine" / "combined.png")
    output_path = Path(_resolve_project_path(output))
    if not output_path.suffix:
        output_path = output_path.with_suffix(".png")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    save_image = canvas
    if output_path.suffix.lower() in {".jpg", ".jpeg"}:
        save_image = canvas.convert("RGB")
        save_image.save(output_path, quality=95)
    elif output_path.suffix.lower() == ".png":
        save_image.save(output_path, compress_level=1)
    else:
        save_image.save(output_path)
    return {
        "status": "completed",
        "mode": mode,
        "output": str(output_path),
        "width": canvas.width,
        "height": canvas.height,
        "note": note,
        "command": f"内部 Pillow 双图组合：{req.image_a} + {req.image_b} -> {output_path}",
    }


def _save_gif_frame(frame: Image.Image, output: Path, suffix: str) -> None:
    if suffix == "jpg":
        frame.convert("RGB").save(output, quality=95)
    elif suffix == "png":
        frame.save(output, format="PNG", compress_level=1)
    else:
        frame.save(output, format=suffix.upper())


@app.post("/api/toolbox/gif/extract")
def toolbox_gif_extract(req: GifExtractRequest):
    gif_path = _resolve_project_path(req.gif_path.strip())
    if not os.path.isfile(gif_path):
        raise HTTPException(400, "GIF 文件不存在")
    output_dir = Path(_resolve_project_path(req.output_dir.strip())) if req.output_dir.strip() else TOOLBOX_OUTPUT / "gif_frames" / Path(gif_path).stem
    output_dir.mkdir(parents=True, exist_ok=True)
    frame_format = (req.format or "png").lower().lstrip(".")
    if frame_format not in {"png", "webp", "jpg", "jpeg", "bmp"}:
        raise HTTPException(400, "输出格式仅支持 png、webp、jpg、jpeg、bmp")
    every_n = max(1, int(req.every_n or 1))
    max_frames = max(0, int(req.max_frames or 0))
    prefix = _safe_toolbox_filename(req.prefix, "frame").rsplit(".", 1)[0] or "frame"
    frames: List[Dict[str, Any]] = []
    manifest: Dict[str, Any] = {}
    try:
        suffix = "jpg" if frame_format == "jpeg" else frame_format
        with Image.open(gif_path) as gif, ThreadPoolExecutor(max_workers=3) as writers:
            # GIF disposal depends on earlier frames. Decode in order and only
            # parallelize independent frame compression with a bounded queue.
            pending = deque()
            capacity = min(3, max(1, (64 * 1024 * 1024) // (gif.width * gif.height * 4)))
            for index, frame in enumerate(ImageSequence.Iterator(gif)):
                if index % every_n != 0:
                    continue
                if len(pending) >= capacity:
                    pending.popleft().result()
                duration = int(frame.info.get("duration", 0) or 0)
                oriented = ImageOps.exif_transpose(frame) if frame.getexif().get(274, 1) != 1 else frame
                frame_image = oriented.convert("RGBA")
                output = output_dir / f"{prefix}_{index:04d}.{suffix}"
                if capacity == 1:
                    _save_gif_frame(frame_image, output, suffix)
                else:
                    pending.append(writers.submit(_save_gif_frame, frame_image, output, suffix))
                frames.append({
                    "index": index,
                    "path": str(output),
                    "duration_ms": duration,
                    "width": frame_image.width,
                    "height": frame_image.height,
                })
                if max_frames and len(frames) >= max_frames:
                    break
            for task in pending:
                task.result()
            manifest = {
                "source": gif_path,
                "output_dir": str(output_dir),
                "frame_count": len(frames),
                "format": frame_format,
                "every_n": every_n,
                "frames": frames,
            }
            manifest_path = output_dir / f"{prefix}_manifest.json"
            manifest["manifest"] = str(manifest_path)
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        raise HTTPException(400, f"GIF 分解失败：{exc}") from exc
    return {"status": "completed", **manifest}


@app.post("/api/toolbox/timestamp/convert")
def toolbox_timestamp_convert(req: TimestampConvertRequest):
    local_tz, timezone_label = _parse_timestamp_timezone(req.timezone_name)
    return convert_timestamp(req.value, req.input_type, local_tz, timezone_label)


@app.get("/api/toolbox/ocr-barcode/status")
def toolbox_ocr_barcode_status():
    zxing_ok, zxing_version = _check_python_package("zxingcpp")
    rapid_ok, rapid_version = _check_python_package("rapidocr_onnxruntime")
    available = zxing_ok or rapid_ok
    engines = []
    if zxing_ok:
        engines.append(f"ZXing-C++ {zxing_version}".strip())
    if rapid_ok:
        engines.append(f"RapidOCR ONNXRuntime {rapid_version}".strip())
    message = "二维码/条码与 OCR 识别已就绪" if available else f"未检测到识别依赖：请检查 {OCR_BARCODE_VENDOR}"
    return {
        "available": available,
        "root": str(OCR_BARCODE_ROOT),
        "vendor": str(OCR_BARCODE_VENDOR),
        "exe": "",
        "barcode_engine": "ZXing-C++" if zxing_ok else "OpenCV 备用",
        "ocr_engine": "RapidOCR ONNXRuntime" if rapid_ok else "",
        "supported_protocols": SUPPORTED_CODE_FORMATS,
        "supported_ocr_formats": sorted(ext.lstrip(".") for ext in OCR_IMAGE_EXTS),
        "message": f"{message}：{' / '.join(engines)}" if engines else message,
    }


@app.post("/api/toolbox/ocr-barcode/recognize")
def toolbox_ocr_barcode_recognize(req: OcrBarcodeRequest):
    image_path = _ensure_supported_ocr_image(req.image_path)
    codes: List[Dict[str, Any]] = []
    code_notes: List[str] = []
    ocr_result: Dict[str, Any] = {"available": False, "engine": "", "text": "", "lines": [], "error": ""}
    if req.recognize_codes:
        zxing_codes, zxing_note = _decode_codes_with_zxing(image_path)
        code_notes.append(zxing_note)
        codes.extend(zxing_codes)
        if not codes:
            cv_codes, cv_note = _decode_codes_with_opencv(image_path)
            code_notes.append(cv_note)
            codes.extend(cv_codes)
        codes = _dedupe_code_results(codes)
    if req.recognize_text:
        ocr_result = _run_rapidocr(image_path)
    text_parts: List[str] = []
    if codes:
        text_parts.append("二维码/条码结果：")
        for index, item in enumerate(codes, start=1):
            text_parts.append(f"{index}. [{item.get('format', '未知格式')}] {item.get('text', '')}")
    elif req.recognize_codes:
        text_parts.append("未识别到二维码或条码。")
    if ocr_result.get("text"):
        text_parts.append("\nOCR 文本：")
        text_parts.append(str(ocr_result["text"]))
    elif req.recognize_text:
        text_parts.append(f"\nOCR 未识别到文本。{ocr_result.get('error') or ''}".strip())
    return {
        "status": "completed",
        "source": image_path,
        "command": f"内部识别：{image_path}",
        "supported_protocols": SUPPORTED_CODE_FORMATS,
        "supported_ocr_formats": sorted(ext.lstrip(".") for ext in OCR_IMAGE_EXTS),
        "codes": codes,
        "code_notes": code_notes,
        "ocr": ocr_result,
        "text": "\n".join(text_parts).strip(),
    }


@lru_cache(maxsize=4)
def _exiftool_version(exe: Path, modified_ns: int, size: int) -> str:
    result = subprocess.run(
        [str(exe), "-ver"], cwd=str(exe.parent), capture_output=True,
        text=True, encoding="utf-8", errors="replace", timeout=10,
        creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    return ((result.stdout or "") + (result.stderr or "")).strip()


@app.get("/api/toolbox/exif/status")
def toolbox_exif_status():
    exe = _find_exiftool_exe()
    version = ""
    if exe:
        try:
            info = exe.stat()
            version = _exiftool_version(exe, info.st_mtime_ns, info.st_size)
        except Exception as exc:
            version = f"版本读取失败：{exc}"
    return {
        "available": bool(exe),
        "root": str(EXIFTOOL_ROOT),
        "exe": str(exe) if exe else "",
        "version": version,
        "message": f"ExifTool 已就绪：{version}" if exe and version else ("ExifTool 已就绪" if exe else f"未检测到 ExifTool：请放到 {EXIFTOOL_ROOT}"),
    }


@app.post("/api/toolbox/exif/inspect")
def toolbox_exif_inspect(req: ExifInspectRequest):
    exe = _ensure_exiftool_available()
    file_path = _resolve_project_path(req.file_path)
    if not os.path.isfile(file_path):
        raise HTTPException(400, "文件不存在")
    cmd = [
        str(exe),
        "-json",
        "-G1",
        "-a",
        "-s",
        "-api",
        "LargeFileSupport=1",
        file_path,
    ]
    try:
        result = subprocess.run(
            cmd,
            cwd=str(exe.parent),
            capture_output=True,
            timeout=60,
            creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(500, "ExifTool 读取超时") from exc
    stdout = result.stdout.decode("utf-8", errors="replace")
    stderr = result.stderr.decode("utf-8", errors="replace")
    if result.returncode != 0 and not stdout.strip():
        raise HTTPException(500, (stderr or "ExifTool 执行失败").strip())
    try:
        parsed = json.loads(stdout or "[]")
    except json.JSONDecodeError as exc:
        raise HTTPException(500, f"ExifTool 输出解析失败：{exc}") from exc
    metadata = parsed[0] if parsed else {}
    preferred = [
        "SourceFile",
        "System:FileName",
        "System:Directory",
        "System:FileSize",
        "File:FileName",
        "File:Directory",
        "File:FileSize",
        "File:FileType",
        "File:MIMEType",
        "IFD0:Make",
        "EXIF:Make",
        "IFD0:Model",
        "EXIF:Model",
        "ExifIFD:LensMake",
        "EXIF:LensMake",
        "ExifIFD:LensModel",
        "EXIF:LensModel",
        "Composite:LensID",
        "ExifIFD:LensInfo",
        "EXIF:LensInfo",
        "EXIF:DateTimeOriginal",
        "ExifIFD:DateTimeOriginal",
        "EXIF:CreateDate",
        "ExifIFD:CreateDate",
        "EXIF:ModifyDate",
        "IFD0:ModifyDate",
        "Composite:ImageSize",
        "File:ImageWidth",
        "File:ImageHeight",
        "EXIF:ExposureTime",
        "ExifIFD:ExposureTime",
        "EXIF:FNumber",
        "ExifIFD:FNumber",
        "EXIF:ISO",
        "ExifIFD:ISO",
        "EXIF:FocalLength",
        "ExifIFD:FocalLength",
        "Composite:GPSLatitude",
        "Composite:GPSLongitude",
        "Composite:GPSPosition",
    ]
    summary: List[Dict[str, Any]] = []
    for key in preferred:
        if key in metadata:
            summary.append({"key": key, "label": _exif_label(key), "value": metadata[key]})
        if len(summary) >= 14:
            break
    if not summary:
        for key, value in metadata.items():
            if isinstance(value, (str, int, float, bool)):
                summary.append({"key": key, "label": _exif_label(key), "value": value})
            if len(summary) >= 12:
                break
    sections = _build_exif_sections(metadata)
    return {
        "status": "completed",
        "engine": "ExifTool",
        "exe": str(exe),
        "command": _format_command_for_display(cmd),
        "returncode": result.returncode,
        "stderr": stderr.strip(),
        "metadata": metadata,
        "summary": summary,
        "sections": sections,
    }


@app.get("/api/toolbox/translate/status")
def toolbox_translate_status():
    return TRANSLATE_ENGINE.status()


@app.post("/api/toolbox/translate")
def toolbox_translate(req: TranslateRequest):
    try:
        text = validate_translation_input(req.text or "")
        result = TRANSLATE_ENGINE.translate(text, req.direction)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(500, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, f"翻译失败：{exc}") from exc
    return {"status": "completed", "direction": req.direction, "text": result}


@app.post("/api/toolbox/translate/export")
def toolbox_translate_export(req: TranslateExportRequest):
    text = req.text.strip()
    if len(text) > MAX_DOCUMENT_CHARS:
        raise HTTPException(400, "当前仅支持导出不超过 200 万字符的 plist 结果")
    if not is_plist_document(text):
        raise HTTPException(400, "只能导出完整有效、使用 UTF-8 编码声明的 XML plist 结果")
    output_dir = (TOOLBOX_OUTPUT / "translate").resolve()
    stamp = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d-%H%M%S")
    output_path = output_dir / f"translated-{stamp}-{uuid.uuid4().hex[:12]}.plist"
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        with output_path.open("x", encoding="utf-8", newline="") as destination:
            destination.write(text)
    except OSError as exc:
        raise HTTPException(500, f"导出 plist 失败：{exc}") from exc
    return {"status": "completed", "output": str(output_path)}


@app.get("/hxy.ico")
@app.get("/favicon.ico")
def app_icon():
    icon_path = PROJECT_ROOT / "hxy.ico"
    if not icon_path.is_file():
        raise HTTPException(404, "图标不存在")
    return FileResponse(str(icon_path), media_type="image/x-icon")


class MontageRequest(BaseModel):
    folder: str
    mode: str = "custom"
    cols: int = 0
    cell_width: int = 0
    cell_height: int = 0
    gap: int = 0
    background: str = "white"
    sort_mode: str = "name_asc"
    output: str = ""


class SmartJigsawRequest(BaseModel):
    folder: str
    width: int = 0
    height: int = 0
    output: str = ""


@app.post("/api/jigsaw/smart")
def smart_jigsaw(req: SmartJigsawRequest):
    folder = Path(req.folder.strip())
    if not req.folder.strip() or not folder.is_dir():
        raise HTTPException(400, "请选择有效的碎块文件夹")
    if min(req.width, req.height) < 0:
        raise HTTPException(400, "宽度和高度不能为负数")
    output = Path(req.output.strip()) if req.output.strip() else JIGSAW_OUTPUT / f"智能还原-{uuid.uuid4().hex[:12]}.png"
    try:
        output = output.with_suffix(".png").resolve()
        files = [path for entry in _list_images(str(folder)) if (path := Path(entry)).is_file()]
    except (OSError, ValueError) as exc:
        raise HTTPException(400, f"无法读取碎块目录或输出路径：{exc}") from exc
    if any(path.resolve() == output for path in files):
        raise HTTPException(400, "输出路径与源碎块冲突，请选择另一个位置")
    try:
        image, rows, cols, method = restore_tiles(files, req.width, req.height)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    temporary = None
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".tmp", delete=False) as destination:
            temporary = Path(destination.name)
            image.save(destination, format="PNG", compress_level=1)
        temporary.replace(output)
    except OSError as exc:
        raise HTTPException(400, f"保存还原图片失败：{exc}") from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {"output": str(output), "rows": rows, "cols": cols, "width": image.width, "height": image.height, "method": method}


@app.post("/api/montage")
def montage_execute(req: MontageRequest):
    global _legacy_cancel
    if not os.path.isdir(req.folder):
        raise HTTPException(400, "文件夹不存在")
    files = _sort_files(_list_images(req.folder), req.sort_mode)
    if not files:
        raise HTTPException(400, "没有找到图片")
    _legacy_cancel = False
    total = len(files)
    fidelity_mode = req.mode == "fidelity"
    cols = req.cols if req.cols > 0 else max(int(total ** 0.5), 1)
    rows = (total + cols - 1) // cols
    gap = 0 if fidelity_mode else max(req.gap, 0)
    auto_width = req.cell_width <= 0
    auto_height = req.cell_height <= 0
    max_width = 0
    max_height = 0
    has_alpha = False
    if auto_width or auto_height:
        for fp in files:
            try:
                with Image.open(fp) as probe:
                    width, height = probe.size
                    if auto_width:
                        max_width = max(max_width, width)
                    if auto_height:
                        max_height = max(max_height, height)
                    if probe.mode in ("RGBA", "LA") or (probe.mode == "P" and "transparency" in probe.info):
                        has_alpha = True
            except Exception:
                continue
    elif fidelity_mode:
        for fp in files:
            try:
                with Image.open(fp) as probe:
                    if probe.mode in ("RGBA", "LA") or (probe.mode == "P" and "transparency" in probe.info):
                        has_alpha = True
                        break
            except Exception:
                continue
    cw = req.cell_width if req.cell_width > 0 else max_width
    ch = req.cell_height if req.cell_height > 0 else max_height
    if cw <= 0 or ch <= 0:
        raise HTTPException(400, "无法读取图片尺寸，请检查源文件夹中的图片是否有效")
    can_w, can_h = cols * cw + (cols + 1) * gap, rows * ch + (rows + 1) * gap
    output = req.output or os.path.join(req.folder, "montage_result.png")
    output_path = Path(output)
    if fidelity_mode and output_path.suffix.lower() != ".png":
        output_path = output_path.with_suffix(".png")
        output = str(output_path)
    if fidelity_mode:
        canvas_mode = "RGBA" if has_alpha else "RGB"
        canvas_bg = (0, 0, 0, 0) if canvas_mode == "RGBA" else req.background
        canvas = Image.new(canvas_mode, (can_w, can_h), canvas_bg)
    else:
        canvas = Image.new("RGB", (can_w, can_h), req.background)
    for idx, fp in enumerate(files):
        if _legacy_cancel:
            return {"status": "cancelled", "message": "已取消"}
        try:
            with Image.open(fp) as img:
                if fidelity_mode:
                    if canvas.mode == "RGBA":
                        if img.mode != "RGBA":
                            img = img.convert("RGBA")
                    elif img.mode != "RGB":
                        img = img.convert("RGB")
                else:
                    if img.mode in ("RGBA", "P", "LA"):
                        img = img.convert("RGBA")
                        base = Image.new("RGBA", img.size, req.background)
                        img = Image.alpha_composite(base, img).convert("RGB")
                    elif img.mode != "RGB":
                        img = img.convert("RGB")
                    if img.width > cw or img.height > ch:
                        img = ImageOps.contain(img, (cw, ch), Image.LANCZOS)
                cell_x = gap + (idx % cols) * (cw + gap)
                cell_y = gap + (idx // cols) * (ch + gap)
                paste_x = cell_x + max((cw - img.width) // 2, 0)
                paste_y = cell_y + max((ch - img.height) // 2, 0)
                canvas.paste(img, (paste_x, paste_y))
        except Exception:
            pass
    suffix = Path(output).suffix.lower()
    if suffix in {".jpg", ".jpeg"} and not fidelity_mode:
        canvas.save(output, quality=95, subsampling=0, optimize=True)
    elif suffix == ".png":
        canvas.save(output, compress_level=0 if fidelity_mode else 2)
    else:
        canvas.save(output)
    cell_mode = "自动（按原图最大尺寸）" if auto_width or auto_height else f"{cw}x{ch}"
    extra = " | LSB/隐写保真模式" if fidelity_mode else ""
    return {
        "status": "completed",
        "output": output,
        "info": f"{total} 张图片 -> {cols}x{rows}，单格 {cell_mode}，画布 {can_w}x{can_h}px{extra}",
    }


@app.post("/api/montage/cancel")
def montage_cancel():
    global _legacy_cancel
    _legacy_cancel = True
    return {"status": "cancelling", "message": "正在取消"}


@app.get("/api/montage/status")
def montage_status():
    return {"running": False}


class StretchRequest(BaseModel):
    image_path: str
    cols: int
    rows: int
    mode: str = "area"
    output: str = ""


@app.post("/api/stretch")
def stretch_execute(req: StretchRequest):
    if not os.path.isfile(req.image_path):
        raise HTTPException(400, "图片不存在")
    if req.cols <= 0 or req.rows <= 0:
        raise HTTPException(400, "列数和行数必须大于 0")
    with Image.open(req.image_path) as img:
        ow, oh = img.size
        if req.mode == "keep_width":
            nw, nh = ow, round(ow * req.rows / req.cols)
        elif req.mode == "keep_height":
            nw, nh = round(oh * req.cols / req.rows), oh
        else:
            side = ((ow / req.cols) * (oh / req.rows)) ** 0.5
            nw, nh = round(side * req.cols), round(side * req.rows)
        output = req.output or os.path.splitext(req.image_path)[0] + "_square.png"
        img.resize((nw, nh), Image.LANCZOS).save(output)
    return {"status": "completed", "output": output, "info": f"{ow}x{oh} -> {nw}x{nh}"}


class GapsCreateRequest(BaseModel):
    src_path: str
    piece_size: int = DEFAULT_PIECE_SIZE
    output: str = ""


class GapsSolveRequest(BaseModel):
    puzzle_path: str
    piece_size: int = DEFAULT_PIECE_SIZE
    generations: int = DEFAULT_GENERATIONS
    population: int = DEFAULT_POPULATION
    output: str = ""


class GapsAutoRequest(BaseModel):
    src_path: str


@app.post("/api/gaps/create")
def gaps_create(req: GapsCreateRequest):
    _ensure_gaps_available()
    if not os.path.isfile(req.src_path):
        raise HTTPException(400, "原图不存在")
    os.makedirs(JIGSAW_OUTPUT, exist_ok=True)
    output = req.output or str(JIGSAW_OUTPUT / (Path(req.src_path).stem + "_puzzle.jpg"))
    os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
    safe_src = _prepare_gaps_input(req.src_path, req.piece_size)
    safe_output = _prepare_gaps_output(output, ".jpg")
    cmd = [PYTHON_EXE, "-m", "gaps.cli", "create", safe_src, safe_output, "--size", str(req.piece_size)]

    def on_success(task):
        if os.path.isfile(safe_output):
            shutil.copyfile(safe_output, output)
        return {"output": output}

    def cleanup():
        _cleanup_paths(safe_src, safe_output)

    return _start_process_task("gaps.create", cmd, str(GAPS_ROOT), 120, output_dir=os.path.dirname(output) or ".", on_success=on_success, cleanup=cleanup)


@app.post("/api/gaps/solve")
def gaps_solve(req: GapsSolveRequest):
    _ensure_gaps_available()
    if not os.path.isfile(req.puzzle_path):
        raise HTTPException(400, "拼图不存在")
    os.makedirs(JIGSAW_OUTPUT, exist_ok=True)
    output = req.output or str(JIGSAW_OUTPUT / "solved_result.png")
    os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
    safe_puzzle = _prepare_gaps_input(req.puzzle_path)
    safe_output = _prepare_gaps_output(output, ".png")
    cmd = [PYTHON_EXE, "-m", "gaps.cli", "run", safe_puzzle, safe_output, "--size", str(req.piece_size), "--generations", str(req.generations), "--population", str(req.population), "--selection", "tournament", "--mutation", "0.02"]

    def on_success(task):
        if os.path.isfile(safe_output):
            shutil.copyfile(safe_output, output)
        return {"output": output}

    def cleanup():
        _cleanup_paths(safe_puzzle, safe_output)

    return _start_process_task("gaps.solve", cmd, str(GAPS_ROOT), 600, output_dir=os.path.dirname(output) or ".", on_success=on_success, cleanup=cleanup)


@app.post("/api/gaps/cancel")
def gaps_cancel():
    with _task_lock:
        task_id = _latest_task_by_kind.get("gaps.solve") or _latest_task_by_kind.get("gaps.create")
    if task_id:
        return _cancel_task(task_id)
    return {"status": "cancelling"}


@app.post("/api/gaps/auto")
def gaps_auto_config(req: GapsAutoRequest):
    if not os.path.isfile(req.src_path):
        raise HTTPException(400, "原图不存在")
    w, h = _get_image_dims(req.src_path)
    divisors = [d for d in range(32, min(w, h, 128) + 1) if w % d == 0 and h % d == 0]
    if not divisors:
        return {"found": False, "error": f"{w}x{h} 没有合适的公共碎片边长"}
    ps = min(divisors, key=lambda d: abs((w // d) * (h // d) - 200))
    cols, rows, total = w // ps, h // ps, (w // ps) * (h // ps)
    return {"found": True, "piece_size": ps, "cols": cols, "rows": rows, "total_pieces": total, "generations": max(10, min(200, total // 2)), "population": max(50, min(2000, total * 2))}


class DiskImageInfoRequest(BaseModel):
    image_path: str


class DiskImageMountRequest(BaseModel):
    image_path: str
    read_only: bool = True
    fake_signature: bool = True
    stage_to_local: bool = False
    timeout_seconds: int = 1800


class DiskImageDismountRequest(BaseModel):
    image_path: str = ""
    device_path: str = ""
    strategy: str = "aim"
    timeout_seconds: int = 300


def _safe_read_text(path: Path, max_bytes: int = 512 * 1024) -> str:
    try:
        data = path.read_bytes()[:max_bytes]
    except OSError:
        return ""
    for encoding in ("utf-8", "utf-16", "gb18030", "latin-1"):
        try:
            return data.decode(encoding, errors="ignore")
        except Exception:
            continue
    return ""


def _read_plist(path: Path) -> Dict[str, Any]:
    try:
        with path.open("rb") as f:
            value = plistlib.load(f)
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def _parse_build_prop(text: str) -> Dict[str, str]:
    props: Dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        props[key.strip()] = value.strip()
    return props


def _parse_xml_attributes(path: Path, max_items: int = 2000) -> List[Dict[str, str]]:
    try:
        tree = ElementTree.parse(path)
    except Exception:
        return []
    items: List[Dict[str, str]] = []
    for element in tree.iter():
        if len(items) >= max_items:
            break
        data = {str(k): str(v) for k, v in element.attrib.items()}
        if element.tag:
            data["_tag"] = str(element.tag)
        if data:
            items.append(data)
    return items


def _mobile_timestamp(value: Any) -> str:
    if value is None or value == "":
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        text = str(value).strip()
        return text[:32]
    if number <= 0:
        return ""
    candidates = [
        (number, "unix"),
        (number / 1000, "unix_ms"),
        (number / 1000000, "unix_us"),
        (number / 1000000000, "unix_ns"),
        (number + 978307200, "apple"),
        (number / 1000 + 978307200, "apple_ms"),
        (number / 1000000000 + 978307200, "apple_ns"),
    ]
    for seconds, _kind in candidates:
        if 946684800 <= seconds <= 4102444800:
            try:
                return datetime.fromtimestamp(seconds, timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                continue
    return str(int(number)) if number.is_integer() else str(number)


def _add_recent_app(
    recent_apps: Dict[str, Dict[str, str]],
    package: Any,
    label: str = "",
    last_used: Any = "",
    source: str = "",
    path: Optional[Path] = None,
    evidence: str = "",
) -> None:
    package_text = str(package or "").strip()
    label_text = str(label or "").strip()
    if not package_text and not label_text:
        return
    key = package_text or label_text
    current = recent_apps.setdefault(key, {
        "package": package_text,
        "label": label_text,
        "last_used": "",
        "source": "",
        "path": "",
        "evidence": "",
    })
    if package_text and not current.get("package"):
        current["package"] = package_text
    if label_text and not current.get("label"):
        current["label"] = label_text
    timestamp = _mobile_timestamp(last_used)
    if timestamp and (not current.get("last_used") or timestamp > current["last_used"]):
        current["last_used"] = timestamp
    if source and source not in current.get("source", ""):
        current["source"] = " / ".join(filter(None, [current.get("source", ""), source]))
    if path and not current.get("path"):
        current["path"] = str(path)
    if evidence and not current.get("evidence"):
        current["evidence"] = evidence[:240]


def _extract_ios_app_id(text: str) -> str:
    match = re.search(r"\b([A-Z0-9][A-Z0-9.-]+\.[A-Z0-9][A-Z0-9.-]+)\b", text, re.IGNORECASE)
    return match.group(1) if match else ""


def _scan_sqlite_recent_apps(path: Path, recent_apps: Dict[str, Dict[str, str]]) -> bool:
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)
    except Exception:
        return False
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        tables = [str(row[0]) for row in rows if row and row[0]]
        scanned = False
        for table in tables[:80]:
            try:
                columns = [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()]
            except Exception:
                continue
            lower_columns = {str(col).lower(): str(col) for col in columns}
            app_cols = [
                original for lowered, original in lower_columns.items()
                if any(token in lowered for token in ("bundle", "package", "identifier", "application", "app_id", "process"))
            ]
            time_cols = [
                original for lowered, original in lower_columns.items()
                if any(token in lowered for token in ("last", "time", "date", "start", "end", "timestamp", "usage"))
            ]
            if not app_cols:
                continue
            select_cols = list(dict.fromkeys(app_cols[:3] + time_cols[:3]))
            if not select_cols:
                continue
            quoted = ", ".join(f'"{col}"' for col in select_cols)
            order_col = time_cols[0] if time_cols else select_cols[0]
            try:
                data_rows = conn.execute(f'SELECT {quoted} FROM "{table}" ORDER BY "{order_col}" DESC LIMIT 80').fetchall()
            except Exception:
                try:
                    data_rows = conn.execute(f'SELECT {quoted} FROM "{table}" LIMIT 80').fetchall()
                except Exception:
                    continue
            for row in data_rows:
                values = dict(zip(select_cols, row))
                package = ""
                for col in app_cols:
                    candidate = values.get(col)
                    if candidate:
                        package = str(candidate)
                        break
                if not package:
                    continue
                last_used = ""
                for col in time_cols:
                    if values.get(col):
                        last_used = values.get(col)
                        break
                _add_recent_app(recent_apps, package, "", last_used, f"SQLite:{table}", path, ", ".join(f"{k}={v}" for k, v in values.items() if v not in (None, "")))
                scanned = True
        return scanned
    finally:
        conn.close()


def _scan_android_recent_xml(path: Path, recent_apps: Dict[str, Dict[str, str]]) -> int:
    count = 0
    for attrs in _parse_xml_attributes(path):
        package = attrs.get("package") or attrs.get("pkg") or attrs.get("component") or attrs.get("name") or attrs.get("id")
        if not package:
            continue
        if "/" in package:
            package = package.split("/", 1)[0]
        if "." not in package:
            continue
        last_used = (
            attrs.get("lastTimeUsed")
            or attrs.get("lastTimeVisible")
            or attrs.get("lastTimeForegroundServiceUsed")
            or attrs.get("lastActiveTime")
            or attrs.get("time")
        )
        _add_recent_app(recent_apps, package, "", last_used, "Android 使用记录 XML", path, " ".join(f"{k}={v}" for k, v in attrs.items() if k != "_tag"))
        count += 1
    return count


def _parse_android_settings_xml(path: Path) -> Dict[str, str]:
    settings: Dict[str, str] = {}
    for attrs in _parse_xml_attributes(path, max_items=8000):
        name = attrs.get("name") or attrs.get("id")
        value = attrs.get("value") or attrs.get("defaultValue") or attrs.get("package") or attrs.get("tag")
        if name and value is not None:
            settings[str(name)] = str(value)
    return settings


ANDROID_SETTING_KEYS = {
    "device_name",
    "bluetooth_name",
    "adb_enabled",
    "development_settings_enabled",
    "install_non_market_apps",
    "package_verifier_enable",
    "auto_time",
    "auto_time_zone",
    "time_12_24",
    "wifi_on",
    "airplane_mode_on",
    "data_roaming",
    "device_provisioned",
    "user_setup_complete",
    "lock_screen_owner_info",
    "android_id",
    "default_input_method",
    "enabled_input_methods",
    "location_providers_allowed",
}


def _truthy_android_setting(value: str) -> str:
    text = str(value or "").strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return "开启"
    if text in {"0", "false", "no", "off"}:
        return "关闭"
    return str(value or "").strip()


def _add_mobile_setting(
    settings_rows: List[Dict[str, str]],
    namespace: str,
    key: str,
    value: Any,
    path: Path,
    note: str = "",
) -> None:
    text = str(value or "").strip()
    if not key or not text:
        return
    settings_rows.append({
        "namespace": namespace,
        "key": key,
        "value": text,
        "path": str(path),
        "note": note,
    })


def _extract_android_settings(
    path: Path,
    settings_rows: List[Dict[str, str]],
    summary: Dict[str, str],
) -> int:
    values = _parse_android_settings_xml(path)
    if not values:
        return 0
    lower_name = path.name.lower()
    namespace = "global" if "global" in lower_name else "secure" if "secure" in lower_name else "system"
    interesting = {
        "device_name": "设备名称",
        "bluetooth_name": "蓝牙名称",
        "adb_enabled": "ADB 调试",
        "development_settings_enabled": "开发者选项",
        "install_non_market_apps": "允许未知来源安装",
        "package_verifier_enable": "应用验证",
        "auto_time": "自动时间",
        "auto_time_zone": "自动时区",
        "time_12_24": "时间格式",
        "wifi_on": "Wi-Fi",
        "airplane_mode_on": "飞行模式",
        "data_roaming": "数据漫游",
        "device_provisioned": "设备初始化",
        "user_setup_complete": "用户设置完成",
        "lock_screen_owner_info": "锁屏机主信息",
        "android_id": "Android ID",
        "default_input_method": "默认输入法",
        "enabled_input_methods": "启用输入法",
        "location_providers_allowed": "定位提供方",
    }
    for key, label in interesting.items():
        if key not in values:
            continue
        value = values[key]
        display = _truthy_android_setting(value) if key.endswith("_enabled") or key.endswith("_on") or key in {"auto_time", "auto_time_zone", "install_non_market_apps", "package_verifier_enable", "device_provisioned", "user_setup_complete", "data_roaming"} else value
        _add_mobile_setting(settings_rows, namespace, key, display, path, label)
    _mobile_value(summary, "device_name", values.get("device_name") or values.get("bluetooth_name"))
    _mobile_value(summary, "android_id", values.get("android_id"))
    return len(values)


def _scan_android_packages_xml(path: Path, recent_apps: Dict[str, Dict[str, str]]) -> int:
    count = 0
    for attrs in _parse_xml_attributes(path, 8000):
        package = attrs.get("name") or attrs.get("package") or attrs.get("realName")
        if not package or "." not in package:
            continue
        package_evidence = " ".join(
            f"{key}={value}"
            for key, value in attrs.items()
            if key in {"_tag", "name", "package", "codePath", "nativeLibraryPath", "ft", "it", "ut", "userId"}
        )
        _add_recent_app(
            recent_apps,
            package,
            "",
            attrs.get("ft") or attrs.get("it") or attrs.get("ut"),
            "Android 应用清单",
            path,
            package_evidence or "packages.xml",
        )
        count += 1
    return count


def _android_xml_profile(path: Path, lower: str, full_lower: str) -> Dict[str, Any]:
    attrs = _parse_xml_attributes(path, max_items=200)
    if not attrs:
        return {"kind": "", "score": 0}
    keys = {item.get("name") or item.get("id") or "" for item in attrs}
    tag_names = {item.get("_tag", "").lower() for item in attrs}
    attr_names = {key for item in attrs for key in item.keys()}
    score = 0
    kind = ""
    if keys.intersection(ANDROID_SETTING_KEYS) or "settings_" in lower or "settings" in full_lower:
        score += 3
        kind = "settings"
    if {"package", "pkg", "lastTimeUsed", "lastTimeVisible", "lastTimeForegroundServiceUsed"}.intersection(attr_names) or "usagestats" in full_lower or "usage" in lower:
        score += 3
        kind = "usage"
    if "package" in tag_names or "packages" in lower or any(("codePath" in item or "userId" in item) and "." in str(item.get("name", "")) for item in attrs):
        score += 3
        kind = "packages"
    return {"kind": kind, "score": score, "keys": keys}


def _looks_like_mobile_text(path: Path, lower: str) -> tuple[str, Dict[str, str]]:
    if lower.endswith((".prop", ".txt", ".log", ".json", ".xml", ".plist")):
        text = _safe_read_text(path, max_bytes=256 * 1024)
    else:
        return "", {}
    if not text:
        return "", {}
    if "ro.build.version.release" in text or "ro.product." in text or "ro.serialno" in text:
        return "android-prop-text", _parse_build_prop(text)
    if "com.apple." in text or "ProductVersion" in text or "MobileSync" in text or "Lockdown" in text:
        return "ios-text", {}
    return "", {}


def _path_mobile_hints(path: Path) -> tuple[int, int, List[str]]:
    text = str(path).lower().replace("\\", "/")
    ios_tokens = (
        "mobilesync",
        "itunes",
        "iphone",
        "ipad",
        "ios",
        "apple",
        "manifest.plist",
        "manifest.db",
        "knowledgec",
        "screentime",
        "苹果",
        "备份",
    )
    android_tokens = (
        "/data/",
        "data_system",
        "android",
        "安卓",
        "build.prop",
        "settings_global",
        "settings_secure",
        "settings_system",
        "packages.xml",
        "usagestats",
        "recent_tasks",
        "mmssms",
        "contacts2",
    )
    ios_hits = [token for token in ios_tokens if token in text]
    android_hits = [token for token in android_tokens if token in text]
    return len(ios_hits), len(android_hits), [*ios_hits[:4], *android_hits[:4]]


def _scan_ios_recent_text(path: Path, recent_apps: Dict[str, Dict[str, str]]) -> int:
    count = 0
    text = _safe_read_text(path, 1024 * 1024)
    for match in re.finditer(r"\b[A-Z0-9][A-Z0-9.-]+\.[A-Z0-9][A-Z0-9.-]+\b", text, re.IGNORECASE):
        bundle = match.group(0)
        if bundle.lower().startswith(("http.", "www.")):
            continue
        _add_recent_app(recent_apps, bundle, "", "", "iOS 文本/日志痕迹", path, "")
        count += 1
        if count >= 80:
            break
    return count


def _append_mobile_evidence(evidence: List[Dict[str, str]], kind: str, path: Path, note: str) -> None:
    evidence.append({"kind": kind, "path": str(path), "note": note})


def _mobile_value(summary: Dict[str, str], key: str, value: Any) -> None:
    if value is None:
        return
    text = str(value).strip()
    if text and not summary.get(key):
        summary[key] = text


def _scan_mobile_backup(root: Path, requested_system: str, max_files: int) -> Dict[str, Any]:
    summary: Dict[str, str] = {
        "system_type": "",
        "device_name": "",
        "system_version": "",
        "brand": "",
        "model": "",
        "serial_number": "",
        "imei": "",
        "phone_number": "",
        "android_id": "",
        "backup_type": "",
    }
    evidence: List[Dict[str, str]] = []
    counters = {"files_scanned": 0, "ios_hits": 0, "android_hits": 0, "recent_app_hits": 0, "loose_hits": 0}
    matched_files: List[str] = []
    recent_apps: Dict[str, Dict[str, str]] = {}
    settings_rows: List[Dict[str, str]] = []

    for current, dirs, files in os.walk(root):
        dirs[:] = [item for item in dirs if item.lower() not in {"node_modules", ".git", "__pycache__", "$recycle.bin", "cache", "tmp"}]
        current_path = Path(current)
        current_lower = str(current_path).lower().replace("\\", "/")
        path_ios_hits, path_android_hits, path_hints = _path_mobile_hints(current_path)
        if path_ios_hits:
            counters["ios_hits"] += min(path_ios_hits, 2)
            _mobile_value(summary, "system_type", "iOS")
            if "apple" in path_hints or "苹果" in path_hints or "iphone" in path_hints or "ipad" in path_hints:
                _mobile_value(summary, "brand", "Apple")
        if path_android_hits:
            counters["android_hits"] += min(path_android_hits, 2)
            _mobile_value(summary, "system_type", "Android")
        if any(token in current_lower for token in (
            "/mobile/backup/",
            "/mobilesync/backup",
            "/system/",
            "/data/system",
            "/data/data",
            "/private/var/mobile",
            "/var/mobile",
        )):
            if "ios" in current_lower or "mobilesync" in current_lower or "private/var/mobile" in current_lower or "/var/mobile" in current_lower:
                counters["ios_hits"] += 1
                _mobile_value(summary, "system_type", "iOS")
                _mobile_value(summary, "brand", "Apple")
            if "/data/" in current_lower or "/system/" in current_lower:
                counters["android_hits"] += 1
                _mobile_value(summary, "system_type", "Android")
        for name in files:
            counters["files_scanned"] += 1
            if counters["files_scanned"] > max_files:
                break
            lower = name.lower()
            path = current_path / name
            relative = str(path.relative_to(root))
            full_lower = str(path).lower().replace("\\", "/")
            path_ios_hits, path_android_hits, file_path_hints = _path_mobile_hints(path)
            if path_ios_hits or path_android_hits:
                counters["loose_hits"] += 1
                if path_ios_hits:
                    counters["ios_hits"] += 1
                    _mobile_value(summary, "system_type", "iOS")
                if path_android_hits:
                    counters["android_hits"] += 1
                    _mobile_value(summary, "system_type", "Android")

            if lower in {"manifest.plist", "info.plist", "status.plist"}:
                data = _read_plist(path)
                if data:
                    counters["ios_hits"] += 1
                    matched_files.append(relative)
                    _append_mobile_evidence(evidence, "iOS plist", path, "检测到 iTunes/Finder 备份元数据")
                    _mobile_value(summary, "system_type", "iOS")
                    _mobile_value(summary, "backup_type", "iTunes/Finder Backup")
                    _mobile_value(summary, "device_name", data.get("Device Name") or data.get("Display Name"))
                    _mobile_value(summary, "system_version", data.get("Product Version") or data.get("iOS Version"))
                    _mobile_value(summary, "brand", "Apple")
                    _mobile_value(summary, "model", data.get("Product Type") or data.get("Product Name"))
                    _mobile_value(summary, "serial_number", data.get("Serial Number"))
                    _mobile_value(summary, "imei", data.get("IMEI") or data.get("IMEI 2"))
                    _mobile_value(summary, "phone_number", data.get("Phone Number"))

            if lower in {"device_values.plist", "com.apple.mobilegestalt.plist", "lockdownd.plist"} or lower.endswith(".plist"):
                data = _read_plist(path)
                if data:
                    flat_keys = set(data.keys())
                    if not flat_keys:
                        flat_keys = set()
                    device_keys = {"ProductType", "ProductVersion", "DeviceName", "SerialNumber", "UniqueDeviceID", "BuildVersion", "DeviceClass", "DeviceColor", "HardwareModel", "MarketingName"}
                    if device_keys.intersection(flat_keys) or "private/var/mobile" in full_lower or path_ios_hits:
                        counters["ios_hits"] += 1
                        counters["loose_hits"] += 1 if lower not in {"device_values.plist", "com.apple.mobilegestalt.plist", "lockdownd.plist"} else 0
                        matched_files.append(relative)
                        _append_mobile_evidence(evidence, "iOS device plist", path, "检测到 iOS 设备或系统配置线索")
                        _mobile_value(summary, "system_type", "iOS")
                        _mobile_value(summary, "brand", "Apple")
                        _mobile_value(summary, "device_name", data.get("DeviceName") or data.get("UserAssignedDeviceName"))
                        _mobile_value(summary, "system_version", data.get("ProductVersion") or data.get("BuildVersion"))
                        _mobile_value(summary, "model", data.get("ProductType") or data.get("MarketingName"))
                        _mobile_value(summary, "serial_number", data.get("SerialNumber") or data.get("UniqueDeviceID"))

            text_kind = ""
            text_props: Dict[str, str] = {}
            if lower.endswith((".prop", ".txt", ".log", ".json", ".xml", ".plist")):
                text_kind, text_props = _looks_like_mobile_text(path, lower)

            if lower in {"build.prop", "default.prop", "vendor_build.prop", "system_build.prop"} or lower.endswith(".prop") or text_kind == "android-prop-text":
                text = _safe_read_text(path)
                props = text_props or _parse_build_prop(text)
                if any(key.startswith("ro.") for key in props):
                    counters["android_hits"] += 1
                    if lower not in {"build.prop", "default.prop", "vendor_build.prop", "system_build.prop"}:
                        counters["loose_hits"] += 1
                    matched_files.append(relative)
                    _append_mobile_evidence(evidence, "Android properties", path, "检测到 Android 系统属性文件")
                    _mobile_value(summary, "system_type", "Android")
                    _mobile_value(summary, "backup_type", "Android filesystem / image backup")
                    _mobile_value(summary, "brand", props.get("ro.product.brand") or props.get("ro.product.manufacturer"))
                    _mobile_value(summary, "model", props.get("ro.product.model") or props.get("ro.product.device") or props.get("ro.product.name"))
                    _mobile_value(summary, "device_name", props.get("ro.product.name") or props.get("ro.product.device"))
                    _mobile_value(summary, "system_version", props.get("ro.build.version.release") or props.get("ro.system.build.version.release"))
                    _mobile_value(summary, "serial_number", props.get("ro.serialno") or props.get("ro.boot.serialno"))

            xml_profile = _android_xml_profile(path, lower, full_lower) if lower.endswith(".xml") else {"kind": "", "score": 0}
            android_artifact_by_name = lower in {"packages.xml", "settings_secure.xml", "settings_global.xml", "settings_system.xml", "mmssms.db", "contacts2.db", "accounts.db"}
            android_artifact_by_content = xml_profile.get("score", 0) >= 3
            if android_artifact_by_name or android_artifact_by_content:
                counters["android_hits"] += 1
                if not android_artifact_by_name:
                    counters["loose_hits"] += 1
                matched_files.append(relative)
                _append_mobile_evidence(evidence, "Android artifact", path, "检测到 Android 应用/设置/数据库痕迹" + ("（非标准路径/文件名）" if not android_artifact_by_name else ""))
                _mobile_value(summary, "system_type", "Android")
                _mobile_value(summary, "backup_type", "Android data backup")
                if lower in {"settings_secure.xml", "settings_global.xml", "settings_system.xml"} or xml_profile.get("kind") == "settings":
                    parsed_count = _extract_android_settings(path, settings_rows, summary)
                    if parsed_count:
                        _append_mobile_evidence(evidence, "Android settings", path, f"解析到 SettingsProvider {parsed_count} 个设置项")
                if lower == "packages.xml" or xml_profile.get("kind") == "packages":
                    package_hits = _scan_android_packages_xml(path, recent_apps)
                    if package_hits:
                        counters["recent_app_hits"] += package_hits

            if lower.endswith(".xml") and (any(token in full_lower for token in ("/usagestats/", "usage", "recent", "tasks")) or xml_profile.get("kind") == "usage"):
                hits = _scan_android_recent_xml(path, recent_apps)
                if hits:
                    counters["android_hits"] += 1
                    counters["recent_app_hits"] += hits
                    matched_files.append(relative)
                    _append_mobile_evidence(evidence, "Android recent apps", path, f"解析到 {hits} 条 Android 最近使用/前台应用记录")
                    _mobile_value(summary, "system_type", "Android")
                    _mobile_value(summary, "backup_type", "Android data backup")

            if text_kind == "ios-text":
                counters["ios_hits"] += 1
                counters["loose_hits"] += 1
                matched_files.append(relative)
                _append_mobile_evidence(evidence, "iOS text artifact", path, "检测到 iOS 文本/配置痕迹（非标准路径）")
                _mobile_value(summary, "system_type", "iOS")
                _mobile_value(summary, "brand", "Apple")

            if lower in {"manifest.mbdb", "manifest.db"} or (lower.endswith(".db") and path_ios_hits and "manifest" in lower):
                counters["ios_hits"] += 1
                matched_files.append(relative)
                _append_mobile_evidence(evidence, "iOS manifest", path, "检测到 iOS 备份清单")
                _mobile_value(summary, "system_type", "iOS")
                _mobile_value(summary, "brand", "Apple")
                _mobile_value(summary, "backup_type", "iTunes/Finder Backup")

            if lower.endswith((".db", ".sqlite", ".sqlite3")) and any(token in full_lower for token in (
                "knowledge",
                "screentime",
                "application",
                "app",
                "usage",
                "recent",
                "manifest.db",
                "knowledgec",
                "screentime",
                "applicationstate",
            )):
                scanned = _scan_sqlite_recent_apps(path, recent_apps)
                if scanned:
                    if any(token in full_lower for token in ("knowledge", "screentime", "manifest.db", "private/var/mobile")):
                        counters["ios_hits"] += 1
                        _mobile_value(summary, "system_type", "iOS")
                        _mobile_value(summary, "brand", "Apple")
                    else:
                        counters["android_hits"] += 1
                        _mobile_value(summary, "system_type", "Android")
                    counters["recent_app_hits"] = len(recent_apps)
                    matched_files.append(relative)
                    _append_mobile_evidence(evidence, "Recent app database", path, "解析到应用使用/安装/最近活动数据库线索")

            if lower.endswith((".log", ".txt", ".json", ".plist")) and any(token in full_lower for token in (
                "knowledge",
                "screentime",
                "applicationstate",
                "mobile/containers/bundle/application",
                "mobile/containers/data/application",
            )):
                hits = _scan_ios_recent_text(path, recent_apps)
                if hits:
                    counters["ios_hits"] += 1
                    counters["recent_app_hits"] = len(recent_apps)
                    matched_files.append(relative)
                    _append_mobile_evidence(evidence, "iOS app usage text", path, f"解析到 {hits} 条 iOS 应用标识痕迹")
                    _mobile_value(summary, "system_type", "iOS")
                    _mobile_value(summary, "brand", "Apple")
        if counters["files_scanned"] > max_files:
            break

    requested = requested_system.strip().lower()
    if requested in {"android", "ios"}:
        summary["system_type"] = "Android" if requested == "android" else "iOS"
    elif not summary["system_type"]:
        if counters["ios_hits"] > counters["android_hits"]:
            summary["system_type"] = "iOS"
        elif counters["android_hits"] > counters["ios_hits"]:
            summary["system_type"] = "Android"

    confidence = "低"
    if counters["ios_hits"] or counters["android_hits"] or recent_apps:
        confidence = "中"
    if summary.get("device_name") or summary.get("system_version") or summary.get("model"):
        confidence = "高"
    recent_app_rows = sorted(
        recent_apps.values(),
        key=lambda item: item.get("last_used") or "",
        reverse=True,
    )[:120]
    counters["recent_app_hits"] = len(recent_apps)

    return {
        "root_path": str(root),
        "summary": summary,
        "confidence": confidence,
        "evidence": evidence[:80],
        "recent_apps": recent_app_rows,
        "settings": settings_rows[:120],
        "matched_files": matched_files[:120],
        "counters": counters,
        "message": "分析完成" if evidence or recent_apps else "未识别到明确手机备份痕迹，可手动选择系统类型后结合文件清单继续排查。",
    }


@app.get("/api/disk/aim/status")
def disk_aim_status():
    exe = _find_aim_cli()
    if not exe:
        return {
            "available": False,
            "admin": _is_process_elevated(),
            "adapter_ready": False,
            "root": str(AIM_ROOT),
            "exe": "",
            "mounted": _disk_mounts,
            "message": "请安装官方 Arsenal Image Mounter，并选择其 aim_cli.exe。",
        }
    admin = _is_process_elevated()
    adapter_ready = _has_aim_adapter()
    message = "Arsenal Image Mounter 已就绪"
    if not admin:
        message = "已找到 AIM。请以管理员身份运行 HXY，再启动挂载。"
    elif not adapter_ready:
        message = "已找到 AIM。请先安装或加载 Arsenal 虚拟 SCSI 驱动。"
    known_devices = _aim_known_devices(exe)
    if known_devices:
        _disk_mounts[:] = [
            item for item in _disk_mounts
            if item.get("device_path") and item.get("device_path") in known_devices
        ]
    else:
        _disk_mounts.clear()
    mounted = list(_disk_mounts)
    tracked_devices = {item.get("device_path") for item in mounted}
    for device in known_devices:
        if device and device not in tracked_devices:
            disk_match = re.search(r"PhysicalDrive(\d+)", device, re.IGNORECASE)
            disk_number = int(disk_match.group(1)) if disk_match else None
            mounted.append({
                "image_path": "",
                "device_path": device,
                "strategy": "aim",
                "provider": "auto",
                "read_only": True,
                "drive_letter": "",
                "volumes": _volumes_for_disk_number(disk_number),
                "mounted_at": None,
            })
    return {
        "available": True,
        "admin": admin,
        "adapter_ready": adapter_ready,
        "root": str(exe.parent),
        "exe": str(exe),
        "mounted": mounted,
        "list_output": _aim_list_output(exe),
        "message": message,
    }


@app.get("/api/disk/drives")
def disk_drives():
    drives = [drive for drive in _available_drive_letters() if drive[:1].upper() not in {"A", "B", "C"}]
    preferred = next((drive for drive in ["M:", "N:", "P:", "Q:", "R:", "S:", "T:", "Z:"] if drive in drives), drives[0] if drives else "")
    return {"available_drives": drives, "default": preferred}


@app.post("/api/disk/image-info")
def disk_image_info(req: DiskImageInfoRequest):
    image_path = req.image_path.strip()
    if not os.path.isfile(image_path):
        raise HTTPException(400, "镜像文件不存在")
    ext = Path(image_path).suffix.lower().lstrip(".") or "unknown"
    size = os.path.getsize(image_path)
    provider = _aim_provider_for_image(image_path)
    supported = Path(image_path).suffix.lower() in {
        ".e01", ".ex01", ".s01", ".l01", ".raw", ".img", ".dd", ".001",
        ".vmdk", ".vhd", ".vhdx", ".vdi", ".qcow", ".qcow2", ".aff", ".aff4", ".iso",
    }
    return {
        "path": os.path.abspath(image_path),
        "format": ext,
        "size": size,
        "size_human": _fmt_size(size),
        "strategy": "aim",
        "provider": provider,
        "mountable": supported and _find_aim_cli() is not None,
        "error": "" if supported else f"暂不支持的格式：.{ext}",
    }


@app.post("/api/disk/aim/mount")
def disk_aim_mount(req: DiskImageMountRequest):
    exe = _ensure_aim_available()
    image_path = req.image_path.strip()
    if not os.path.isfile(image_path):
        raise HTTPException(400, "镜像文件不存在")
    if sys.platform != "win32":
        raise HTTPException(400, "AIM 挂载只支持 Windows")
    if not _is_process_elevated():
        raise HTTPException(400, "AIM 挂载需要管理员权限，请用管理员身份启动本软件")
    source_path = os.path.abspath(image_path)
    mount_path = source_path
    staging_dir: Optional[Path] = None

    aim_args = ["--mount", "--online", "--background", "--readonly" if req.read_only else "--writable"]
    if req.fake_signature:
        aim_args.append("--fakesig")

    if req.stage_to_local:
        staging_dir = AIM_STAGING_ROOT / uuid.uuid4().hex
        mount_path = str(staging_dir / Path(source_path).name)
        script = "\n".join([
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8",
            "$OutputEncoding = [System.Text.Encoding]::UTF8",
            "$ErrorActionPreference = 'Stop'",
            f"New-Item -ItemType Directory -Force -LiteralPath {_ps_quote(str(staging_dir))} | Out-Null",
            "Write-Output '镜像位于 VC/虚拟盘/网络盘时，先复制到本地临时目录以便 AIM 驱动访问。'",
            f"Copy-Item -LiteralPath {_ps_quote(source_path)} -Destination {_ps_quote(mount_path)} -Force",
            "Write-Output '本地临时副本已准备完成，开始调用 AIM 挂载。'",
            f"& {_ps_quote(str(exe))} {' '.join(_ps_quote(arg) for arg in [*aim_args, f'--filename={mount_path}'])}",
            "exit $LASTEXITCODE",
        ])
        cmd = _mountd_command(script)
        display_command = (
            f"Copy-Item {source_path} -> {mount_path}\n"
            f"{exe} {' '.join([*aim_args, f'--filename={mount_path}'])}"
        )
        cwd = str(PROJECT_ROOT)
    else:
        cmd = [str(exe), *aim_args, f"--filename={mount_path}"]
        display_command = ""
        cwd = str(exe.parent)

    def on_success(task):
        disk_number = _find_aim_disk_number()
        device_path = f"\\\\?\\PhysicalDrive{disk_number}" if disk_number is not None else ""
        if not device_path:
            devices = _aim_known_devices(exe)
            device_path = devices[-1] if devices else ""
            disk_match = re.search(r"PhysicalDrive(\d+)", device_path, re.IGNORECASE)
            disk_number = int(disk_match.group(1)) if disk_match else None
        entry = {
            "image_path": source_path,
            "mounted_source_path": mount_path,
            "device_path": device_path,
            "strategy": "aim",
            "provider": "auto",
            "read_only": req.read_only,
            "staged": req.stage_to_local,
            "drive_letter": "",
            "volumes": _volumes_for_disk_number(disk_number),
            "mounted_at": time.time(),
        }
        _disk_mounts[:] = [item for item in _disk_mounts if item.get("image_path") != entry["image_path"]]
        _disk_mounts.append(entry)
        return {"output": device_path, "mounted": entry}

    return _start_process_task(
        "disk.aim.mount",
        cmd,
        cwd,
        max(10, min(req.timeout_seconds, 7200)),
        display_command=display_command,
        output_dir="",
        on_success=on_success,
        output_encoding="utf-8" if req.stage_to_local else _windows_console_encoding(),
    )


@app.post("/api/disk/aim/dismount")
def disk_aim_dismount(req: DiskImageDismountRequest):
    exe = _ensure_aim_available()
    image_path = os.path.abspath(req.image_path) if req.image_path else ""
    device_path = req.device_path.strip()
    mounted: Optional[Dict[str, Any]] = None
    if not device_path and image_path:
        mounted = next((item for item in _disk_mounts if item.get("image_path") == image_path), None)
        if mounted:
            device_path = mounted.get("device_path") or ""
    if not device_path:
        devices = _aim_known_devices(exe)
        device_path = devices[-1] if devices else ""
    if not device_path:
        if image_path:
            removed = [item for item in _disk_mounts if item.get("image_path") == image_path]
            for item in removed:
                _remove_aim_staging_for(item)
            _disk_mounts[:] = [item for item in _disk_mounts if item.get("image_path") != image_path]
        else:
            stale = list(_disk_mounts)
            for item in stale:
                _remove_aim_staging_for(item)
            _disk_mounts.clear()
        return {
            "task_id": "",
            "kind": "disk.aim.dismount",
            "status": "completed",
            "command": f"{exe} --list",
            "cwd": str(exe.parent),
            "stdout": "未检测到可卸载的 AIM 虚拟磁盘，已清理软件中的过期挂载记录。\n",
            "stderr": "",
            "log": "未检测到可卸载的 AIM 虚拟磁盘，已清理软件中的过期挂载记录。\n",
            "returncode": 0,
            "output_dir": "",
            "output": "",
            "cancel_requested": False,
            "created_at": time.time(),
            "updated_at": time.time(),
        }
    cmd = [str(exe), f"--dismount={device_path}", "--force"]

    def on_success(task):
        if image_path:
            removed = [item for item in _disk_mounts if item.get("image_path") == image_path]
            for item in removed:
                _remove_aim_staging_for(item)
            _disk_mounts[:] = [item for item in _disk_mounts if item.get("image_path") != image_path]
        else:
            for item in list(_disk_mounts):
                _remove_aim_staging_for(item)
            _disk_mounts.clear()
        return {"output": device_path}

    return _start_process_task("disk.aim.dismount", cmd, str(exe.parent), max(10, min(req.timeout_seconds, 1800)), output_dir=device_path, on_success=on_success, output_encoding=_windows_console_encoding())


@app.post("/api/system/cleanup")
def system_cleanup():
    return {"status": "ok", **_cleanup_runtime_resources_sync()}


@app.get("/api/hxy-chat/status")
def hxy_chat_status():
    lan_ip_items = _local_lan_ip_items()
    return {
        "root": str(HXY_CHAT_ROOT),
        "lan_ips": [item["ip"] for item in lan_ip_items],
        "lan_ip_items": lan_ip_items,
        "group": _chat_service_status("group"),
        "single": _chat_service_status("single"),
    }


@app.get("/api/hxy-chat/lan-ips")
def hxy_chat_lan_ips():
    items = _local_lan_ip_items()
    return {"ips": [item["ip"] for item in items], "items": items}


@app.post("/api/hxy-chat/{kind}/start")
def hxy_chat_start(kind: str):
    return _start_chat_service(kind)


@app.post("/api/hxy-chat/{kind}/stop")
def hxy_chat_stop(kind: str):
    spec = _chat_service_spec(kind)
    proc = _chat_processes.get(kind)
    stopped_owned = False
    if proc and proc.poll() is None:
        _terminate_process(proc)
        stopped_owned = True
    _chat_processes.pop(kind, None)
    deadline = time.time() + 3
    while time.time() < deadline:
        if not _is_local_port_open(int(spec["port"])):
            break
        time.sleep(0.15)
    status = _chat_service_status(kind)
    if status["external"]:
        message = f"端口 {spec['port']} 仍有外部服务占用，软件只能停止自己启动的聊天服务。"
    elif status["running"]:
        message = "已发送停止请求，但端口仍在释放中，请稍后刷新状态。"
    elif stopped_owned:
        message = "服务已停止"
    else:
        message = "没有检测到由软件启动的聊天服务"
    return {**status, "message": message}


def _chat_client_page(kind: str, desktop_theme: str):
    client = _chat_service_spec(kind)["client"]
    if not client.is_file():
        raise HTTPException(404, "聊天页面不存在")
    if desktop_theme not in {"light", "dark"}:
        return FileResponse(client)
    theme = (HXY_CHAT_ROOT / "desktop-theme.html").read_text(encoding="utf-8")
    document = client.read_text(encoding="utf-8")
    document = document.replace('<html lang="zh-CN">', f'<html lang="zh-CN" data-desk-theme="{desktop_theme}">', 1)
    return HTMLResponse(document.replace("</head>", theme + "\n</head>", 1))


@app.get("/hxy-chat/group")
def hxy_chat_group_client(desktop_theme: str = ""):
    return _chat_client_page("group", desktop_theme)


@app.get("/hxy-chat/single")
def hxy_chat_single_client(desktop_theme: str = ""):
    return _chat_client_page("single", desktop_theme)
