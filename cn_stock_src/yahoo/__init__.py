"""Read daily K-line data from Yahoo Finance v8 chart API (CSV kept for legacy fixtures).

Yahoo blocks mainland China exit IPs with HTTP 403 geo-block pages; a proxy with a
browser User-Agent returns 200. Proxy configuration is honored via standard
environment variables (HTTPS_PROXY etc.) or an injected session.
"""
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from io import StringIO
from types import SimpleNamespace
from urllib.parse import urlencode

import pandas as pd
from cn_stock_src.cn_stock_base import BROWSER_UA, request_text
from cn_stock_src.cn_stock_util import YAHOO_K_LINE_COLUMNS, to_int_date

__author__ = 'Cedric Zhuang'

__all__ = ["daily_k_line"]


log = logging.getLogger(__name__)


def daily_k_line(index, **kwargs):
    return YahooStock.daily_k_line(index, **kwargs)


def _adapt_legacy_method(method):
    """Adapt legacy 1-arg method(url) hooks returning .text into the transport seam."""
    if method is None:
        return None

    def call(url, headers=None, timeout=30):
        try:
            resp = method(url, headers=headers, timeout=timeout)
        except TypeError:
            resp = method(url)
        if not hasattr(resp, 'content'):
            text = resp.text
            content = text.encode('utf-8') if isinstance(text, str) else text
            return SimpleNamespace(status_code=resp.status_code, content=content,
                                   headers=getattr(resp, 'headers', None) or {})
        return resp
    return call


class YahooStock(object):
    _CHART_URL = 'https://query2.finance.yahoo.com/v8/finance/chart/{}'
    _HEADERS = {'User-Agent': BROWSER_UA, 'Accept': 'application/json'}

    def __init__(self):
        pass

    @staticmethod
    def _process_data(df, drop_zero_volume=True):
        """Normalize legacy CSV DataFrame columns and date index."""
        df.columns = YAHOO_K_LINE_COLUMNS
        df['date'] = df.date.apply(to_int_date)
        df = df.set_index('date').sort_index()
        if drop_zero_volume:
            df = df[df.volume != 0]
        return df

    @staticmethod
    def _parse_v8(body, index, drop_zero_volume=False):
        payload = json.loads(body)
        chart = payload.get('chart') or {}
        error = chart.get('error')
        results = chart.get('result')
        if error or not results or not isinstance(results, list):
            desc = (error.get('description') or error.get('code')
                    if isinstance(error, dict) else error)
            raise ValueError('yahoo chart error for {}: {}'.format(index, desc))

        result = results[0] or {}
        timestamps = result.get('timestamp')
        if not timestamps:
            raise ValueError('yahoo chart has no timestamps for {} (error: {})'
                             .format(index, error))

        meta = result.get('meta') or {}
        gmtoffset = meta.get('gmtoffset', 28800)
        tz = timezone(timedelta(seconds=gmtoffset))

        indicators = result.get('indicators') or {}
        quote = (indicators.get('quote') or [{}])[0] or {}
        adjclose_list = ((indicators.get('adjclose') or [{}])[0] or {}).get('adjclose')
        n = len(timestamps)

        def series(arr):
            if arr is None:
                return [None] * n
            return list(arr[:n]) + [None] * max(0, n - len(arr))

        dates = [int(datetime.fromtimestamp(ts, tz=tz).strftime('%Y%m%d'))
                 for ts in timestamps]
        df = pd.DataFrame({
            'date': dates,
            'open': series(quote.get('open')),
            'high': series(quote.get('high')),
            'low': series(quote.get('low')),
            'close': series(quote.get('close')),
            'volume': series(quote.get('volume')),
            'adjClose': series(adjclose_list if adjclose_list is not None
                               else quote.get('close')),
        })
        df = df.set_index('date').sort_index()
        df = df[YAHOO_K_LINE_COLUMNS[1:]]
        df.index = df.index.astype('int64')
        if drop_zero_volume:
            df = df[df.volume != 0]
        df.columns.name = index
        df.attrs['source'] = 'yahoo'
        return df

    @staticmethod
    def daily_k_line(index, protocol=None, method=None, session=None, timeout=30,
                     drop_zero_volume=False):
        """get daily K line from Yahoo Finance v8 chart API.

        :param index: stock index like sh600000
        :param protocol: ignored legacy parameter, kept for call compatibility
        :param method: optional transport callable injection (debug/tests)
        :param session: optional session object with .get(url, headers, timeout)
        :param timeout: request timeout in seconds
        :param drop_zero_volume: drop suspended (volume==0) days if True
        :return: DataFrame with columns open, high, low, close, volume, adjClose and int date index
        """
        yahoo_index = YahooStock._index_converter(index)
        params = {'period1': 0, 'period2': int(time.time()), 'interval': '1d'}
        request_url = '{}?{}'.format(YahooStock._CHART_URL.format(yahoo_index),
                                     urlencode(params))
        log.debug("url: %s", request_url)
        body = request_text(request_url, headers=YahooStock._HEADERS,
                            encoding='utf-8', timeout=timeout,
                            method=_adapt_legacy_method(method), session=session)
        if body.lstrip().startswith('{'):
            return YahooStock._parse_v8(body, index, drop_zero_volume)
        df = pd.read_csv(StringIO(body))
        df = YahooStock._process_data(df, drop_zero_volume=drop_zero_volume)
        df.columns.name = index
        df.attrs['source'] = 'yahoo'
        return df

    @staticmethod
    def _index_converter(index):
        """convert stock index into yahoo format

        for example, 'sh600000' should be '600000.ss'
        :param index: normal index
        :return: index used by yahoo
        """
        if index.startswith('sh'):
            ret = index[2:] + '.ss'
        elif index.startswith('sz'):
            ret = index[2:] + '.sz'
        else:
            ret = index
        return ret
