import json
"""Tencent market data adapters (qfq daily K-line and realtime quotes)."""
import logging
import re
from datetime import datetime, timedelta
from urllib.parse import quote

from pandas import DataFrame

from cn_stock_src.cn_stock_base import BROWSER_UA, CnStockBase, request_text
from cn_stock_src.cn_stock_util import TRADE_DETAIL_COLUMNS, YAHOO_K_LINE_COLUMNS, to_int_date

__author__ = 'Cedric Zhuang'

log = logging.getLogger(__name__)

TENCENT_QFQ_URL = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get'
_HEADERS = {'User-Agent': BROWSER_UA}


def _parse_qfq_rows(payload, code):
    if not isinstance(payload, dict) or payload.get('code') not in (0, '0', None):
        raise ValueError('tencent qfq bad response for {}: code={}'.format(
            code, payload.get('code') if isinstance(payload, dict) else type(payload)))
    data = payload.get('data')
    if not isinstance(data, dict) or not isinstance(data.get(code), dict):
        raise ValueError('tencent qfq missing data for {}'.format(code))
    rows = data[code].get('qfqday')
    if not isinstance(rows, list):
        raise ValueError('tencent qfq missing qfqday key for {}'.format(code))
    return rows


def daily_k_line(index, count=640, max_pages=10, start=None, end=None,
                 timeout=30, method=None, session=None, drop_zero_volume=False):
    """Fetch Tencent qfq daily K-line with bounded backward pagination.

    Row layout is [date, open, close, high, low, volume(lots)]; volume is
    multiplied by 100 to shares. Prices are already forward-adjusted (qfq),
    so adjClose equals close. Only columns 0..5 are read.
    """
    data_cols = list(YAHOO_K_LINE_COLUMNS[1:])
    end_date = end or datetime.now().strftime('%Y-%m-%d')
    by_day = {}

    pages = max(1, int(max_pages)) if max_pages else 1
    for _ in range(pages):
        param = '{},{},{},{},{},qfq'.format(
            index, 'day', start or '', end_date, int(count))
        url = '{}?param={}'.format(TENCENT_QFQ_URL, quote(param, safe=','))
        body = request_text(url, headers=_HEADERS, encoding='utf-8',
                            timeout=timeout, method=method, session=session)
        rows = _parse_qfq_rows(json.loads(body), index)
        if not rows:
            break

        for r in rows:
            day_str = r[0][:10]
            by_day.setdefault(day_str, r)

        earliest = min(r[0][:10] for r in rows)
        if len(rows) < int(count) or (start and earliest <= start):
            break
        # Move end backward to the earliest date seen (server end is inclusive;
        # overlapping dates are deduplicated via by_day).
        next_end = (datetime.strptime(earliest, '%Y-%m-%d') - timedelta(days=1)
                    ).strftime('%Y-%m-%d')
        if next_end >= end_date:
            break
        end_date = next_end

    days_sorted = sorted(by_day)
    records = []
    for d in days_sorted:
        r = by_day[d]
        close_val = float(r[2])
        records.append({
            'date': to_int_date(d),
            'open': float(r[1]),
            'high': float(r[3]),
            'low': float(r[4]),
            'close': close_val,
            'volume': float(r[5]) * 100.0,
            'adjClose': close_val,
        })
    if records:
        df = DataFrame(records, columns=['date'] + data_cols).set_index('date')
        df.index = df.index.astype('int64')
    else:
        df = DataFrame(columns=data_cols)
        df.index.name = 'date'
    if drop_zero_volume and not df.empty:
        df = df[df.volume != 0]
    df.columns.name = index
    df.attrs['source'] = 'tencent'
    return df



def _parse_tencent_quotes(body):
    """Parse Tencent v_{symbol}="..." lines into the 30-column quote schema.

    Tencent uses price-before-volume order and lot/10k-yuan units:
    volumes are lots (x100 -> shares) and amount is 10k yuan (x10000 -> yuan).
    """
    rows, labels = [], []
    for seg in body.split(';'):
        seg = seg.strip()
        if not seg:
            continue
        m = re.match(r'^(?:var\s+)?v_([a-zA-Z0-9]+)\s*=\s*"(.*)"$', seg)
        if m is None:
            log.warning('skipping malformed tencent line: %s', seg[:60])
            continue
        symbol, data = m.group(1, 2)
        if not data:
            log.info('empty tencent quote for %s, skip.', symbol)
            continue
        f = data.split('~')
        if len(f) <= 37:
            log.warning('skipping short tencent quote for %s (%d fields)',
                        symbol, len(f))
            continue
        ts = f[30]
        row = [
            f[1],                       # name (1)
            float(f[5]),                # open (5)
            float(f[4]),                # close = previous close (4)
            float(f[3]),                # price = current (3)
            float(f[33]),               # high (33)
            float(f[34]),               # low (34)
            float(f[6]) * 100.0,        # volume: lots -> shares (6)
            float(f[37]) * 10000.0,     # amount: 10k yuan -> yuan (37)
        ]
        # buy1..5: price at 9,11,13,15,17; volume (lots) at 10,12,14,16,18
        for k in range(5):
            row.append(float(f[10 + 2 * k]) * 100.0)  # volume in shares
            row.append(float(f[9 + 2 * k]))           # price
        # sell1..5: price at 19,21,23,25,27; volume (lots) at 20,22,24,26,28
        for k in range(5):
            row.append(float(f[20 + 2 * k]) * 100.0)
            row.append(float(f[19 + 2 * k]))
        row.extend([
            int(ts[:8]),
            '{}:{}:{}'.format(ts[8:10], ts[10:12], ts[12:14]),
        ])
        rows.append(row)
        labels.append(symbol)
    df = DataFrame(rows, index=labels, columns=TRADE_DETAIL_COLUMNS)
    df.attrs['source'] = 'tencent'
    return df


class TencentStock(CnStockBase):
    _BASE = 'https://qt.gtimg.cn/q={}'
    _HEADERS = {'User-Agent': BROWSER_UA}
    _ENCODING = 'gb18030'

    @classmethod
    def _get_base(cls):
        return cls._BASE

    @classmethod
    def _join_indices(cls, indices):
        return ','.join(indices)

    @classmethod
    def _parse(cls, body):
        return _parse_tencent_quotes(body)


def latest(*indices, **kwargs):
    return TencentStock.latest(indices, **kwargs)
