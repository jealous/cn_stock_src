import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from hamcrest import assert_that, equal_to, instance_of
import requests
from cn_stock_src import CnStockHttpError, CnStockGeoBlockError
from cn_stock_src.cn_stock_base import CnStockBase, request_text
from cn_stock_src.sina.sina_stock import SinaStock

__author__ = 'Cedric Zhuang'


def make_response(status_code=200, body=b'', headers=None):
    if isinstance(body, str):
        body = body.encode('utf-8')
    # Deliberately omit .text so tests fail if raw bytes are not decoded explicitly.
    return SimpleNamespace(status_code=status_code, content=body,
                           headers=headers or {})


class HttpLayerTest(TestCase):
    def test_headers_and_gb18030_decoding_on_injected_method(self):
        raw = 'var hq_str_sh600000="浦发银行,1";'.encode('gb18030')
        calls = []

        def fake_method(url, headers=None, timeout=None):
            calls.append((url, headers, timeout))
            return make_response(200, raw)

        headers = {'User-Agent': 'TestBrowser/1.0',
                   'Referer': 'https://finance.sina.com.cn'}
        result = request_text('https://example.test/list=sh600000',
                              headers=headers, encoding='gb18030',
                              method=fake_method)
        self.assertIs(type(result), str)
        assert_that(result, equal_to('var hq_str_sh600000="浦发银行,1";'))
        assert_that(len(calls), equal_to(1))
        assert_that(calls[0], equal_to(
            ('https://example.test/list=sh600000', headers, 30)))

    def test_legacy_text_response_and_signature_adaptation(self):
        calls = []

        def legacy_method(url):
            calls.append(url)
            return SimpleNamespace(status_code=200, text='浦发银行')

        result = request_text('https://example.test/legacy', encoding='gb18030',
                              method=legacy_method)
        assert_that(result, equal_to('浦发银行'))
        assert_that(calls, equal_to(['https://example.test/legacy']))

        received = []

        def headers_only(url, headers=None):
            received.append(headers)
            return SimpleNamespace(status_code=200, text='ok')

        request_text('https://example.test/headers', headers={'X': '1'},
                     method=headers_only)
        assert_that(received, equal_to([{'X': '1'}]))

        timeouts = []

        def timeout_only(url, timeout=None):
            timeouts.append(timeout)
            return SimpleNamespace(status_code=200, text='ok')

        request_text('https://example.test/timeout', timeout=7,
                     method=timeout_only)
        assert_that(timeouts, equal_to([7]))

        def required_keywords(url, headers, timeout):
            received.append((headers, timeout))
            return SimpleNamespace(status_code=200, text='ok')

        request_text('https://example.test/required', headers={'X': '2'},
                     timeout=9, method=required_keywords)
        assert_that(received[-1], equal_to(({'X': '2'}, 9)))

        with patch('cn_stock_src.cn_stock_base.inspect.signature',
                   side_effect=ValueError('not introspectable')):
            assert_that(request_text('https://example.test/opaque',
                                     method=legacy_method), equal_to('浦发银行'))

    def test_callback_type_error_is_not_retried(self):
        calls = []
        error = TypeError('callback bug')

        def broken_method(url):
            calls.append(url)
            raise error

        with self.assertRaises(TypeError) as ctx:
            request_text('https://example.test/broken', method=broken_method)
        self.assertIs(ctx.exception, error)
        self.assertEqual(len(calls), 1)

    def test_default_and_session_paths_return_str_and_pass_timeout(self):
        with patch('cn_stock_src.cn_stock_base.requests.get') as mock_get:
            mock_get.return_value = make_response(200, 'ok')
            result = request_text('https://example.test/a', headers={'X': '1'})
            self.assertIs(type(result), str)
            assert_that(result, equal_to('ok'))
            _, kwargs = mock_get.call_args
            assert_that(kwargs['timeout'], equal_to(30))
            assert_that(kwargs['headers'], equal_to({'X': '1'}))

        session = SimpleNamespace(get=lambda url, headers=None, timeout=None:
                                  make_response(200, 'sess'))
        calls = []

        def record_get(url, headers=None, timeout=None):
            calls.append(timeout)
            return make_response(200, 'sess')

        session.get = record_get
        assert_that(request_text('https://example.test/b', session=session,
                                 timeout=7), equal_to('sess'))
        assert_that(calls, equal_to([7]))

    def test_base_retrieve_data_uses_adapter_encoding_and_headers(self):
        calls = []

        def fake_method(url, headers=None, timeout=None):
            calls.append((url, headers, timeout))
            return make_response(
                200, 'var hq_str_sh600000="浦发银行,14.5,14.4,14.6,14.7,14.3,'
                     '14.5,14.6,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,'
                     '19,20,21,22,2015-01-30,15:03:04,00";'.encode('gb18030'))

        df = SinaStock.latest(['sh600000'], method=fake_method, timeout=11)
        assert_that(df.loc['sh600000']['name'], equal_to('浦发银行'))
        assert_that(calls[0][2], equal_to(11))
        self.assertIs(type(calls[0][0]), str)

        class DummySource(CnStockBase):
            _BASE = 'https://dummy.test/{}'
            _HEADERS = {'User-Agent': 'UA', 'Referer': 'https://ref.test'}

            @classmethod
            def _get_base(cls):
                return cls._BASE

            @classmethod
            def _join_indices(cls, indices):
                return ','.join(indices)

        DummySource._retrieve_data(['abc'], method=fake_method,
                                   encoding='gb18030',
                                   headers={'Referer': 'https://override.test'})
        assert_that(calls[-1][1], equal_to(
            {'User-Agent': 'UA', 'Referer': 'https://override.test'}))

    def test_retries_only_transient_and_respects_retry_after(self):
        for status in (429, 500, 503):
            responses = [make_response(status, 'err'), make_response(200, 'ok')]
            calls = []
            sleeps = []

            def fake(url, headers=None, timeout=None):
                calls.append(url)
                return responses.pop(0)

            with patch('time.sleep', side_effect=lambda s: sleeps.append(s)):
                result = request_text('https://example.test/x', retries=2,
                                      method=fake)
            assert_that(result, equal_to('ok'))
            assert_that(len(calls), equal_to(2))
            assert_that(len(sleeps), equal_to(1))

        with patch('time.sleep') as mock_sleep:
            responses = [make_response(429, headers={'Retry-After': '4'}),
                         make_response(200, 'ok')]
            assert_that(request_text(
                'https://example.test/x',
                method=lambda u, headers=None, timeout=None: responses.pop(0)),
                equal_to('ok'))
            mock_sleep.assert_called_once_with(4.0)

        attempts = []
        def always_503(url, headers=None, timeout=None):
            attempts.append(url)
            return make_response(503, 'busy')

        with patch('time.sleep') as mock_sleep:
            with self.assertRaises(CnStockHttpError) as ctx:
                request_text('https://example.test/s', retries=2, method=always_503)
            assert_that(ctx.exception.status_code, equal_to(503))
            assert_that(len(attempts), equal_to(3))
            assert_that(mock_sleep.call_count, equal_to(2))
            mock_sleep.reset_mock()

            with self.assertRaises(CnStockHttpError):
                request_text('https://example.test/s', retries=0, method=always_503)
            assert_that(len(attempts), equal_to(4))
            mock_sleep.assert_not_called()

    def test_retry_delay_caps_and_invalid_error_bytes(self):
        cases = [('9999', 2.0), ('-3', 0.0), ('nan', 0.5), ('invalid', 0.5)]
        for retry_after, expected in cases:
            with self.subTest(retry_after=retry_after):
                responses = [make_response(
                    429, b'\xff', headers={'Retry-After': retry_after}),
                    make_response(200, 'ok')]
                with patch('time.sleep') as mock_sleep, patch(
                        'cn_stock_src.cn_stock_base.random.uniform', return_value=0):
                    result = request_text(
                        'https://example.test/capped', retries=1, max_backoff=2,
                        method=lambda url: responses.pop(0))
                assert_that(result, equal_to('ok'))
                mock_sleep.assert_called_once_with(expected)

        responses = [make_response(503, b'\xff')] * 4 + [make_response(200, 'ok')]
        with patch('time.sleep') as mock_sleep, patch(
                'cn_stock_src.cn_stock_base.random.uniform', return_value=1.0):
            request_text('https://example.test/exponential', retries=4,
                         backoff_factor=1, max_backoff=2,
                         method=lambda url: responses.pop(0))
        for call in mock_sleep.call_args_list:
            self.assertGreaterEqual(call.args[0], 0)
            self.assertLessEqual(call.args[0], 2)

        for status in (429, 503):
            for encoding in ('utf-8', 'gb18030'):
                with self.subTest(status=status, encoding=encoding):
                    calls = []

                    def invalid_body(url):
                        calls.append(url)
                        return make_response(status, b'\xff')

                    with patch('time.sleep'):
                        with self.assertRaises(CnStockHttpError) as ctx:
                            request_text('https://example.test/invalid', retries=1,
                                         encoding=encoding, method=invalid_body)
                    assert_that(ctx.exception.status_code, equal_to(status))
                    self.assertEqual(len(calls), 2)

    def test_connection_and_timeout_errors_retried(self):
        with patch('time.sleep') as mock_sleep:
            attempts = []
            def flaky(url, headers=None, timeout=None):
                attempts.append(1)
                if len(attempts) < 3:
                    raise requests.exceptions.ConnectionError('down')
                return make_response(200, 'ok')

            assert_that(request_text('https://example.test/c', retries=2,
                                     method=flaky), equal_to('ok'))
            assert_that(len(attempts), equal_to(3))
            assert_that(mock_sleep.call_count, equal_to(2))

            with self.assertRaises(requests.exceptions.Timeout):
                request_text(
                    'https://example.test/t', retries=1,
                    method=lambda u, headers=None, timeout=None: (_ for _ in ()).throw(
                        requests.exceptions.Timeout('slow')))
            assert_that(mock_sleep.call_count, equal_to(3))

    def test_4xx_not_retried_and_error_attributes(self):
        for status in (400, 404):
            attempts = []
            def fake(url, headers=None, timeout=None):
                attempts.append(1)
                body = json.dumps({'chart': {'error': {
                    'code': 'Not Found',
                    'description': 'No data found, symbol may be delisted'}}})
                return make_response(status, body)

            with patch('time.sleep') as mock_sleep:
                with self.assertRaises(CnStockHttpError) as ctx:
                    request_text('https://example.test/missing', retries=3,
                                 method=fake)
                self.assertIs(type(ctx.exception), CnStockHttpError)
                assert_that(ctx.exception.url,
                            equal_to('https://example.test/missing'))
                assert_that(ctx.exception.status_code, equal_to(status))
                assert_that(ctx.exception.description, equal_to(
                    'No data found, symbol may be delisted'))
                assert_that(str(ctx.exception), equal_to(
                    'request failed.  url: https://example.test/missing, '
                    'response status code: {}: No data found, symbol may be '
                    'delisted'.format(status)))
                assert_that(attempts, equal_to([1]))
                mock_sleep.assert_not_called()

    def test_geo_block_raises_without_retry(self):
        attempts = []
        def fake(url, headers=None, timeout=None):
            attempts.append(1)
            return make_response(403, '<html>无法从中国大陆使用 Yahoo</html>')

        with patch('time.sleep') as mock_sleep:
            with self.assertRaises(CnStockGeoBlockError) as ctx:
                request_text('https://query1.finance.yahoo.com/x', retries=3,
                             method=fake)
            assert_that(ctx.exception, instance_of(CnStockHttpError))
            assert_that(ctx.exception.status_code, equal_to(403))
            assert_that(len(attempts), equal_to(1))
            mock_sleep.assert_not_called()
