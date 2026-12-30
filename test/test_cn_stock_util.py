from unittest import TestCase
from hamcrest import assert_that, equal_to
from cn_stock_src.cn_stock_util import to_int_date

__author__ = 'stack'


class ToIntDateTest(TestCase):
    def test_date_and_datetime(self):
        assert_that(to_int_date('2015-01-30'), equal_to(20150130))
        assert_that(to_int_date('2015-01-30 15:03:04'), equal_to(20150130))
        assert_that(to_int_date('2015/04/30'), equal_to(20150430))

    def test_public_all_exports_geoblock_error(self):
        import cn_stock_src.cn_stock_util as util
        self.assertIn('CnStockGeoBlockError', util.__all__)
        namespace = {}
        exec('from cn_stock_src.cn_stock_util import *', namespace)
        for name in ('CnStockHttpError', 'CnStockParseError',
                     'CnStockGeoBlockError'):
            self.assertIn(name, namespace)
        self.assertIs(namespace['CnStockGeoBlockError'],
                      util.CnStockGeoBlockError)

    def test_no_thread_pool_helpers_reintroduced(self):
        import inspect
        from pathlib import Path
        import cn_stock_src.cn_stock_util as util
        import cn_stock_src.cn_stock_base as base
        import cn_stock_src.sina.sina_stock as sina_stock
        import cn_stock_src.sina.sina_stock_info as sina_info

        self.assertFalse(hasattr(util, 'multi_thread'))
        self.assertFalse(hasattr(util, 'get_thread_count'))
        for mod in (util, base, sina_stock, sina_info):
            src = Path(inspect.getfile(mod)).read_text(encoding='utf-8')
            for token in ('multi_thread', 'get_thread_count', 'multiprocessing',
                          'ThreadPool', 'Pool('):
                self.assertNotIn(token, src)
