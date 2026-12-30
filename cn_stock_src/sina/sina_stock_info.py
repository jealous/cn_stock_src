# coding=utf-8
import logging
import re
from pandas import DataFrame
from cn_stock_src.cn_stock_util import SINA_STOCK_INFO_COLUMNS
from cn_stock_src.sina.sina_stock import SinaStock

log = logging.getLogger(__name__)

__author__ = 'Cedric Zhuang'

__all__ = []


class SinaStockInfo(SinaStock):
    """Get stock info from sina.

    Get company base information from sina.
    Example output:

    Sample request:
    https://hq.sinajs.cn/list=sh600000_i

    Sample response:
    var hq_str_sh600000_i="A,pfyh,2.1940,2.4606,1.8660,12.4020,11145.9783,
    1865347.1415,1492277.7132,1492277.7132,0,CNY,409.2200,459.0300,10.0000,
    1,15.0400,897.7300,347.9900";

    Meaning of each field:

    A,				A股
    pfyh,			拼音缩写
    2.1940,			最近年度每股收益
    2.4606,			最近四个季度每股收益和
    1.8660,			季度每股收益
    12.4020,		季度每股净资产
    11145.9783,
    1865347.1415,	总股本（万元）
    1492277.7132,	流通股（万元）
    1492277.7132,	流通A股（万元）
    0,				流通B股（万元）
    CNY,			货币
    409.2200,		最近年度净利润（亿元）
    459.0300,		最近四个季度净利润（亿元）
    10.0000,		发行价格
    1,
    15.0400,		净资产收益率
    897.7300,		季度主营业务收入（亿元）
    347.9900		季度净利润（亿元）
    """

    @classmethod
    def _join_indices(cls, indices):
        info_names = []
        for index in indices:
            info_names.append("{}_i".format(index))
        return ",".join(info_names)

    @classmethod
    def _parse(cls, body):
        stocks = body.split(';')
        rows, labels = [], []
        for stock in stocks:
            stock = stock.strip()
            if len(stock) == 0:
                continue
            m = re.match(r'var hq_str_(.*?)_i="(.*)"', stock)
            if m is None:
                raise ValueError("response text is not valid: {}"
                                 .format(stock))
            index, data = m.group(1, 2)
            if len(data) == 0:
                log.info("info data for stock %s is empty, skip.", index)
                continue
            fields = data.split(',')[:19]
            if len(fields) < 19:
                raise ValueError("response text is not valid: {}".format(stock))
            row = [fields[0], fields[1]]
            row.extend(float(v) for v in fields[2:11])
            row.append(fields[11])
            row.extend(float(v) for v in fields[12:19])
            rows.append(row)
            labels.append(index)
        df = DataFrame(rows, index=labels, columns=SINA_STOCK_INFO_COLUMNS)
        df.attrs['source'] = 'sina'
        return df
