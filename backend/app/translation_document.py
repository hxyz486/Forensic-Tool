"""Translate plist field labels without changing their evidence values.

The XML parser supplies the actual key locations.  Annotations are inserted
into the original UTF-8 text, so formatting, escaped text, and data payloads
are preserved.  No DTD is fetched and no Base64 payload is decoded.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from xml.parsers import expat


MAX_TEXT_CHARS = 8000
MAX_DOCUMENT_CHARS = 2_000_000
_MAX_XML_DEPTH = 128
_VALUES = frozenset({"dict", "array", "string", "integer", "real", "date", "data", "true", "false"})
_CONTAINERS = frozenset({"plist", "dict", "array"})
_APPLE_DTD = frozenset({
    "http://www.apple.com/DTDs/PropertyList-1.0.dtd",
    "https://www.apple.com/DTDs/PropertyList-1.0.dtd",
})
_INTEGER = re.compile(r"[+-]?[0-9]+|0x[0-9a-fA-F]+")
_REAL = re.compile(r"[+-]?(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|inf(?:inity)?|nan)", re.I)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_BASE64 = re.compile(r"[A-Za-z0-9+/]*={0,2}")
_XML_WHITESPACE = re.compile(r"[ \t\r\n]")
_PLIST_MARKUP = re.compile(r"<plist(?=[\s/>]|$)|<!DOCTYPE\s+plist(?=[\s>\[]|$)", re.I)


@dataclass
class _Element:
    name: str
    children: list[str] = field(default_factory=list)
    text: list[str] = field(default_factory=list)
    self_closing: bool = False
    opening_end: int = 0


@dataclass(frozen=True)
class _Key:
    text: str
    end: int


def _trim_input(text: str) -> str:
    if not isinstance(text, str):
        raise ValueError("待翻译文本必须是字符串")
    source = text.strip()
    if not source:
        raise ValueError("请输入待翻译文本")
    if len(source) > MAX_DOCUMENT_CHARS:
        raise ValueError(f"文档不能超过 {MAX_DOCUMENT_CHARS:,} 个字符")
    return source


def _parse_plist(source: str) -> tuple[bytes, list[_Key]]:
    try:
        original = source.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError("plist 文档包含无效的 Unicode 字符") from exc
    parser = expat.ParserCreate(encoding="utf-8")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    stack: list[_Element] = []
    keys: list[_Key] = []
    root_seen = False

    def reject(message: str) -> None:
        raise ValueError(message)

    def tag_end(start: int) -> int:
        # Expat has already validated the tag.  Quoted attribute values can
        # contain ">", so do not use a naive first-angle-bracket search.
        quote = 0
        for index in range(start, len(original)):
            char = original[index]
            if quote:
                if char == quote:
                    quote = 0
            elif char in (34, 39):
                quote = char
            elif char == 62:
                return index + 1
        reject("plist XML 标签不完整")
        return 0

    def start_element(name: str, attrs: dict[str, str]) -> None:
        nonlocal root_seen
        if len(stack) >= _MAX_XML_DEPTH:
            reject("plist 文档嵌套层数过多")
        if not stack:
            if root_seen or name != "plist":
                reject("文档必须是完整的 XML plist")
            root_seen = True
            if set(attrs) - {"version"} or attrs.get("version", "1.0") != "1.0":
                reject("不支持的 plist 版本或属性")
        else:
            parent = stack[-1]
            if attrs:
                reject("plist 字段不能包含自定义 XML 属性")
            if parent.name == "dict":
                expected_key = len(parent.children) % 2 == 0
                if (expected_key and name != "key") or (not expected_key and name not in _VALUES):
                    reject("plist 字典必须按 key 与值成对排列")
            elif parent.name in {"plist", "array"}:
                if name not in _VALUES or (parent.name == "plist" and parent.children):
                    reject("plist 根节点必须包含一个有效值")
            else:
                reject("plist 标量字段不能包含子元素")
            parent.children.append(name)
        start = parser.CurrentByteIndex
        opening_end = tag_end(start)
        self_closing = original[start:opening_end - 1].rstrip().endswith(b"/")
        stack.append(_Element(name, self_closing=self_closing, opening_end=opening_end))

    def text_data(text: str) -> None:
        if stack:
            stack[-1].text.append(text)
        elif text.strip():
            reject("plist XML 根节点外包含文本")

    def end_element(name: str) -> None:
        item = stack.pop()
        value = "".join(item.text)
        stripped = value.strip()
        if name in _CONTAINERS:
            if stripped:
                reject("plist 容器中包含无效文本")
            if name == "plist" and len(item.children) != 1:
                reject("plist 根节点必须包含一个有效值")
            if name == "dict" and len(item.children) % 2:
                reject("plist 字典缺少字段值")
        elif name == "key":
            end = item.opening_end if item.self_closing else tag_end(parser.CurrentByteIndex)
            keys.append(_Key(value, end))
        elif name == "integer" and not _INTEGER.fullmatch(stripped):
            reject("plist integer 字段不是有效整数")
        elif name == "real" and not _REAL.fullmatch(stripped):
            reject("plist real 字段不是有效数字")
        elif name == "date":
            if not _DATE.fullmatch(stripped):
                reject("plist date 字段格式无效")
            try:
                datetime.strptime(stripped, "%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                reject("plist date 字段日期无效")
        elif name == "data":
            # Validate the alphabet and padding without decoding evidence.
            compact = _XML_WHITESPACE.sub("", value)
            if len(compact) % 4 or not _BASE64.fullmatch(compact):
                reject("plist data 字段不是有效 Base64")
        elif name in {"true", "false"} and stripped:
            reject("plist 布尔字段不能包含文本")

    def doctype(name: str, system_id: str | None, public_id: str | None, has_subset: bool) -> None:
        if (has_subset or name != "plist" or system_id not in _APPLE_DTD
                or public_id not in {None, "-//Apple//DTD PLIST 1.0//EN"}):
            reject("plist 文档不允许自定义 DTD 或实体")

    def entity(*_args: object) -> None:
        reject("plist 文档不允许自定义实体")

    def external_entity(*_args: object) -> int:
        reject("plist 文档不允许读取外部实体")
        return 0

    def xml_declaration(_version: str, encoding: str | None, _standalone: int) -> None:
        if encoding is not None and encoding.lower() not in {"utf-8", "utf8"}:
            reject("plist 文档编码声明必须为 UTF-8，才能保留原文并添加中文注释")

    parser.StartElementHandler = start_element
    parser.EndElementHandler = end_element
    parser.CharacterDataHandler = text_data
    parser.StartDoctypeDeclHandler = doctype
    parser.EntityDeclHandler = entity
    parser.ExternalEntityRefHandler = external_entity
    parser.XmlDeclHandler = xml_declaration
    try:
        parser.Parse(original, True)
    except expat.ExpatError as exc:
        raise ValueError(f"plist XML 无效（第 {exc.lineno} 行，第 {exc.offset + 1} 列）") from exc
    if not root_seen or stack:
        reject("文档必须是完整的 XML plist")
    return original, keys


def is_plist_document(text: str) -> bool:
    """Return whether text is a complete, safe XML property-list document."""
    try:
        _parse_plist(_trim_input(text))
        return True
    except ValueError:
        return False


def looks_like_plist_document(text: str) -> bool:
    """Recognize plist-shaped input that must be validated before inference.

    This intentionally includes truncated or unsafe documents.  Ordinary
    sentences mentioning an XML tag are not classified as documents.
    """
    if not isinstance(text, str):
        return False
    source = text.lstrip("\ufeff \t\r\n")
    return source.startswith("<") and _PLIST_MARKUP.search(source) is not None


def validate_translation_input(text: str) -> str:
    """Trim input; permit large inputs only when they are valid XML plists."""
    source = _trim_input(text)
    if looks_like_plist_document(source):
        _parse_plist(source)
    elif len(source) > MAX_TEXT_CHARS:
        try:
            _parse_plist(source)
        except ValueError as exc:
            raise ValueError(f"普通文本不能超过 {MAX_TEXT_CHARS:,} 个字符；较长输入必须是完整有效的 XML plist。{exc}") from exc
    return source


def _safe_comment(text: str) -> str:
    # XML 1.0 disallows these characters even inside a comment.  Keep the
    # model output from breaking otherwise unchanged evidence XML.
    safe = "".join(
        char if (char in "\t\n\r" or "\x20" <= char <= "\ud7ff"
                 or "\ue000" <= char <= "\ufffd" or "\U00010000" <= char <= "\U0010ffff")
        else "\ufffd"
        for char in text
    ).strip().replace("--", "—")
    return f"<!-- 中文：{safe} -->"


def annotate_plist(text: str, translate_label: Callable[[str], str]) -> str:
    """Add Chinese comments after real keys, preserving all original values.

    The callback receives decoded key text.  Repeated labels share one
    translation within this document; empty labels receive no annotation.
    """
    source = _trim_input(text)
    original, keys = _parse_plist(source)
    translations: dict[str, bytes] = {}
    fragments: list[bytes] = []
    last = 0
    for key in keys:
        if not key.text.strip():
            continue
        comment = translations.get(key.text)
        if comment is None:
            translated = translate_label(key.text)
            if not isinstance(translated, str) or not translated.strip():
                raise RuntimeError("plist 字段翻译未返回有效结果")
            comment = _safe_comment(translated).encode("utf-8")
            translations[key.text] = comment
        fragments.extend((original[last:key.end], comment))
        last = key.end
    fragments.append(original[last:])
    return b"".join(fragments).decode("utf-8")
