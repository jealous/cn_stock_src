from cn_stock_src.sina.sina_stock import SinaStock, fetch_daily_k_line
from cn_stock_src.sina.sina_stock_info import SinaStockInfo

__author__ = 'Cedric Zhuang'

__all__ = ["latest", "latest_company_info", "daily_k_line"]


def latest(*indices):
    return SinaStock.latest(indices)


def latest_company_info(*indices):
    return SinaStockInfo.latest(indices)


def daily_k_line(index, **kwargs):
    return fetch_daily_k_line(index, **kwargs)
