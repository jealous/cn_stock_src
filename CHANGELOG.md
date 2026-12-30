# Changelog

All notable changes to this project are documented here. Version `0.2.0`
implements the modernization specification originally tracked in the
maintainer's issue tracker (tickets #2–#13 and upstream PR review remediation
#15–#19, with specs #1 and #14).

## 0.2.0 — Python 3.11+ and multi-source restoration

Source-only release (no PyPI publication); requires **Python >=3.11** and
**`pandas>=2.2,<4`** (verified across Python 3.11/3.12/3.13 and pandas 2.2/3.1).

### Breaking changes

- **Legacy thread helpers removed:** `cn_stock_util.multi_thread` and
  `cn_stock_util.get_thread_count` (and internal thread-pool helpers) are
  removed. Large index lists use synchronous sequential chunking via
  `CnStockBase._get_batch_size` (batch size 100 for Sina quotes and company
  info, 200 for legacy Netease quotes); no thread or process pools are used.
- **Runtime and Python baseline:** runtime dependencies `six` and `int_date`
  were removed. Python **>=3.11** and `pandas>=2.2,<4` are required; runtime
  dependencies are only `requests` and `pandas`.
- **Financial units unified to 万元:** all `financial_info` backends
  (`eastmoney`, `sina_report`, and legacy Netease) return monetary values in
  **10,000 CNY (万元, 10^4 CNY)**. Eastmoney values are divided by 10,000
  instead of 1,000; the historical `(10**5)` column suffix is retained as an
  upstream naming typo for schema compatibility.
- **Yahoo `drop_zero_volume=False` default:** daily K-line keeps zero-volume
  bars (e.g. suspensions) by default; pass `drop_zero_volume=True` to drop them.
- **Netease and multi-source default routing:** realtime quotes default to
  Sina with Tencent fallback; `NeteaseStock` defaults to `backend='sina'`
  (configurable via `CN_STOCK_NETEASE_BACKEND` or module `DEFAULT_BACKEND`);
  `financial_info` defaults to Eastmoney F10 with Sina three-statement HTML
  fallback. Netease endpoints are never automatic fallbacks and are kept only
  for offline fixtures and explicit `backend='legacy'`.
- **Fallback triggers narrowed:** automatic source fallback on errors occurs
  only for   `CnStockGeoBlockError`, `CnStockHttpError` with status 403/429/5xx,
  `requests.exceptions.RequestException` (connection/timeout errors),
  `json.JSONDecodeError`, and `CnStockParseError` (new `ValueError` subclass).
  Other exceptions such as
  `KeyError`, `TypeError`, plain `ValueError`, and HTTP 400/401/404 propagate
  immediately. Empty results degrade when `fallback=True`, and `fallback=False`
  disables fallback at every stage (raising instead).
- **Legacy `method=` hook normalization:** injected callbacks may be
  `method(url, headers=None, timeout=None)` or legacy one-argument
  `method(url)`, returning responses with `.content` bytes or already-decoded
  `.text`. `headers` and `timeout` are passed only when the callback signature
  accepts them, and callback exceptions (including `TypeError`) are never
  retried with a different signature.

### Scope of changes

- Python 3.11+ / pandas 2+ boot compatibility and offline-first pytest config
- Shared HTTP layer (`request_text`), bounded retries, geo-block/HTTP errors and transport injection
- Sina HTTPS/Referer/GB18030 restoration, 43-field company info prefix parsing and removal of legacy thread pools in favor of synchronous chunking
- Eastmoney F10 financial backend (`backend='eastmoney'`, default)
- TDX 32-byte record alignment guards, truncation warnings and integer index dtypes
- Yahoo v8 chart API client with explicit epoch window, local-timezone dates and `adjClose`
- K-line fallback chain (Yahoo → Sina → Tencent qfq) plus optional `curl_cffi` TLS and non-geographic cookie/crumb
- Tencent realtime quote adapter and default Sina → Tencent realtime fallback
- Sina three-statement HTML fallback backend (`sina_report`) using stdlib `HTMLParser`
- PEP 621 packaging, SPDX license metadata and removal of legacy build files
- GitHub Actions CI matrix, lint, clean-venv wheel smoke and opt-in live tests
- README modernization and 0.2.0 release verification
- Upstream PR review remediation: 万元 unit unification, transport/retry hardening,
  sequential quote chunking, narrowed fallback triggers and minor hygiene fixes

### Highlights

- **Python 3.11+ and pandas 2.2–3.x**: replaces legacy pandas idioms (`.ix`,
  in-place `set_index`, `DataFrame.append` multiprocessing closures) with modern
  pandas 2/3 behavior; TDX integer date/minute indexes use integer arithmetic.
- **PEP 621 packaging**: `pyproject.toml` (setuptools `>=77`, SPDX `BSD-3-Clause`
  license metadata and `LICENSE` shipped in wheel/sdist) is the single source of
  truth. Removed `setup.py` (and build-time `pypandoc`), `tox.ini`, `.travis.yml`,
  and runtime dependencies `six` and `int_date`. Runtime dependencies are only
  `requests` and `pandas>=2.2,<4`; `yahoo-tls` extra provides `curl_cffi>=0.9`.
- **Multi-source backends**:
  - Realtime: Sina HTTPS (`Referer` + browser UA + GB18030) primary, Tencent
    realtime fallback (lot→share and 10k-yuan→yuan conversions; price-before-volume
    fields). `NeteaseStock` routes to Sina by default (`backend='sina'`, module
    default or `CN_STOCK_NETEASE_BACKEND`).
  - Company info: Sina 43-field payload via its 19-field prefix; legacy
    `TRADE_DETAIL_COLUMNS` `close` keeps previous-close semantics.
  - Financial: Eastmoney F10 primary with Sina three-statement HTML fallback;
    explicit `backend='eastmoney' | 'sina_report' | 'legacy'`. Monetary values are
    unified in 万元 across backends (legacy `(10**5)` column labels retained);
    missing numeric cells are `NaN`; derived `main business profit` approximation
    documented in README.
  - Daily K-line: Yahoo v8 primary with real `adjClose` on non-mainland networks;
    Sina unadjusted and Tencent qfq fallbacks with documented `adjClose = close`
    approximations. Default `drop_zero_volume=False` keeps zero-volume bars.
  - Provenance and fallback observability: `fallback=True` default on quote, K-line
    and financial facades (`fallback=False` opts out); serving backend recorded in
    `DataFrame.attrs['source']` and fallback transitions logged as `WARNING`.
- **Yahoo geo-block vs TLS**: mainland HTTP 403 geo-blocks raise
  `CnStockGeoBlockError` immediately (never retried or retried with cookie/crumb),
  trigger `fallback=True` degradation when enabled, and are bypassed only by
  non-mainland network egress (proxy env or session), not by `curl_cffi` TLS
  impersonation alone.
- **Netease legacy-only policy**: Netease upstream endpoints are unavailable and
  are **never** used as automatic fallbacks. Legacy parsers and fixtures are kept
  for offline regression tests and explicit `backend='legacy'` usage only.
- **CI and tests**: GitHub Actions runs Python 3.11/3.12/3.13 × pandas 2.2/3.1 offline
  tests with warnings treated as errors, ruff lint, wheel build + fresh venv smoke
  outside the checkout, and a manual `workflow_dispatch`-only non-gating live job.
  Default pytest excludes `live` tests and runs with zero network access.
