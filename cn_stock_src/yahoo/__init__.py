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
from urllib.parse import urlencode

import pandas as pd
import requests
from cn_stock_src.cn_stock_base import BROWSER_UA, is_fallback_error, request_text
from cn_stock_src.cn_stock_util import (CnStockParseError,
                                       YAHOO_K_LINE_COLUMNS, to_int_date)

__author__ = 'Cedric Zhuang'

__all__ = ["daily_k_line"]


log = logging.getLogger(__name__)


def daily_k_line(index, **kwargs):
    return YahooStock.daily_k_line(index, **kwargs)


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
        if not isinstance(payload, dict) or not isinstance(
                payload.get('chart'), dict):
            raise CnStockParseError(
                'yahoo chart payload missing chart object for {}'.format(index))
        chart = payload['chart']
        error = chart.get('error')
        if error:
            desc = (error.get('description') or error.get('code')
                    if isinstance(error, dict) else error)
            raise ValueError('yahoo chart error for {}: {}'.format(index, desc))
        results = chart.get('result')
        if not isinstance(results, list) or not results:
            raise CnStockParseError(
                'yahoo chart missing result list for {} (error: {})'.format(
                    index, error))

        result = results[0]
        if not isinstance(result, dict):
            raise CnStockParseError(
                'yahoo chart result is not an object for {}'.format(index))
        timestamps = result.get('timestamp')
        if not timestamps:
            raise ValueError('yahoo chart has no timestamps for {} (error: {})'
                             .format(index, error))

        meta = result.get('meta') or {}
        gmtoffset = meta.get('gmtoffset', 28800)
        tz = timezone(timedelta(seconds=gmtoffset))

        indicators = result.get('indicators')
        quotes = indicators.get('quote') if isinstance(indicators, dict) else None
        if (not isinstance(quotes, list) or not quotes
                or not isinstance(quotes[0], dict)):
            raise CnStockParseError(
                'yahoo chart missing indicators.quote for {}'.format(index))
        quote = quotes[0]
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
    def _fetch_primary(index, method=None, session=None, timeout=30,
                       drop_zero_volume=False, use_tls_client=False,
                       use_cookie_crumb=False):
        if use_tls_client and method is None:
            try:
                import curl_cffi.requests as crequests
            except ImportError:
                log.warning('curl_cffi not installed; using default transport')
            else:
                # Keep Yahoo cookies across the challenge and chart retry.
                with crequests.Session(impersonate='chrome') as client:
                    def tls_method(url, headers=None, timeout=30):
                        try:
                            return client.get(url, headers=headers, timeout=timeout)
                        except crequests.exceptions.Timeout as exc:
                            raise requests.Timeout(str(exc)) from exc
                        except crequests.exceptions.ConnectionError as exc:
                            raise requests.ConnectionError(str(exc)) from exc

                    return YahooStock._fetch_chart(
                        index, tls_method, None, timeout, drop_zero_volume,
                        use_cookie_crumb)

        return YahooStock._fetch_chart(index, method, session, timeout,
                                       drop_zero_volume, use_cookie_crumb)

    @staticmethod
    def _fetch_chart(index, method, session, timeout, drop_zero_volume,
                     use_cookie_crumb):
        from cn_stock_src import CnStockHttpError, CnStockGeoBlockError

        yahoo_index = YahooStock._index_converter(index)
        params = {'period1': 0, 'period2': int(time.time()), 'interval': '1d'}
        base_url = YahooStock._CHART_URL.format(yahoo_index)

        def fetch_url(extra=None, session_obj=session):
            merged = dict(params)
            if extra:
                merged.update(extra)
            url = '{}?{}'.format(base_url, urlencode(merged))
            return request_text(url, headers=YahooStock._HEADERS, encoding='utf-8',
                                timeout=timeout, method=method,
                                session=session_obj)

        try:
            body = fetch_url()
        except CnStockHttpError as exc:
            # Only non-geo-block 401/403 may try cookie/crumb, at most once.
            if (not use_cookie_crumb or isinstance(exc, CnStockGeoBlockError)
                    or exc.status_code not in (401, 403)):
                raise
            cookie_url = 'https://fc.yahoo.com'
            host_root = base_url.split('/v8/')[0]
            cookie_session = session
            if cookie_session is None and method is None:
                cookie_session = requests.Session()

            def accept_cookie(response):
                if 200 <= response.status_code < 300:
                    return True
                return bool(getattr(response, 'cookies', None))

            request_text(cookie_url, headers=YahooStock._HEADERS,
                         encoding='utf-8', timeout=timeout,
                         method=method, session=cookie_session,
                         accept_response=accept_cookie)
            crumb = request_text(host_root + '/v1/test/getcrumb',
                                 headers=YahooStock._HEADERS,
                                 encoding='utf-8', timeout=timeout,
                                 method=method,
                                 session=cookie_session).strip()
            body = fetch_url({'crumb': crumb}, session_obj=cookie_session)

        if body.lstrip().startswith('{'):
            return YahooStock._parse_v8(body, index, drop_zero_volume)
        df = pd.read_csv(StringIO(body))
        df = YahooStock._process_data(df, drop_zero_volume=drop_zero_volume)
        df.columns.name = index
        df.attrs['source'] = 'yahoo'
        return df

    @staticmethod
    def daily_k_line(index, protocol=None, method=None, session=None, timeout=30,
                     drop_zero_volume=False, fallback=True, use_tls_client=False,
                     use_cookie_crumb=False):
        """get daily K line (Yahoo v8 primary; optional fallback to Sina then Tencent).

        Fallback order with fallback=True: Yahoo -> Sina unadjusted -> Tencent qfq.
        Sina adjClose is close (unadjusted); Tencent adjClose is close (already qfq).
        """
        from cn_stock_src.sina.sina_stock import fetch_daily_k_line as sina_kline
        from cn_stock_src.tencent import daily_k_line as tencent_kline

        try:
            df = YahooStock._fetch_primary(
                index, method=method, session=session, timeout=timeout,
                drop_zero_volume=drop_zero_volume, use_tls_client=use_tls_client,
                use_cookie_crumb=use_cookie_crumb)
        except Exception as exc:
            if not fallback or not is_fallback_error(exc):
                raise
            log.warning('yahoo k-line stage failed (%s), falling back to sina', exc)
        else:
            if not df.empty:
                return df
            if not fallback:
                raise ValueError('yahoo returned empty k-line data for {}'.format(index))
            log.warning('yahoo k-line stage failed: empty data, falling back to sina')

        try:
            df_sina = sina_kline(index, timeout=timeout, method=method,
                                 session=session,
                                 drop_zero_volume=drop_zero_volume)
        except Exception as exc:
            if not fallback or not is_fallback_error(exc):
                raise
            log.warning('sina k-line stage failed (%s), falling back to tencent', exc)
        else:
            if not df_sina.empty:
                return df_sina
            if not fallback:
                raise ValueError('sina returned empty k-line data for {}'.format(index))
            log.warning('sina k-line stage failed: empty data, falling back to tencent')

        return tencent_kline(index, timeout=timeout, method=method,
                             session=session, drop_zero_volume=drop_zero_volume)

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
