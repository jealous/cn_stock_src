# Stock data source for Chinese markets

[![CI](https://github.com/jealous/cn_stock_src/actions/workflows/ci.yml/badge.svg)](https://github.com/jealous/cn_stock_src/actions/workflows/ci.yml)

## Introduction

`cn_stock_src` retrieves China stock quotes, company profiles, financial reports,
and daily K-line data as `pandas.DataFrame` objects, and reads local
[通达信 / TDX](https://www.tdx.com.cn/) binary files offline. Version **0.2.0**
supports **Python 3.11+** (3.11, 3.12, 3.13 tested) and **pandas 2.2–3.x**
(`pandas>=2.2,<4`).

This release is distributed as source from
[jealous/cn_stock_src](https://github.com/jealous/cn_stock_src). It is **not**
published to PyPI.

## Installation

Install Python 3.11 or newer first, then install directly from the repository:

```bash
# Standard runtime (requests + pandas>=2.2,<4)
pip install git+https://github.com/jealous/cn_stock_src.git

# Optional curl_cffi transport tier for Yahoo (TLS client impersonation)
pip install "git+https://github.com/jealous/cn_stock_src.git#egg=cn_stock_src[yahoo-tls]"
```

> **Note for pull-request reviewers:** the `jealous/cn_stock_src` URLs above (and the
> CI badge) refer to this repository's post-merge state and only become valid once this
> PR is merged. To try 0.2.0 before merge, install from the PR head branch:
> `pip install "git+https://github.com/tonyxianyuan/cn_stock_src.git@modernize-0.2.0#egg=cn_stock_src[yahoo-tls]"`.

From a local checkout (recommended for development and optional extras):

```bash
pip install -e ".[yahoo-tls]"
pip install -e ".[dev]"        # pytest, pytest-cov, PyHamcrest, ruff, build
```

Do **not** install the bare PyPI package named `cn_stock_src` expecting this
version: that PyPI distribution belongs to the legacy release.

## Tutorial and public API

The public facade keeps the legacy top-level functions and column schemas:

- `latest(*indices, fallback=True, **kwargs)` -> realtime quote `DataFrame` (30 columns).
- `latest_company_info(*indices, method=None, session=None, timeout=30)` -> company profile `DataFrame` (19 columns).
- `financial_info(index, backend=None, method=None, session=None, timeout=30, fallback=True)`
  -> financial `DataFrame` (20 data columns + integer `date` index, descending).
- `daily_k_line(*indices, **kwargs)` -> **generator** yielding one daily K-line
  `DataFrame` per requested symbol (6 data columns + integer `date` index, ascending).
- `tdx(install_root_folder)` / `TdxDataSource(install_root_folder)` -> local TDX reader
  with generator methods `read_kline`, `read_5_minute`, and `read_1_minute`.
- Legacy adapter classes remain importable: `SinaStock`, `SinaStockInfo`,
  `TencentStock`, `NeteaseStock`, `NeteaseStockInfo`, `YahooStock`, `TdxDataSource`.

### 1. Realtime quotes (network required; works from mainland networks)

```python
from cn_stock_src import latest

df = latest('sh600000', 'sz000001')  # Sina primary, Tencent fallback by default
print(df.attrs['source'], list(df.index))
print(df[['name', 'price', 'close', 'open', 'volume', 'date', 'time']])
```

Representative output (values change intraday):

```text
sina ['sh600000', 'sz000001']
          name   price   close    open    volume      date      time
sh600000  浦发银行  12.87  14.22  13.93  334859429  20261225  14:59:59
```

### 2. Company profile (network required; Sina)

```python
from cn_stock_src import latest_company_info

info = latest_company_info('sh600000')
print(info.loc['sh600000', ['type', 'pinyin', 'currency']])
print(info.columns.tolist())
```

Output is the legacy 19-field schema parsed from the first 19 fields of Sina's
current 43-field payload (`type`, `pinyin`, numeric ratios/capital/profit fields,
`currency`, and legacy `'unknown'` columns). Note that `'unknown'` appears twice
in `info.columns`, so `info['unknown']` returns a 2-column `DataFrame`.

### 3. Financial reports by quarter (network required; Eastmoney primary)

```python
from cn_stock_src import financial_info

# Default: Eastmoney F10, falling back to Sina three-statement HTML on failure.
fin = financial_info('sh600000')
print(fin.attrs['source'], fin.index[:3].tolist())

# Direct Sina HTML backend (no Eastmoney call):
sina_fin = financial_info('sh600000', backend='sina_report', fallback=False)
print(sina_fin.attrs['source'], len(sina_fin))
```

### 4. Daily K-line (network required; Yahoo v8 primary with fallbacks)

`daily_k_line` is a generator; iterate over it or call `next(...)`:

```python
from cn_stock_src import daily_k_line

for k in daily_k_line('sh600000', 'sz000001'):
    # k.attrs['source'] is 'yahoo', 'sina', or 'tencent'
    print(k.attrs['source'], len(k), k.index[0], k.index[-1], k.columns.tolist())
```

To call one backend directly with backend-specific options:

```python
from cn_stock_src.sina import daily_k_line as sina_daily_k_line
from cn_stock_src.tencent import daily_k_line as tencent_daily_k_line
from cn_stock_src.yahoo import daily_k_line as yahoo_daily_k_line

sina_k = sina_daily_k_line('sh600000', datalen=6000, drop_zero_volume=False)
tc_k = tencent_daily_k_line('sh600000', count=640, max_pages=10)
yahoo_k = yahoo_daily_k_line('sh600000', fallback=True, use_tls_client=False)
```

### 5. TDX local binary files (offline; no network needed)

TDX expects files under `<root>/vipdoc/{sh,sz}/lday/*.day` and
`<root>/vipdoc/{sh,sz}/{fzline,minline}/*.{lc5,lc1}`. This snippet builds a tiny
synthetic `.day` file in a temporary folder and runs fully offline:

```python
import tempfile
from pathlib import Path
from struct import pack

from cn_stock_src import tdx

with tempfile.TemporaryDirectory() as root:
    lday = Path(root) / 'vipdoc' / 'sh' / 'lday'
    lday.mkdir(parents=True)
    # .day record layout 'IIIIIfII': date, open, high, low, close (cents), amount (float), volume, reserved
    (lday / 'sh600000.day').write_bytes(
        pack('IIIIIfII', 20261224, 1400, 1450, 1390, 1430, 123456.0, 50000, 0)
        + pack('IIIIIfII', 20261225, 1430, 1460, 1410, 1440, 234567.0, 60000, 0)
    )
    day_df = next(tdx(root).read_kline('sh600000'))
    print(day_df.index.tolist(), day_df.index.name, day_df.columns.name)
```

Expected output:

```text
[20261224, 20261225] date sh600000
```

## Data source status and architecture

Status verified **2026-12-25** (review remediation re-checked Sina and Eastmoney
on **2026-12-29**). Every adapter routes HTTP through a shared helper
(`cn_stock_src.cn_stock_base.request_text`) with explicit byte decoding
(`.content.decode(encoding, errors='replace')` or already-decoded `.text`),
browser User-Agent per adapter, bounded exponential backoff + jitter capped at
`max_backoff` on HTTP 429/5xx and connection/timeout errors (numeric
`Retry-After` clamped to `[0, max_backoff]`; NaN/invalid values use bounded
backoff), and no retry on non-429 4xx responses.

| Source | Role (default) | Endpoint / contract notes | `df.attrs['source']` |
| --- | --- | --- | --- |
| Sina realtime & company info | Realtime primary; company info only backend | `https://hq.sinajs.cn` HTTPS with browser UA + `Referer: https://finance.sina.com.cn` + GB18030; 43-field info payload parsed via 19-field prefix; sequential chunks of up to 100 symbols (no thread/process pool) | `'sina'` |
| Tencent realtime & qfq K-line | Realtime fallback; K-line 2nd fallback | `https://qt.gtimg.cn/q=` (GB18030) and `fqkline/get` (`qfq`); price-before-volume fields, lot ×100 → shares and amount ×10,000 → yuan conversions | `'tencent'` |
| Eastmoney F10 | Financial primary (`financial_info`) | `datacenter.eastmoney.com` (`MAINFINADATA`, `GINCOME` paginated) plus `emweb.securities.eastmoney.com` balance/cashflow endpoints using `hidctype` token and 5-date batches; yuan → 万元 conversion into legacy `(10**5)` columns (see unit notes below) | `'eastmoney'` |
| Sina daily K-line & three-statement HTML | K-line 1st fallback after Yahoo; financial fallback (`sina_report` / automatic when Eastmoney fails) | `CN_MarketData.getKLineData` (`scale=240`, `datalen=6000`, unadjusted prices, volume in shares); `vFD_BalanceSheet` / `vFD_ProfitStatement` / `vFD_CashFlow` HTML parsed with stdlib `HTMLParser` (GB18030, page unit label aware) | `'sina'` (K-line) / `'sina_report'` (financial) |
| Yahoo v8 chart | Daily K-line primary | `query2.finance.yahoo.com/v8/finance/chart/` with explicit `period1=0&period2=<now>&interval=1d` (never `range=max`); local timezone from `meta.gmtoffset`; real `adjClose` when reachable (non-mainland network / proxy) | `'yahoo'` |
| TDX local binary | Offline local files only | `.day` and `.lc5`/`.lc1` records are both 32-byte aligned (`calcsize == 32`); trailing partial bytes ignored with a warning; empty files return empty schema-stable frames; integer date/minute indexes | none (local data) |
| Netease (163) | **Legacy-only / offline fixtures and explicit opt-in** | Upstream endpoints are decommissioned/unavailable (502/connection failures verified 2026-12-24/25). **Never used as an automatic fallback.** Only offline legacy parsers/fixtures or explicit `backend='legacy'` are retained | none (legacy parser) |

## Backend selection, fallback and configuration

### Backend parameters, module defaults and environment override

- **Realtime facade**: `latest(...)` calls `cn_stock_src.sina.latest(..., fallback=True)`
  (Sina → Tencent). `NeteaseStock.latest` and `cn_stock_src.netease.latest` default
  to `backend='sina'` (same Sina → Tencent path) instead of contacting Netease.
- **Netease quote module default / env override**: when `backend=None`,
  `NeteaseStock` resolves `os.environ['CN_STOCK_NETEASE_BACKEND']` falling back to
  module constant `cn_stock_src.netease.DEFAULT_BACKEND` (`'sina'`). Accepted values
  are `'sina'` and `'legacy'`; anything else raises `ValueError` before network I/O.
  Setting `cn_stock_src.netease.DEFAULT_BACKEND = 'legacy'` changes the module
  default in-process. `backend='legacy'` explicitly opts into the retired Netease
  HTTP parser and is never selected by automatic fallback.
- **Financial reports**: `financial_info(index, backend=..., fallback=True)` and
  `NeteaseStockInfo.latest` accept `'eastmoney'` (default via module constant
  `cn_stock_src.netease.FINANCIAL_DEFAULT_BACKEND`), `'sina_report'`, or `'legacy'`.
  With `'eastmoney'` and `fallback=True` (default), fallback-eligible failures
  log a `WARNING` and fall back to `sina_report` (see fallback eligibility
  below). With `fallback=False`, failures raise immediately.
- **Daily K-line**: top-level `daily_k_line(*indices, **kwargs)` forwards kwargs to
  `yahoo.daily_k_line(index, fallback=True, drop_zero_volume=False, timeout=30,
  method=None, session=None, use_tls_client=False, use_cookie_crumb=False)`.
  With `fallback=True`, failure order is Yahoo → Sina unadjusted → Tencent qfq.
  Pass `fallback=False` to disable fallbacks (used when you specifically require
  Yahoo's native `adjClose` or want to test a single source).
- **Legacy URL configurability**: explicit legacy adapters read their URL template
  from class attribute `_BASE` (a format string with one `{}` placeholder), which
  callers/tests may override for a mirror or local server:
  `NeteaseStock._BASE`, `NeteaseStockInfo._BASE`, `SinaStock._BASE`,
  `SinaStockInfo._BASE`, `TencentStock._BASE`. Financial `eastmoney` / `sina_report`
  endpoint bases live in module constants `cn_stock_src.netease.eastmoney.EM_BASE`,
  `DC_URL`, and `cn_stock_src.netease.sina_report.STATEMENT_URLS`.

### Fallback toggle, warnings and provenance labels

`fallback=True` is the default for realtime quotes, K-line and financial reports
so domestic applications keep returning data when a primary source is blocked or
down. Fallback transitions are logged with `logging` at `WARNING` level naming the
failed stage and the next source. Automatic fallback is limited to
`CnStockGeoBlockError`, `CnStockHttpError` with status 403/429/5xx,
`requests.exceptions.RequestException` (connection/timeout errors),
`json.JSONDecodeError`, and `CnStockParseError` (a `ValueError` subclass);
`KeyError`, `TypeError`, plain `ValueError`, HTTP 400/401/404, and injected
callback exceptions propagate immediately. Empty results
fall back when `fallback=True` and raise when `fallback=False` at every stage.
Always inspect `df.attrs['source']` rather than assuming which backend served the
result:

| Data | Possible `df.attrs['source']` values |
| --- | --- |
| `latest(...)` | `'sina'` or `'tencent'` |
| `daily_k_line(...)` | `'yahoo'`, `'sina'`, or `'tencent'` |
| `financial_info(...)` | `'eastmoney'`, `'sina_report'`, or none (legacy Netease parser) |

### Transport and session injection (`method` / `session`)

All network adapters and facade functions accept `timeout` (default 30 s) and
injected transport objects for testing or custom proxy pools:

- `session=`: any `requests.Session`-like object exposing
  `.get(url, headers=..., timeout=...)`. Standard `requests.get` is used by
  default, which honors `HTTP_PROXY` / `HTTPS_PROXY` environment variables.
- `method=`: callable `(url, headers=None, timeout=None)` returning a response
  object with `.status_code`, `.content` (bytes) or `.text` (str), and optional
  `.headers`. The shared transport also accepts legacy one-argument
  `method(url)` callables and `.text`-only responses across all adapters and
  fallback stages; `headers`/`timeout` are passed only when the callback signature
  accepts them, and exceptions raised inside the callback are never retried with
  a different signature.

Offline `method` injection example (no network):

```python
from types import SimpleNamespace
from cn_stock_src.sina.sina_stock import SinaStock

# 32 comma-separated fields: price/open/prev-close/high/low then zeros up to index 29.
fields = ['浦发银行', '10.0', '10.1', '10.5', '10.6', '9.9'] + ['0'] * 24
fields.extend(['2026-12-25', '14:59:00'])
body = 'var hq_str_sh600000="' + ','.join(fields) + '";'

def fake_get(url, headers=None, timeout=None):
    raw = body.encode('gb18030')
    assert headers['Referer'] == 'https://finance.sina.com.cn'
    return SimpleNamespace(status_code=200, content=raw, headers={})

df = SinaStock.latest(('sh600000',), method=fake_get)
assert df.loc['sh600000', 'name'] == '浦发银行'
print(df.attrs['source'], df.loc['sh600000', 'price'])
```

To route Python traffic (including Yahoo v8) through a non-mainland network without
editing code, export standard proxy variables before running Python (use your own
proxy host and port; never commit credentials):

```bash
export HTTPS_PROXY=http://your-proxy-host:port
export HTTP_PROXY=http://your-proxy-host:port
```

Or pass a configured `requests.Session()` via `session=` (if setting
`session.proxies` explicitly, set `session.trust_env = False` so ambient environment
proxy settings do not override it).

## Field semantics and unit caveats

- **Realtime `close` vs `price`**: in `TRADE_DETAIL_COLUMNS` (and `df` from
  `latest()`), **`close` is previous close** (legacy `yestclose` semantics) and
  **`price` is current/last price**. `open`, `high`, `low`, `price` and bid/ask
  prices are in yuan. `volume` and bid/ask volumes are in **shares**; `amount` is in
  **yuan**. Sina maps field 3 (`price`) and field 2 (previous close) explicitly;
  Tencent maps field 3 to `price`, field 4 to `close`, and multiplies lot volumes
  by 100 and 10k-yuan turnover by 10,000. Tencent reads `high`/`low` from indices
  33/34 (price-before-volume layout). Unknown/suspended empty quotes are skipped
  (logged at INFO); malformed non-empty lines raise `ValueError` on Sina and are
  warned-and-skipped on Tencent.
- **Financial schema and NaN**: `financial_info` returns the legacy
  `NETEASE_STOCK_INFO_COLUMNS` contract (20 data columns, `'date'` removed from
  columns and used as an integer `YYYYMMDD` index sorted descending). Missing
  numeric cells are `NaN` in `float` columns; only `'name'` is text.
- **Financial units and legacy column names**: all `financial_info` backends
  return monetary values in **10,000 CNY (万元, 10^4 CNY)**. The historical
  `(10**5)` column suffix is an upstream naming typo and is retained unchanged
  for schema compatibility. Legacy Netease values keep their original scale.
- **Eastmoney mapping and scale**: monetary values reported by Eastmoney in
  yuan are divided by **10000**. `main business income(10**5)` maps total
  operating revenue (`TOTAL_OPERATE_INCOME`, fallback `TOTALOPERATEREVE`), not
  Netease's retired narrow main-business revenue. `main business profit(10**5)`
  is a **derived approximation**: `(TOTAL_OPERATE_INCOME - OPERATE_COST) / 10000`
  when `OPERATE_COST` is present, falling back to
  `(TOTAL_OPERATE_INCOME - TOTAL_OPERATE_COST) / 10000`, else `NaN`. EPS, BPS,
  per-share operating cash flow and weighted ROE are unscaled.
- **Sina `sina_report` scale and coverage difference**: Sina statement pages
  declare their unit on the page (`单位：万元` in verified captures). The parser
  converts monetary values to **10,000 CNY (万元)** — factor 1.0 for `万元`,
  0.0001 for `元` — so common monetary values use the same scale as Eastmoney
  and legacy Netease. EPS is natural yuan/share (`元/股`). `main business profit`, BPS, ROE
  (`net assets yield weighted (%)`), per-share operating cash flow and
  non-recurring-deducted net profit are not present in those three HTML statements
  and are intentionally left `NaN` (logged at INFO). `main business income` maps
  `营业总收入` (general) or `营业收入` (bank template); labels are matched by
  normalized label text, not row position.
- **K-line columns and `adjClose` approximations**: K-line DataFrames have 6 data
  columns `['open', 'high', 'low', 'close', 'volume', 'adjClose']` with ascending
  integer `date` (`YYYYMMDD`) index and `columns.name == index`. Native Yahoo v8
  supplies real corporate-action `adjClose` from the `adjclose` indicator (lookup
  by key name, never array position). Fallbacks approximate `adjClose`:
  **Sina sets `adjClose = close` on unadjusted prices** (corporate actions cause
  price gaps); **Tencent already returns forward-adjusted (`qfq`) OHLC prices and
  sets `adjClose = close`**. `adjClose` from Sina and Tencent therefore differs in
  adjustment basis from Yahoo's historical adjusted close. Volumes are in shares.
- **K-line history limits and `drop_zero_volume`**: Yahoo requests the full
  history (`period1=0` to now, ~6,300 daily bars for a 2001 listing). Sina defaults
  to `datalen=6000` most recent bars. Tencent paginates backward with `count=640`
  per page and `max_pages=10` by default — bounded to **at most ~6,400 bars**
  (fewer on short final pages; overlapping boundary dates deduplicated, sorted
  ascending). `drop_zero_volume=False` is the default everywhere and **keeps**
  zero-volume days (e.g. suspensions); pass `drop_zero_volume=True` to drop them.
- **Yahoo 403 geo-block vs TLS fingerprinting**: Yahoo Finance blocks mainland
  China exit IPs with an **HTTP 403 geographic block page** (detected by body
  markers and raised immediately as `CnStockGeoBlockError` without retries). This
  is **IP geolocation blocking, not TLS fingerprinting** — installing `yahoo-tls`
  and passing `use_tls_client=True` (`curl_cffi` Chrome impersonation) does **not**
  bypass a geographic block. What gives native Yahoo data and real `adjClose` is
  running Python's network traffic through a non-mainland exit (proxy env or a
  non-mainland `session` with working TLS handshakes; note `requests` uses its own
  TLS stack and some proxies have intermittent handshake issues). Meanwhile
  `fallback=True` (default) catches the geo-block and serves Sina or Tencent data
  with a warning and accurate `attrs['source']`. Passing `use_cookie_crumb=True`
  only helps **non-geographic** 401/403 responses (fetches `fc.yahoo.com` cookie
  and `/v1/test/getcrumb` and retries with the crumb at most once, reusing the same
  session); it is skipped on `CnStockGeoBlockError`.

## Testing, lint and release verification

Default pytest runs are **offline-only** (`addopts = "-m 'not live'"` in
`pyproject.toml`) and replay recorded fixtures (GB18030 quotes, 43-field company
info, Eastmoney/Sina financial payloads, Yahoo v8 JSON, Sina/Tencent K-line and
quote captures, TDX binaries):

```bash
ruff check .
python -m pytest -m "not live"
python -m build
```

Opt-in live smoke tests are marked `live`, collect cleanly with `pytest -m live`,
and **fail loudly** (never silently skip) when intentionally run and broken:

```bash
# Full live suite using ambient network settings (direct mainland IP checks Yahoo geo-block fallback):
pytest -m live

# Require native Yahoo v8 through a non-mainland proxy (fails if proxy cannot reach Yahoo):
CN_STOCK_TEST_PROXY=http://your-proxy-host:port pytest -m live test/test_live_sources.py -k yahoo
```

Live tests cover Sina quotes/company info, Eastmoney financials, TDX (synthetic or
`CN_STOCK_TEST_TDX_ROOT`), Yahoo v8 native vs geo-block fallback, K-line and
realtime quote fallback chains. See `test/test_live_sources.py` docstring for all
options.

CI (`.github/workflows/ci.yml`) runs on every push/PR:

- `test`: `ubuntu-latest`, Python 3.11 × pandas 2.2/3.1, Python 3.12 × pandas 2.2/3.1,
  Python 3.13 × pandas 2.2/3.1 (explicit `pandas>=2.2,<2.3` and `pandas>=3.1,<3.2`
  bounds), running `ruff check .` and offline pytest with
  `-W error::DeprecationWarning -W error::FutureWarning`.
- `build`: builds sdist + wheel, checks `LICENSE` inside the wheel, installs the
  wheel into a fresh virtual environment, verifies license metadata files and
  runs import/`TdxDataSource` smoke from outside the checkout.
- `live`: informational (`continue-on-error: true`), runs **only** on manual
  `workflow_dispatch`, never on push/PR, and requires no repository secrets.

### Manual live smoke record (2026-12-25)

Verified on Python 3.13.14 / pandas 3.1.2 / Windows x86_64 on **2026-12-25** (all
commands exited 0 with **6 passed, 0 skipped** unless noted):

- Ambient non-mainland proxy environment (`pytest -m live` / file-targeted):
  **6 passed** — Sina, Eastmoney, TDX and native Yahoo v8 (`source='yahoo'`) all live.
- Mainland direct network path (proxy env stripped, `HTTPS_PROXY`/`HTTP_PROXY` etc.
  unset): Yahoo v8 `fallback=False` raised `CnStockGeoBlockError` on HTTP 403 as
  expected; default `daily_k_line` logged fallback warnings and returned Sina data
  with `source='sina'`. Full live suite run without proxy env also passed 6/6
  (Yahoo test verified fallback labeling; Sina/Eastmoney/Tencent needed no proxy).
- Negative check with an unreachable `CN_STOCK_TEST_PROXY`: live Yahoo test failed
  with non-zero exit code (no silent skip), confirming fail-loud behavior.
- Subsequent re-runs on the same exit IP observed intermittent Tencent
  `fqkline/get` upstream WAF responses (HTTP 501) under rapid repeated probing;
  the K-line Tencent-fallback live test failed loudly (non-zero exit, no skip),
  while Sina fallback and the other live checks kept passing. This reflects
  upstream rate-limit/WAF protection rather than silent test skipping.
- Offline verification: monkeypatching `socket.socket.connect`, `connect_ex` and
  `socket.create_connection` to raise `OSError` still yielded **59 passed, 6
  deselected** — default tests make zero network connections.

### Post-review verification record (2026-12-29)

Verified on Python 3.13.14 / pandas 3.1.2 / Windows x86_64 after the upstream
review remediation:

- Offline: `.venv` `pytest -q -W error` -> **86 passed, 6 deselected, 81 subtests
  passed**; `ruff check .` clean; `python -m build` produced sdist and wheel and a
  fresh-venv wheel install passed import/facade smoke outside the checkout.
- Live spot-check (`pytest -o addopts="" -m live -v test/test_live_sources.py -k
  "test_sina_live_quotes_and_company_info or test_eastmoney_live_financial_info"`):
  **2 passed, 4 deselected** in 11.28s (Sina realtime/company info and Eastmoney
  financial info, both status 200; no environment-only proxy errors encountered).
- Live Eastmoney/Sina cross-check (`sh600519`, 2025-12-31 through 2026-09-30):
  `total assets(10**5)`, `main business income(10**5)` and `net margin(10**5)`
  matched within 0.004 万元 across all four overlapping periods (for example
  2026-09-30 total assets: Eastmoney `31,830,489.188` vs Sina `31,830,489.19`
  万元; `df.attrs['source']` was `'eastmoney'` and `'sina_report'`).

To report issues, visit:
https://github.com/jealous/cn_stock_src/issues

## License

The original project declared the BSD license in `setup.py` and PyPI metadata without
shipping a separate license file. This release records that declaration under the
BSD 3-Clause License; see [LICENSE](LICENSE) for the full text and copyright notice.
