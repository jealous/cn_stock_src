from unittest import TestCase
from hamcrest import assert_that, equal_to
from cn_stock_src.cn_stock_util import to_int_date

__author__ = 'stack'


class ToIntDateTest(TestCase):
    def test_date_and_datetime(self):
        assert_that(to_int_date('2015-01-30'), equal_to(20150130))
        assert_that(to_int_date('2015-01-30 15:03:04'), equal_to(20150130))
        assert_that(to_int_date('2015/04/30'), equal_to(20150430))
