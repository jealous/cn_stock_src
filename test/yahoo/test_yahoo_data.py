from unittest import TestCase
from unittest.mock import patch
from hamcrest import assert_that, equal_to
from cn_stock_src.cn_stock_util import read_file_in_same_dir
from cn_stock_src.yahoo import YahooStock

__author__ = 'Cedric Zhuang'


class MockResponse(object):
    def __init__(self):
        self.status_code = 200
        self.text = ''


class YahooStockTest(TestCase):
    def get_mock_input(self, _):
        response = MockResponse
        response.status_code = 200
        response.text = read_file_in_same_dir(__file__,
                                              'yahoo_stock_kline.txt')
        return response

    def test_index_converter_sh(self):
        yahoo_index = YahooStock._index_converter('sh600010')
        assert_that(yahoo_index, equal_to('600010.ss'))

    def test_index_converter_sz(self):
        yahoo_index = YahooStock._index_converter('sz000010')
        assert_that(yahoo_index, equal_to('000010.sz'))

    def test_retrieve_data(self):
        df = YahooStock.daily_k_line('sh600010', method=self.get_mock_input)
        assert_that(df.columns.name, equal_to('sh600010'))
        assert_that(len(df), equal_to(5))
        record = df.loc[20150206]
        assert_that(record.loc['open'], equal_to(4.94))
        assert_that(record.loc['adjClose'], equal_to(4.74))


class YahooV8ChartTest(TestCase):
    """Offline tests on real v8 recording (2026-12-25, query2.finance.yahoo.com via proxy)."""

    def test_v8_fixture_schema_dates_and_adjclose(self):
        import json as _json
        from pandas.api.types import is_integer_dtype
        from cn_stock_src.cn_stock_util import YAHOO_K_LINE_COLUMNS
        text = read_file_in_same_dir(__file__, 'yahoo_v8_kline.json')
        calls = []

        class Resp(object):
            status_code = 200
            content = ('  \n' + text).encode('utf-8')
            headers = {}

        def method(url, headers=None, timeout=None):
            calls.append((url, headers, timeout))
            return Resp()

        df = YahooStock.daily_k_line('sh600010', method=method)
        assert_that(list(df.columns), equal_to(YAHOO_K_LINE_COLUMNS[1:]))
        assert_that(list(df.index), equal_to([20150202, 20150203, 20150204, 20150205, 20150206]))
        self.assertTrue(is_integer_dtype(df.index))
        assert_that(df.columns.name, equal_to('sh600010'))
        assert_that(df.attrs.get('source'), equal_to('yahoo'))
        raw = _json.loads(text)['chart']['result'][0]
        adj = raw['indicators']['adjclose'][0]['adjclose']
        assert_that(df.loc[20150202, 'adjClose'], equal_to(adj[0]))
        assert_that(df.loc[20150206, 'adjClose'], equal_to(adj[-1]))

        from urllib.parse import urlparse, parse_qs
        url, headers, timeout = calls[0]
        qs = parse_qs(urlparse(url).query)
        self.assertEqual(qs['interval'], ['1d'])
        self.assertEqual(qs['period1'], ['0'])
        self.assertIn('period2', qs)
        self.assertNotIn('range', qs)
        self.assertIn('Mozilla', headers['User-Agent'])
        self.assertNotIn('python-requests', headers['User-Agent'])
        assert_that(headers['Accept'], equal_to('application/json'))

    @staticmethod
    def _v8_payload(timestamps, volumes=None, gmtoffset=28800):
        n = len(timestamps)
        volumes = volumes if volumes is not None else [100] * n
        meta = {} if gmtoffset is None else {'gmtoffset': gmtoffset}
        return {
            'chart': {
                'error': None,
                'result': [{
                    'meta': meta,
                    'timestamp': timestamps,
                    'indicators': {
                        # Deliberately non-alphabetical key order.
                        'quote': [{'low': [1.0] * n, 'close': [2.0] * n,
                                   'open': [1.5] * n, 'high': [2.2] * n,
                                   'volume': volumes}],
                        'adjclose': [{'adjclose': [1.9] * n}],
                    },
                }],
            }
        }

    def test_utc_1600_maps_to_next_shanghai_day_and_sorting(self):
        from datetime import datetime, timezone
        import json as _json
        ts1 = int(datetime(2015, 2, 1, 16, 0, tzinfo=timezone.utc).timestamp())  # UTC Feb 1 -> SH Feb 2
        ts2 = int(datetime(2015, 2, 2, 16, 0, tzinfo=timezone.utc).timestamp())  # UTC Feb 2 -> SH Feb 3
        # Reverse order in payload to verify ascending sort.
        payload = self._v8_payload([ts2, ts1], volumes=[500, 0], gmtoffset=None)
        body = _json.dumps(payload)

        df = YahooStock._parse_v8(body, 'sh600000')
        assert_that(list(df.index), equal_to([20150202, 20150203]))
        assert_that(df.loc[20150202, 'volume'], equal_to(0))  # zero-volume retained by default

        df_drop = YahooStock._parse_v8(body, 'sh600000', drop_zero_volume=True)
        assert_that(list(df_drop.index), equal_to([20150203]))
        assert_that(df_drop.loc[20150203, 'adjClose'], equal_to(1.9))

    def test_chart_errors_and_404_and_geo_block(self):
        import json as _json
        from types import SimpleNamespace
        from cn_stock_src import CnStockHttpError, CnStockGeoBlockError

        err_body = {'chart': {'result': None, 'error': {
            'code': 'Not Found', 'description': 'provider says no such symbol'}}}
        with self.assertRaises(ValueError) as ctx:
            YahooStock._parse_v8(_json.dumps(err_body), 'sh600000')
        self.assertIn('provider says no such symbol', str(ctx.exception))

        with self.assertRaises(ValueError):
            YahooStock._parse_v8(_json.dumps({'chart': {'error': None, 'result': [{'meta': {}}]}}), 'sh600000')

        # HTTP 404 JSON error carries provider description and is not retried.
        attempts = []
        def not_found(url, headers=None, timeout=None):
            attempts.append(1)
            return SimpleNamespace(status_code=404, headers={}, content=_json.dumps(
                {'chart': {'error': {'code': 'Not Found',
                                    'description': 'No data found, symbol may be delisted'},
                           'result': None}}).encode('utf-8'))

        with patch('time.sleep') as mock_sleep:
            with self.assertRaises(CnStockHttpError) as hctx:
                YahooStock.daily_k_line('sh600010', method=not_found)
            self.assertIs(type(hctx.exception), CnStockHttpError)
            assert_that(hctx.exception.status_code, equal_to(404))
            self.assertIn('No data found, symbol may be delisted', str(hctx.exception))
            self.assertIsNotNone(hctx.exception.url)
            assert_that(attempts, equal_to([1]))
            mock_sleep.assert_not_called()

        # Geo-block 403 with real mainland block phrase -> no retries.
        geo_attempts = []
        geo_html = ('<html>2021 年 11 月 1 日起，用户将无法从中国大陆使用 Yahoo 的产品与服务。</html>').encode('utf-8')
        def geo(url, headers=None, timeout=None):
            geo_attempts.append(1)
            return SimpleNamespace(status_code=403, headers={}, content=geo_html)

        with patch('time.sleep') as mock_sleep:
            with self.assertRaises(CnStockGeoBlockError):
                YahooStock.daily_k_line('sh600010', method=geo, fallback=False)
            assert_that(geo_attempts, equal_to([1]))
            mock_sleep.assert_not_called()
