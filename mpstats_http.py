"""Shared HTTP transport. Never forward the account key outside the API."""
import json
import os
import re
from typing import Any
import httpx

TOKEN = os.environ.get("MPSTATS_TOKEN", "").strip()
MAX_RESPONSE_CHARS = int(os.environ.get("MAX_RESPONSE_CHARS", "25000"))
TIMEOUT = float(os.environ.get("MPSTATS_TIMEOUT", "90"))

API_ROOT = "https://mpstats.io/api"
BASES = {
    "wb": f"{API_ROOT}/analytics/v1/wb",
    "oz": f"{API_ROOT}/analytics/v1/oz",
    "ym": API_ROOT,
}

MARKET_ALIASES = {
    "wb": "wb", "wildberries": "wb", "вб": "wb", "вайлдберриз": "wb",
    "oz": "oz", "ozon": "oz", "озон": "oz",
    "ym": "ym", "yandex": "ym", "yandex_market": "ym", "яндекс": "ym",
    "яндекс маркет": "ym", "ям": "ym",
}

def _market(value: str) -> str:
    key = (value or "wb").strip().lower()
    if key not in MARKET_ALIASES:
        raise ValueError(
            f"Неизвестный маркетплейс: {value}. Допустимо: wb, oz, ym."
        )
    return MARKET_ALIASES[key]


def _body(start: int, limit: int, sort_by: str | None, sort_dir: str,
          filters: dict[str, Any] | None) -> dict[str, Any]:
    sort_model: list[dict[str, str]] = []
    if sort_by:
        sort_model = [{"colId": sort_by, "sort": sort_dir}]
    start = max(0, int(start))
    # API не отдаёт больше 500 строк за запрос
    limit = min(max(1, int(limit)), 500)
    return {
        "startRow": start,
        "endRow": start + limit,
        "filterModel": filters or {},
        "sortModel": sort_model,
    }


def _page(payload: Any, start: int, limit: int) -> Any:
    """Часть методов игнорирует пагинацию и отдаёт всё — режем на своей стороне."""
    start = max(0, int(start))
    limit = max(1, int(limit))
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        rows = payload["data"]
        if len(rows) > limit:
            payload = dict(payload)
            payload["total"] = payload.get("total") or len(rows)
            payload["data"] = rows[start:start + limit]
    elif isinstance(payload, list) and len(payload) > limit:
        total = len(payload)
        payload = {"total": total, "data": payload[start:start + limit]}
    return payload


def _trim(payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if len(text) <= MAX_RESPONSE_CHARS:
        return text
    cut = text[:MAX_RESPONSE_CHARS]
    return (
        cut
        + f'\n\n[ОБРЕЗАНО: ответ {len(text)} символов, показано '
        f'{MAX_RESPONSE_CHARS}. Уменьши limit или сузь период/фильтр.]'
    )


def api_url(method: str, base: str, path: str) -> str:
    if method.upper() not in ("GET", "POST") or base not in BASES.values():
        raise ValueError("Unsupported MPSTATS request")
    if path.startswith(API_ROOT + "/"):
        relative = path[len(API_ROOT) + 1:]
    else:
        relative = (base + "/" + path.removeprefix("/"))[len(API_ROOT) + 1:]
    if relative == "user/report_api_limit" and method.upper() == "GET":
        return API_ROOT + "/" + relative
    if not re.fullmatch(r"(?:analytics/v1/(?:wb|oz)|ym/get|ozon)(?:/[a-zA-Z0-9_-]+)+", relative):
        raise ValueError("Use an MPSTATS analytics path without a query string")
    return API_ROOT + "/" + relative


async def _call(method: str, base: str, path: str,
                params: dict[str, Any] | None = None,
                body: dict[str, Any] | None = None) -> Any:
    if not TOKEN:
        raise RuntimeError(
            "MPSTATS_TOKEN не задан на сервере — добавь переменную окружения."
        )
    url = api_url(method, base, path)
    clean = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
    if any(k.lower().strip() in {"auth-token", "token", "x-mpstats-token", "authorization"} for k in clean):
        raise ValueError("Do not include credentials in query parameters")
    headers = {
        "X-Mpstats-TOKEN": TOKEN,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False) as client:
        resp = await client.request(
            method.upper(), url, params=clean, headers=headers,
            json=body if method.upper() == "POST" else None,
        )
    if 300 <= resp.status_code < 400:
        raise RuntimeError("MPSTATS redirect blocked")
    if resp.status_code == 401:
        raise RuntimeError("401: неверный или просроченный токен MPSTATS.")
    if resp.status_code == 429:
        retry = resp.headers.get("Retry-After", "?")
        retry = retry if retry.isdecimal() else "?"
        raise RuntimeError(
            f"429: превышен лимит запросов MPSTATS. Повторить через {retry} с."
        )
    if resp.status_code >= 400:
        raise RuntimeError(f"MPSTATS API HTTP {resp.status_code}")
    try:
        return json.loads(resp.text.replace(TOKEN, "[redacted]"))
    except ValueError:
        raise RuntimeError("MPSTATS returned invalid JSON") from None
