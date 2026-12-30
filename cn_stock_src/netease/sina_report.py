"""Sina three-statement HTML financial fallback (backend='sina_report').

Uses only Python's standard-library HTMLParser on the HTML tables.
Sina statement pages declare their unit (e.g. 单位：万元); we read the unit
label from each page and convert monetary cells to 10,000 yuan (万元):
factor 1.0 when page unit is 万元, and 1/10000 when page unit is 元.
The historical (10**5) column suffix is an upstream naming typo for 万元 (10^4 CNY).
Per-share EPS is kept at natural scale (元/股).

Mapping coverage notes:
- `main business income` maps 营业总收入 (general enterprises) or 营业收入
  (bank operating income template) — an accounting definition difference from
  legacy Netease's main-business revenue.
- `net margin` uses parent-company net profit (归属于母公司(所有者)的净利润).
- `main business profit`, net assets per share (BPS), ROE (net assets yield),
  per-share operating cash flow, and deducted non-recurring net profit are not
  directly carried by Sina's three statement pages and are left as NaN.
"""
import logging
import re
from html.parser import HTMLParser

import numpy as np
import pandas as pd

from cn_stock_src.cn_stock_base import BROWSER_UA, request_text
from cn_stock_src.cn_stock_util import CNY_PER_WAN, NETEASE_STOCK_INFO_COLUMNS, \
    to_int_date

__author__ = 'Cedric Zhuang'

log = logging.getLogger(__name__)

SINA_REFERER_HEADERS = {
    'User-Agent': BROWSER_UA,
    'Referer': 'https://finance.sina.com.cn',
}

STATEMENT_URLS = {
    'balance': 'https://money.finance.sina.com.cn/corp/go.php/vFD_BalanceSheet/stockid/{code}/ctrl/part/displaytype/4.phtml',
    'income': 'https://money.finance.sina.com.cn/corp/go.php/vFD_ProfitStatement/stockid/{code}/ctrl/part/displaytype/4.phtml',
    'cashflow': 'https://money.finance.sina.com.cn/corp/go.php/vFD_CashFlow/stockid/{code}/ctrl/part/displaytype/4.phtml',
}

DATA_COLUMNS = [c for c in NETEASE_STOCK_INFO_COLUMNS if c != 'date']


def _normalize_label(label):
    s = re.sub(r'\s+', '', label).replace('\u3000', '')
    s = re.sub(r'^[一二三四五六七八九十]+、', '', s)
    s = re.sub(r'^(加|减)[:：]', '', s)
    return s


class _TableCollector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.tables = []
        self.cur_row = None
        self.cur_cell = None

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == 'table':
            self.stack.append([])
        elif tag == 'tr' and self.stack:
            self.cur_row = []
        elif tag in ('td', 'th') and self.cur_row is not None:
            self.cur_cell = []

    def handle_data(self, data):
        if self.cur_cell is not None:
            self.cur_cell.append(data)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ('td', 'th') and self.cur_cell is not None and self.cur_row is not None:
            self.cur_row.append(''.join(self.cur_cell).strip())
            self.cur_cell = None
        elif tag == 'tr' and self.cur_row is not None and self.stack:
            self.stack[-1].append(self.cur_row)
            self.cur_row = None
        elif tag == 'table' and self.stack:
            finished = self.stack.pop()
            if self.stack:
                self.stack[-1].append(finished)
            else:
                self.tables.append(finished)


def _parse_number(cell):
    s = re.sub(r'[\s,]', '', cell)
    if s in ('', '--', 'None', 'nan', 'NaN', '—'):
        return None
    s = re.sub(r'[（(].*?[)）]', '', s) if s.endswith(')') or s.endswith('）') else s
    try:
        return float(s)
    except ValueError:
        return None


def parse_sina_statement_html(html_text):
    """Parse one Sina statement page into (money_factor, labels_to_raw_values_by_date)."""
    m = re.search(r'单位\s*[:：]\s*(万元|元)', html_text)
    if m is None:
        raise ValueError('Sina statement page has no unit label (单位：...)')
    unit = m.group(1)
    money_factor = 1.0 if unit == '万元' else 1.0 / CNY_PER_WAN  # 万元 -> 万元; 元 -> /10000

    parser = _TableCollector()
    parser.feed(html_text)
    target_table = None
    for table in parser.tables:
        # Flatten one level in case a wrapper table nested inner tables.
        subtables = [t for t in table if isinstance(t, list) and t and isinstance(t[0], list)]
        candidates = subtables if subtables else [table]
        for cand in candidates:
            if any(row and _normalize_label(row[0]) in ('报表日期', '报告日期')
                   for row in cand):
                target_table = cand
                break
        if target_table is not None:
            break
    if target_table is None:
        raise ValueError('no report-date table found in Sina statement HTML')

    header_row = next(row for row in target_table
                      if row and _normalize_label(row[0]) in ('报表日期', '报告日期'))
    date_cols = []  # list of (cell_index, int_yyyymmdd)
    for idx, cell in enumerate(header_row):
        if re.match(r'^\d{4}[-/]\d{2}[-/]\d{2}$', cell.strip()):
            date_cols.append((idx, to_int_date(cell.strip())))
    if not date_cols:
        raise ValueError('no report dates in Sina statement header')

    label_values = {}
    for row in target_table:
        if not row:
            continue
        label = _normalize_label(row[0])
        if not label or label in ('报表日期', '报告日期'):
            continue
        values = label_values.setdefault(label, {})
        for idx, d_int in date_cols:
            if idx < len(row):
                values[d_int] = _parse_number(row[idx])
    return money_factor, label_values


def _lookup(label_values, candidates, d_int):
    for label in candidates:
        norm = _normalize_label(label)
        if norm in label_values and label_values[norm].get(d_int) is not None:
            return label_values[norm][d_int]
    return None


def parse_sina_financial_pages(balance_html, income_html, cashflow_html):
    """Merge three Sina statement HTML strings into the 20-col + int date index frame."""
    b_factor, bal = parse_sina_statement_html(balance_html)
    i_factor, inc = parse_sina_statement_html(income_html)
    c_factor, cf = parse_sina_statement_html(cashflow_html)

    all_dates = set()
    for lv in (bal, inc, cf):
        for vals in lv.values():
            all_dates.update(vals.keys())
    dates = sorted(all_dates, reverse=True)

    def mon(lv, factor, cands, d):
        v = _lookup(lv, cands, d)
        return np.nan if v is None else v * factor

    # Company name comes from the page title (e.g. 浦发银行(600000) ...), fill string.
    title_name = ''
    for html_text in (income_html, balance_html, cashflow_html):
        m = re.search(r'([\u4e00-\u9fffA-Za-z0-9]+)\(\d{6}\)\s*[\u4e00-\u9fff]*\s*(?:资产负债表|利润表|现金流量表)', html_text)
        if m:
            title_name = m.group(1)
            break

    records = []
    for d in dates:
        non_op_in = _lookup(inc, ['营业外收入'], d)
        non_op_out = _lookup(inc, ['营业外支出'], d)
        net_non_op = ((non_op_in - non_op_out) * i_factor
                      if non_op_in is not None and non_op_out is not None else np.nan)
        eps_raw = _lookup(inc, ['基本每股收益(元/股)', '基本每股收益'], d)
        records.append({
            'name': title_name,
            'per-share earnings': np.nan if eps_raw is None else eps_raw,
            'net assets per share': np.nan,
            'Net cash flow from operating activities per share': np.nan,
            'main business income(10**5)': mon(inc, i_factor,
                ['营业总收入', '营业收入'], d),
            'main business profit(10**5)': np.nan,
            'operating profit(10**5)': mon(inc, i_factor, ['营业利润'], d),
            'equity earnings(10**5)': mon(inc, i_factor, ['投资收益', '投资净收益'], d),
            'net non-operating income(10**5)': net_non_op,
            'total profit(10**5)': mon(inc, i_factor, ['利润总额'], d),
            'net margin(10**5)': mon(inc, i_factor,
                ['归属于母公司所有者的净利润', '归属于母公司的净利润'], d),
            'Net profit (ex. non recurring gains and losses)(10**5)': np.nan,
            'Net cash flow from operating activities(10**5)': mon(
                cf, c_factor, ['经营活动产生的现金流量净额'], d),
            'Net increase in cash and cash equivalents(10**5)': mon(
                cf, c_factor, ['现金及现金等价物净增加额', '现金及现金等价物的净增加额'], d),
            'total assets(10**5)': mon(bal, b_factor, ['资产总计'], d),
            'floating assets(10**5)': mon(bal, b_factor, ['流动资产合计'], d),
            'gross liabilities(10**5)': mon(bal, b_factor, ['负债合计'], d),
            'floating liabilities(10**5)': mon(bal, b_factor, ['流动负债合计'], d),
            'shareholders interests(10**5)': mon(
                bal, b_factor, ['归属于母公司股东的权益', '归属于母公司股东权益合计'], d),
            'net assets yield weighted (%)': np.nan,
        })

    df = pd.DataFrame(records, columns=DATA_COLUMNS, index=dates)
    df.index.name = 'date'
    for col in DATA_COLUMNS:
        if col != 'name':
            df[col] = df[col].astype(float)
    unfilled = [c for c in DATA_COLUMNS if c != 'name' and df[c].isna().all()]
    if unfilled:
        log.info('sina_report fields unfilled by Sina statement pages: %s', unfilled)
    df.attrs['source'] = 'sina_report'
    return df


def fetch_sina_report_financial(index, timeout=30, method=None, session=None):
    code = index[2:] if index[:2].lower() in ('sh', 'sz') else index
    pages = {}
    for kind, template in STATEMENT_URLS.items():
        url = template.format(code=code)
        pages[kind] = request_text(url, headers=SINA_REFERER_HEADERS,
                                   encoding='gb18030', timeout=timeout,
                                   method=method, session=session)
    df = parse_sina_financial_pages(pages['balance'], pages['income'], pages['cashflow'])
    if df.empty:
        raise ValueError('sina_report returned no rows for {}'.format(index))
    return df
