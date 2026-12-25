# Changelog

## 0.2.0

Modernization release for Python 3.11+ and pandas 2.2–3.x.

- **Python and pandas support**: Requires Python >=3.11 and `pandas>=2.2,<4`; replaces
  legacy pandas indexing idioms with pandas 2/3 compatible operations.
- **Packaging**: Adopts PEP 621 metadata in `pyproject.toml` (setuptools >=77, SPDX
  `BSD-3-Clause` license metadata) and removes `setup.py`, `tox.ini`, `.travis.yml`,
  and the `six`, `int_date`, and `pypandoc` dependencies.
- **Multi-source backends**:
  - Realtime quotes: Sina (GB18030, browser User-Agent and Referer) with Tencent
    fallback; legacy Netease quotes route to Sina unless `backend='legacy'` is requested.
  - Company info: Sina 43-field payload (19-field prefix contract).
  - Financial statements: Eastmoney F10 (`backend='eastmoney'`, default) with Sina
    three-statement HTML fallback (`backend='sina_report'` or `fallback=True`);
    explicit `backend='legacy'` retains the old Netease parser.
  - Daily K-line: Yahoo v8 chart primary (`adjClose` from chart response) with
    Sina and Tencent (`qfq`) fallback backends and optional `curl_cffi` transport
    via the `yahoo-tls` extra.
  - TDX local binary reader: aligned 32-byte record reads with safe truncation handling.
- **Fallback behavior**: Quote, financial, and K-line calls default to
  `fallback=True` (opt out with `fallback=False`) and expose the serving source in
  `DataFrame.attrs['source']`. Yahoo geographic 403 blocks fail fast as
  `CnStockGeoBlockError` and do not trigger cookie/crumb retries.
- **Netease legacy-only status**: Upstream Netease endpoints are decommissioned or
  unreliable and are never used as automatic fallbacks. The Netease modules remain
  importable for offline fixtures and explicit `backend='legacy'` usage only.
- **Testing**: Default pytest runs are offline-only (`-m 'not live'`); live network
  smoke tests are opt-in via `pytest -m live`.
