"""Category, brand, seller and item analytics."""
from typing import Any
from urllib.parse import quote
from mpstats_http import BASES, _call, _market, _trim
from reports import SKU_REPORTS_WB, SKU_REPORTS_OZ, _category_tree, _entity_report

async def mpstats_categories(
    marketplace: str = "wb",
    query: str = "",
    limit: int = 100,
    date: str | None = None,
) -> str:
    """Дерево категорий маркетплейса с поиском по подстроке.

    Возвращает точные пути категорий (`path`), которые нужны всем остальным
    инструментам. Дерево большое — всегда сужай через query.

    Args:
        marketplace: wb | oz (для ym дерево не отдаётся, используй известный путь)
        query: подстрока для поиска, регистронезависимо (например «чехлы»)
        limit: сколько категорий вернуть (по умолчанию 100)
        date: дата среза YYYY-MM-DD (опционально)
    """
    market = _market(marketplace)
    if market == "ym":
        raise ValueError("Для Яндекс Маркета список категорий по API не отдаётся.")
    rows = await _category_tree(market, date)
    needle = query.strip().lower()
    if needle:
        rows = [r for r in rows
                if needle in str(r.get("path", "")).lower()
                or needle in str(r.get("name", "")).lower()]
    total = len(rows)
    rows = rows[: max(1, limit)]
    return _trim({"total_found": total, "shown": len(rows), "categories": rows})


async def mpstats_category(
    path: str,
    d1: str,
    d2: str,
    marketplace: str = "wb",
    report: str = "items",
    start: int = 0,
    limit: int = 50,
    sort_by: str | None = "revenue",
    sort_dir: str = "desc",
    fbs: int | None = None,
    filters: dict[str, Any] | None = None,
) -> str:
    """Аналитика категории: товары, разрезы по брендам/продавцам, тренды.

    Args:
        path: полный путь категории из mpstats_categories
        d1: начало периода YYYY-MM-DD
        d2: конец периода YYYY-MM-DD
        marketplace: wb | oz | ym
        report: items (товары) | categories (подкатегории) | brands | sellers |
            trends | by_date | price_segmentation | keywords | subjects (wb) |
            niches (oz) | warehouses (wb) | geography
        start: смещение для постраничной выдачи
        limit: сколько строк вернуть (максимум 5000, по умолчанию 50)
        sort_by: колонка сортировки (revenue, sales, balance, rating, comments)
        sort_dir: asc | desc
        fbs: 1 — учитывать FBS-товары
        filters: filterModel в формате MPSTATS (ag-grid)
    """
    return _trim(await _entity_report(_market(marketplace), "category", report,
                                      path, d1, d2, start, limit, sort_by,
                                      sort_dir, filters, fbs))


async def mpstats_brand(
    brand: str,
    d1: str,
    d2: str,
    marketplace: str = "wb",
    report: str = "items",
    start: int = 0,
    limit: int = 50,
    sort_by: str | None = "revenue",
    sort_dir: str = "desc",
    fbs: int | None = None,
    filters: dict[str, Any] | None = None,
) -> str:
    """Аналитика бренда: товары, категории, продавцы, динамика, тренды.

    Args:
        brand: название бренда как в карточках маркетплейса
        d1: начало периода YYYY-MM-DD
        d2: конец периода YYYY-MM-DD
        marketplace: wb | oz | ym
        report: items | categories | sellers | by_date | trends |
            price_segmentation | keywords | subjects (wb) | niches (oz) |
            warehouses (wb) | geography
        start: смещение постраничной выдачи
        limit: сколько строк вернуть
        sort_by: колонка сортировки
        sort_dir: asc | desc
        fbs: 1 — учитывать FBS
        filters: filterModel в формате MPSTATS
    """
    return _trim(await _entity_report(_market(marketplace), "brand", report,
                                      brand, d1, d2, start, limit, sort_by,
                                      sort_dir, filters, fbs))


async def mpstats_seller(
    seller: str,
    d1: str,
    d2: str,
    marketplace: str = "wb",
    report: str = "items",
    start: int = 0,
    limit: int = 50,
    sort_by: str | None = "revenue",
    sort_dir: str = "desc",
    fbs: int | None = None,
    filters: dict[str, Any] | None = None,
) -> str:
    """Аналитика продавца: ассортимент, категории, бренды, динамика.

    Args:
        seller: id продавца или название (для wb — supplier_id)
        d1: начало периода YYYY-MM-DD
        d2: конец периода YYYY-MM-DD
        marketplace: wb | oz | ym
        report: items | categories | brands | by_date | trends |
            price_segmentation | keywords | subjects (wb) | niches (oz) |
            warehouses (wb) | geography
        start: смещение постраничной выдачи
        limit: сколько строк вернуть
        sort_by: колонка сортировки
        sort_dir: asc | desc
        fbs: 1 — учитывать FBS
        filters: filterModel в формате MPSTATS
    """
    return _trim(await _entity_report(_market(marketplace), "seller", report,
                                      seller, d1, d2, start, limit, sort_by,
                                      sort_dir, filters, fbs))


async def mpstats_sku(
    sku: str,
    marketplace: str = "wb",
    report: str = "card",
    d1: str | None = None,
    d2: str | None = None,
    date: str | None = None,
) -> str:
    """Аналитика конкретного товара по его id на маркетплейсе.

    Args:
        sku: идентификатор товара (артикул WB / SKU Ozon / id ЯМ)
        marketplace: wb | oz | ym
        report: card (карточка) | full | sales (продажи и остатки) |
            by_period | balance | balance_sizes | balance_colors |
            sales_sizes | sales_heatmap | stores | search_stats | keywords |
            keywords_hourly | comments | comments_ai (oz) | by_day (oz) |
            categories (oz) | faq (wb) | photos_history (wb)
        d1: начало периода YYYY-MM-DD (для исторических отчётов)
        d2: конец периода YYYY-MM-DD
        date: конкретная дата среза (для balance / by_day)
    """
    market = _market(marketplace)
    params = {"d1": d1, "d2": d2, "date": date}
    if market == "ym":
        return _trim(await _call("GET", BASES["ym"],
                                 f"ym/get/item/{quote(str(sku))}/sales", params))
    table = SKU_REPORTS_WB if market == "wb" else SKU_REPORTS_OZ
    if report not in table:
        raise ValueError(
            f"Отчёт {report} недоступен для {market}. Доступно: {sorted(table)}"
        )
    suffix = table[report]
    api_path = f"items/{quote(str(sku))}" + (f"/{suffix}" if suffix else "")
    return _trim(await _call("GET", BASES[market], api_path, params))
