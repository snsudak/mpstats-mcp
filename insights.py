"""Subject analytics, similar items, comparison and forecasting."""
from mpstats_http import BASES, _body, _call, _market, _page, _trim

async def mpstats_subject(
    subject: str,
    d1: str,
    d2: str,
    report: str = "items",
    start: int = 0,
    limit: int = 50,
    sort_by: str | None = "revenue",
    sort_dir: str = "desc",
    fbs: int | None = None,
) -> str:
    """Ниша (предмет) Wildberries — аналитика по предмету, а не по категории.

    Args:
        subject: id предмета WB (числовой) или его название
        d1: начало периода YYYY-MM-DD
        d2: конец периода YYYY-MM-DD
        report: items | categories | brands | sellers | trends | by_date |
            keywords | geography | similar | warehouses | price_segmentation
        start: смещение постраничной выдачи
        limit: сколько строк вернуть
        sort_by: колонка сортировки
        sort_dir: asc | desc
        fbs: 1 — учитывать FBS
    """
    params = {"path": subject, "d1": d1, "d2": d2}
    if fbs is not None:
        params["fbs"] = fbs
    body = _body(start, limit, sort_by, sort_dir, None)
    data = await _call("POST", BASES["wb"], f"subject/{report}", params, body)
    return _trim(_page(data, start, limit))


async def mpstats_similar(
    sku: str,
    report: str = "items",
    family: str = "similar",
    d1: str | None = None,
    d2: str | None = None,
    start: int = 0,
    limit: int = 50,
    sort_by: str | None = "revenue",
    sort_dir: str = "desc",
) -> str:
    """Похожие товары Wildberries и аналитика по этой выборке.

    Args:
        sku: артикул WB, вокруг которого строится выборка
        report: items | categories | brands | sellers | trends | by_date |
            keywords | warehouses | price_segmentation
        family: similar (похожие по WB) | identical (ИИ-аналоги MPSTATS) |
            identical_wb (аналоги WB) | in_similar (у кого товар в похожих)
        d1: начало периода YYYY-MM-DD
        d2: конец периода YYYY-MM-DD
        start: смещение постраничной выдачи
        limit: сколько строк вернуть
        sort_by: колонка сортировки
        sort_dir: asc | desc
    """
    if family not in {"similar", "identical", "identical_wb", "in_similar"}:
        raise ValueError("family: similar | identical | identical_wb | in_similar")
    params = {"path": sku, "d1": d1, "d2": d2}
    body = _body(start, limit, sort_by, sort_dir, None)
    data = await _call("POST", BASES["wb"], f"{family}/{report}", params, body)
    return _trim(_page(data, start, limit))


async def mpstats_compare(
    value: str,
    d11: str,
    d12: str,
    d21: str,
    d22: str,
    marketplace: str = "wb",
    entity: str = "category",
    limit: int = 50,
    fbs: int | None = None,
) -> str:
    """Сравнение двух периодов по категории, бренду, продавцу или нише.

    Args:
        value: путь категории / бренд / id продавца / id предмета
        d11: начало первого периода YYYY-MM-DD
        d12: конец первого периода YYYY-MM-DD
        d21: начало второго периода YYYY-MM-DD
        d22: конец второго периода YYYY-MM-DD
        marketplace: wb | oz | ym
        entity: category | brand | seller | subject (только wb)
        limit: сколько строк вернуть
        fbs: 1 — учитывать FBS
    """
    market = _market(marketplace)
    params = {"path": value, "d11": d11, "d12": d12, "d21": d21, "d22": d22}
    if fbs is not None:
        params["fbs"] = fbs
    body = _body(0, limit, None, "desc", None)
    if market == "ym":
        data = await _call("POST", BASES["ym"], f"ym/get/{entity}/compare",
                           params, body)
    else:
        data = await _call("POST", BASES[market], f"{entity}/compare", params, body)
    return _trim(_page(data, 0, limit))


async def mpstats_forecast(
    path: str,
    report: str = "forecast/daily",
    entity: str = "category",
    period: str | None = None,
) -> str:
    """ИИ-прогнозы и сезонность Wildberries по категории или нише.

    Args:
        path: путь категории или id предмета
        report: forecast/daily | forecast/trend | season_effects/annual |
            season_effects/weekly
        entity: category | subject
        period: период для прогноза (опционально)
    """
    params = {"path": path, "period": period}
    return _trim(await _call("GET", BASES["wb"], f"{entity}/{report}", params))
