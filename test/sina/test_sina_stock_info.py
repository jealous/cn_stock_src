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
        text = read_file_in_same_dir(__file__, 'sina_stock_info_43_live.txt')
        raw = text.encode('gb18030')
        calls = []

        class Resp(object):
            status_code = 200
            content = raw

        def method(url, headers=None, timeout=None):
            calls.append((url, headers))
            return Resp()

        data = SinaStockInfo.latest(['sh600000'], method=method)
        assert_that(list(data.columns), equal_to(SINA_STOCK_INFO_COLUMNS))
        assert_that(len(data.columns), equal_to(19))
        assert_that(list(data.index), equal_to(['sh600000']))
        assert_that(calls[0][0],
                    equal_to('https://hq.sinajs.cn/list=sh600000_i'))
        assert_that(calls[0][1]['Referer'], equal_to('https://finance.sina.com.cn'))

        row = data.loc['sh600000']
        assert_that(row['type'], equal_to('A'))
        assert_that(row['pinyin'], equal_to('pfyh'))
        assert_that(row['currency'], equal_to('CNY'))
        assert_that(row['per-share earnings(year)'], equal_to(1.52))
        assert_that(row['issue price'], equal_to(10.0))
        for pos, col in enumerate(SINA_STOCK_INFO_COLUMNS):
            if col not in ('type', 'pinyin', 'currency'):
                self.assertTrue(is_float_dtype(data.iloc[:, pos]), col)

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
