# coding=utf-8
from cn_stock_src.cn_stock_util import CnStockHttpError as CnStockHttpError
from cn_stock_src.cn_stock_util import CnStockGeoBlockError as CnStockGeoBlockError
from cn_stock_src.cn_stock_util import CnStockParseError as CnStockParseError

__author__ = 'Cedric Zhuang'

__all__ = [
    'latest',
    'latest_company_info',
    'CnStockHttpError',
    'CnStockGeoBlockError',
    'CnStockParseError']


def latest(*indices, fallback=True, **kwargs):
    """ Get the latest stock data (Sina with Tencent fallback by default)

    Check readme for sample and output.
    :param indices: stock indices
    :return: data frame containing the latest stock data
    """
    from cn_stock_src import sina
    return sina.latest(*indices, fallback=fallback, **kwargs)


def latest_company_info(*indices, method=None, session=None, timeout=30):
    """ Get the basic company information for indices

    Check readme for sample output.
    :param indices: stock indices
    :return: data frame containing the basic information
    """
    from cn_stock_src import sina
    return sina.latest_company_info(*indices, method=method, session=session,
                                    timeout=timeout)


def financial_info(index, backend=None, method=None, session=None, timeout=30,
                   fallback=True):
    """get company financial info (Eastmoney F10 by default; 'legacy' for Netease HTML)

    Monetary values are in ten-thousand CNY (万元, 10^4 CNY). The historical
    (10**5) column suffix is an upstream naming typo.
    :param index: stock index
    :param backend: optional backend name ('eastmoney', 'sina_report' or 'legacy')
    :return: data frame containing financial data by report period
    """
    from cn_stock_src import netease
    return netease.NeteaseStockInfo.latest(index, backend=backend, method=method,
                                           session=session, timeout=timeout,
                                           fallback=fallback)


def daily_k_line(*indices, **kwargs):
    """ Get the k line for stock indices

    Check readme for sample output.
    :param indices: stock indices
    :return: generator of the DataFrame
    """
    from cn_stock_src import yahoo
    for index in indices:
        yield yahoo.daily_k_line(index, **kwargs)


def tdx(install_root_folder):
    from cn_stock_src.tdx import TdxDataSource
    return TdxDataSource(install_root_folder)
