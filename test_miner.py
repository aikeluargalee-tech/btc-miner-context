"""Offline regression tests. All market data in these tests is synthetic."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import metrics as m
import miner

NOW = datetime(2027,1,2,10,25,tzinfo=m.UTC)
LAST = NOW.date()-m.DAY
START = m.midnight(LAST-27*m.DAY)


def issue_rows():
    return [dict(asset='btc',time=str(LAST-j*m.DAY),PriceUSD='50000',
                 IssTotNtv='450',IssTotUSD='22500000',FeeTotNtv='5',BlkCnt='144',
                 HashRate='1000000000') for j in range(453,-1,-1)]


def day_rows():
    return [{'t':str(LAST-i*m.DAY),'minerReserveBtc':100000+i*288,
             'minerInBtc':0, 'minerOutBtc':288} for i in range(30,-1,-1)]


def tiny_rows():
    return [dict(t=m.iso(START+i*timedelta(minutes=5)), minerOutBtc=1)
            for i in range(28*288)]


def bars():
    base=NOW.replace(minute=0,second=0)
    return [[ts,100,105,98,104,20,ts+3599999,0,0,8]
            for ts in [int((base-i*m.HOUR).timestamp())*1000 for i in range(799,-1,-1)]]


class Computation(unittest.TestCase):
    def test_puell_window_includes_latest_excludes_fees(self):
        rows=issue_rows()
        rows[-366].update(IssTotUSD='45000000',PriceUSD='100000')
        rows[-1].update(IssTotUSD='11250000',PriceUSD='25000',FeeTotNtv=55)
        n=m.network({'data':rows},LAST)
        self.assertAlmostEqual(n['puell'],365/729)
        self.assertEqual(len(n['trend']['puell']),90)
        self.assertAlmostEqual(n['hashprice'],505*25000/1_000_000)
        self.assertEqual(n['hash_ehs_7d'],1000)

    def test_gap_or_duplicate_fails_closed(self):
        rows=issue_rows()
        for invalid in (rows[:-1],rows[1:],rows+[rows[-1]]):
            with self.assertRaises(ValueError):
                m.network({'data':invalid},LAST)

    def test_invalid_number(self):
        for value in [False,'NaN','inf',-1]:
            with self.assertRaises(ValueError):
                m.number(value)

    def test_difficulty(self):
        t=int(NOW.timestamp())
        data=[[t-120,4032,90,.9],[t-1200000,2016,100,1]]
        self.assertAlmostEqual(m.difficulty(data,NOW)['pct'],-10)
        with self.assertRaises(ValueError):
            m.difficulty(data,NOW+29*m.DAY)

    def test_stale_partial_and_wrong_bucket(self):
        src={'id':'miner-flows','granularity':'day','series':[],'stale':False,'includesPartial':False}
        for change in [{'stale':True},{'includesPartial':True},{'granularity':'5m'}]:
            with self.assertRaises(ValueError):
                m.chart_rows({'result':{'structuredContent':dict(src,**change)}},'day')

    def test_reserves_and_reconciliation(self):
        rows=day_rows()
        data=m.wallets(rows,LAST)
        self.assertEqual(data['reserve_7d_change'],-7*288)
        self.assertEqual(data['outflow_ratio'],1)
        rows[-1]['minerReserveBtc']+=1
        with self.assertRaises(ValueError):
            m.wallets(rows,LAST)

    def test_myt_rollover_and_all_hours(self):
        h=m.hourly_outflows(tiny_rows(),day_rows(),LAST)
        self.assertEqual(len(h),672)
        for t in h:
            if t.hour==16:
                h[t]=100
        profile=m.timing(h)
        self.assertEqual(profile['lead_hours'],[0])
        self.assertEqual(profile['weekly_leaders'],[[0]]*4)

    def test_missing_duplicate_and_different_daily_total(self):
        rows=tiny_rows()
        for invalid in [rows[1:],rows+[rows[-1]],rows[:-1]+[dict(rows[-1],minerOutBtc=2)]]:
            with self.assertRaises(ValueError):
                m.hourly_outflows(invalid,day_rows(),LAST)

    def test_only_closed_aligned_spot_data(self):
        candles=m.bars(bars(),NOW)
        self.assertEqual(len(candles),799)
        market=m.market(candles,NOW)
        self.assertEqual(market['end'],'2027-01-02T08:00:00Z')
        self.assertEqual(market['h24']['taker_delta_btc'],-96)
        self.assertAlmostEqual(market['h4']['return_pct'],4)
        del candles[NOW.replace(hour=7,minute=0)]
        with self.assertRaises(ValueError):
            m.market(candles,NOW)

    def test_event_uses_next_open_disjoint_windows_and_no_future_tail(self):
        hours={START+i*m.HOUR:10 for i in range(672)}
        candles={k:(100,100,100,100,10,5) for k in hours}
        event=START+7*m.DAY
        hours[event]=hours[event+m.HOUR]=hours[max(hours)]=100
        candles[event]=(100,200,100,200,20,8)
        candles[event+4*m.HOUR]=(100,100,90,90,10,5)
        s=m.response(hours,candles)
        self.assertEqual((s['events'],s['negative'],s['matched']),(1,1,1))
        self.assertAlmostEqual(s['median_4h_pct'],-10)
        self.assertEqual(s['comparison_median_pct'],0)

    def test_no_events(self):
        hours={START+i*m.HOUR:1 for i in range(672)}
        candles={k:(1,1,1,1,1,1) for k in hours}
        self.assertIsNone(m.response(hours,candles)['median_4h_pct'])

    def test_disclosure_breakdown(self):
        rows=miner.disclosures(NOW)
        r=next(r for r in rows if r['ticker']=='CLSK' and r['end']=='2026-09-30')
        self.assertEqual((r['sold'],r['spot'],r['calls'],r['unsplit']),(702,2,700,0))
        self.assertIsNone(next(r for r in rows if r['ticker']=='MARA')['spot'])
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'sales.json'
            path.write_text(json.dumps([dict(r,spot=999)]))
            with self.assertRaises(ValueError):
                miner.disclosures(NOW,path)

    @patch('miner.fetch',side_effect=TimeoutError('private error'))
    def test_outage_and_render_safety(self,_):
        with contextlib.redirect_stderr(io.StringIO()):
            data=miner.collect(NOW)
        state=miner.health(data)
        self.assertEqual(state['status'],'INCOMPLETE')
        self.assertFalse(any(state['available'].values()))
        self.assertIsNone(state['confirmed_current_sales_btc'])
        self.assertNotIn('private error',json.dumps(data))
        data['sales'][0]['note']='</script><script>bad()</script>'
        with tempfile.TemporaryDirectory() as td:
            miner.render(data,Path(td))
            text=(Path(td)/'index.html').read_text(encoding='utf-8')
            self.assertNotIn('<script>bad()',text)
            self.assertNotIn('__SNAPSHOT_JSON__',text)
            self.assertEqual(json.loads((Path(td)/'miner_context.json').read_text()),state)

    def test_public_filing_index(self):
        html = ('<a href="https://www.sec.gov/Archives/edgar/data/1507605/000095014226003169/report.htm">'
                '<span>8-K</span><time dateTime="2026-11-30">Nov 30, 2026</time></a>')
        row = miner.listed_filing('MARA', NOW, html)
        self.assertEqual((row['form'],row['published'],row['via']),('8-K','2026-11-30','Aries'))
        self.assertTrue(row['source'].endswith('/0000950142-26-003169-index.htm'))
        for bad in [html.replace('www.sec.gov','untrusted.invalid'), html.replace('1507605','1167419'),
                    html.replace('2026-','2028-'),html.replace('8-K','S-3')]:
            with self.assertRaises(ValueError):
                miner.listed_filing('MARA',NOW,bad)

    @patch('miner.CONTACT','synthetic test agent')
    @patch('miner.fetch')
    def test_all_sources(self,fetch):
        def fake(url,payload=None,agent=None):
            if 'coinmetrics' in url:
                return {'data':issue_rows()}
            if 'mempool' in url:
                t=int(NOW.timestamp())
                return [[t-500,2016,100,1],[t-5,4032,105,1.05]]
            if 'binance' in url:
                return bars()
            if 'sec.gov' in url:
                return {'cik':url.split('CIK')[1][:10],'filings':{'recent':{
                    'filingDate':['2026-12-15'],'form':['8-K'],'accessionNumber':['0001104659-26-123456']}}}
            args=payload['params']['arguments']
            if args['granularity']=='day':
                rows=day_rows()
            else:
                rows=[r for r in tiny_rows() if args['from']<=r['t']<=args['to']]
            return {'result':{'structuredContent':dict(args,stale=False,includesPartial=False,series=rows)}}
        fetch.side_effect=fake
        data=miner.collect(NOW)
        self.assertEqual(data['errors'],{})
        self.assertEqual(data['clock']['bucket_count'],8064)
        self.assertEqual(miner.health(data)['status'],'AVAILABLE')
        del data['wallets']
        self.assertEqual(miner.assess(data)['status'],'INCOMPLETE')


if __name__=='__main__':
    unittest.main()
