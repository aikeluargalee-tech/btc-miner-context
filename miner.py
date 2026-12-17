"""Build a read-only BTC miner research dashboard. Python 3.11+, standard library."""
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import metrics as m

ROOT = Path(__file__).resolve().parent
AGENT = 'BTC-Miner-Context/1.0 (+https://github.com/aikeluargalee-tech/btc-miner-context)'
CIKS = {'MARA': '0001507605', 'CLSK': '0000827876', 'RIOT': '0001167419', 'IREN': '0001878848'}
CONTACT = os.getenv('SEC_USER_AGENT', '').strip()
FORMS = ('8-K','10-K','10-Q','6-K','20-F','8-K/A','10-K/A','10-Q/A')
CHART = 'https://kotecharts.com/c/miner-flows'
SOURCES = {
    'network': 'https://community.coinmetrics.io/',
    'difficulty': 'https://mempool.space/mining',
    'wallets': CHART, 'clock': CHART,
    'spot': 'https://www.binance.com/en/trade/BTC_USDT?type=spot',
    'sec': 'https://www.sec.gov/edgar/search/'
}
REQUIRED = ('network', 'difficulty', 'wallets', 'spot')


def fetch(url, payload=None, agent=AGENT, *, page=False):
    headers = {'User-Agent': agent, 'Accept': 'text/html' if page else 'application/json'}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        headers.update({'Content-Type':'application/json', 'Accept':'application/json, text/event-stream'})
    for attempt in range(2):
        try:
            with urlopen(Request(url, data=body, headers=headers), timeout=25) as resp:
                raw = resp.read(6_000_001)
            m.require(len(raw)<=6_000_000, 'source larger than expected')
            if page:
                return raw.decode('utf-8')
            if raw.startswith((b'event:', b'data:')):
                raw = next(line[5:] for line in raw.splitlines() if line.startswith(b'data:'))
            return json.loads(raw)
        except (URLError, TimeoutError, ConnectionError) as error:
            if attempt or (isinstance(error, HTTPError) and error.code < 500):
                raise
            time.sleep(2)


def chart(start, end, bucket):
    args = {'id':'miner-flows', 'from': str(start), 'to': str(end), 'granularity':bucket,
            'includePartial':False, 'maxPoints':2000}
    if bucket == '5m':
        args['from'] += 'T00:00:00Z'
        args['to'] += 'T23:59:59Z'
    data = fetch('https://kotecharts.com/api/v1/mcp', {
        'jsonrpc':'2.0', 'id':1, 'method':'tools/call',
        'params':{'name':'get_chart','arguments':args}})
    return m.chart_rows(data,bucket)


def network(last):
    url = ('https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc'
           '&metrics=PriceUSD,BlkCnt,HashRate,IssTotNtv,FeeTotNtv,IssTotUSD'
           f'&start_time={last-453*m.DAY}&end_time={last}&page_size=1000')
    return m.network(fetch(url),last)


def difficulty(now):
    return m.difficulty(fetch('https://mempool.space/api/v1/mining/difficulty-adjustments/1y'),now)


def spot(now):
    for host in ['data-api.binance.vision','api.binance.com']:
        try:
            rows = fetch(f'https://{host}/api/v3/klines?symbol=BTCUSDT&interval=1h&limit=800')
            candles = m.bars(rows, now)
            return m.market(candles,now), candles
        except (OSError, ValueError, IndexError, KeyError, TypeError):
            if host == 'api.binance.com':
                raise


def edgar(ticker, now):
    cik = CIKS[ticker]
    d = fetch(f'https://data.sec.gov/submissions/CIK{cik}.json',agent=CONTACT)
    m.require(int(d['cik']) == int(cik), 'wrong issuer')
    recent = d['filings']['recent']
    records = []
    for form, stamp, acc in zip(*(recent[k] for k in ['form','filingDate','accessionNumber']), strict=True):
        if form not in FORMS:
            continue
        m.require(re.fullmatch(r'\d{10}-\d\d-\d{6}', acc) and date.fromisoformat(stamp) <= now.date(),
                  'invalid filing reference')
        src = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}/{acc}-index.htm"
        records.append(dict(ticker=ticker, published=stamp, form=form, source=src, via='SEC EDGAR'))
    m.require(records,'no eligible SEC filing returned')
    return max(records,key=lambda r:r['published'])


def listed_filing(ticker, now, page):
    """Extract only validated SEC accession IDs, filing forms and publication dates."""
    cik = int(CIKS[ticker])
    entries = re.findall(
        rf'<a\s+href="https://www\.sec\.gov/Archives/edgar/data/{cik}/(\d{{18}})/[A-Za-z0-9_.-]+"[^>]*>(.*?)</a>',
        page, flags=re.S)
    rows = []
    for accession, body in entries:
        form = re.search(r'<span\b[^>]*>\s*([0-9A-Z/-]+)\s*</span>', body)
        stamp = re.search(r'<time\b[^>]*datetime="(\d{4}-\d{2}-\d{2})"', body, flags=re.I)
        if not form or not stamp or form[1] not in FORMS:
            continue
        when = date.fromisoformat(stamp[1])
        if when > now.date() or accession[10:12] != stamp[1][2:4]:
            continue
        ref = accession[:10]+'-'+accession[10:12]+'-'+accession[12:]
        # Construct links ourselves so an upstream URL can never select another domain.
        src = f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{ref}-index.htm'
        rows.append(dict(ticker=ticker, published=stamp[1], form=form[1], source=src, via='Aries'))
    m.require(rows,'no eligible issuer filing in index')
    return max(rows,key=lambda r:r['published'])


def filings(ticker, now):
    if CONTACT:
        try:
            return edgar(ticker, now)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            print(f'{ticker} · EDGAR {error_name(exc)}. Checking the public index.',file=sys.stderr)
    page = fetch(f'https://landingpage.aries.com/us/en/stocks/{ticker}/filings', page=True)
    return listed_filing(ticker, now, page)


def disclosures(now, path=ROOT/'sales.json'):
    rows = json.loads(path.read_text(encoding='utf-8'))
    seen = set()
    for r in rows:
        p = tuple(date.fromisoformat(r[k]) for k in ('start','end','published'))
        m.require(p[0]<=p[1]<=p[2]<=now.date(),'invalid disclosure dates')
        key = (r['ticker'],p[0],p[1])
        m.require(key not in seen and r['ticker'] in CIKS, 'duplicate or unsupported issuer')
        seen.add(key)
        url = urlsplit(r['source'])
        m.require(url.scheme=='https' and url.netloc in
                  ('ir.mara.com','investors.cleanspark.com','www.sec.gov','www.riotplatforms.com','iren.com'),
                  'use an approved issuer or EDGAR link')
        m.number(r['produced'])
        sold = m.number(r['sold'])
        parts = [m.number(r[k]) for k in ('spot','calls','basis') if r[k] is not None]
        m.require(sum(parts) <= sold+1e-8, 'subcategories exceed total BTC sold')
        m.require(len(parts)<3 or abs(sum(parts)-sold)<1e-8, 'sales do not add up')
        r['unsplit'] = round(sold-sum(parts),8)
    return sorted(rows,key=lambda r:r['published'],reverse=True)


def error_name(e):
    # Never publish arbitrary server responses, URLs with credentials, or environment variables.
    if isinstance(e, HTTPError):
        return f'HTTP {e.code}'
    if isinstance(e, (TimeoutError, URLError, ConnectionError)):
        return 'Connection or timeout'
    return 'Source validation failed'


def assess(report):
    missing = [k for k in REQUIRED if not report.get(k)]
    if missing:
        return {'status':'INCOMPLETE','title':'Assessment paused',
                'detail':'Missing inputs · '+', '.join(missing)}
    n, w, p = (report[k] for k in ('network','wallets','spot'))
    squeezed = n['puell_7d'] < 1 and n['hashprice_gap_pct'] < 0
    slowing = n['ribbon_gap_pct'] < 0
    if squeezed and slowing:
        title = 'Revenue pressure and lower hashrate'
    elif squeezed:
        title = 'Miner revenue is under pressure'
    elif n['puell_7d'] >= 1 and n['hashprice_gap_pct'] >= 0 and not slowing:
        title = 'Miner economics are holding up'
    else:
        title = 'Miner conditions are mixed'
    ratio = w['outflow_ratio']
    volume = (f"Wallet outflows were {ratio:.2f}× their 30-day median."
              if ratio is not None else 'No usable outflow baseline.')
    delta = p['h24']['taker_delta_btc']
    side = 'Sellers led' if delta < 0 else 'Buyers led' if delta > 0 else 'Buyers and sellers were even'
    level = {'held':'held at or above','below':'closed below','reclaimed':'recovered to or above'}[p['support']]
    return {'status':'AVAILABLE','title':title,
            'detail': f"{volume} {side} on Binance spot over 24 hours. BTC {level} the prior week’s low."}


def collect(now):
    last = now.date() - m.DAY
    end = now.replace(hour=now.hour//4*4,minute=0,second=0,microsecond=0)
    expiry = min(now+6*m.HOUR, end+6*m.HOUR, m.midnight(last)+m.DAY+30*m.HOUR)
    report = dict(schema='1.0',generated_at=m.iso(now),expires_at=m.iso(expiry),as_of=str(last),
                  sources=SOURCES, sales=disclosures(now), filings=[],errors={},
                  sales_scope='Selected historical disclosures. Current miner spot sales unknown.')
    tasks = {'network': (network,last), 'difficulty': (difficulty,now), 'spot': (spot,now),
             'wallets': (chart,last-30*m.DAY,last,'day')}
    first = last - (m.DAYS-1)*m.DAY
    pieces = []
    for j in range(0,m.DAYS,6):
        key = f'window_{j}'
        pieces.append(key)
        tasks[key] = (chart,first+j*m.DAY,min(last,first+(j+5)*m.DAY),'5m')
    for ticker in CIKS:
        tasks[ticker] = (filings,ticker,now)
    results = {}
    def failure(key, exc):
        which = 'clock' if key in pieces else key
        report['errors'][which] = error_name(exc)
        print(f'{key} failed ({type(exc).__name__}) · {error_name(exc)}',file=sys.stderr)
        if type(exc) is ValueError and str(exc).startswith(('need ', 'incomplete ', 'missing ', 'reserve ', 'hourly ')):
            print(str(exc)[:120],file=sys.stderr)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(*job):key for key,job in tasks.items()}
        for f in as_completed(futures):
            key = futures[f]
            try:
                results[key] = f.result()
            except Exception as exc:
                failure(key,exc)
    for key in ('network','difficulty'):
        if key in results:
            report[key] = results[key]
    if 'spot' in results:
        report['spot'],candles = results['spot']
    for ticker in CIKS:
        if ticker in results:
            report['filings'].append(results[ticker])
    if 'wallets' in results:
        daily = results['wallets']
        try:
            report['wallets'] = m.wallets(daily,last)
        except Exception as exc:
            failure('wallets',exc)
    if 'wallets' in report and all(k in results for k in pieces):
        try:
            hours = m.hourly_outflows([r for k in pieces for r in results[k]],daily,last)
            report['clock'] = m.timing(hours)
        except Exception as exc:
            failure('clock',exc)
        if 'spot' in report and 'clock' in report:
            try:
                report['study'] = m.response(hours,candles)
            except Exception as exc:
                failure('study',exc)
    report['assessment'] = assess(report)
    return report


def health(report):
    # A health check only. Do not distribute the providers' time series via a data API.
    return {**{k:report[k] for k in ('schema','generated_at','expires_at','as_of','errors')},
            'status':report['assessment']['status'],
            'available':{k:k in report for k in (*REQUIRED,'clock','study')},
            'filings_checked':len(report['filings']),
            'filing_indexes':sorted({r['via'] for r in report['filings']}),
            'confirmed_current_sales_btc':None}


def render(report, output=ROOT/'public'):
    output.mkdir(parents=True,exist_ok=True)
    template = (ROOT/'dashboard.html').read_text(encoding='utf-8')
    token = '__SNAPSHOT_JSON__'
    m.require(template.count(token)==1,'missing or duplicate snapshot tag')
    data = json.dumps(report, ensure_ascii=False, allow_nan=False, separators=(',',':')).replace('<','\\u003c')
    (output/'index.html').write_text(template.replace(token,data),encoding='utf-8')
    (output/'miner_context.json').write_text(json.dumps(health(report),indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    snap = collect(datetime.now(m.UTC))
    render(snap)
    print(json.dumps(health(snap),indent=2))
    if snap['assessment']['status']!='AVAILABLE':
        print('::warning::Assessment paused. Check source status on the dashboard.')
