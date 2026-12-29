import json
from types import SimpleNamespace
from urllib.parse import urlparse, parse_qs
from unittest import TestCase
from unittest.mock import patch

import pandas as pd
from pandas.api.types import is_float_dtype, is_integer_dtype
from hamcrest import assert_that, equal_to

import cn_stock_src
from cn_stock_src.cn_stock_util import NETEASE_STOCK_INFO_COLUMNS, \
    read_file_in_same_dir, to_int_date
from cn_stock_src.netease import NeteaseStockInfo
from cn_stock_src.netease import eastmoney

EXPECTED_COLUMNS = [c for c in NETEASE_STOCK_INFO_COLUMNS if c != 'date']


class RecordedEastmoney(object):
    """Replay recorded Eastmoney responses at the method transport seam."""

    def __init__(self, bundle):
        self.bundle = bundle
        self.urls = []

    def __call__(self, url, headers=None, timeout=None):
        self.urls.append((url, headers, timeout))
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        if 'reportName' in qs:
            name = qs['reportName'][0]
            key = ('mainfinadata' if name == 'RPT_F10_FINANCE_MAINFINADATA'
                   else 'gincome')
            page = int(qs.get('pageNumber', ['1'])[0])
            all_rows = self.bundle[key]
            pages = max(1, (len(all_rows) + 199) // 200)
            body = {'success': True, 'result': {
                'pages': pages, 'data': all_rows[(page - 1) * 200:page * 200]}}
            return SimpleNamespace(status_code=200,
                                   content=json.dumps(body).encode('utf-8'))
        if parsed.path.endswith('/Index'):
            return SimpleNamespace(status_code=200,
                                   content=self.bundle['index_html'].encode('utf-8'))
        if parsed.path.endswith('DateAjaxNew'):
            prefix = 'zcfzb' if 'zcfzb' in parsed.path else 'xjllb'
            return SimpleNamespace(
                status_code=200,
                content=json.dumps(self.bundle[prefix + '_dates']).encode('utf-8'))
        if parsed.path.endswith('AjaxNew'):
            prefix = 'zcfzb' if 'zcfzb' in parsed.path else 'xjllb'
            wanted = qs['dates'][0].split(',')
            rows = {r['REPORT_DATE'][:10]: r for r in self.bundle[prefix + '_rows']}
            body = {'pages': 1, 'data': [rows[d] for d in wanted if d in rows],
                    'count': len(wanted)}
            return SimpleNamespace(status_code=200,
                                   content=json.dumps(body).encode('utf-8'))
        raise AssertionError('unexpected URL: ' + url)


def load_bundle(code):
    return json.loads(read_file_in_same_dir(
        __file__, 'netease/eastmoney_{}.json'.format(code)))


class EastmoneyFinanceTest(TestCase):
    def test_bank_and_general_enterprise_contracts(self):
        for code, secucode_part in [('sh600000', '600000.SH'),
                                    ('sh600519', '600519.SH')]:
            bundle = load_bundle(code)
            transport = RecordedEastmoney(bundle)
            df = cn_stock_src.financial_info(code, method=transport)

            assert_that(list(df.columns), equal_to(EXPECTED_COLUMNS))
            self.assertTrue(df.index.name == 'date')
            self.assertTrue(is_integer_dtype(df.index))
            dates = list(df.index)
            self.assertEqual(dates, sorted(dates, reverse=True))
            assert_that(len(dates), equal_to(10))
            self.assertTrue(all(isinstance(d, int) for d in dates))
            self.assertEqual(df.attrs.get('source'), 'eastmoney')
            for col in EXPECTED_COLUMNS:
                if col != 'name':
                    self.assertTrue(is_float_dtype(df[col]), col)

            # Exact unit conversions and unscaled ratios against raw fixture rows.
            main_by_date = {r['REPORT_DATE'][:10]: r for r in bundle['mainfinadata']}
            bal_by_date = {r['REPORT_DATE'][:10]: r for r in bundle['zcfzb_rows']}
            inc_by_date = {r['REPORT_DATE'][:10]: r for r in bundle['gincome']}
            for d_int in dates:
                d_str = '{}-{}-{}'.format(str(d_int)[:4], str(d_int)[4:6], str(d_int)[6:])
                m, z, g = main_by_date[d_str], bal_by_date[d_str], inc_by_date[d_str]
                row = df.loc[d_int]
                assert_that(row['per-share earnings'], equal_to(m['EPSJB']))
                assert_that(row['net assets per share'], equal_to(m['BPS']))
                assert_that(row['net assets yield weighted (%)'], equal_to(m['ROEJQ']))
                assert_that(row['net margin(10**5)'],
                            equal_to(g['PARENT_NETPROFIT'] / 10000.0))
                assert_that(row['shareholders interests(10**5)'],
                            equal_to(z['TOTAL_PARENT_EQUITY'] / 10000.0))

            # Every statement AjaxNew call batches at most 5 dates.
            ajax_urls = [u for u, _, _ in transport.urls
                         if urlparse(u).path.endswith('AjaxNew')
                         and not urlparse(u).path.endswith('DateAjaxNew')]
            self.assertEqual(len(ajax_urls), 4)  # 2 batches for zcfzb + 2 for xjllb
            for u in ajax_urls:
                self.assertLessEqual(len(parse_qs(urlparse(u).query)['dates'][0].split(',')), 5)
            # Browser UA and Referer headers reach transport.
            self.assertIn('Mozilla', transport.urls[0][1]['User-Agent'])
            assert_that(transport.urls[0][1]['Referer'],
                        equal_to('https://emweb.securities.eastmoney.com/'))
            self.assertTrue(any(secucode_part in u[0] for u in transport.urls[:2]))

    def test_bank_missing_current_assets_and_liabilities_are_nan(self):
        bundle = load_bundle('sh600000')
        df = cn_stock_src.financial_info('sh600000',
                                         method=RecordedEastmoney(bundle))
        self.assertTrue(df['floating assets(10**5)'].isna().all())
        self.assertTrue(df['floating liabilities(10**5)'].isna().all())

    def test_general_enterprise_current_assets_and_cost_priority(self):
        bundle = load_bundle('sh600519')
        df = cn_stock_src.financial_info('sh600519',
                                         method=RecordedEastmoney(bundle))
        self.assertFalse(df['floating assets(10**5)'].isna().any())
        self.assertFalse(df['floating liabilities(10**5)'].isna().any())
        inc0 = bundle['gincome'][0]
        d0 = to_int_date(inc0['REPORT_DATE'][:10])
        expected_cost_profit = (inc0['TOTAL_OPERATE_INCOME'] - inc0['OPERATE_COST']) / 10000.0
        assert_that(df.loc[d0, 'main business profit(10**5)'],
                    equal_to(expected_cost_profit))

        # Mutate copies only: OPERATE_COST None -> TOTAL_OPERATE_COST; both None -> NaN.
        m_income = [dict(r) for r in bundle['gincome']]
        m_income[0]['OPERATE_COST'] = None
        df_fb = eastmoney.parse_eastmoney_financial(
            bundle['mainfinadata'], m_income, bundle['zcfzb_rows'], bundle['xjllb_rows'])
        assert_that(df_fb.loc[d0, 'main business profit(10**5)'], equal_to(
            (inc0['TOTAL_OPERATE_INCOME'] - inc0['TOTAL_OPERATE_COST']) / 10000.0))

        m_income[0]['TOTAL_OPERATE_COST'] = None
        df_nan = eastmoney.parse_eastmoney_financial(
            bundle['mainfinadata'], m_income, bundle['zcfzb_rows'], bundle['xjllb_rows'])
        self.assertTrue(pd.isna(df_nan.loc[d0, 'main business profit(10**5)']))

        # Missing NONBUSINESS_EXPENSE yields missing net non-operating income.
        m_income2 = [dict(r) for r in bundle['gincome']]
        m_income2[0]['NONBUSINESS_EXPENSE'] = None
        df2 = eastmoney.parse_eastmoney_financial(
            bundle['mainfinadata'], m_income2, bundle['zcfzb_rows'], bundle['xjllb_rows'])
        self.assertTrue(pd.isna(df2.loc[d0, 'net non-operating income(10**5)']))
        expected_net_non_op = (
            inc0['NONBUSINESS_INCOME'] - inc0['NONBUSINESS_EXPENSE']) / 10000.0
        assert_that(df.loc[d0, 'net non-operating income(10**5)'],
                    equal_to(expected_net_non_op))

    def test_2014_total_assets_match_legacy_fixture_scale(self):
        legacy_body = read_file_in_same_dir(
            __file__, 'netease/zycwzb_600000,season.html')
        legacy_df = NeteaseStockInfo._parse(legacy_body)
        legacy_assets = legacy_df.loc[20141231, 'total assets(10**5)']

        df = eastmoney.parse_eastmoney_financial([], [], [{
            'REPORT_DATE': '2014-12-31 00:00:00',
            'TOTAL_ASSETS': legacy_assets * 10000.0,
        }], [])

        self.assertEqual(legacy_assets, 419592400)
        self.assertEqual(df.loc[20141231, 'total assets(10**5)'], legacy_assets)

    def test_pagination_hidctype_space_and_legacy_and_invalid_backend(self):
        # Pagination across result.pages=2
        rows_p1 = [{'REPORT_DATE': '2026-06-30 00:00:00', 'EPSJB': 1.0}]
        rows_p2 = [{'REPORT_DATE': '2026-03-31 00:00:00', 'EPSJB': 0.5}]
        seen_pages = []

        def paged_method(url):
            qs = parse_qs(urlparse(url).query)
            if 'reportName' in qs:
                p = int(qs['pageNumber'][0])
                seen_pages.append(p)
                data = rows_p1 if p == 1 else rows_p2
                return SimpleNamespace(status_code=200, text=json.dumps(
                    {'result': {'pages': 2, 'data': data}}))
            if 'Index' in url:
                return SimpleNamespace(
                    status_code=200, text='<input id="hidctype" value="3" />')
            raise AssertionError('unexpected url ' + url)

        with patch('cn_stock_src.netease.eastmoney._fetch_statement_rows',
                   return_value=[]):
            df = eastmoney.fetch_eastmoney_financial('sh600000', method=paged_method)
        assert_that(seen_pages, equal_to([1, 2, 1, 2]))
        assert_that(len(df), equal_to(2))

        # Legacy backend still works through NeteaseStockInfo with method injection.
        legacy_body = read_file_in_same_dir(
            __file__, 'netease/zycwzb_600000,season.html')

        def legacy_method(url):
            return SimpleNamespace(status_code=200, text=legacy_body)

        legacy_df = NeteaseStockInfo.latest('sh600000', backend='legacy',
                                            method=legacy_method)
        self.assertEqual(legacy_df.loc[20141231, 'name'], '浦发银行')

        def no_network(url, headers=None, timeout=None):
            raise AssertionError('network must not be called')
        self.assertRaises(ValueError, NeteaseStockInfo.latest, 'sh600000',
                          backend='unknown', method=no_network)

    def test_datacenter_pagination_bounded_and_stops_on_empty_batch(self):
        for extra, expected_pages in (({}, 20), ({'max_pages': 3}, 3)):
            seen = []

            def huge_pages(url):
                page = int(parse_qs(urlparse(url).query)['pageNumber'][0])
                seen.append(page)
                return SimpleNamespace(status_code=200, text=json.dumps({
                    'result': {'pages': 10 ** 6,
                               'data': [{'REPORT_DATE': '2026-06-30'}]}}))

            rows = eastmoney._fetch_dc_rows(
                'RPT_F10_FINANCE_MAINFINADATA', '600000.SH', 30,
                huge_pages, None, **extra)
            assert_that(seen, equal_to(list(range(1, expected_pages + 1))))
            assert_that(len(rows), equal_to(expected_pages))

        seen = []

        def empty_second_page(url):
            page = int(parse_qs(urlparse(url).query)['pageNumber'][0])
            seen.append(page)
            data = [{'REPORT_DATE': '2026-06-30'}] if page == 1 else []
            return SimpleNamespace(status_code=200, text=json.dumps({
                'result': {'pages': 5, 'data': data}}))

        rows = eastmoney._fetch_dc_rows(
            'RPT_F10_FINANCE_MAINFINADATA', '600000.SH', 30,
            empty_second_page, None)
        assert_that(seen, equal_to([1, 2]))
        assert_that(len(rows), equal_to(1))
