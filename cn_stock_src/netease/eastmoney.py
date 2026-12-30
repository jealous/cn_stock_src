"""Eastmoney F10 financial data backend (default financial_info source).

Monetary fields are reported in yuan by Eastmoney and converted here by /10000
to ten-thousand CNY (万元) columns of NETEASE_STOCK_INFO_COLUMNS. The historical
(10**5) suffix is an upstream naming typo; the values use 10^4 CNY.
`main business income` uses total operating revenue (TOTAL_OPERATE_INCOME), not
the retired Netease site's main-business revenue figure.
`main business profit` is a derived approximation:
(TOTAL_OPERATE_INCOME - OPERATE_COST) / 10000 when OPERATE_COST is present,
falling back to (TOTAL_OPERATE_INCOME - TOTAL_OPERATE_COST) / 10000, else NaN.
"""
import json
import logging
import re
from urllib.parse import urlencode

import numpy as np
from pandas import DataFrame

from cn_stock_src.cn_stock_base import BROWSER_UA, request_text
from cn_stock_src.cn_stock_util import CNY_PER_WAN, NETEASE_STOCK_INFO_COLUMNS, \
    to_int_date

__author__ = 'Cedric Zhuang'

log = logging.getLogger(__name__)

EM_BASE = 'https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/'
DC_URL = 'https://datacenter.eastmoney.com/securities/api/data/v1/get'
EM_HEADERS = {
    'User-Agent': BROWSER_UA,
    'Referer': 'https://emweb.securities.eastmoney.com/',
}

DATA_COLUMNS = [c for c in NETEASE_STOCK_INFO_COLUMNS if c != 'date']


def _get_text(url, timeout, method, session):
    return request_text(url, headers=EM_HEADERS, encoding='utf-8',
                        timeout=timeout, method=method, session=session)


def _to_em_codes(index):
    code = index[2:] if index[:2].lower() in ('sh', 'sz') else index
    market = index[:2].lower() if index[:2].lower() in ('sh', 'sz') else (
        'sh' if code.startswith('6') else 'sz')
    return '{}.{}'.format(code, market.upper()), market.upper() + code


def _fetch_dc_rows(report_name, secucode, timeout, method, session,
                   max_pages=20):
    base_params = {
        'reportName': report_name,
        'columns': 'ALL',
        'filter': '(SECUCODE="{}")'.format(secucode),
        'pageSize': 200,
        'sortTypes': -1,
        'sortColumns': 'REPORT_DATE',
        'source': 'HSF10',
        'client': 'PC',
    }
    rows = []
    page = 1
    pages = 1
    while page <= pages:
        url = '{}?{}'.format(DC_URL, urlencode(
            dict(base_params, pageNumber=page)))
        payload = json.loads(_get_text(url, timeout, method, session))
        result = payload.get('result') or {}
        pages = min(result.get('pages') or 1, max_pages)
        data = result.get('data') or []
        if not data:
            break
        rows.extend(data)
        page += 1
    return rows


def _fetch_statement_rows(prefix, ctype, upper_code, timeout, method, session):
    date_url = ('{}{}DateAjaxNew?companyType={}&reportDateType=0&code={}'
                .format(EM_BASE, prefix, ctype, upper_code))
    date_payload = json.loads(_get_text(date_url, timeout, method, session))
    dates = [item['REPORT_DATE'][:10] for item in date_payload.get('data') or []]

    rows = []
    for i in range(0, len(dates), 5):
        batch = dates[i:i + 5]
        url = ('{}{}AjaxNew?{}'.format(EM_BASE, prefix, urlencode({
            'companyType': ctype,
            'reportDateType': 0,
            'reportType': 1,
            'dates': ','.join(batch),
            'code': upper_code,
        })))
        payload = json.loads(_get_text(url, timeout, method, session))
        rows.extend(payload.get('data') or [])
    return rows


def _by_report_date(rows):
    return {row['REPORT_DATE'][:10]: row for row in rows if row.get('REPORT_DATE')}


def _wan(value):
    return np.nan if value is None else float(value) / CNY_PER_WAN


def _raw(value):
    return np.nan if value is None else float(value)


def _first_non_null(*values):
    for value in values:
        if value is not None:
            return value
    return None


def parse_eastmoney_financial(main_rows, income_rows, zcfzb_rows, xjllb_rows):
    """Merge Eastmoney rows keyed by REPORT_DATE into the 20-column + date index frame."""
    main_map = _by_report_date(main_rows)
    inc_map = _by_report_date(income_rows)
    bal_map = _by_report_date(zcfzb_rows)
    cf_map = _by_report_date(xjllb_rows)
    dates = sorted(set(main_map) | set(inc_map) | set(bal_map) | set(cf_map),
                   reverse=True)

    records = []
    index = []
    for d in dates:
        m = main_map.get(d, {})
        g = inc_map.get(d, {})
        z = bal_map.get(d, {})
        x = cf_map.get(d, {})

        cost = g.get('OPERATE_COST')
        if cost is None:
            cost = g.get('TOTAL_OPERATE_COST')
        rev = g.get('TOTAL_OPERATE_INCOME')
        main_biz_profit = ((rev - cost) / CNY_PER_WAN
                           if rev is not None and cost is not None else np.nan)

        non_op_inc = g.get('NONBUSINESS_INCOME')
        non_op_exp = g.get('NONBUSINESS_EXPENSE')
        net_non_op = ((non_op_inc - non_op_exp) / CNY_PER_WAN
                      if non_op_inc is not None and non_op_exp is not None
                      else np.nan)

        index.append(to_int_date(d))
        records.append({
            'name': m.get('SECURITY_NAME_ABBR'),
            'per-share earnings': _raw(m.get('EPSJB')),
            'net assets per share': _raw(m.get('BPS')),
            'Net cash flow from operating activities per share':
                _raw(m.get('MGJYXJJE')),
            'main business income(10**5)': _wan(_first_non_null(
                g.get('TOTAL_OPERATE_INCOME'), m.get('TOTALOPERATEREVE'))),
            'main business profit(10**5)': main_biz_profit,
            'operating profit(10**5)': _wan(g.get('OPERATE_PROFIT')),
            'equity earnings(10**5)': _wan(g.get('INVEST_INCOME')),
            'net non-operating income(10**5)': net_non_op,
            'total profit(10**5)': _wan(g.get('TOTAL_PROFIT')),
            'net margin(10**5)': _wan(g.get('PARENT_NETPROFIT')),
            'Net profit (ex. non recurring gains and losses)(10**5)': _wan(
                _first_non_null(g.get('DEDUCT_PARENT_NETPROFIT'),
                                m.get('KCFJCXSYJLR'))),
            'Net cash flow from operating activities(10**5)': _wan(
                x.get('NETCASH_OPERATE')),
            'Net increase in cash and cash equivalents(10**5)': _wan(
                x.get('CCE_ADD')),
            'total assets(10**5)': _wan(_first_non_null(
                z.get('TOTAL_ASSETS'), m.get('TOTAL_ASSETS_PK'))),
            'floating assets(10**5)': _wan(z.get('TOTAL_CURRENT_ASSETS')),
            'gross liabilities(10**5)': _wan(_first_non_null(
                z.get('TOTAL_LIABILITIES'), m.get('LIABILITY'))),
            'floating liabilities(10**5)': _wan(z.get('TOTAL_CURRENT_LIAB')),
            'shareholders interests(10**5)': _wan(z.get('TOTAL_PARENT_EQUITY')),
            'net assets yield weighted (%)': _raw(m.get('ROEJQ')),
        })

    df = DataFrame(records, columns=DATA_COLUMNS, index=index)
    df.index.name = 'date'
    for col in DATA_COLUMNS:
        if col != 'name':
            df[col] = df[col].astype(float)
    df.attrs['source'] = 'eastmoney'
    return df


def fetch_eastmoney_financial(index, timeout=30, method=None, session=None):
    secucode, upper_code = _to_em_codes(index)
    lower_code = upper_code.lower()

    main_rows = _fetch_dc_rows('RPT_F10_FINANCE_MAINFINADATA', secucode,
                               timeout, method, session)
    income_rows = _fetch_dc_rows('RPT_F10_FINANCE_GINCOME', secucode,
                                 timeout, method, session)

    page_url = '{}Index?type=web&code={}'.format(EM_BASE, lower_code)
    html = _get_text(page_url, timeout, method, session)
    matched = re.search(r'<input[^>]*id="hidctype"[^>]*>', html)
    tag = matched.group(0) if matched else ''
    ctype_match = re.search(r'value="([^"]+)"', tag)
    if ctype_match is None:
        ctype_match = re.search(
            r'value="([^"]+)"[^>]*id="hidctype"', html) or re.search(
            r'id="hidctype"[^>]*value="([^"]+)"', html)
    if ctype_match is None:
        raise ValueError('unable to find hidctype for {}'.format(index))
    ctype = ctype_match.group(1)

    zcfzb_rows = _fetch_statement_rows('zcfzb', ctype, upper_code,
                                       timeout, method, session)
    xjllb_rows = _fetch_statement_rows('xjllb', ctype, upper_code,
                                       timeout, method, session)
    return parse_eastmoney_financial(main_rows, income_rows,
                                     zcfzb_rows, xjllb_rows)
