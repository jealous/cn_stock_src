# Changelog

All notable changes to this fork are documented here. Version `0.2.0` implements
the modernization specification in
[tonyxianyuan/cn_stock_src#1](https://github.com/tonyxianyuan/cn_stock_src/issues/1).

## 0.2.0 — Python 3.11+ and multi-source restoration

Source-only release (no PyPI publication); requires **Python >=3.11** and
**`pandas>=2.2,<4`** (verified across Python 3.11/3.12/3.13 and pandas 2.2/3.1).

### Ticket traceability

- [#2](https://github.com/tonyxianyuan/cn_stock_src/issues/2) — Python 3.11+ / pandas 2+ boot compatibility and offline-first pytest config
- [#3](https://github.com/tonyxianyuan/cn_stock_src/issues/3) — Shared HTTP layer (`request_text`), bounded retries, geo-block/HTTP errors and transport injection
- [#4](https://github.com/tonyxianyuan/cn_stock_src/issues/4) — Sina HTTPS/Referer/GB18030 restoration, 43-field company info prefix parsing and removal of legacy thread pools/batching
- [#5](https://github.com/tonyxianyuan/cn_stock_src/issues/5) — Eastmoney F10 financial backend (`backend='eastmoney'`, default)
- [#6](https://github.com/tonyxianyuan/cn_stock_src/issues/6) — TDX 32-byte record alignment guards, truncation warnings and integer index dtypes
- [#7](https://github.com/tonyxianyuan/cn_stock_src/issues/7) — Yahoo v8 chart API client with explicit epoch window, local-timezone dates and `adjClose`
- [#8](https://github.com/tonyxianyuan/cn_stock_src/issues/8) — K-line fallback chain (Yahoo → Sina → Tencent qfq) plus optional `curl_cffi` TLS and non-geographic cookie/crumb tiers
- [#9](https://github.com/tonyxianyuan/cn_stock_src/issues/9) — Tencent realtime quote adapter and default Sina → Tencent realtime fallback
- [#10](https://github.com/tonyxianyuan/cn_stock_src/issues/10) — Sina three-statement HTML fallback backend (`sina_report`) using stdlib `HTMLParser`
- [#11](https://github.com/tonyxianyuan/cn_stock_src/issues/11) — PEP 621 packaging, SPDX license metadata and removal of legacy build files
- [#12](https://github.com/tonyxianyuan/cn_stock_src/issues/12) — GitHub Actions CI matrix, lint, clean-venv wheel smoke and opt-in live tests
- [#13](https://github.com/tonyxianyuan/cn_stock_src/issues/13) — README modernization and 0.2.0 release verification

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
    explicit `backend='eastmoney' | 'sina_report' | 'legacy'`. Missing numeric
    cells are `NaN`; derived `main business profit` approximation documented in README.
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
