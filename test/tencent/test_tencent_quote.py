from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from hamcrest import assert_that, equal_to
from pandas.api.types import is_numeric_dtype, is_integer_dtype

import cn_stock_src
from cn_stock_src import CnStockGeoBlockError, CnStockHttpError
from cn_stock_src.cn_stock_util import TRADE_DETAIL_COLUMNS, read_file_in_same_dir
from cn_stock_src.tencent import TencentStock, _parse_tencent_quotes


class TencentQuoteTest(TestCase):
    """Offline tests on real 2026-12-25 capture from https://qt.gtimg.cn/q=sh600000,sz000001."""

    def test_module_docstring_is_non_empty(self):
        import importlib
        module = importlib.import_module('cn_stock_src.tencent')
        self.assertIsInstance(module.__doc__, str)
        self.assertTrue(module.__doc__.strip())

    def test_30_columns_and_exact_unit_conversions(self):
        text = read_file_in_same_dir(__file__, 'tencent_quote_live.txt')
        df = TencentStock.latest(['sh600000', 'sz000001'], method=_make_method(text))
        assert_that(list(df.columns), equal_to(TRADE_DETAIL_COLUMNS))
        assert_that(list(df.index), equal_to(['sh600000', 'sz000001']))
        assert_that(df.attrs.get('source'), equal_to('tencent'))

        raw_fields = text.split('"')[1].split('~')
        row = df.loc['sh600000']
        assert_that(row['name'], equal_to('浦发银行'))
        assert_that(row['price'], equal_to(float(raw_fields[3])))
        assert_that(row['close'], equal_to(float(raw_fields[4])))
        assert_that(row['open'], equal_to(float(raw_fields[5])))
        assert_that(row['high'], equal_to(float(raw_fields[33])))
        assert_that(row['low'], equal_to(float(raw_fields[34])))
        assert_that(row['volume'], equal_to(float(raw_fields[6]) * 100))
        assert_that(row['amount'], equal_to(float(raw_fields[37]) * 10000))
        # price-before-volume order: buy price idx 9 / vol idx 10, sell price idx 19 / vol idx 20.
        assert_that(row['buy1_price'], equal_to(float(raw_fields[9])))
        assert_that(row['buy1_volume'], equal_to(float(raw_fields[10]) * 100))
        assert_that(row['buy5_price'], equal_to(float(raw_fields[17])))
        assert_that(row['buy5_volume'], equal_to(float(raw_fields[18]) * 100))
        assert_that(row['sell1_price'], equal_to(float(raw_fields[19])))
        assert_that(row['sell1_volume'], equal_to(float(raw_fields[20]) * 100))
        assert_that(row['sell5_price'], equal_to(float(raw_fields[27])))
        assert_that(row['sell5_volume'], equal_to(float(raw_fields[28]) * 100))
        for col in df.columns:
            if col not in ('name', 'time'):
                self.assertTrue(is_numeric_dtype(df[col]), col)

    def test_synthetic_timestamp_and_closing_auction_zeros(self):
        # Build 88 fields with timestamp 20261225145151 and levels 2-5 at 0.00 / 0.
        fields = ['0'] * 88
        fields[1] = '测试银行'
        fields[3], fields[4], fields[5] = '10.0', '9.9', '9.95'
        fields[6], fields[33], fields[34], fields[37] = '500', '10.1', '9.8', '500'
        fields[9], fields[10] = '9.99', '100'
        fields[19], fields[20] = '10.01', '200'
        for i in (11, 12, 13, 14, 15, 16, 17, 18, 21, 22, 23, 24, 25, 26, 27, 28):
            fields[i] = '0.00' if i % 2 == 1 else '0'
        fields[30] = '20261225145151'
        body = 'v_sz000002="' + '~'.join(fields) + '";'
        df = _parse_tencent_quotes(body)
        row = df.loc['sz000002']
        assert_that(row['date'], equal_to(20261225))
        self.assertTrue(is_integer_dtype(df['date']))
        assert_that(row['time'], equal_to('14:51:51'))
        assert_that(row['buy2_volume'], equal_to(0))
        assert_that(row['sell5_price'], equal_to(0.0))

    def test_sina_failure_falls_back_to_tencent_and_fallback_false(self):
        t_text = read_file_in_same_dir(__file__, 'tencent_quote_live.txt')
        t_raw = t_text.encode('gb18030')
        urls = []

        def method(url, headers=None, timeout=None):
            urls.append(url)
            if 'sinajs.cn' in url:
                return SimpleNamespace(status_code=403, headers={}, content=b'forbidden')
            if 'gtimg.cn' in url:
                return SimpleNamespace(status_code=200, headers={}, content=t_raw)
            raise AssertionError('unexpected url ' + url)

        with patch('time.sleep'):  # silence 403 backoff (none for 403 anyway)
            with self.assertLogs('cn_stock_src.sina', level='WARNING'):
                df = cn_stock_src.latest('sh600000', 'sz000001', method=method)
        assert_that(df.attrs.get('source'), equal_to('tencent'))
        assert_that(len(df.columns), equal_to(30))
        self.assertTrue(any('qt.gtimg.cn' in u for u in urls))
        self.assertFalse(any('126.net' in u for u in urls))

        # fallback=False raises Sina's CnStockHttpError directly.
        urls.clear()
        with self.assertRaises(CnStockHttpError) as ctx:
            cn_stock_src.latest('sh600000', fallback=False, method=method)
        assert_that(ctx.exception.status_code, equal_to(403))
        self.assertFalse(any('gtimg.cn' in u for u in urls))

        # netease.latest (default sina backend) also falls back to Tencent.
        from cn_stock_src.netease import latest as netease_latest
        df3 = netease_latest('sh600000', method=method)
        assert_that(df3.attrs.get('source'), equal_to('tencent'))

    def test_sina_success_sets_source_attr(self):
        sina_text = read_file_in_same_dir(__file__, '../sina/sina_quote_live.txt')
        from cn_stock_src import latest
        df = latest('sh600000', method=_make_method(sina_text))
        assert_that(df.attrs.get('source'), equal_to('sina'))
        assert_that(df.loc['sh600000']['name'], equal_to('浦发银行'))


def _make_method(text):
    def method(url):
        return SimpleNamespace(status_code=200, text=text)
    return method


class QuoteFallbackNarrowingTest(TestCase):
    def test_parser_type_key_value_errors_never_fallback(self):
        from unittest.mock import patch
        from cn_stock_src.sina.sina_stock import SinaStock

        t_text = read_file_in_same_dir(__file__, 'tencent_quote_live.txt')
        for exc in (TypeError('p-type'), KeyError('p-key'), ValueError('p-val')):
            with self.subTest(exc=type(exc).__name__, mode='patched'):
                urls = []

                def method(url):
                    urls.append(url)
                    body = 'x' if 'sinajs.cn' in url else t_text
                    return SimpleNamespace(status_code=200, text=body)

                with patch.object(SinaStock, '_parse', side_effect=exc):
                    with self.assertRaises(type(exc)) as ctx:
                        cn_stock_src.latest('sh600000', method=method, fallback=True)
                self.assertIs(ctx.exception, exc)
                self.assertEqual(len(urls), 1)
                self.assertIn('sinajs.cn', urls[0])

        urls = []

        def garbage_method(url):
            urls.append(url)
            return SimpleNamespace(status_code=200, text='garbage body')

        with self.assertRaises(ValueError):
            cn_stock_src.latest('sh600000', method=garbage_method, fallback=True)
        self.assertEqual(len(urls), 1)

        for callback_exc in (KeyError('cb'), TypeError('cb'), ValueError('cb')):
            calls = []

            def bad_callback(url):
                calls.append(url)
                raise callback_exc

            with self.assertRaises(type(callback_exc)) as ctx:
                cn_stock_src.latest('sh600000', method=bad_callback, fallback=True)
            self.assertIs(ctx.exception, callback_exc)
            self.assertEqual(len(calls), 1)

    def test_eligible_quote_errors_fallback_and_fallback_false(self):
        import json
        from contextlib import nullcontext
        from unittest.mock import patch
        import requests
        from cn_stock_src import CnStockParseError
        from cn_stock_src.sina.sina_stock import SinaStock

        t_text = read_file_in_same_dir(__file__, 'tencent_quote_live.txt')
        cases = {
            'geo': CnStockGeoBlockError,
            '403': CnStockHttpError,
            '429': CnStockHttpError,
            '503': CnStockHttpError,
            'conn': requests.exceptions.ConnectionError,
            'timeout': requests.exceptions.Timeout,
            'json': json.JSONDecodeError,
            'parse': CnStockParseError,
        }
        for name, expected_exc in cases.items():
            for fallback in (True, False):
                with self.subTest(name=name, fallback=fallback):
                    urls = []

                    def method(url):
                        urls.append(url)
                        if 'sinajs.cn' in url:
                            if name == 'geo':
                                return SimpleNamespace(status_code=403,
                                                       text='无法从中国大陆使用 Yahoo')
                            if name == '403':
                                return SimpleNamespace(status_code=403, text='no')
                            if name in ('429', '503'):
                                return SimpleNamespace(status_code=int(name), text='err')
                            if name == 'conn':
                                raise requests.exceptions.ConnectionError('down')
                            if name == 'timeout':
                                raise requests.exceptions.Timeout('slow')
                            return SimpleNamespace(status_code=200, text='ok')
                        return SimpleNamespace(status_code=200, text=t_text)

                    parse_exc = None
                    if name == 'json':
                        parse_exc = json.JSONDecodeError('bad', 'x', 0)
                    elif name == 'parse':
                        parse_exc = CnStockParseError('bad schema')
                    ctx_mgr = (patch.object(SinaStock, '_parse', side_effect=parse_exc)
                               if parse_exc is not None else nullcontext())
                    with patch('time.sleep'), ctx_mgr:
                        if fallback:
                            with self.assertLogs('cn_stock_src.sina', level='WARNING'):
                                df = cn_stock_src.latest('sh600000', method=method)
                            self.assertEqual(df.attrs.get('source'), 'tencent')
                            self.assertTrue(any('gtimg.cn' in u for u in urls))
                        else:
                            with self.assertRaises(expected_exc):
                                cn_stock_src.latest('sh600000', method=method,
                                                    fallback=False)
                            self.assertFalse(any('gtimg.cn' in u for u in urls))

    def test_quote_empty_result_respects_fallback_false(self):
        t_text = read_file_in_same_dir(__file__, 'tencent_quote_live.txt')
        urls = []

        def empty_method(url):
            urls.append(url)
            text = 'var hq_str_sh600000="";' if 'sinajs.cn' in url else t_text
            return SimpleNamespace(status_code=200, text=text)

        df = cn_stock_src.latest('sh600000', method=empty_method, fallback=True)
        self.assertEqual(df.attrs.get('source'), 'tencent')
        self.assertTrue(any('gtimg.cn' in u for u in urls))

        urls.clear()
        with self.assertRaises(ValueError):
            cn_stock_src.latest('sh600000', method=empty_method, fallback=False)
        self.assertTrue(urls and all('sinajs.cn' in u for u in urls))
