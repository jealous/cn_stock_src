"""Opt-in live smoke checks (excluded from default offline runs).

Run explicitly with:
    pytest -m live test/test_live_sources.py
"""
import re
import pytest
from cn_stock_src import latest, latest_company_info, financial_info

pytestmark = pytest.mark.live


def test_sina_live_quotes_and_company_info():
    quotes = latest('sh600000', 'sz000001')
    assert len(quotes) == 2
    assert re.search(r'[\u4e00-\u9fff]', quotes.loc['sh600000', 'name'])
    assert re.search(r'[\u4e00-\u9fff]', quotes.loc['sz000001', 'name'])

    info = latest_company_info('sh600000')
    assert len(info) == 1
    assert info.loc['sh600000', 'currency'] == 'CNY'


def test_eastmoney_live_financial_info():
    df = financial_info('sh600000')
    assert len(df) > 0
    assert df['per-share earnings'].notna().any()
    assert df['net assets yield weighted (%)'].notna().any()
    assert df['total assets(10**5)'].notna().any()
    assert df.attrs.get('source') == 'eastmoney'
