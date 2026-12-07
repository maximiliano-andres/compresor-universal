"""Utilidades JSON de alto rendimiento basadas en orjson (motor Rust)."""

from __future__ import annotations

from typing import Any

import orjson

JSONDecodeError = orjson.JSONDecodeError

_UTF8_BOM_BYTES = b"\xef\xbb\xbf"


def loads(data: bytes | bytearray | memoryview | str) -> Any:
    """Parsea JSON con orjson (Rust), tolerando BOM UTF-8 en archivos empresariales."""
    if isinstance(data, str):
        cleaned: bytes | str = data.lstrip("\ufeff")
    elif isinstance(data, (bytes, bytearray)):
        cleaned = bytes(data[3:]) if bytes(data[:3]) == _UTF8_BOM_BYTES else bytes(data)
    else:
        raw = bytes(data)
        cleaned = raw[3:] if raw[:3] == _UTF8_BOM_BYTES else raw
    return orjson.loads(cleaned)


def dumps_bytes(obj: Any, *, indent: bool = False) -> bytes:
    """Serializa un objeto a bytes UTF-8 compactos (o indentados) usando orjson."""
    option = orjson.OPT_INDENT_2 if indent else 0
    return orjson.dumps(obj, option=option, default=str)


def dumps_str(obj: Any, *, indent: bool = False) -> str:
    """Serializa un objeto a string UTF-8 usando orjson."""
    return dumps_bytes(obj, indent=indent).decode("utf-8")


def structlog_serializer(obj: Any, **_kwargs: Any) -> str:
    """Serializador compatible con ``structlog.processors.JSONRenderer``."""
    return dumps_str(obj, indent=False)
