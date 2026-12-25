# coding=utf-8
from unittest import TestCase
from hamcrest import equal_to, assert_that
from cn_stock_src.cn_stock_util import read_file_in_same_dir
from cn_stock_src.sina.sina_stock import SinaStock

__author__ = 'Cedric Zhuang'


class MockResponse(object):
    def __init__(self):
        self.status_code = 200
        self.text = ''


class SinaStockTest(TestCase):
    def test_latest(self):
        """Parse a captured Sina quote fixture offline."""
        body = read_file_in_same_dir(__file__, 'sina_stock_detail.txt')
        body = body.encode('ascii').decode('unicode_escape')
        data = SinaStock._parse(body)
        assert_that(len(data), equal_to(2))

        stock = data.loc['sh999999']
        assert_that(stock['name'], equal_to('浦发银行'))
        assert_that(stock.open, equal_to(14.58))
        assert_that(stock.price, equal_to(14.47))
        assert_that(stock.close, equal_to(14.42))
        assert_that(stock.high, equal_to(14.69))
        assert_that(stock.low, equal_to(14.36))
        assert_that(stock.volume, equal_to(207865327))
        assert_that(stock.amount, equal_to(3021747775))

        assert_that(stock.buy1_volume, equal_to(111100))
        assert_that(stock.buy1_price, equal_to(14.47))
        assert_that(stock.buy2_volume, equal_to(201300))
        assert_that(stock.buy2_price, equal_to(14.46))
        assert_that(stock.buy3_volume, equal_to(451773))
        assert_that(stock.buy3_price, equal_to(14.45))
        assert_that(stock.buy4_volume, equal_to(210555))
        assert_that(stock.buy4_price, equal_to(14.44))
        assert_that(stock.buy5_volume, equal_to(404000))
        assert_that(stock.buy5_price, equal_to(14.43))

        assert_that(stock.sell1_volume, equal_to(58047))
        assert_that(stock.sell1_price, equal_to(14.48))
        assert_that(stock.sell2_volume, equal_to(309031))
        assert_that(stock.sell2_price, equal_to(14.49))
        assert_that(stock.sell3_volume, equal_to(582880))
        assert_that(stock.sell3_price, equal_to(14.50))
        assert_that(stock.sell4_volume, equal_to(109444))
        assert_that(stock.sell4_price, equal_to(14.51))
        assert_that(stock.sell5_volume, equal_to(367634))
        assert_that(stock.sell5_price, equal_to(14.52))

        assert_that(stock.date, equal_to(20150130))
        assert_that(stock.time, equal_to('15:03:04'))


class SinaStockLivePayloadTest(TestCase):
    """Offline tests on 2026-12-25 capture from https://hq.sinajs.cn/list=... ."""

    def _make_method(self, fixture_name):
        calls = []
        raw = read_file_in_same_dir(__file__, fixture_name).encode('gb18030')

        class Resp(object):
            status_code = 200
            content = raw

        def method(url, headers=None, timeout=None):
            calls.append((url, headers, timeout))
            return Resp()
        return method, calls

    def test_live_payload_schema_names_and_dtypes(self):
        from pandas.api.types import is_numeric_dtype
        from cn_stock_src.cn_stock_util import TRADE_DETAIL_COLUMNS
        method, calls = self._make_method('sina_quote_live.txt')
        data = SinaStock.latest(['sh600000', 'sz000001', 'sh000000'], method=method)

        assert_that(list(data.columns), equal_to(TRADE_DETAIL_COLUMNS))
        assert_that(list(data.index), equal_to(['sh600000', 'sz000001']))
        assert_that(calls[0][0],
                    equal_to('https://hq.sinajs.cn/list=sh600000,sz000001,sh000000'))
        assert_that(calls[0][1]['Referer'], equal_to('https://finance.sina.com.cn'))
        self.assertIn('Mozilla', calls[0][1]['User-Agent'])

        sh = data.loc['sh600000']
        assert_that(sh['name'], equal_to('浦发银行'))
        assert_that(sh['open'], equal_to(10.83))
        assert_that(sh['close'], equal_to(10.81))
        assert_that(sh['price'], equal_to(10.90))
        assert_that(sh['high'], equal_to(11.00))
        assert_that(sh['low'], equal_to(10.81))
        assert_that(sh['volume'], equal_to(40113771))
        assert_that(sh['date'], equal_to(20261225))
        assert_that(sh['time'], equal_to('15:34:58'))
        assert_that(data.loc['sz000001']['name'], equal_to('平安银行'))
        for col in data.columns:
            if col not in ('name', 'time'):
                self.assertTrue(is_numeric_dtype(data[col]), col)

    def test_empty_symbol_skipped_consistently(self):
        fields = [str(i) for i in range(32)]
        fields[0], fields[30], fields[31] = '平安银行', '2015-01-30', '15:03:04'
        body = ('var hq_str_sh600000="";\n'
                'var hq_str_sz000001="' + ','.join(fields) + '";')
        data = SinaStock._parse(body)
        assert_that(list(data.index), equal_to(['sz000001']))

    def test_malformed_body_raises_value_error(self):
        self.assertRaises(ValueError, SinaStock._parse, 'garbage body')
