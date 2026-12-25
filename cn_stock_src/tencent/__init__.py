"""Tencent market data adapters (qfq daily K-line; realtime quotes in tencent_quote)."""
import logging
from datetime import datetime, timedelta
from urllib.parse import quote

from pandas import DataFrame

from cn_stock_src.cn_stock_base import BROWSER_UA, request_text
from cn_stock_src.cn_stock_util import YAHOO_K_LINE_COLUMNS, to_int_date

__author__ = 'Cedric Zhuang'

log = logging.getLogger(__name__)

TENCENT_QFQ_URL = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get'
_HEADERS = {'User-Agent': BROWSER_UA}


def _parse_qfq_rows(payload, code):
    import json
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
    import json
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
