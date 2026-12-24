"""SafeJSONResponse to guarantee zero NaN/Infinity/Decimal serialization crashes."""
from __future__ import annotations

import datetime
import decimal
import json
import math
from typing import Any

from fastapi.responses import JSONResponse


def sanitize_for_json(obj: Any) -> Any:
    """Recursively replace NaN, Infinity, -Infinity with None and convert non-JSON types."""
    if obj is None:
        return None
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, int):
        return obj
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, str):
        return obj
    if isinstance(obj, decimal.Decimal):
        f_val = float(obj)
        return None if (math.isnan(f_val) or math.isinf(f_val)) else f_val
    if isinstance(obj, (datetime.datetime, datetime.date, datetime.time)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [sanitize_for_json(v) for v in obj]
    # Handle PyArrow / NumPy scalar objects if present
    if hasattr(obj, "as_py"):
        return sanitize_for_json(obj.as_py())
    if hasattr(obj, "item"):
        return sanitize_for_json(obj.item())
    return str(obj)


class SafeJSONResponse(JSONResponse):
    """JSONResponse subclass that cleans NaN/Inf/Decimal values prior to rendering."""

    def render(self, content: Any) -> bytes:
        cleaned = sanitize_for_json(content)
        return json.dumps(
            cleaned,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
