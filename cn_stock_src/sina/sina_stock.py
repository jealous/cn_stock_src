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
from cn_stock_src.cn_stock_base import BROWSER_UA, CnStockBase

__author__ = 'Cedric Zhuang'

__all__ = []

log = logging.getLogger(__name__)


class SinaStock(CnStockBase):
    _BASE = "https://hq.sinajs.cn/list={}"
    _HEADERS = {
        'User-Agent': BROWSER_UA,
        'Referer': 'https://finance.sina.com.cn',
    }
    _ENCODING = 'gb18030'

    def __init__(self):
        super(SinaStock, self).__init__()

    @classmethod
    def _get_base(cls):
        return cls._BASE

    @classmethod
    def _get_batch_size(cls):
        return 100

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
        df = DataFrame(rows, index=labels, columns=TRADE_DETAIL_COLUMNS)
        df.attrs['source'] = 'sina'
        return df

    @classmethod
    def _join_indices(cls, indices):
        return ','.join(indices)


SINA_KLINE_URL = ('https://money.finance.sina.com.cn/quotes_service/'
                  'api/json_v2.php/CN_MarketData.getKLineData')


def fetch_daily_k_line(index, datalen=6000, timeout=30, method=None, session=None,
                       drop_zero_volume=False):
    """Fetch Sina daily K-line (unadjusted prices, volume in shares).

    adjClose is set equal to close because Sina's endpoint is unadjusted.
    """
    import json
    from urllib.parse import urlencode
    from cn_stock_src.cn_stock_base import request_text
    from cn_stock_src.cn_stock_util import YAHOO_K_LINE_COLUMNS

    params = {'symbol': index, 'scale': 240, 'ma': 'no', 'datalen': int(datalen)}
    url = '{}?{}'.format(SINA_KLINE_URL, urlencode(params))
    body = request_text(url, headers=SinaStock._HEADERS, encoding='utf-8',
                        timeout=timeout, method=method, session=session)
    raw = json.loads(body)
    if not isinstance(raw, list):
        raise ValueError('unexpected sina k-line payload for {}'.format(index))

    data_cols = list(YAHOO_K_LINE_COLUMNS[1:])
    records = []
    for item in raw:
        records.append({
            'date': to_int_date(item['day']),
            'open': float(item['open']),
            'high': float(item['high']),
            'low': float(item['low']),
            'close': float(item['close']),
            'volume': float(item['volume']),
        })
    if records:
        df = DataFrame([{c: r[c] for c in data_cols[:-1]} for r in records],
                       index=[r['date'] for r in records])
        df.index.name = 'date'
        df = df.sort_index()
        df['adjClose'] = df['close']
    else:
        df = DataFrame(columns=data_cols)
        df.index.name = 'date'
    df = df[data_cols]
    if drop_zero_volume and not df.empty:
        df = df[df.volume != 0]
    df.columns.name = index
    df.attrs['source'] = 'sina'
    return df
