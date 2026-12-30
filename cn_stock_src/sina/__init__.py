from cn_stock_src.sina.sina_stock import SinaStock, fetch_daily_k_line
from cn_stock_src.sina.sina_stock_info import SinaStockInfo

__author__ = 'Cedric Zhuang'

__all__ = ["latest", "latest_company_info", "daily_k_line"]


def latest(*indices, fallback=True, method=None, session=None, timeout=30):
    """Sina realtime quotes with optional Tencent fallback on transient failures."""
    import logging
    from cn_stock_src.cn_stock_base import is_fallback_error
    log = logging.getLogger(__name__)

    try:
        df = SinaStock.latest(indices, method=method, session=session,
                              timeout=timeout)
    except Exception as exc:
        if not fallback or not is_fallback_error(exc):
            raise
        log.warning('sina realtime stage failed (%s), falling back to tencent', exc)
    else:
        if not df.empty:
            return df
        if not fallback:
            raise ValueError('sina returned no quote data')
        log.warning('sina realtime stage failed (empty result), falling back to tencent')

    from cn_stock_src.tencent import TencentStock
    return TencentStock.latest(indices, method=method, session=session,
                               timeout=timeout)


def latest_company_info(*indices, method=None, session=None, timeout=30):
    return SinaStockInfo.latest(indices, method=method, session=session,
                                timeout=timeout)


def daily_k_line(index, **kwargs):
    return fetch_daily_k_line(index, **kwargs)
