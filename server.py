"""ChatGPT and Claude entry point."""
import os
import re
from typing import Any, Literal
from typing_extensions import TypedDict

import httpx
from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

import catalog
import insights
from mpstats_http import TOKEN, BASES, API_ROOT, _call, _trim, _market

MCP_PATH = os.environ.get("MCP_PATH", "").strip()
PORT = int(os.environ.get("PORT", "8000"))


def auth_config():
    """Keep the original private route until OAuth is explicitly enabled."""
    keys = ("MCP_PUBLIC_ORIGIN", "MCP_GITHUB_CLIENT_ID", "MCP_GITHUB_CLIENT_SECRET",
            "MCP_GITHUB_USER_ID")
    origin, client, secret, owner = values = [os.getenv(k, "").strip() for k in keys]
    if not any(values):
        return None
    if not all(values) or not re.fullmatch(r"https://[a-zA-Z0-9.-]+", origin) or not re.fullmatch(r"[1-9][0-9]*", owner):
        raise RuntimeError("Incomplete GitHub OAuth configuration")
    from fastmcp.server.auth.providers.github import GitHubProvider

    class OwnerOnly(GitHubProvider):
        async def verify_token(self, token):
            verified = await super().verify_token(token)
            if verified is None:
                return None
            claims = verified.claims or {}
            if str(claims.get("sub")) != owner:
                return None
            return verified

    return OwnerOnly(client_id=client, client_secret=secret, base_url=origin)


def endpoint(auth, path):
    if auth is not None:
        return "/mcp"
    if not re.fullmatch(r"/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]{24,}/mcp", path):
        raise RuntimeError("Configure OAuth or a private MCP_PATH with a random segment.")
    return path


AUTH = auth_config()
mcp = FastMCP(
    auth=AUTH,
    name="MPSTATS",
    instructions=(
        "Аналитика маркетплейсов MPSTATS: Wildberries (wb), Ozon (oz), "
        "Яндекс Маркет (ym).\n"
        "Порядок работы: сначала найти точный путь категории через "
        "mpstats_categories (поиск по подстроке), затем запрашивать отчёты.\n"
        "Даты всегда в формате YYYY-MM-DD, период d1..d2. Для сравнения "
        "периодов — mpstats_compare.\n"
        "Списочные отчёты постраничные: параметры start/limit, сортировка "
        "sort_by/sort_dir.\n"
        "Если готового инструмента не хватает — mpstats_request (сырой вызов "
        "отчёта API).\n"
        "Данные MPSTATS содержат выбросы (ошибки цен продавцов, несовпадение "
        "единиц). Перед выводом проверять порядок величин и явно помечать "
        "аномалии, а не выдавать их за факт."
    ),
)

for tool in (catalog.mpstats_categories, catalog.mpstats_category, catalog.mpstats_brand,
             catalog.mpstats_seller, catalog.mpstats_sku, insights.mpstats_subject,
             insights.mpstats_similar, insights.mpstats_compare, insights.mpstats_forecast):
    mcp.tool(tool)


class QueryItem(TypedDict):
    name: str
    value: str | int | float | bool


@mcp.tool(annotations={"readOnlyHint": True, "destructiveHint": False})
async def mpstats_account_limits() -> str:
    """Проверить остаток лимита MPSTATS. Совместимость с ChatGPT."""
    return _trim(await _call("GET", API_ROOT, "user/report_api_limit"))


@mcp.tool
async def mpstats_query(
    path: str,
    method: Literal["GET", "POST"] = "GET",
    query: list[QueryItem] | None = None,
    body: dict[str, Any] | None = None,
) -> str:
    """Запрос отчёта относительно /api/, например analytics/v1/oz/category/items."""
    if method == "GET" and body is not None:
        raise ValueError("GET does not accept a request body")
    if body is not None:
        start = int(body.get("startRow", 0))
        end = int(body.get("endRow", start))
        if not (0 <= start <= end <= start + 500):
            raise ValueError("Request a maximum of 500 rows at a time")
    params: dict[str, list[Any]] = {}
    for item in query or []:
        name = item["name"].strip()
        if not name:
            raise ValueError("Missing query parameter name")
        params.setdefault(name, []).append(item["value"])
    return _trim(await _call(method, API_ROOT, path, params, body))


@mcp.tool
async def mpstats_api_limit() -> str:
    """Остаток лимита запросов к API MPSTATS по текущему тарифу.

    Вызывать первым при подозрении на 429 или перед тяжёлой серией запросов.
    """
    return _trim(await _call("GET", API_ROOT, "user/report_api_limit"))


@mcp.tool
async def mpstats_request(
    path: str,
    method: str = "GET",
    marketplace: str = "wb",
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> str:
    """Запрос аналитического отчёта MPSTATS API, если готового инструмента нет.

    Args:
        path: путь относительно базы маркетплейса, например category/niches
            или items/123456/keywords. Можно также указать путь от api/ или полный URL отчёта https://mpstats.io/api/.
        method: GET | POST
        marketplace: wb | oz | ym — какую базу использовать
        params: query-параметры (d1, d2, path, fbs и т.д.)
        body: тело POST-запроса; по умолчанию стандартная пагинация
    """
    market = _market(marketplace)
    base = BASES[market]
    if path.startswith("api/"):
        base, path = API_ROOT, path[4:]
    payload = body
    if method.upper() == "POST" and payload is None:
        payload = {"startRow": 0, "endRow": 50, "filterModel": {},
                   "sortModel": [{"colId": "revenue", "sort": "desc"}]}
    return _trim(await _call(method, base, path, params, payload))


# --------------------------------------------------------------------------- #
# Служебные роуты
# --------------------------------------------------------------------------- #
@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "token_configured": bool(TOKEN)})


if __name__ == "__main__":
    import uvicorn
    app = mcp.http_app(path=endpoint(AUTH, MCP_PATH))
    uvicorn.run(app, host="0.0.0.0", port=PORT, access_log=False)
