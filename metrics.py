"""Closed-interval calculations. All source days are UTC. MYT has a fixed +08 offset."""
from datetime import date, datetime, timedelta, timezone
from math import isclose, isfinite
from statistics import mean, median

UTC = timezone.utc
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
DAYS = 28


def require(test, message):
    if not test:
        raise ValueError(message)


def number(value, minimum=0):
    require(not isinstance(value, bool), "boolean where a number was required")
    v = float(value)
    require(isfinite(v) and v >= minimum, "bad number or negative balance")
    return v


def iso(t):
    return t.astimezone(UTC).isoformat(timespec='seconds').replace('+00:00', 'Z')


def midnight(day):
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def change(new, old):
    return 100 * (new / old - 1) if old else None


def dates(rows, last, count, field):
    """Use an exact final date and a contiguous history. No padding gaps."""
    window = {}
    for row in rows:
        stamp = date.fromisoformat(row[field][:10])
        if last - (count-1)*DAY <= stamp <= last:
            require(stamp not in window, f'duplicate {stamp}')
            window[stamp] = row
    require(len(window) == count, f'need {count} closed days through {last}, got {len(window)}')
    return [window[k] for k in sorted(window)]


def network(data, last):
    days = dates(data['data'], last, 454, 'time')
    issues, price, hashes, revenue, fees, block_n = [], [], [], [], [], []
    for row in days:
        require(row['asset'] == 'btc', 'non-BTC row')
        qty = number(row['IssTotNtv'], 1e-12)
        usd = number(row['PriceUSD'], 1e-9)
        th = number(row['HashRate'], 1)
        fee = number(row['FeeTotNtv'])
        blocks = number(row['BlkCnt'], 1)
        require(blocks.is_integer(), 'non-integer block count')
        issue = number(row['IssTotUSD'], 1e-9)
        require(isclose(issue, usd * qty, rel_tol=.002), 'issuance value mismatch')
        price.append(usd)
        issues.append(issue)
        hashes.append(th / 1e6)   # TH/s to EH/s
        revenue.append((qty+fee) * usd / (th / 1000))  # USD per PH/s for this day
        fees.append(fee)
        block_n.append(int(blocks))
    puell = [issues[i] / mean(issues[i-364:i+1]) for i in range(364, len(days))]
    short = mean(hashes[-30:])
    long = mean(hashes[-60:])
    old_diff = mean(hashes[-31:-1]) - mean(hashes[-61:-1])
    hp7, hp30 = mean(revenue[-7:]), mean(revenue[-30:])
    return dict(day=str(last), blocks=block_n[-1], issued_btc=qty,
                issuance_usd=issues[-1], fees_btc=fees[-1], price_usd=price[-1],
                puell=puell[-1], puell_7d=mean(puell[-7:]),
                hashprice=revenue[-1], hashprice_7d=hp7, hashprice_30d=hp30,
                hashprice_gap_pct=change(hp7, hp30), hash_ehs_7d=mean(hashes[-7:]),
                hash_ehs_30d=short, hash_ehs_60d=long, ribbon_gap_pct=change(short, long),
                ribbon='below' if short < long else 'above' if short > long else 'equal',
                cross='up' if old_diff <= 0 < short-long else 'down' if old_diff >= 0 > short-long else None,
                trend={'start': str(last-89*DAY), 'puell':puell,
                       'hashprice':revenue[-90:], 'btc_usd':price[-90:]})


def difficulty(records, now):
    rows = sorted(records, key=lambda r: r[1])
    require(len(rows) >= 2, 'need two difficulty adjustments')
    prev, row = rows[-2:]
    t = datetime.fromtimestamp(row[0], UTC)
    require(t <= now and now - t < 28*DAY, 'difficulty update outside freshness limit')
    require(row[1] - prev[1] == 2016 and row[1] % 2016 == 0, 'missing adjustment')
    ratio = number(row[2], 1) / number(prev[2], 1)
    require(isclose(number(row[3]), ratio, rel_tol=1e-4), 'adjustment mismatch')
    return dict(time=iso(t), height=row[1], difficulty_t=row[2]/1e12, pct=(ratio-1)*100)


def chart_rows(payload, bucket):
    result = payload['result']
    require(not result.get('isError'), 'Kote rejected request')
    import json
    d = result.get('structuredContent') or json.loads(result['content'][0]['text'])
    require(d['id']=='miner-flows' and d['granularity']==bucket, 'wrong chart or interval')
    require(d.get('stale') is False and d.get('includesPartial') is False, 'Kote stale or partial')
    require(d.get('freshness',{}).get('state') in ('fresh',None), 'Kote freshness warning')
    return d['series']


def wallets(rows, last):
    days = dates(rows, last, 31, 't')
    reserve = [number(r['minerReserveBtc'], 1) for r in days]
    incoming = [number(r['minerInBtc']) for r in days]
    outgoing = [number(r['minerOutBtc']) for r in days]
    for i in range(1, len(days)):
        require(abs(reserve[i]-reserve[i-1] - (incoming[i]-outgoing[i])) < .01,
                'reserve and transfer totals disagree')
    baseline = median(outgoing[:-1])
    return dict(day=str(last), reserve_btc=reserve[-1], reserve_7d_change=reserve[-1]-reserve[-8],
                reserve_30d_change=reserve[-1]-reserve[0], inflow_btc=incoming[-1],
                outflow_btc=outgoing[-1], net_btc=incoming[-1]-outgoing[-1],
                outflow_prior_30d_median=baseline,
                outflow_ratio=outgoing[-1]/baseline if baseline else None)


def hourly_outflows(rows, day_rows, last):
    first = midnight(last-(DAYS-1)*DAY)
    buckets = {}
    for row in rows:
        t = datetime.fromisoformat(row['t'].replace('Z','+00:00'))
        require(t.tzinfo is not None and first <= t < first+DAYS*DAY and not t.minute % 5
                and not t.second and not t.microsecond and t not in buckets, 'misaligned or duplicate 5m row')
        buckets[t] = number(row['minerOutBtc'])
    require(len(buckets) == DAYS*288, f'incomplete 5m coverage ({len(buckets)} of {DAYS*288})')
    hourly = {first+i*HOUR:sum(buckets[first+i*HOUR+timedelta(minutes=m)]
              for m in range(0,60,5)) for i in range(DAYS*24)}
    for j, daily in enumerate(dates(day_rows,last,DAYS,'t')):
        total = sum(hourly[first+j*DAY+h*HOUR] for h in range(24))
        require(isclose(total, number(daily['minerOutBtc']), abs_tol=.01, rel_tol=1e-6),
                'hourly outflow does not reconcile with daily series')
    return hourly


def timing(hours):
    # One observation at each MYT clock hour for every complete UTC source day.
    groups = [[] for _ in range(24)]
    for t in sorted(hours):
        groups[(t.hour+8)%24].append(hours[t])
    require(all(len(g)==DAYS for g in groups), 'incomplete clock')
    all_medians = [median(g) for g in groups]
    def leaders(vals):
        return [i for i,v in enumerate(vals) if v==max(vals)] if max(vals)>0 else []
    blocks = [leaders([median(g[i:i+7]) for g in groups]) for i in range(0,DAYS,7)]
    return dict(start=str(min(hours).date()), end=str(max(hours).date()),
                bucket_count=len(hours)*12, median_btc=all_medians,
                lead_hours=leaders(all_medians), weekly_leaders=blocks)


def bars(payload, now):
    candles = {}
    for row in payload:
        t = datetime.fromtimestamp(row[0]/1000,UTC)
        if t+HOUR > now:
            continue
        require(t not in candles and not (t.minute or t.second or t.microsecond)
                and row[6]==row[0]+3599999, 'wrong Binance interval or duplicate')
        op,hi,lo,close = [number(v,1e-9) for v in row[1:5]]
        vol,buy = number(row[5]), number(row[9])
        require(lo <= min(op,close) <= max(op,close) <= hi and buy<=vol, 'invalid kline')
        candles[t]=(op,hi,lo,close,vol,buy)
    return candles


def market(candles, now):
    end = now.replace(hour=(now.hour//4)*4,minute=0,second=0,microsecond=0)
    times = [end-i*HOUR for i in range(8*24,0,-1)]
    require(all(t in candles for t in times), 'missing closed Binance hours')
    seq = [candles[t] for t in times]
    def measure(n):
        chunk = seq[-n:]
        total = sum(r[4] for r in chunk)
        buys = sum(r[5] for r in chunk)
        require(total > 0,'no observed volume')
        return dict(return_pct=change(chunk[-1][3],chunk[0][0]),
                    taker_delta_btc=2*buys-total, taker_buy_pct=100*buys/total)
    low = min(r[2] for r in seq[:-24])
    close = seq[-1][3]
    return dict(end=iso(end), close_usdt=close, prior_week_low=low,
                support='below' if close < low else 'reclaimed' if min(r[2] for r in seq[-24:]) < low
                else 'held', h4=measure(4), h24=measure(24))


def response(hours, candles):
    """Follow large transfers for four closed hours and match against ordinary hours."""
    stop = max(hours)+HOUR
    ts = sorted(hours)
    spikes, others = [], {i:[] for i in range(24)}
    for t in ts[7*24:]:
        if t+5*HOUR > stop:
            continue
        norm = median(hours[t-i*DAY] for i in range(1,8))
        if norm <= 0:
            continue
        # Nearest-rank 90th percentile of 168 preceding hourly values, excluding t.
        high = sorted(hours[t-i*HOUR] for i in range(1,169))[151]
        require(all(t+i*HOUR in candles for i in range(1,5)), 'matched Binance history has gaps')
        ret = change(candles[t+4*HOUR][3], candles[t+HOUR][0])
        if hours[t] >= max(2*norm,high):
            spikes.append((t,ret))
        else:
            others[t.hour].append((t,ret))
    events, controls = [], []
    next_free = ts[0]
    for t,ret in spikes:
        if t < next_free:
            continue
        # Only disjoint event windows. Controls can be reused across events.
        events.append(ret)
        next_free = t+4*HOUR
        baseline = [r for _,r in others[t.hour]]
        if baseline:
            controls.append(median(baseline))
    return dict(events=len(events),median_4h_pct=median(events) if events else None,
                negative=sum(x<0 for x in events),matched=len(controls),
                comparison_median_pct=median(controls) if controls and len(controls)==len(events) else None)
