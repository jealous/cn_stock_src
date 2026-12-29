import json
from datetime import date, timedelta
from types import SimpleNamespace
from urllib.parse import urlparse, parse_qs
from unittest import TestCase
from unittest.mock import patch
from hamcrest import assert_that, equal_to

from cn_stock_src import CnStockHttpError, CnStockGeoBlockError
from cn_stock_src.yahoo import YahooStock
from cn_stock_src.sina.sina_stock import fetch_daily_k_line as sina_kline
from cn_stock_src.tencent import daily_k_line as tencent_kline
from cn_stock_src.cn_stock_util import read_file_in_same_dir, YAHOO_K_LINE_COLUMNS

DATA_COLS = YAHOO_K_LINE_COLUMNS[1:]


def resp(body, status=200, cookies=None):
    raw = body.encode('utf-8') if isinstance(body, str) else body
    return SimpleNamespace(status_code=status, content=raw, headers={},
                           cookies=cookies or {})


def valid_sina_body():
    return read_file_in_same_dir('test/sina/x', 'sina_kline_live.json')


class KlineFallbackTest(TestCase):
    def test_geo_block_skips_crumb_and_falls_back_order(self):
        sina_json = read_file_in_same_dir(__file__, 'sina/sina_kline_live.json')
        tc_bundle = json.loads(read_file_in_same_dir(__file__, 'tencent/tencent_qfq_kline.json'))
        tc_body = json.dumps(tc_bundle['page1_sample'])

        urls = []
        def chain_method(url):
            urls.append(url)
            if 'yahoo.com' in url and '/chart/' in url:
                return SimpleNamespace(status_code=403,
                                       text='<html>无法从中国大陆使用 Yahoo</html>')
            if 'sina.com.cn' in url:
                return SimpleNamespace(status_code=200, text='bad json {{{')
            if 'gtimg.cn' in url:
                return SimpleNamespace(status_code=200, text=tc_body)
            raise AssertionError('unexpected url ' + url)

        with patch('time.sleep') as mock_sleep:
            df = YahooStock.daily_k_line('sh600000', method=chain_method)
            self.assertEqual(mock_sleep.call_count, 0)  # geo-block never sleeps/retries
        assert_that(df.attrs.get('source'), equal_to('tencent'))
        assert_that(list(df.columns), equal_to(DATA_COLS))
        self.assertEqual(len(urls), 3)  # 1 Yahoo + 1 Sina + 1 Tencent
        self.assertIn('yahoo.com', urls[0])
        self.assertNotIn('fc.yahoo.com', urls[0])
        self.assertIn('sina.com.cn', urls[1])
        self.assertIn('gtimg.cn', urls[2])
        self.assertFalse(any('fc.yahoo.com' in u or 'getcrumb' in u for u in urls))

        # Sina succeeds after Yahoo geo-block -> source is sina, Tencent untouched.
        urls2 = []
        def sina_ok_method(url):
            urls2.append(url)
            if 'yahoo.com' in url:
                return SimpleNamespace(status_code=403,
                                       text='<html>无法从中国大陆使用 Yahoo</html>')
            if 'sina.com.cn' in url:
                return SimpleNamespace(status_code=200, text=sina_json)
            raise AssertionError('tencent should not be called')

        df2 = YahooStock.daily_k_line('sh600000', method=sina_ok_method)
        assert_that(df2.attrs.get('source'), equal_to('sina'))
        self.assertEqual(len(urls2), 2)

        # fallback=False raises original geo-block immediately.
        with self.assertRaises(CnStockGeoBlockError):
            YahooStock.daily_k_line('sh600000', method=sina_ok_method, fallback=False)
        self.assertEqual(len(urls2), 3)  # exactly one more Yahoo call, no Sina

        # Top-level facade forwards keywords.
        import cn_stock_src
        gen = cn_stock_src.daily_k_line('sh600000', method=sina_ok_method)
        assert_that(next(gen).attrs.get('source'), equal_to('sina'))

    def test_callback_type_error_does_not_enter_fallback(self):
        calls = []
        error = TypeError('callback bug')

        def broken_method(url):
            calls.append(url)
            raise error

        with self.assertRaises(TypeError) as ctx:
            YahooStock.daily_k_line('sh600000', method=broken_method)
        self.assertIs(ctx.exception, error)
        self.assertEqual(len(calls), 1)

    def test_non_geo_403_cookie_crumb_enabled_and_bounded(self):
        v8_json = read_file_in_same_dir(__file__, 'yahoo/yahoo_v8_kline.json')
        urls = []

        def crumb_method(url, headers=None, timeout=None):
            urls.append(url)
            qs = parse_qs(urlparse(url).query)
            if 'fc.yahoo.com' in url:
                return resp('not found', status=404, cookies={'A1': 'xyz'})
            if 'getcrumb' in url:
                return resp('crumb-xyz', status=200)
            if qs.get('crumb') == ['crumb-xyz']:
                return resp(v8_json, status=200)
            return resp('plain 403 forbidden (not geo block)', status=403)

        # Disabled -> no fc.yahoo.com/getcrumb calls.
        with self.assertRaises(CnStockHttpError) as ctx:
            YahooStock.daily_k_line('sh600000', method=crumb_method, fallback=False)
        assert_that(ctx.exception.status_code, equal_to(403))
        self.assertFalse(any('fc.yahoo.com' in u for u in urls))

        # Enabled -> fc.yahoo.com + getcrumb + one chart retry with crumb, then succeeds.
        urls.clear()
        df = YahooStock.daily_k_line('sh600000', method=crumb_method, fallback=False,
                                     use_cookie_crumb=True)
        assert_that(df.attrs.get('source'), equal_to('yahoo'))
        self.assertEqual(len(urls), 4)
        self.assertIn('fc.yahoo.com', urls[1])
        self.assertIn('getcrumb', urls[2])
        self.assertIn('crumb=crumb-xyz', urls[3])

        # Bounded: second 403 does NOT trigger another crumb round.
        urls.clear()
        def always_forbid_after_crumb(url, headers=None, timeout=None):
            urls.append(url)
            if 'fc.yahoo.com' in url:
                return resp('', status=200)
            if 'getcrumb' in url:
                return resp('crumb-2', status=200)
            return resp('403 still forbidden', status=403)

        with self.assertRaises(CnStockHttpError):
            YahooStock.daily_k_line('sh600000', method=always_forbid_after_crumb,
                                    fallback=False, use_cookie_crumb=True)
        self.assertEqual(len(urls), 4)  # chart, cookie, crumb, 1 retry chart -> stop

    def test_cookie_fetch_rejects_missing_cookies_and_retries_429_5xx(self):
        for status, cookies, expected_calls in (
                (404, None, 1), (429, {'A1': 'xyz'}, 3), (503, None, 3)):
            with self.subTest(status=status):
                calls = []

                def method(url, headers=None, timeout=None):
                    calls.append(url)
                    if '/chart/' in url:
                        return resp('unauthorized', status=401)
                    if 'fc.yahoo.com' in url:
                        return resp('cookie response', status=status, cookies=cookies)
                    raise AssertionError('crumb must not be requested')

                with patch('time.sleep'):
                    with self.assertRaises(CnStockHttpError) as ctx:
                        YahooStock.daily_k_line(
                            'sh600000', method=method, fallback=False,
                            use_cookie_crumb=True)
                assert_that(ctx.exception.status_code, equal_to(status))
                cookie_calls = [url for url in calls if 'fc.yahoo.com' in url]
                self.assertEqual(len(cookie_calls), expected_calls)

        class PreexistingCookieSession(object):
            cookies = {'PRE': 'old'}

            def get(self, url, headers=None, timeout=None):
                if '/chart/' in url:
                    return resp('unauthorized', status=401)
                if 'fc.yahoo.com' in url:
                    return resp('no new cookie', status=404)
                raise AssertionError('crumb must not be requested')

        with patch('time.sleep'):
            with self.assertRaises(CnStockHttpError) as ctx:
                YahooStock.daily_k_line(
                    'sh600000', session=PreexistingCookieSession(),
                    fallback=False, use_cookie_crumb=True)
        assert_that(ctx.exception.status_code, equal_to(404))

    def test_sina_kline_fixture_and_datalen(self):
        sina_json = read_file_in_same_dir(__file__, 'sina/sina_kline_live.json')
        calls = []
        def m(url, headers=None, timeout=None):
            calls.append(url)
            return resp(sina_json)

        df = sina_kline('sh600000', method=m)
        assert_that(list(df.columns), equal_to(DATA_COLS))
        assert_that(df.attrs.get('source'), equal_to('sina'))
        self.assertTrue(df.index.is_monotonic_increasing)
        self.assertTrue(isinstance(int(df.index[-1]), int))
        row = df.loc[20261225]
        assert_that(row['close'], equal_to(10.90))
        assert_that(row['open'], equal_to(10.83))
        assert_that(row['volume'], equal_to(40113771))  # shares, not lots
        assert_that(row['adjClose'], equal_to(row['close']))
        assert_that(parse_qs(urlparse(calls[0]).query)['datalen'], equal_to(['6000']))

        sina_kline('sh600000', datalen=8000, method=m)
        assert_that(parse_qs(urlparse(calls[1]).query)['datalen'], equal_to(['8000']))

    def test_tencent_fixture_mapping_and_bad_params(self):
        bundle = json.loads(read_file_in_same_dir(__file__, 'tencent/tencent_qfq_kline.json'))
        body = json.dumps(bundle['page1_sample'])
        df = tencent_kline('sh600000', max_pages=1, method=lambda url: SimpleNamespace(
            status_code=200, text=body))
        assert_that(list(df.columns), equal_to(DATA_COLS))
        assert_that(df.attrs.get('source'), equal_to('tencent'))
        raw_row = bundle['page1_sample']['data']['sh600000']['qfqday'][0]
        rec = df.loc[int(raw_row[0].replace('-', ''))]
        assert_that(rec['open'], equal_to(float(raw_row[1])))
        assert_that(rec['close'], equal_to(float(raw_row[2])))
        assert_that(rec['high'], equal_to(float(raw_row[3])))
        assert_that(rec['low'], equal_to(float(raw_row[4])))
        assert_that(rec['volume'], equal_to(float(raw_row[5]) * 100))
        assert_that(rec['adjClose'], equal_to(rec['close']))

        # bad_param_response has code=1 and data missing qfqday -> ValueError, not AttributeError.
        bad = json.dumps(bundle['bad_param_response'])
        with self.assertRaises(ValueError):
            tencent_kline('sh600000', method=lambda u, headers=None, timeout=None: resp(bad))
        # data = [] -> ValueError.
        empty_data = json.dumps({'code': 0, 'data': []})
        with self.assertRaises(ValueError):
            tencent_kline('sh600000', method=lambda u, headers=None, timeout=None: resp(empty_data))

    def test_tencent_pagination_dedup_and_max_pages(self):
        def make_window(end_d, n):
            out = []
            d = date.fromisoformat(end_d)
            while len(out) < n:
                out.append(['{}'.format(d.isoformat()), '10.0', '10.5', '10.8', '9.9', '100'])
                d -= timedelta(days=1)
            return out[::-1]  # ascending order

        w1 = make_window('2026-12-24', 640)
        w2 = make_window(w1[0][0], 640)  # overlapping boundary date
        pages = [w1, w2, make_window('2023-06-01', 50)]
        seen_end = []
        def page_method(url, headers=None, timeout=None):
            param = parse_qs(urlparse(url).query)['param'][0]
            parts = param.split(',')
            seen_end.append(parts[3])
            self.assertEqual(parts[5], 'qfq')
            if not pages:
                raise AssertionError('unexpected extra page ' + param)
            return resp(json.dumps({'code': 0, 'data': {'sh600000': {'qfqday': pages.pop(0)}}}))

        df = tencent_kline('sh600000', count=640, max_pages=10, method=page_method)
        self.assertEqual(len(df), 1280 + 50 - 1)  # 2 full + 1 short page minus 1 overlap
        self.assertEqual(len(set(df.index)), len(df))
        self.assertTrue(df.index.is_monotonic_increasing)
        self.assertEqual(len(seen_end), 3)  # stopped on short page before max_pages

        # max_pages=1 stops after a single page.
        seen_end.clear()
        pages = [w1, w2]
        df1 = tencent_kline('sh600000', count=640, max_pages=1, method=page_method)
        self.assertEqual(len(df1), 640)
        self.assertEqual(len(seen_end), 1)

    def test_primary_works_without_curl_cffi_and_tls_toggle(self):
        import sys
        v8_json = read_file_in_same_dir(__file__, 'yahoo/yahoo_v8_kline.json')
        with patch.dict(sys.modules, {'curl_cffi': None, 'curl_cffi.requests': None}):
            df = YahooStock.daily_k_line(
                'sh600010', use_tls_client=True, method=lambda u, headers=None, timeout=None: resp(v8_json))
            assert_that(df.attrs.get('source'), equal_to('yahoo'))
            # Default path also works with curl_cffi absent.
            df2 = YahooStock.daily_k_line(
                'sh600010', method=lambda u, headers=None, timeout=None: resp(v8_json))
            assert_that(df2.attrs.get('source'), equal_to('yahoo'))


class CookieSessionReuseTest(TestCase):
    def test_session_reused_across_cookie_crumb_and_retry(self):
        v8_json = read_file_in_same_dir(__file__, 'yahoo/yahoo_v8_kline.json')

        class FakeSession(object):
            def __init__(self):
                self.calls = []
                self.cookies = []

            def get(self, url, headers=None, timeout=None):
                self.calls.append(url)
                if 'fc.yahoo.com' in url:
                    self.cookies.append('A1=xyz')
                    return SimpleNamespace(status_code=404, headers={}, content=b'nf',
                                           cookies={'A1': 'xyz'})
                if 'getcrumb' in url:
                    assert self.cookies, 'cookie from fc.yahoo.com must be set first'
                    return SimpleNamespace(status_code=200, headers={}, content=b'c-session')
                from urllib.parse import urlparse, parse_qs
                if parse_qs(urlparse(url).query).get('crumb') == ['c-session']:
                    return SimpleNamespace(status_code=200, headers={}, content=v8_json.encode('utf-8'))
                return SimpleNamespace(status_code=401, headers={}, content=b'unauthorized')

        fs = FakeSession()
        df = YahooStock.daily_k_line('sh600000', session=fs, fallback=False,
                                     use_cookie_crumb=True)
        assert_that(df.attrs.get('source'), equal_to('yahoo'))
        assert_that(len(fs.calls), equal_to(4))
