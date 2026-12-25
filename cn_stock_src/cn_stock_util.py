# coding=utf-8
from __future__ import unicode_literals
import logging.config
import os
from multiprocessing import Pool, cpu_count

__author__ = 'Cedric Zhuang'

__all__ = ['CnStockHttpError']


def get_thread_count():
    return cpu_count() + 2


def multi_thread(func, items, call_back=None, thread_count=None):
    if thread_count is None:
        thread_count = get_thread_count()

    executor = Pool(thread_count)
    results = executor.map(func, items)
    if call_back is not None:
        results = executor.map(call_back, results)
    return results


def to_int_date(date_str):
    """Convert YYYY-MM-DD (or YYYY/MM/DD, optional time suffix) to int YYYYMMDD."""
    return int(date_str[:10].replace('-', '').replace('/', ''))


def get_file_dir(f):
    return os.path.dirname(os.path.realpath(f))


def read_file_in_same_dir(source_file, filename):
    folder = get_file_dir(source_file)
    the_file = os.path.join(folder, filename)
    with open(the_file, 'r') as f:
        ret = f.read()
    return ret


def config_logger():
    logging.config.dictConfig({
        'version': 1,
        'disable_existing_loggers': False,

        'formatters': {
            'standard': {
                'format': '%(asctime)s [%(levelname)s] %(name)s: %(message)s'
            },
        },
        'handlers': {
            'default': {
                'level': 'INFO',
                'class': 'logging.StreamHandler',
                'formatter': 'standard'
            },
        },
        'loggers': {
            '': {
                'handlers': ['default'],
                'level': 'INFO',
                'propagate': True
            }
        }
    })


class CnStockHttpError(Exception):
    def __init__(self, url, status_code, description=None):
        self.url = url
        self.status_code = status_code
        self.description = description
        msg = ('request failed.  url: {}, response status code: {}'
               .format(url, status_code))
        if description:
            msg = '{}: {}'.format(msg, description)
        super(CnStockHttpError, self).__init__(msg)


class CnStockGeoBlockError(CnStockHttpError):
    """Raised on upstream geographic-block responses without retries."""


TRADE_DETAIL_COLUMNS = ['name', 'open', 'close', 'price',
                        'high', 'low', 'volume', 'amount',
                        'buy1_volume', 'buy1_price',
                        'buy2_volume', 'buy2_price',
                        'buy3_volume', 'buy3_price',
                        'buy4_volume', 'buy4_price',
                        'buy5_volume', 'buy5_price',
                        'sell1_volume', 'sell1_price',
                        'sell2_volume', 'sell2_price',
                        'sell3_volume', 'sell3_price',
                        'sell4_volume', 'sell4_price',
                        'sell5_volume', 'sell5_price',
                        'date', 'time']

K_LINE_COLUMNS = ['date', 'open', 'high', 'low',
                  'close', 'volume', 'amount']

YAHOO_K_LINE_COLUMNS = ['date', 'open', 'high', 'low',
                        'close', 'volume', 'adjClose']

SINA_STOCK_INFO_COLUMNS = ['type',
                           'pinyin',
                           'per-share earnings(year)',
                           'per-share earnings(four quarters)',
                           'per-share earnings(quarter)',
                           'net assets per share',
                           'unknown',
                           'general capital(10,000Y)',
                           'floating stock(10,000Y)',
                           'floating A stock(10,000Y)',
                           'floating B stock(10,000Y)',
                           'currency',
                           'annual net profit(10**8Y)',
                           'four quarters net profit(10**8Y)',
                           'issue price',
                           'unknown',
                           'return on equity',
                           'quarter main business income(10**8Y)',
                           'quarter net profit(10**8Y)']

NETEASE_STOCK_INFO_COLUMNS = [
    # 股票中文名
    'name',
    # 日期(季度或年)
    'date',
    # 基本每股收益(元)
    'per-share earnings',
    # 每股净资产(元)
    'net assets per share',
    # 每股经营活动产生的现金流量净额(元)
    'Net cash flow from operating activities per share',
    # 主营业务收入(万元)
    'main business income(10**5)',
    # 主营业务利润(万元)
    'main business profit(10**5)',
    # 营业利润(万元)
    'operating profit(10**5)',
    # 投资收益(万元)
    'equity earnings(10**5)',
    # 营业外收支净额(万元)
    'net non-operating income(10**5)',
    # 利润总额(万元)
    'total profit(10**5)',
    # 净利润(万元)
    'net margin(10**5)',
    # 净利润(扣除非经常性损益后)(万元)
    'Net profit (ex. non recurring gains and losses)(10**5)',
    # 经营活动产生的现金流量净额(万元)
    'Net cash flow from operating activities(10**5)',
    # 现金及现金等价物净增加额(万元)
    'Net increase in cash and cash equivalents(10**5)',
    # 总资产(万元)
    'total assets(10**5)',
    # 流动资产(万元)
    'floating assets(10**5)',
    # 总负债(万元)
    'gross liabilities(10**5)',
    # 流动负债(万元)
    'floating liabilities(10**5)',
    # 股东权益不含少数股东权益(万元)
    'shareholders interests(10**5)',
    # 净资产收益率加权(%)
    'net assets yield weighted (%)'
]
