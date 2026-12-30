import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import pytest
import requests

from cn_stock_src.cn_stock_util import read_file_in_same_dir
from cn_stock_src.yahoo import YahooStock
from test.test_kline_fallback import resp


class CurlTimeout(Exception):
    pass


class CurlConnectionError(Exception):
    pass


@pytest.fixture
def curl(monkeypatch):
    # Exercise the optional transport even when curl_cffi isn't installed.
    client = MagicMock()
    client.get.side_effect = AssertionError("expected a shared session")
    client.exceptions = SimpleNamespace(
        Timeout=CurlTimeout, ConnectionError=CurlConnectionError)
    monkeypatch.setitem(sys.modules, 'curl_cffi', SimpleNamespace(requests=client))
    monkeypatch.setitem(sys.modules, 'curl_cffi.requests', client)
    return client


def test_tls_cookie_exchange_uses_one_session(curl):
    session = curl.Session.return_value.__enter__.return_value
    chart = read_file_in_same_dir(__file__, 'yahoo/yahoo_v8_kline.json')
    session.get.side_effect = [
        resp('', 401), resp('', 404, cookies={'A3': 'cookie'}),
        resp('abc+/='), resp(chart),
    ]
    df = YahooStock.daily_k_line('sh600010', use_tls_client=True,
                                use_cookie_crumb=True, timeout=7)
    assert df.attrs['source'] == 'yahoo'
    curl.Session.assert_called_once_with(impersonate='chrome')
    calls = session.get.call_args_list
    assert len(calls) == 4
    assert all(call.kwargs['timeout'] == 7 for call in calls)
    assert calls[1].args[0] == 'https://fc.yahoo.com'
    assert calls[2].args[0].endswith('/v1/test/getcrumb')
    assert parse_qs(urlparse(calls[3].args[0]).query)['crumb'] == ['abc+/=']
    curl.Session.return_value.__exit__.assert_called_once()


@pytest.mark.parametrize('error', [CurlTimeout, CurlConnectionError])
def test_tls_retries_then_falls_back(curl, error):
    session = curl.Session.return_value.__enter__.return_value
    session.get.side_effect = error('offline')
    sina = read_file_in_same_dir(__file__, 'sina/sina_kline_live.json')
    with patch('cn_stock_src.cn_stock_base.time.sleep') as sleep, \
            patch('requests.get', return_value=resp(sina)) as get:
        df = YahooStock.daily_k_line('sh600000', use_tls_client=True)
    assert session.get.call_count == 3
    assert sleep.call_count == 2
    get.assert_called_once()
    assert df.attrs['source'] == 'sina'
    curl.Session.return_value.__exit__.assert_called_once()


def test_tls_disabled_fallback_preserves_cause(curl):
    session = curl.Session.return_value.__enter__.return_value
    session.get.side_effect = CurlTimeout('offline')
    with patch('cn_stock_src.cn_stock_base.time.sleep'), \
            pytest.raises(requests.Timeout) as exc:
        YahooStock.daily_k_line('sh600000', use_tls_client=True, fallback=False)
    assert isinstance(exc.value.__cause__, CurlTimeout)
    assert session.get.call_count == 3
