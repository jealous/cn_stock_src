# coding=utf-8
from unittest import TestCase
from pandas.api.types import is_float_dtype
from hamcrest import assert_that, equal_to
from cn_stock_src.cn_stock_util import read_file_in_same_dir, \
    SINA_STOCK_INFO_COLUMNS
from cn_stock_src.sina.sina_stock_info import SinaStockInfo

__author__ = 'Cedric Zhuang'


class SinaStockInfoTest(TestCase):
    """Offline tests using 2026-12-25 capture from https://hq.sinajs.cn/list=sh600000_i."""

    def test_parse_widened_43_field_payload_via_http_layer(self):
        from types import SimpleNamespace
        import cn_stock_src
        from cn_stock_src import sina

        text = read_file_in_same_dir(__file__, 'sina_stock_info_43_live.txt')
        calls = []

        def method(url):
            calls.append(url)
            return SimpleNamespace(status_code=200, text=text)

        data = SinaStockInfo.latest(['sh600000'], method=method, timeout=7)
        assert_that(list(data.columns), equal_to(SINA_STOCK_INFO_COLUMNS))
        assert_that(len(data.columns), equal_to(19))
        assert_that(list(data.index), equal_to(['sh600000']))
        assert_that(calls[0], equal_to('https://hq.sinajs.cn/list=sh600000_i'))

        row = data.loc['sh600000']
        assert_that(row['type'], equal_to('A'))
        assert_that(row['pinyin'], equal_to('pfyh'))
        assert_that(row['currency'], equal_to('CNY'))
        assert_that(row['per-share earnings(year)'], equal_to(1.52))
        assert_that(row['issue price'], equal_to(10.0))
        for pos, col in enumerate(SINA_STOCK_INFO_COLUMNS):
            if col not in ('type', 'pinyin', 'currency'):
                self.assertTrue(is_float_dtype(data.iloc[:, pos]), col)

        for facade in (cn_stock_src.latest_company_info, sina.latest_company_info):
            facade_data = facade('sh600000', method=method, timeout=7)
            self.assertTrue(facade_data.equals(data))
        self.assertEqual(len(calls), 3)

    def test_legacy_19_field_fixture_still_parses(self):
        body = read_file_in_same_dir(__file__, 'sina_stock_info.txt')
        data = SinaStockInfo._parse(body)
        assert_that(list(data.columns), equal_to(SINA_STOCK_INFO_COLUMNS))
        assert_that(len(data), equal_to(3))

    def test_empty_info_symbol_skipped_and_malformed_raises(self):
        valid = read_file_in_same_dir(__file__, 'sina_stock_info_43_live.txt')
        body = 'var hq_str_sz999999_i="";\n' + valid
        data = SinaStockInfo._parse(body)
        assert_that(list(data.index), equal_to(['sh600000']))
        self.assertRaises(ValueError, SinaStockInfo._parse,
                          'var hq_str_sh600000_i="A,too_short";')

    def test_company_info_chunking_order_source_and_empty(self):
        from types import SimpleNamespace
        from cn_stock_src import latest_company_info

        payload = read_file_in_same_dir(
            __file__, 'sina_stock_info_43_live.txt').split('"')[1]
        symbols = ['sh{:06d}'.format(600000 + i) for i in range(250)]
        batches = []

        def method(url):
            req = url.split('list=')[1].split(',')
            batches.append(req)
            syms = [s[:-2] if s.endswith('_i') else s for s in req]
            body = ''.join('var hq_str_{}_i="{}";'.format(s, payload) for s in syms)
            return SimpleNamespace(status_code=200, text=body)

        df = latest_company_info(*symbols, method=method)
        self.assertEqual([len(b) for b in batches], [100, 100, 50])
        self.assertEqual(df.index.tolist(), symbols)
        self.assertEqual(df.attrs.get('source'), 'sina')
        self.assertEqual(list(df.columns), SINA_STOCK_INFO_COLUMNS)

        batches.clear()
        one = SinaStockInfo.latest('sh600000', method=method)
        self.assertEqual(len(batches), 1)
        self.assertEqual(batches[0], ['sh600000_i'])
        self.assertEqual(one.index.tolist(), ['sh600000'])

        batches.clear()
        df_empty = SinaStockInfo.latest([], method=method)
        self.assertEqual(batches, [])
        self.assertTrue(df_empty.empty)
        self.assertEqual(list(df_empty.columns), SINA_STOCK_INFO_COLUMNS)
        self.assertEqual(df_empty.attrs.get('source'), 'sina')
