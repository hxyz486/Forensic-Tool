"""Timestamp conversion with explicit epochs and exact integer arithmetic."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from decimal import Decimal, ROUND_FLOOR, localcontext
from typing import Any

from fastapi import HTTPException


UNIX_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
APPLE_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)
WINDOWS_EPOCH = datetime(1601, 1, 1, tzinfo=timezone.utc)
NANOSECONDS = 1_000_000_000
JS_SAFE_INTEGER = (1 << 53) - 1

ALIASES = {
    "unix_s": "unix", "seconds": "unix",
    "milliseconds": "unix_ms", "microseconds": "unix_us",
    "nanoseconds": "unix_ns", "filetime": "windows_filetime",
    "chrome": "webkit", "chrome_webkit": "webkit", "datetime": "iso",
    "ios": "apple", "cocoa": "apple", "mac_absolute": "apple", "nsdate": "apple",
}
FORMATS = {
    "unix": (UNIX_EPOCH, NANOSECONDS),
    "unix_ms": (UNIX_EPOCH, 1_000_000),
    "unix_us": (UNIX_EPOCH, 1_000),
    "unix_ns": (UNIX_EPOCH, 1),
    "apple": (APPLE_EPOCH, NANOSECONDS),
    "apple_ms": (APPLE_EPOCH, 1_000_000),
    "apple_us": (APPLE_EPOCH, 1_000),
    "apple_ns": (APPLE_EPOCH, 1),
    "windows_filetime": (WINDOWS_EPOCH, 100),
    "webkit": (WINDOWS_EPOCH, 1_000),
}


def _delta_nanoseconds(dt: datetime) -> int:
    delta = dt - UNIX_EPOCH
    return ((delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds) * 1000


MIN_NANOSECONDS = _delta_nanoseconds(datetime.min.replace(tzinfo=timezone.utc))
MAX_NANOSECONDS = _delta_nanoseconds(datetime.max.replace(tzinfo=timezone.utc)) + 999


@dataclass(frozen=True)
class ParsedTimestamp:
    utc: datetime
    nanoseconds: int
    input_type: str
    requested_type: str
    epoch: datetime | None


def _detect_numeric_type(raw: str, apple: bool = False) -> str:
    digits = raw.lstrip("+-").split(".", 1)[0].lstrip("0") or "0"
    length = len(digits)
    if apple:
        if length >= 17:
            return "apple_ns"
        if length >= 14:
            return "apple_us"
        if length >= 11:
            return "apple_ms"
        return "apple"
    if length >= 19:
        return "unix_ns"
    if length == 18:
        return "windows_filetime"
    if length == 17:
        return "webkit"
    if length == 16:
        return "unix_us"
    if length >= 12:
        return "unix_ms"
    return "unix"


def parse_timestamp(value: str, input_type: str = "auto") -> ParsedTimestamp:
    raw = value.strip()
    if not raw:
        raise HTTPException(400, "请输入时间戳或时间字符串")
    if len(raw) > 256:
        raise HTTPException(400, "时间戳输入过长，请检查数值和所选单位")
    requested_type = (input_type or "auto").strip().lower()
    kind = ALIASES.get(requested_type, requested_type)
    if kind not in FORMATS and kind not in {"auto", "apple_auto", "iso"}:
        raise HTTPException(400, f"不支持的时间戳类型：{input_type}")

    numeric = re.fullmatch(r"[-+]?[0-9]+(?:\.[0-9]+)?", raw)
    try:
        if kind == "iso" or (kind == "auto" and not numeric):
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            dt = (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
            return ParsedTimestamp(dt, _delta_nanoseconds(dt), "iso", requested_type, None)
        if not numeric:
            raise HTTPException(400, "该时间戳类型需要十进制数字，请检查输入值或选择 ISO / 日期字符串")
        if kind in {"auto", "apple_auto"}:
            kind = _detect_numeric_type(raw, apple=kind == "apple_auto")
        epoch, scale = FORMATS[kind]
        # Decimal prevents rounding of 18/19 digit FILETIME and nanosecond values.
        with localcontext() as context:
            context.prec = max(40, len(raw) + 12)
            nanos = int((Decimal(raw) * scale).to_integral_value(rounding=ROUND_FLOOR))
        nanos += _delta_nanoseconds(epoch)
        if not MIN_NANOSECONDS <= nanos <= MAX_NANOSECONDS:
            raise HTTPException(400, "时间戳超出可转换的日期范围（公元 1 至 9999 年），请检查输入类型和单位")
        dt = UNIX_EPOCH + timedelta(microseconds=nanos // 1000)
        return ParsedTimestamp(dt, nanos, kind, requested_type, epoch)
    except (ValueError, OverflowError, OSError) as exc:
        raise HTTPException(400, "时间解析失败或日期超出范围，请检查输入值、时间戳类型和时区") from exc


def _json_integer(value: int) -> int | str:
    return value if abs(value) <= JS_SAFE_INTEGER else str(value)


def convert_timestamp(value: str, input_type: str, local_tz: tzinfo, timezone_label: str) -> dict[str, Any]:
    parsed = parse_timestamp(value, input_type)
    try:
        local = parsed.utc.astimezone(local_tz)
    except (ValueError, OverflowError, OSError) as exc:
        raise HTTPException(400, "转换到目标时区后日期超出范围，请调整输入值或时区") from exc
    nanos = parsed.nanoseconds
    windows_nanos = nanos - _delta_nanoseconds(WINDOWS_EPOCH)
    apple_nanos = nanos - _delta_nanoseconds(APPLE_EPOCH)
    result = {
        "status": "completed", "input": value,
        "input_type": parsed.input_type, "requested_type": parsed.requested_type,
        "epoch": parsed.epoch.isoformat() if parsed.epoch else None,
        "timezone": timezone_label, "utc": parsed.utc.isoformat(), "local": local.isoformat(),
        "unix_seconds": _json_integer(nanos // NANOSECONDS),
        "unix_milliseconds": _json_integer(nanos // 1_000_000),
        "unix_microseconds": _json_integer(nanos // 1_000),
        "unix_nanoseconds": _json_integer(nanos),
        "windows_filetime": _json_integer(windows_nanos // 100),
        "chrome_webkit": _json_integer(windows_nanos // 1_000),
        "apple_seconds": _json_integer(apple_nanos // NANOSECONDS),
        "apple_milliseconds": _json_integer(apple_nanos // 1_000_000),
        "apple_microseconds": _json_integer(apple_nanos // 1_000),
        "apple_nanoseconds": _json_integer(apple_nanos),
        "precision_note": "标准时间显示到微秒；整数时间戳保留纳秒精度，较低单位向下取整。超过安全整数范围的值以文本显示。",
    }
    if parsed.requested_type in {"auto", "apple_auto"} and parsed.input_type != "iso":
        result["detection_note"] = (
            "自动识别依据数字位数推测单位，请结合来源核对。iOS 的 Apple/Cocoa 时间从 2001 年开始；"
            "Unix 时间从 1970 年开始，两者不能仅凭数字确定。"
        )
    return result
