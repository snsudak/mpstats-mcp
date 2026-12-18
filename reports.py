"""Report routing and category cache."""
import asyncio
import time
from typing import Any
from mpstats_http import BASES, _body, _call, _page

# --------------------------------------------------------------------------- #
# Роутинг отчётов
# --------------------------------------------------------------------------- #
# Отчёты, доступные по сущностям category / brand / seller для WB и Ozon.
WB_ENTITY_REPORTS = {
    "items", "categories", "brands", "sellers", "trends", "by_date",
    "price_segmentation", "subjects", "keywords", "warehouses", "geography",
    "niches",
}
OZ_ENTITY_REPORTS = {
    "items", "categories", "brands", "sellers", "trends", "by_date",
    "price_segmentation", "keywords", "niches", "geography",
}

# Яндекс Маркет живёт на старых путях ym/get/...
YM_ROUTES = {
    ("category", "items"): ("POST", "ym/get/category"),
    ("category", "categories"): ("GET", "ym/get/category/categories"),
    ("category", "sellers"): ("GET", "ym/get/category/sellers"),
    ("category", "brands"): ("GET", "ym/get/category/brands"),
    ("category", "by_date"): ("GET", "ym/get/category/by_date"),
    ("category", "price_segmentation"): ("GET", "ym/get/category/price_segmentation"),
    ("brand", "items"): ("POST", "ym/get/brand"),
    ("brand", "categories"): ("GET", "ym/get/brand/categories"),
    ("brand", "sellers"): ("GET", "ym/get/brand/sellers"),
    ("brand", "by_date"): ("GET", "ym/get/brand/by_date"),
    ("brand", "price_segmentation"): ("GET", "ym/get/brand/price_segmentation"),
    ("seller", "items"): ("POST", "ym/get/seller"),
    ("seller", "categories"): ("GET", "ym/get/seller/categories"),
    ("seller", "brands"): ("GET", "ym/get/seller/brands"),
    ("seller", "by_date"): ("GET", "ym/get/seller/by_date"),
    ("seller", "price_segmentation"): ("GET", "ym/get/seller/price_segmentation"),
}

SKU_REPORTS_WB = {
    "card": "", "full": "full", "by_period": "by_period",
    "balance": "balance/stores", "balance_sizes": "balance/sizes",
    "balance_stores_sizes": "balance/stores_and_sizes",
    "balance_colors": "balance/colors",
    "sales": "sales/stores", "sales_sizes": "sales/sizes",
    "sales_heatmap": "sales/heatmap", "stores": "stores",
    "search_stats": "search_stats", "keywords": "keywords",
    "keywords_hourly": "keywords/hourly", "comments": "comments",
    "faq": "faq", "photos_history": "photos_history",
}
SKU_REPORTS_OZ = {
    "card": "full", "full": "full", "sales": "sales", "by_day": "by_day",
    "balance": "balance", "categories": "categories", "keywords": "keywords",
    "by_period": "by_period", "search_stats": "search_stats",
    "stores": "stores", "comments": "comments",
    "comments_ai": "comments/ai_recommendations",
}


async def _entity_report(market: str, entity: str, report: str, path: str,
                         d1: str | None, d2: str | None, start: int, limit: int,
                         sort_by: str | None, sort_dir: str,
                         filters: dict[str, Any] | None, fbs: int | None) -> Any:
    params = {"path": path, "d1": d1, "d2": d2}
    if fbs is not None:
        params["fbs"] = fbs

    if market == "ym":
        route = YM_ROUTES.get((entity, report))
        if not route:
            raise ValueError(
                f"Для Яндекс Маркета нет отчёта {entity}/{report}. "
                f"Доступно: {sorted(r for (e, r) in YM_ROUTES if e == entity)}"
            )
        method, api_path = route
        body = _body(start, limit, sort_by, sort_dir, filters) if method == "POST" else None
        data = await _call(method, BASES["ym"], api_path, params, body)
        return _page(data, start, limit)

    allowed = WB_ENTITY_REPORTS if market == "wb" else OZ_ENTITY_REPORTS
    if report not in allowed:
        raise ValueError(
            f"Отчёт {report} недоступен для {market}/{entity}. "
            f"Доступно: {sorted(allowed)}"
        )
    body = _body(start, limit, sort_by, sort_dir, filters)
    data = await _call("POST", BASES[market], f"{entity}/{report}", params, body)
    return _page(data, start, limit)


# Дерево категорий кэшируется: API отдаёт максимум 500 строк за запрос,
# а полное дерево — это десятки страниц, то есть десятки единиц лимита.
_CAT_CACHE: dict[str, tuple[float, list[Any]]] = {}
_CAT_TTL = 21600  # 6 часов
_CAT_PAGE = 500  # ограничение API на диапазон строк
_CAT_LOCKS: dict[str, asyncio.Lock] = {}


async def _category_tree(market: str, date: str | None) -> list[Any]:
    """Полное дерево категорий одним запросом (эндпоинт отдаёт его целиком)."""
    key = f"{market}:{date or ''}"
    lock = _CAT_LOCKS.setdefault(key, asyncio.Lock())
    async with lock:
        hit = _CAT_CACHE.get(key)
        now = time.time()
        if hit and now - hit[0] < _CAT_TTL:
            return hit[1]
        body = {"startRow": 0, "endRow": _CAT_PAGE,
                "filterModel": {}, "sortModel": []}
        data = await _call("POST", BASES[market], "category/list",
                           {"date": date}, body)
        rows = data.get("data", data) if isinstance(data, dict) else data
        rows = rows if isinstance(rows, list) else []
        _CAT_CACHE[key] = (time.time(), rows)
        return rows
