import inspect
import json
import logging
import math
import random
import time
import requests
from cn_stock_src import CnStockHttpError, CnStockGeoBlockError

__author__ = 'Cedric Zhuang'

log = logging.getLogger(__name__)

GEO_BLOCK_MARKERS = ('yahoo geo', '无法从中国大陆使用 yahoo')
BROWSER_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')


def _extract_error_description(body_text):
    try:
        payload = json.loads(body_text)
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    chart = payload.get('chart')
    if isinstance(chart, dict) and isinstance(chart.get('error'), dict):
        desc = chart['error'].get('description')
        if desc:
            return str(desc)
    for key in ('description', 'error', 'message'):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _retry_delay(attempt, backoff_factor, max_backoff, response=None):
    headers = getattr(response, 'headers', None)
    if headers:
        retry_after = headers.get('Retry-After')
        if retry_after is not None:
            try:
                value = float(retry_after)
            except (TypeError, ValueError):
                pass
            else:
                if math.isfinite(value):
                    return max(0.0, min(value, max_backoff))
    delay = backoff_factor * (2 ** attempt) + random.uniform(0, backoff_factor)
    return max(0.0, min(delay, max_backoff))


def _call_method(method, url, headers, timeout):
    try:
        signature = inspect.signature(method)
    except (TypeError, ValueError):
        return method(url)
    candidates = (
        {'headers': headers, 'timeout': timeout},
        {'headers': headers},
        {'timeout': timeout},
        {},
    )
    for kwargs in candidates:
        try:
            signature.bind(url, **kwargs)
        except TypeError:
            continue
        return method(url, **kwargs)
    return method(url)


def _response_text(response, encoding):
    content = getattr(response, 'content', None)
    if isinstance(content, bytes):
        return content.decode(encoding, errors='replace')
    return response.text


def request_text(url, headers=None, encoding='utf-8', timeout=30, retries=2,
                 backoff_factor=0.5, max_backoff=30.0, method=None,
                 session=None, accept_response=None):
    """Fetch a URL and return decoded text with bounded retries on transient errors."""
    def do_get():
        if method is not None:
            return _call_method(method, url, headers, timeout)
        if session is not None:
            return session.get(url, headers=headers, timeout=timeout)
        return requests.get(url, headers=headers, timeout=timeout)

    for attempt in range(retries + 1):
        response = None
        try:
            response = do_get()
        except (requests.exceptions.ConnectionError,
                requests.exceptions.Timeout):
            if attempt >= retries:
                raise
            time.sleep(_retry_delay(attempt, backoff_factor, max_backoff))
            continue

        status_code = response.status_code
        body_text = _response_text(response, encoding)
        if status_code == 200:
            return body_text

        if status_code == 403 and any(
                marker in body_text.lower() for marker in GEO_BLOCK_MARKERS):
            raise CnStockGeoBlockError(url, status_code)

        if status_code == 429 or 500 <= status_code < 600:
            if attempt < retries:
                time.sleep(_retry_delay(attempt, backoff_factor, max_backoff,
                                        response))
                continue
        elif accept_response is not None and accept_response(response):
            return body_text

        raise CnStockHttpError(
            url, status_code,
            description=_extract_error_description(body_text))


class CnStockBase(object):
    _HEADERS = {}
    _ENCODING = 'utf-8'

    def __init__(self):
        pass

    @classmethod
    def _get_base(cls):
        raise NotImplementedError('get_base must be implemented')

    @classmethod
    def _parse(cls, body):
        raise NotImplementedError('parse not implemented.')

    @classmethod
    def _join_indices(cls, indices):
        raise NotImplementedError('join_indices not implemented.')

    @classmethod
    def _process_index(cls, index):
        return index

    @classmethod
    def latest(cls, indices, method=None, headers=None, encoding=None,
               timeout=30, session=None):
        data = cls._retrieve_data(indices, method=method, headers=headers,
                                  encoding=encoding, timeout=timeout,
                                  session=session)
        return cls._parse(data)

    @staticmethod
    def _is_valid_number(number):
        from math import isnan, isinf
        valid = True
        if number is None or isinf(number) or isnan(number):
            valid = False
        return valid

    @classmethod
    def _retrieve_data(cls, indices, method=None, headers=None, encoding=None,
                       timeout=30, session=None):
        if hasattr(indices, '__iter__'):
            index = cls._join_indices(indices)
        else:
            index = cls._process_index(indices)
        url = cls._get_base().format(index)
        log.info("GET: %s", url)
        merged_headers = dict(cls._HEADERS)
        if headers:
            merged_headers.update(headers)
        if encoding is None:
            encoding = cls._ENCODING
        return request_text(url, headers=merged_headers or None,
                            encoding=encoding, timeout=timeout,
                            method=method, session=session)
