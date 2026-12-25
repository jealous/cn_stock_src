"""Opt-in live smoke checks (excluded from default offline runs).

They never silently skip: when explicitly selected with ``pytest -m live`` they
run and fail loudly if their target source or fallback chain is broken.

Run without a non-mainland proxy (e.g. a mainland China exit IP):
    pytest -m live test/test_live_sources.py
Yahoo v8 returns HTTP 403 geo-block from mainland IPs; the Yahoo test then verifies
that default ``daily_k_line`` falls back to Sina or Tencent with source labeling.

Run with a non-mainland proxy:
    Standard proxy env (HTTPS_PROXY / https_proxy) lets Yahoo v8 return 200 and
    requires ``source == 'yahoo'`` when reachable:
        HTTPS_PROXY=http://your-proxy-host:port pytest -m live test/test_live_sources.py
    Or set CN_STOCK_TEST_PROXY to require native Yahoo via a dedicated session
    (trust_env=False so ambient proxy variables cannot override it):
        CN_STOCK_TEST_PROXY=http://your-proxy-host:port pytest -m live test/test_live_sources.py

Sina, Tencent and Eastmoney live checks normally run without any proxy. TDX smoke
builds a synthetic TDX tree in a temp directory unless CN_STOCK_TEST_TDX_ROOT
points to a real TDX installation containing sh600000 data.
"""
import logging
import os
import re
from struct import pack
from unittest.mock import patch

import pytest
import requests
from pandas.api.types import is_integer_dtype

from cn_stock_src import (CnStockGeoBlockError, CnStockHttpError,
                          latest, latest_company_info, financial_info)
from cn_stock_src import sina as sina_pkg
from cn_stock_src.tdx import TdxDataSource
from cn_stock_src.yahoo import YahooStock

pytestmark = pytest.mark.live


def test_sina_live_quotes_and_company_info():
    quotes = latest('sh600000', 'sz000001', fallback=False)
    assert len(quotes) == 2
    assert quotes.attrs.get('source') == 'sina'
    assert re.search(r'[\u4e00-\u9fff]', quotes.loc['sh600000', 'name'])
    assert re.search(r'[\u4e00-\u9fff]', quotes.loc['sz000001', 'name'])

    info = latest_company_info('sh600000')
    assert len(info) == 1
    assert info.loc['sh600000', 'currency'] == 'CNY'


def test_eastmoney_live_financial_info():
    df = financial_info('sh600000', fallback=False)
    assert len(df) > 0
    assert df['per-share earnings'].notna().any()
    assert df['net assets yield weighted (%)'].notna().any()
    assert df['total assets(10**5)'].notna().any()
    assert df.attrs.get('source') == 'eastmoney'


def test_tdx_live_smoke(tmp_path):
    root = os.environ.get('CN_STOCK_TEST_TDX_ROOT')
    if not root:
        root = str(tmp_path)
        lday = tmp_path / 'vipdoc' / 'sh' / 'lday'
        fzline = tmp_path / 'vipdoc' / 'sh' / 'fzline'
        lday.mkdir(parents=True)
        fzline.mkdir(parents=True)
        # 23349 encodes 2015-08-21; minute 571 encodes 09:31.
        (lday / 'sh600000.day').write_bytes(
            pack('IIIIIfII', 20150821, 1000, 1100, 900, 1050, 12345.0, 6789, 0))
        (fzline / 'sh600000.lc5').write_bytes(
            pack('hhfffffq', 23349, 571, 10.0, 11.0, 9.0, 10.5, 1000.0, 200))
    tdx = TdxDataSource(root)
    day_df = next(tdx.read_kline('sh600000'))
    assert len(day_df) > 0
    assert is_integer_dtype(day_df.index)
    minute_df = next(tdx.read_5_minute('sh600000'))
    assert len(minute_df) > 0
    if not os.environ.get('CN_STOCK_TEST_TDX_ROOT'):
        assert minute_df.index[0] == (20150821, 931)


def test_yahoo_v8_live_or_geo_blocked_fallback(caplog):
    proxy = os.environ.get('CN_STOCK_TEST_PROXY')
    if proxy:
        session = requests.Session()
        session.trust_env = False
        session.proxies.update({'http': proxy, 'https': proxy})
        df = YahooStock.daily_k_line('sh600010', fallback=False,
                                     session=session, timeout=30)
        assert not df.empty
        assert df.attrs.get('source') == 'yahoo'
        return

    try:
        df = YahooStock.daily_k_line('sh600010', fallback=False, timeout=30)
    except CnStockGeoBlockError:
        with caplog.at_level(logging.WARNING):
            fb = YahooStock.daily_k_line('sh600010', fallback=True, timeout=30)
        assert not fb.empty
        assert fb.attrs.get('source') in ('sina', 'tencent')
        assert any('falling back' in r.getMessage() for r in caplog.records)
    else:
        assert not df.empty
        assert df.attrs.get('source') == 'yahoo'
        assert 'adjClose' in df.columns and df['adjClose'].notna().any()


def test_live_kline_fallback_paths(caplog):
    geo_err = CnStockGeoBlockError('https://query2.finance.yahoo.com/v8/finance/chart/600000.ss',
                                   403, 'geo-blocked')
    with patch.object(YahooStock, '_fetch_primary', side_effect=geo_err):
        with caplog.at_level(logging.WARNING):
            sina_df = YahooStock.daily_k_line('sh600000', fallback=True, timeout=30)
        assert not sina_df.empty
        assert sina_df.attrs.get('source') == 'sina'

        with patch('cn_stock_src.sina.sina_stock.fetch_daily_k_line',
                   side_effect=requests.exceptions.ConnectionError('forced sina outage')):
            caplog.clear()
            with caplog.at_level(logging.WARNING):
                tc_df = YahooStock.daily_k_line('sh600000', fallback=True, timeout=30)
            assert not tc_df.empty
            assert tc_df.attrs.get('source') == 'tencent'
            assert sum('falling back' in r.getMessage() for r in caplog.records) >= 2


def test_live_quote_fallback_to_tencent():
    with patch('cn_stock_src.sina.SinaStock.latest',
               side_effect=CnStockHttpError('https://hq.sinajs.cn/list=sh600000', 503)):
        with pytest.raises(CnStockHttpError):
            sina_pkg.latest('sh600000', fallback=False, timeout=20)
        df = sina_pkg.latest('sh600000', fallback=True, timeout=20)
        assert not df.empty
        assert df.attrs.get('source') == 'tencent'
