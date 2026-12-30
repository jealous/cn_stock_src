# coding=utf-8
from __future__ import unicode_literals
from unittest import TestCase
from hamcrest import assert_that, equal_to, close_to
from cn_stock_src.cn_stock_util import read_file_in_same_dir
from cn_stock_src.netease import NeteaseStock, NeteaseStockInfo

__author__ = 'Cedric Zhuang'


class NeteaseStockTest(TestCase):
    def test_join_indices(self):
        result = NeteaseStock._join_indices(['sh600000', 'sh600010'])
        assert_that(result, equal_to('0600000,0600010'))

    def test_parse(self):
        body = read_file_in_same_dir(__file__, 'daily_detail.json')
        result = NeteaseStock._parse(body)
        sh60 = result.loc['sh600000']
        assert_that(sh60.name, equal_to('sh600000'))
        assert_that(sh60['name'], equal_to(u'浦发银行'))
        assert_that(sh60.open, equal_to(18.28))
        assert_that(sh60.close, equal_to(18.53))
        assert_that(sh60.high, equal_to(18.46))
        assert_that(sh60.low, equal_to(18.05))
        assert_that(sh60.volume, equal_to(412760522))
        assert_that(sh60.amount, equal_to(7523663257))
        assert_that(sh60.buy1_price, equal_to(18.07))
        assert_that(sh60.buy1_volume, close_to(300, 50))
        assert_that(sh60.buy2_price, equal_to(18.06))
        assert_that(sh60.buy2_volume, close_to(532800, 50))
        assert_that(sh60.buy3_price, equal_to(18.05))
        assert_that(sh60.buy3_volume, close_to(1053500, 50))
        assert_that(sh60.buy4_price, equal_to(18.04))
        assert_that(sh60.buy4_volume, close_to(153000, 50))
        assert_that(sh60.buy5_price, equal_to(18.03))
        assert_that(sh60.buy5_volume, close_to(312200, 50))
        assert_that(sh60.sell1_price, equal_to(18.08))
        assert_that(sh60.sell1_volume, close_to(205900, 50))
        assert_that(sh60.sell2_price, equal_to(18.09))
        assert_that(sh60.sell2_volume, close_to(466000, 50))
        assert_that(sh60.sell3_price, equal_to(18.10))
        assert_that(sh60.sell3_volume, close_to(333500, 50))
        assert_that(sh60.sell4_price, equal_to(18.11))
        assert_that(sh60.sell4_volume, close_to(253600, 50))
        assert_that(sh60.sell5_price, equal_to(18.12))
        assert_that(sh60.sell5_volume, close_to(155400, 50))
        assert_that(sh60.date, equal_to(20150430))
        assert_that(sh60.time, equal_to('15:03:02'))


class NeteaseStockInfoTest(TestCase):
    def test_join_indices_error(self):
        self.assertRaises(ValueError,
                          NeteaseStockInfo._join_indices,
                          ['sh600000', 'sz000001'])

    def test_join_indices(self):
        index = NeteaseStockInfo._join_indices(['sh600000'])
        assert_that(index, equal_to('600000'))

    def test_parse(self):
        body = read_file_in_same_dir(__file__, 'zycwzb_600000,season.html')
        result = NeteaseStockInfo._parse(body)
        test_season = result.loc[20141231]
        assert_that(test_season['name'], equal_to('浦发银行'))
        assert_that(test_season['per-share earnings'], equal_to(2.52))
        assert_that(test_season['net assets per share'], equal_to(13.15))
        assert_that(
            test_season['Net cash flow from operating activities per share'],
            equal_to(10.25))
        assert_that(test_season['main business income(10**5)'],
                    equal_to(3340800))
        assert_that(test_season['main business profit(10**5)'],
                    equal_to(1601700))
        assert_that(test_season['operating profit(10**5)'], equal_to(1601700))
        assert_that(test_season['equity earnings(10**5)'], equal_to(-2200))
        assert_that(test_season['net non-operating income(10**5)'],
                    equal_to(None))
        assert_that(test_season['total profit(10**5)'], equal_to(1617100))
        assert_that(test_season['net margin(10**5)'], equal_to(1222700))
        assert_that(
            test_season[
                'Net profit (ex. non recurring gains and losses)(10**5)'],
            equal_to(None))
        assert_that(
            test_season['Net cash flow from operating activities(10**5)'],
            equal_to(19115800))
        assert_that(
            test_season['Net increase in cash and cash equivalents(10**5)'],
            equal_to(-7733200))
        assert_that(test_season['total assets(10**5)'], equal_to(419592400))
        assert_that(test_season['floating assets(10**5)'], equal_to(None))
        assert_that(test_season['gross liabilities(10**5)'],
                    equal_to(393263900))
        assert_that(test_season['floating liabilities(10**5)'], equal_to(None))
        assert_that(test_season['shareholders interests(10**5)'],
                    equal_to(26016900))
        assert_that(test_season['net assets yield weighted (%)'],
                    equal_to(21.02))

    def test_parse_no_data(self):
        body = read_file_in_same_dir(__file__, '001979,season.html')
        result = NeteaseStockInfo._parse(body)
        assert_that(len(result), equal_to(0))


class NeteaseStockBackendTest(TestCase):
    def test_backend_sina_and_default_and_env(self):
        import os
        from unittest.mock import patch
        raw = read_file_in_same_dir(
            __file__, '../sina/sina_quote_live.txt').encode('gb18030')
        urls = []

        class Resp(object):
            status_code = 200
            content = raw

        def method(url, headers=None, timeout=None):
            urls.append(url)
            return Resp()

        with patch.dict(os.environ, {}, clear=True):
            for kwargs in ({}, {'backend': 'sina'}):
                df = NeteaseStock.latest(['sh600000'], method=method, **kwargs)
                assert_that(len(df.columns), equal_to(30))
                assert_that(df.loc['sh600000']['name'], equal_to('浦发银行'))
        assert urls and all(u.startswith('https://hq.sinajs.cn/list=') for u in urls)

        with patch.dict(os.environ, {'CN_STOCK_NETEASE_BACKEND': 'legacy'}):
            legacy_urls = []

            def legacy_method(url, headers=None, timeout=None):
                legacy_urls.append(url)

                class LegacyResp(object):
                    status_code = 200
                    content = read_file_in_same_dir(
                        __file__, 'daily_detail.json').encode('utf-8')
                return LegacyResp()

            df = NeteaseStock.latest(['sh600000'], method=legacy_method)
            assert_that(len(df.columns), equal_to(30))
            assert_that(df.loc['sh600000']['name'], equal_to('浦发银行'))
            assert 'api.money.126.net' in legacy_urls[0]

    def test_backend_legacy_explicit_and_module_latest(self):
        import cn_stock_src.netease as netease

        class Resp(object):
            status_code = 200
            text = read_file_in_same_dir(__file__, 'daily_detail.json')

        urls = []

        def method(url):
            urls.append(url)
            return Resp()

        df = NeteaseStock.latest(['sh600000'], method=method, backend='legacy')
        assert_that(len(df.columns), equal_to(30))
        assert '0600000' in urls[0]

        df2 = netease.latest('sh600000', backend='legacy', method=method)
        assert_that(len(df2.columns), equal_to(30))

    def test_unknown_backend_raises_before_network(self):
        def method(url, headers=None, timeout=None):
            raise AssertionError('network must not be called')
        self.assertRaises(ValueError, NeteaseStock.latest, ['sh600000'],
                          backend='bogus', method=method)

    def test_legacy_chunk_size_200_batches_and_empty(self):
        import json
        from types import SimpleNamespace
        from cn_stock_src.cn_stock_util import TRADE_DETAIL_COLUMNS

        fixture = json.loads(read_file_in_same_dir(__file__, 'daily_detail.json'))
        template = next(iter(fixture.values()))
        symbols = ['sh{:06d}'.format(600000 + i) for i in range(450)]
        batches = []

        def method(url):
            codes = url.split('/data/feed/')[1].split(',money.api')[0].split(',')
            batches.append(codes)
            payload = {}
            for code in codes:
                prefix = 'sh' if code.startswith('0') else 'sz'
                rec = dict(template, symbol=code[1:], type=prefix.upper(), code=code)
                payload[code] = rec
            return SimpleNamespace(status_code=200, text=json.dumps(payload))

        self.assertEqual(NeteaseStock._get_batch_size(), 200)
        df = NeteaseStock.latest(symbols, backend='legacy', method=method)
        self.assertEqual([len(b) for b in batches], [200, 200, 50])
        self.assertEqual(df.index.tolist(), symbols)

        batches.clear()
        df_empty = NeteaseStock.latest([], backend='legacy', method=method)
        self.assertEqual(batches, [])
        self.assertTrue(df_empty.empty)
        self.assertEqual(list(df_empty.columns), TRADE_DETAIL_COLUMNS)
