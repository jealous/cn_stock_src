""" Read stock data from 163

Sample:

```
NeteaseStock.latest(['sh600000', 'sh600010'])
```

"""
from six import iteritems
from six import string_types
from pandas import DataFrame
from cn_stock_src.cn_stock_util import TRADE_DETAIL_COLUMNS, \
    NETEASE_STOCK_INFO_COLUMNS, to_int_date
from cn_stock_src.cn_stock_base import CnStockBase
from cn_stock_src.sina.sina_stock import SinaStock
import json
import os
import re
import numpy as np
import logging

log = logging.getLogger(__name__)

__author__ = 'Cedric Zhuang'

__all__ = ["latest"]

DEFAULT_BACKEND = 'sina'
FINANCIAL_DEFAULT_BACKEND = 'eastmoney'


def _resolve_financial_backend(backend):
    if backend is None:
        backend = FINANCIAL_DEFAULT_BACKEND
    if backend not in ('eastmoney', 'sina_report', 'legacy'):
        raise ValueError('unknown financial backend: {}'.format(backend))
    return backend


def _resolve_backend(backend):
    if backend is None:
        backend = os.environ.get('CN_STOCK_NETEASE_BACKEND', DEFAULT_BACKEND)
    if backend not in ('sina', 'legacy'):
        raise ValueError('unknown netease backend: {}'.format(backend))
    return backend


def latest(*indices, **kwargs):
    return NeteaseStock.latest(indices, **kwargs)


class NeteaseStock(CnStockBase):
    _BASE = "http://api.money.126.net/data/feed/{},money.api"

    @classmethod
    def _get_base(cls):
        return cls._BASE

    @classmethod
    def latest(cls, indices, method=None, backend=None, fallback=True, **kwargs):
        if _resolve_backend(backend) == 'sina':
            from cn_stock_src import sina as sina_pkg
            return sina_pkg.latest(*indices, fallback=fallback, method=method,
                                   **kwargs)
        return super(NeteaseStock, cls).latest(indices, method=method, **kwargs)

    @classmethod
    def _join_indices(cls, indices):
        trans_indices = map(cls._trans_index, indices)
        return ','.join(trans_indices)

    _PREFIX = '_ntes_quote_callback('
    _SUFFIX = ');'

    @classmethod
    def _parse(cls, body):
        if body.startswith(cls._PREFIX):
            body = body.replace(cls._PREFIX, '')
        if body.endswith(cls._SUFFIX):
            body = body.replace(cls._SUFFIX, '')

        stock_map = json.loads(body)

        stocks = DataFrame(columns=TRADE_DETAIL_COLUMNS)
        for name, stock in iteritems(stock_map):
            s_date, s_time = stock['time'].split(' ')
            data = [stock['name'],
                    stock['open'],
                    stock['yestclose'],
                    stock['price'],
                    stock['high'],
                    stock['low'],
                    stock['volume'],
                    stock['turnover'],
                    stock['bidvol1'],
                    stock['bid1'],
                    stock['bidvol2'],
                    stock['bid2'],
                    stock['bidvol3'],
                    stock['bid3'],
                    stock['bidvol4'],
                    stock['bid4'],
                    stock['bidvol5'],
                    stock['bid5'],
                    stock['askvol1'],
                    stock['ask1'],
                    stock['askvol2'],
                    stock['ask2'],
                    stock['askvol3'],
                    stock['ask3'],
                    stock['askvol4'],
                    stock['ask4'],
                    stock['askvol5'],
                    stock['ask5'],
                    to_int_date(s_date),
                    s_time]
            index = '{}{}'.format(stock['type'].lower(), stock['symbol'])
            stocks.loc[index] = data
        return stocks

    @classmethod
    def _trans_index(cls, index):
        ret = index
        if index.startswith('sh'):
            ret = index.replace('sh', '0')
        elif index.startswith('sz'):
            ret = index.replace('sz', '1')
        return ret


class NeteaseStockInfo(CnStockBase):
    """get stock info from netease html

    sample url looks like this:
    report data
    `http://quotes.money.163.com/f10/zycwzb_600010,report.html`

    season data
    `http://quotes.money.163.com/f10/zycwzb_600010,season.html`

    year data
    `http://quotes.money.163.com/f10/zycwzb_600010,year.html`

    season is the preferred source.
    """
    _BASE = "http://quotes.money.163.com/f10/zycwzb_{},report.html"

    @classmethod
    def latest(cls, indices, method=None, backend=None, session=None,
               timeout=30, fallback=True, **kwargs):
        import requests
        from cn_stock_src import CnStockHttpError
        resolved = _resolve_financial_backend(backend)
        if isinstance(indices, str):
            indices = [indices]
        if len(indices) != 1 and resolved != 'legacy':
            raise ValueError('only accept one stock per request.')
        if resolved == 'sina_report':
            from cn_stock_src.netease.sina_report import fetch_sina_report_financial
            return fetch_sina_report_financial(indices[0], timeout=timeout,
                                               method=method, session=session)
        if resolved == 'eastmoney':
            from cn_stock_src.netease.eastmoney import fetch_eastmoney_financial
            try:
                df = fetch_eastmoney_financial(indices[0], timeout=timeout,
                                               method=method, session=session)
                if not df.empty:
                    return df
                if not fallback:
                    raise ValueError('eastmoney returned empty financial data')
                log.warning('eastmoney financial stage failed (empty data), falling back to sina_report')
            except Exception as exc:
                retryable = isinstance(exc, (CnStockHttpError, ValueError,
                                             requests.exceptions.RequestException))
                if not fallback or not retryable:
                    raise
                log.warning('eastmoney financial stage failed (%s), falling back to sina_report', exc)
            from cn_stock_src.netease.sina_report import fetch_sina_report_financial
            return fetch_sina_report_financial(indices[0], timeout=timeout,
                                               method=method, session=session)
        return super(NeteaseStockInfo, cls).latest(
            indices, method=method, timeout=timeout, session=session, **kwargs)

    @classmethod
    def _get_base(cls):
        return cls._BASE

    @classmethod
    def _join_indices(cls, indices):
        length = len(indices)
        if length != 1:
            raise ValueError('only accept one stock per request.')
        return cls._process_index(indices[0])

    @classmethod
    def _process_index(cls, index):
        if index.startswith(('sh', 'sz')):
            index = index[2:]
        return index

    @classmethod
    def _parse(cls, body):
        matched = re.search(r'<div class="col_r" style="">(.*?)</div>', body,
                            re.MULTILINE | re.DOTALL | re.UNICODE)
        if matched is None or len(matched.groups()) == 0:
            raise ValueError('no matched data found.')

        lines = matched.group(1).strip().split('\n')

        value_pattern = re.compile(r'>(.*?)<', re.UNICODE)
        data_array = []
        stock_name = cls._get_stock_name(body)
        for line in lines:
            if r'<tr' not in line:
                continue

            data = []
            line = line.strip()
            for value in re.findall(value_pattern, line):
                value = cls._normalize(value)
                if isinstance(value, string_types) and len(value) == 0:
                    continue
                data.append(value)
            if len(data) > 0:
                data_array.append(data)

        if data_array:
            data_array.insert(0, [stock_name] * len(data_array[0]))
            data_array = np.array(data_array).T
        df = DataFrame(data_array, columns=NETEASE_STOCK_INFO_COLUMNS)
        return df.set_index('date')

    @classmethod
    def _get_stock_name(cls, text):
        ret = ''
        name_pattern = re.compile(r"var STOCKNAME = '(.+)';", re.UNICODE)
        for value in re.findall(name_pattern, text):
            ret = value
            break
        return ret

    @classmethod
    def _normalize(cls, value):
        value = value.strip()
        if value == '--':
            value = None
        elif '-' in value and not value.startswith('-'):
            value = to_int_date(value)
        elif len(value) > 0:
            if ',' in value:
                value = value.replace(',', '')
            value = float(value)
        return value

    @classmethod
    def _trans_index(cls, index):
        ret = index
        if index.startswith('sh'):
            ret = index.replace('sh', '0')
        elif index.startswith('sz'):
            ret = index.replace('sz', '1')
        return ret
