# coding=utf-8
""" Read stock data from sina

Sample:

```
SinaStock.retrieve_data('sh600000')
```

"""
import logging
import re
from pandas import DataFrame
from cn_stock_src.cn_stock_util import TRADE_DETAIL_COLUMNS, to_int_date
from cn_stock_src.cn_stock_base import CnStockBase

__author__ = 'Cedric Zhuang'

__all__ = []

log = logging.getLogger(__name__)


class SinaStock(CnStockBase):
    _BASE = "https://hq.sinajs.cn/list={}"
    _HEADERS = {
        'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                       'AppleWebKit/537.36 (KHTML, like Gecko) '
                       'Chrome/131.0.0.0 Safari/537.36'),
        'Referer': 'https://finance.sina.com.cn',
    }
    _ENCODING = 'gb18030'

    def __init__(self):
        super(SinaStock, self).__init__()

    @classmethod
    def _get_base(cls):
        return cls._BASE

    @classmethod
    def _parse(cls, body):
        stocks = body.split(';')
        rows, labels = [], []
        for stock in stocks:
            stock = stock.strip()
            if len(stock) == 0:
                continue
            m = re.match('var hq_str_(.*)="(.*)"', stock)
            if m is None:
                raise ValueError("response text is not valid: {}"
                                 .format(stock))
            index, data = m.group(1, 2)
            if len(data) == 0:
                log.info("data for stock %s is empty, skip.", index)
                continue
            data_array = data.split(',')[:32]
            if len(data_array) < 32:
                raise ValueError("response text is not valid: {}".format(stock))
            result = [data_array[0]]
            result.extend(list(map(float, data_array[1:6])))
            result.extend(list(map(float, data_array[8:30])))
            result.extend([to_int_date(data_array[30]),
                           data_array[31]])
            rows.append(result)
            labels.append(index)
        return DataFrame(rows, index=labels, columns=TRADE_DETAIL_COLUMNS)

    @classmethod
    def _join_indices(cls, indices):
        return ','.join(indices)
