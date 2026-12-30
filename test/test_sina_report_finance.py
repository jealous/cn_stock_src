import re
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from hamcrest import assert_that, equal_to

import pandas as pd

import cn_stock_src
from cn_stock_src import CnStockHttpError
from cn_stock_src.cn_stock_util import NETEASE_STOCK_INFO_COLUMNS
from cn_stock_src.netease.sina_report import parse_sina_statement_html, \
    parse_sina_financial_pages
from test.test_eastmoney_finance import RecordedEastmoney, load_bundle

DATA_COLS = [c for c in NETEASE_STOCK_INFO_COLUMNS if c != 'date']
BASE = Path(__file__).parent / 'sina' / 'finance'


def load_html(code, kind):
    return (BASE / '{}_{}.html'.format(kind, code)).read_text(encoding='utf-8')


class SinaReportFinanceTest(TestCase):
    def test_bank_fixture_contract_and_missing_labels(self):
        df = parse_sina_financial_pages(load_html('600000', 'balance'),
                                        load_html('600000', 'income'),
                                        load_html('600000', 'cashflow'))
        assert_that(list(df.columns), equal_to(DATA_COLS))
        assert_that(len(DATA_COLS) + 1, equal_to(len(NETEASE_STOCK_INFO_COLUMNS)))
        self.assertEqual(df.index.name, 'date')
        dates = list(df.index)
        self.assertEqual(dates, sorted(dates, reverse=True))
        self.assertTrue(all(type(d) is int or hasattr(d, 'item') for d in dates))
        self.assertEqual(df.attrs.get('source'), 'sina_report')
        self.assertFalse(df['total assets(10**5)'].isna().any())
        self.assertFalse(df['gross liabilities(10**5)'].isna().any())
        self.assertFalse(df['Net cash flow from operating activities(10**5)'].isna().any())
        # Bank template has no current-asset/liability subtotals -> missing, not shifted.
        self.assertTrue(df['floating assets(10**5)'].isna().all())
        self.assertTrue(df['floating liabilities(10**5)'].isna().all())
        self.assertTrue(df['net assets yield weighted (%)'].isna().all())
        self.assertTrue(df['net assets per share'].isna().all())
        assert_that(df.loc[20260930, 'per-share earnings'], equal_to(1.17))

    def test_general_enterprise_fixture_and_unit_factor(self):
        inc_html = load_html('600519', 'income')
        factor, lv = parse_sina_statement_html(inc_html)
        self.assertEqual(factor, 1.0)  # Page explicitly declares 单位：万元
        # Raw cell string '13,328,365.25' -> 13328365.25 万元 without extra /10000 or x100.
        assert_that(lv['营业总收入'][20260930], equal_to(13328365.25))

        df = parse_sina_financial_pages(load_html('600519', 'balance'),
                                        inc_html,
                                        load_html('600519', 'cashflow'))
        assert_that(list(df.columns), equal_to(DATA_COLS))
        self.assertFalse(df['floating assets(10**5)'].isna().any())
        self.assertFalse(df['floating liabilities(10**5)'].isna().any())
        row = df.loc[20260930]
        self.assertAlmostEqual(row['main business income(10**5)'], 13328365.25, places=2)

        # Cross-check with Eastmoney real fixture (yuan / 10000 == 万元).
        em = __import__('json').loads(
            (Path(__file__).parent / 'netease/eastmoney_sh600519.json').read_text(encoding='utf-8'))
        em_inc0 = [r for r in em['gincome'] if r['REPORT_DATE'].startswith('2026-09-30')][0]
        self.assertAlmostEqual(row['main business income(10**5)'],
                               em_inc0['TOTAL_OPERATE_INCOME'] / 10000.0, delta=0.01)

        # Synthetic page declaring 单位：元 -> raw yuan divided by 10000; EPS natural scale.
        yuan_inc = inc_html.replace('单位：万元', '单位：元')
        # Also replace revenue cell with exact 10,000,000 yuan so expected value is 1000 万元.
        yuan_inc = yuan_inc.replace('13,328,365.25', '10,000,000', 1)
        df_yuan = parse_sina_financial_pages(load_html('600519', 'balance'),
                                             yuan_inc,
                                             load_html('600519', 'cashflow'))
        # income page only's revenue changed -> main business income 1000 万元.
        assert_that(df_yuan.loc[20260930, 'main business income(10**5)'], equal_to(1000.0))
        assert_that(df_yuan.loc[20260930, 'per-share earnings'], equal_to(51.53))

    def test_label_matching_not_row_position_and_unmapped_nan(self):
        inc = load_html('600519', 'income')
        bal = load_html('600519', 'balance')
        cf = load_html('600519', 'cashflow')
        df_base = parse_sina_financial_pages(bal, inc, cf)

        # Permute data <tr> rows in place, keeping title (with unit) and date header fixed.
        def shuffle_rows(html):
            table_match = next(m for m in re.finditer(r'<table[^>]*>.*?</table>', html, re.S)
                               if '报表日期' in m.group(0))
            t = table_match.group(0)
            matches = list(re.finditer(r'<tr[^>]*>.*?</tr>', t, re.S))
            movable_idx = [i for i, m in enumerate(matches)
                           if '<td' in m.group(0) and '报表日期' not in m.group(0)]
            reordered = [matches[i].group(0) for i in movable_idx][::-1]
            out, last = [], 0
            for k, m in enumerate(matches):
                out.append(t[last:m.start()])
                out.append(reordered[movable_idx.index(k)] if k in movable_idx else m.group(0))
                last = m.end()
            out.append(t[last:])
            return html[:table_match.start()] + ''.join(out) + html[table_match.end():]

        df_shuf = parse_sina_financial_pages(shuffle_rows(bal), shuffle_rows(inc), shuffle_rows(cf))
        self.assertAlmostEqual(df_base.loc[20260930, 'total assets(10**5)'],
                               df_shuf.loc[20260930, 'total assets(10**5)'])
        self.assertAlmostEqual(df_base.loc[20260930, 'main business income(10**5)'],
                               df_shuf.loc[20260930, 'main business income(10**5)'])
        # Never fabricate main business profit or ROE from unrelated rows.
        self.assertTrue(df_shuf['main business profit(10**5)'].isna().all())
        self.assertTrue(df_shuf['Net profit (ex. non recurring gains and losses)(10**5)'].isna().all())

        # Source code must not use pandas.read_html or undeclared parser deps.
        src = Path(cn_stock_src.__file__).parent.joinpath('netease/sina_report.py').read_text(encoding='utf-8')
        for forbidden in ('read_html', 'lxml', 'bs4', 'BeautifulSoup'):
            self.assertNotIn(forbidden, src)

    def test_eastmoney_and_sina_fallback_monetary_units_match(self):
        code = 'sh600519'
        eastmoney_df = cn_stock_src.financial_info(
            code, method=RecordedEastmoney(load_bundle(code)), fallback=False)

        def method(url, headers=None, timeout=None):
            if 'eastmoney.com' in url:
                return SimpleNamespace(status_code=503, headers={}, content=b'eastmoney down')
            if 'sina.com.cn' in url:
                kind = ('balance' if 'BalanceSheet' in url else
                        'income' if 'ProfitStatement' in url else 'cashflow')
                raw = load_html(code[2:], kind).encode('gb18030')
                return SimpleNamespace(status_code=200, headers={}, content=raw)
            raise AssertionError('unexpected url ' + url)

        with patch('time.sleep'):
            with self.assertLogs('cn_stock_src.netease', level='WARNING'):
                fallback_df = cn_stock_src.financial_info(code, method=method)

        self.assertEqual(eastmoney_df.attrs['source'], 'eastmoney')
        self.assertEqual(fallback_df.attrs['source'], 'sina_report')
        self.assertEqual(list(eastmoney_df.columns), list(fallback_df.columns))
        self.assertEqual(eastmoney_df.index.name, fallback_df.index.name)
        self.assertTrue(eastmoney_df.dtypes.equals(fallback_df.dtypes))
        common_dates = eastmoney_df.index.intersection(fallback_df.index)
        self.assertFalse(common_dates.empty)
        monetary_columns = [c for c in DATA_COLS if c.endswith('(10**5)')]
        comparisons = 0
        for date in common_dates:
            for column in monetary_columns:
                eastmoney_value = eastmoney_df.loc[date, column]
                sina_value = fallback_df.loc[date, column]
                if pd.isna(eastmoney_value) or pd.isna(sina_value):
                    continue
                self.assertAlmostEqual(eastmoney_value, sina_value, delta=0.01)
                comparisons += 1
        self.assertGreater(comparisons, len(common_dates))

    def test_fallback_from_eastmoney_failure_and_fallback_false(self):
        method_calls = []
        def method(url):
            method_calls.append(url)
            if 'eastmoney.com' in url:
                return SimpleNamespace(status_code=503, text='eastmoney down')
            if 'sina.com.cn' in url:
                kind = ('balance' if 'BalanceSheet' in url else
                        'income' if 'ProfitStatement' in url else 'cashflow')
                return SimpleNamespace(status_code=200,
                                       text=load_html('600000', kind))
            raise AssertionError('unexpected url ' + url)

        with patch('time.sleep'):  # no real sleeping during Eastmoney 503 retries
            with self.assertLogs('cn_stock_src.netease', level='WARNING'):
                df = cn_stock_src.financial_info('sh600000', method=method)
        assert_that(df.attrs.get('source'), equal_to('sina_report'))
        self.assertFalse(df['total assets(10**5)'].isna().all())
        # Eastmoney retried (3 attempts for retries=2) then 3 Sina statement pages.
        em_calls = [u for u in method_calls if 'eastmoney.com' in u]
        self.assertEqual(len(em_calls), 3)
        self.assertTrue(any('sina.com.cn' in u for u in method_calls))

        # fallback=False raises Eastmoney error without calling Sina.
        method_calls.clear()
        with patch('time.sleep'):
            with self.assertRaises(CnStockHttpError) as ctx:
                cn_stock_src.financial_info('sh600000', method=method, fallback=False)
        assert_that(ctx.exception.status_code, equal_to(503))
        self.assertFalse(any('sina.com.cn' in u for u in method_calls))

        # Explicit backend='sina_report' works directly without calling Eastmoney.
        method_calls.clear()
        df_direct = cn_stock_src.financial_info('sh600000', backend='sina_report', method=method)
        assert_that(df_direct.attrs.get('source'), equal_to('sina_report'))
        self.assertEqual(len(method_calls), 3)


class FinancialFallbackNarrowingTest(TestCase):
    @staticmethod
    def _method(em_handler, sina_urls):
        def method(url, headers=None, timeout=None):
            if 'eastmoney.com' in url:
                return em_handler(url)
            if 'sina.com.cn' in url:
                sina_urls.append(url)
                kind = ('balance' if 'BalanceSheet' in url else
                        'income' if 'ProfitStatement' in url else 'cashflow')
                return SimpleNamespace(status_code=200, text=load_html('600000', kind))
            raise AssertionError('unexpected url ' + url)
        return method

    def test_http_400_404_and_parser_bugs_never_fallback(self):
        for status in (400, 404):
            with self.subTest(status=status):
                em_calls = []
                sina_urls = []

                def em(url):
                    em_calls.append(url)
                    return SimpleNamespace(status_code=status, text='client error')

                method = self._method(em, sina_urls)
                with self.assertRaises(CnStockHttpError) as ctx:
                    cn_stock_src.financial_info('sh600000', method=method, fallback=True)
                self.assertEqual(ctx.exception.status_code, status)
                self.assertEqual(len(em_calls), 1)
                self.assertEqual(sina_urls, [])

        for mode, expected_exc in (('value', ValueError), ('key', KeyError),
                                   ('type', TypeError)):
            with self.subTest(parser_error=mode):
                sina_urls = []

                def em(url):
                    if 'reportName' in url:
                        body = {'result': {'pages': 1, 'data': []}}
                    elif 'Index' in url:
                        html = ('<html>missing field</html>' if mode == 'value' else
                                '<input id="hidctype" value="3" />')
                        return SimpleNamespace(status_code=200, text=html)
                    elif 'DateAjaxNew' in url:
                        data = ([{}] if mode == 'key' else
                                [None] if mode == 'type' else [])
                        body = {'data': data}
                    else:
                        body = {'data': []}
                    import json
                    return SimpleNamespace(status_code=200, text=json.dumps(body))

                method = self._method(em, sina_urls)
                with self.assertRaises(expected_exc) as ctx:
                    cn_stock_src.financial_info('sh600000', method=method, fallback=True)
                self.assertIs(type(ctx.exception), expected_exc)
                self.assertEqual(sina_urls, [])

        for callback_exc in (TypeError('cb'), KeyError('cb'), ValueError('cb')):
            def broken(url):
                raise callback_exc
            method = self._method(broken, [])
            with self.assertRaises(type(callback_exc)) as ctx:
                cn_stock_src.financial_info('sh600000', method=method, fallback=True)
            self.assertIs(ctx.exception, callback_exc)

    def test_eligible_financial_errors_fallback_and_fallback_false(self):
        import json
        import requests
        from cn_stock_src import CnStockGeoBlockError, CnStockParseError

        cases = {
            'geo': CnStockGeoBlockError,
            '403': CnStockHttpError,
            '429': CnStockHttpError,
            '503': CnStockHttpError,
            'conn': requests.exceptions.ConnectionError,
            'timeout': requests.exceptions.Timeout,
            'json': json.JSONDecodeError,
        }
        for name, expected_exc in cases.items():
            for fallback in (True, False):
                with self.subTest(name=name, fallback=fallback):
                    sina_urls = []

                    def em(url):
                        if name == 'geo':
                            raise CnStockGeoBlockError(url, 403)
                        if name == '403':
                            return SimpleNamespace(status_code=403, text='forbidden')
                        if name in ('429', '503'):
                            return SimpleNamespace(status_code=int(name), text='busy')
                        if name == 'conn':
                            raise requests.exceptions.ConnectionError('down')
                        if name == 'timeout':
                            raise requests.exceptions.Timeout('slow')
                        return SimpleNamespace(status_code=200, text='not-json')

                    method = self._method(em, sina_urls)
                    with patch('time.sleep'):
                        if fallback:
                            with self.assertLogs('cn_stock_src.netease', level='WARNING'):
                                df = cn_stock_src.financial_info('sh600000', method=method)
                            self.assertEqual(df.attrs.get('source'), 'sina_report')
                            self.assertEqual(len(sina_urls), 3)
                        else:
                            with self.assertRaises(expected_exc):
                                cn_stock_src.financial_info(
                                    'sh600000', method=method, fallback=False)
                            self.assertEqual(sina_urls, [])

        for fallback in (True, False):
            with self.subTest(name='parse', fallback=fallback):
                sina_urls = []
                method = self._method(None, sina_urls)
                with patch('cn_stock_src.netease.eastmoney.fetch_eastmoney_financial',
                           side_effect=CnStockParseError('bad structure')):
                    if fallback:
                        with self.assertLogs('cn_stock_src.netease', level='WARNING'):
                            df = cn_stock_src.financial_info('sh600000', method=method)
                        self.assertEqual(df.attrs.get('source'), 'sina_report')
                        self.assertEqual(len(sina_urls), 3)
                    else:
                        with self.assertRaises(CnStockParseError):
                            cn_stock_src.financial_info('sh600000', method=method,
                                                        fallback=False)
                        self.assertEqual(sina_urls, [])

    def test_empty_eastmoney_respects_fallback_false(self):
        from cn_stock_src.netease import eastmoney

        empty_df = eastmoney.parse_eastmoney_financial([], [], [], [])
        self.assertTrue(empty_df.empty)
        for fallback in (True, False):
            with self.subTest(fallback=fallback):
                sina_urls = []
                method = self._method(None, sina_urls)
                with patch('cn_stock_src.netease.eastmoney.fetch_eastmoney_financial',
                           return_value=empty_df):
                    if fallback:
                        with self.assertLogs('cn_stock_src.netease', level='WARNING'):
                            df = cn_stock_src.financial_info('sh600000', method=method)
                        self.assertEqual(df.attrs.get('source'), 'sina_report')
                        self.assertEqual(len(sina_urls), 3)
                    else:
                        with self.assertRaises(ValueError):
                            cn_stock_src.financial_info('sh600000', method=method,
                                                        fallback=False)
                        self.assertEqual(sina_urls, [])
