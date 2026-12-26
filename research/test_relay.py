"""Authenticated ingestion, recovery and read-only failure paths with isolated databases."""
import base64
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
import os
import tempfile
import unittest

import app
from backend import relay as r, observatory as obs, history_db as hist, enrichment
from research.collect import ROOT,TZ,now
from research.test_workbench import _synthetic_fixture


class Relay(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=ROOT/'research')
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for module,name,path in [(obs,'DB','obs'),(hist,'HISTORY_DB','archive'),(r,'KEY','sender')]:
            self.enterContext(patch.object(module,name,self.root/path))
        self.enterContext(patch.dict(os.environ,{'RENDER':'true','APP_PASSWORD':'test','SQ_SKIP_HYDRATE':'1',r.VERIFY:r.pair()}))
        self.key=r.Ed25519PrivateKey.from_private_bytes(r.KEY.read_bytes())
        self.client=app.app.test_client()
        self.auth={'Authorization':'Basic '+base64.b64encode(b'local:test').decode()}
        self.m=_synthetic_fixture()
        self.m['matchDate']=self.m['businessDate']=(datetime.now(TZ).date()+timedelta(days=1)).isoformat()
        for pool in r.KEYS:
            self.m[pool].update(updateDate=now()[:10],updateTime=now()[11:19])
        self.value={'matchInfoList':[{'subMatchList':[self.m]}]}

    def send(self,kind,blob,headers=None):
        return self.client.post('/api/research-sync/'+kind,data=blob,
                                headers=headers or r.signed(self.key,kind,blob))

    def page(self):
        resp=self.client.get('/api/dashboard?refresh=1',headers=self.auth)
        self.assertEqual(resp.status_code,200)
        return resp.json

    def test_auth_and_replay(self):
        self.assertEqual(self.send('check',b'',self.auth).status_code,403)
        h=r.signed(self.key,'check',b'')
        self.assertEqual(self.send('check',b'x',h).status_code,403)
        self.assertEqual(self.send('history',b'',h).status_code,403)
        self.assertEqual(self.send('check',b'',h).status_code,200)
        self.assertEqual(self.send('check',b'',h).status_code,403)
        with patch('time.time_ns',return_value=1000000000000000000):
            old=r.signed(self.key,'check',b'')
        self.assertEqual(self.send('check',b'',old).status_code,403)
        self.assertEqual(self.client.get('/api/dashboard').status_code,401)

    def test_offline_is_not_capture(self):
        d=self.page()
        self.assertIsNone(d['meta']['last_update_time'])
        self.assertEqual(d['matches'],[])
        self.assertIn('等待',d['meta']['reason'])
        self.assertEqual(d['decision']['days'],{})

    def test_no_private_fields_or_cloud_ledger(self):
        self.m.update(secret='never-send',evidence='never-send')
        self.m['had']['note']='never-send'
        self.m['poolList'][0]['receipt']='never-send'
        self.assertNotIn(b'never-send',r.encode(r.calendar(self.value)))
        self.assertEqual(self.client.get('/api/personal',headers=self.auth).status_code,403)
        for path in ('/api/tickets','/api/config','/api/personal','/api/match/123/evidence'):
            self.assertEqual(self.client.post(path,json={},headers=self.auth).status_code,403)

    def test_stale_and_missing_archive(self):
        stale=(datetime.now(TZ)-timedelta(hours=19)).isoformat()
        self.assertEqual(self.send('calendar',r.encode(dict(value=self.value,at=stale))).status_code,422)
        self.assertEqual(self.send('calendar',r.encode(dict(value=self.value,at=now()))).status_code,200)
        d=self.page()
        self.assertEqual(len(d['matches']),1)
        self.assertEqual(d['meta']['status'],'本机同步')
        self.assertIsNone(d['decision']['days'][self.m['businessDate']]['pick'])
        snap=(datetime.now(TZ)-timedelta(minutes=25)).isoformat()
        with closing(obs.connect()) as db,db:
            db.execute('update feeds set at=?',(snap,))
        self.assertEqual(self.page()['meta']['status'],'云端快照')
        with closing(obs.connect()) as db,db:
            db.execute('update feeds set at=?',(stale,))
        self.assertEqual(self.page()['meta']['status'],'离线')

    def test_empty_vs_duplicate(self):
        self.assertEqual(self.send('calendar',r.encode(dict(value={'matchInfoList':[]},at=now()))).status_code,200)
        self.assertIn('没有发布',self.page()['meta']['reason'])
        self.value['matchInfoList'][0]['subMatchList'].append(self.m)
        self.assertEqual(self.send('calendar',r.encode(dict(value=self.value,at=now()))).status_code,422)

    def test_real_archive_roundtrip(self):
        source=ROOT/'data/history_5y.sqlite3'
        if not source.is_file():
            self.skipTest('local history not bundled with public code')
        digest,blob=r.export_history(source)
        self.assertLess(len(blob),4*1024*1024)
        for run in range(2):
            with patch.object(hist,'HISTORY_DB',self.root/('h'+str(run))),patch.object(obs,'DB',self.root/('d'+str(run))):
                self.assertIsNone(self.send('check',b'').json['digest'])
                result=self.send('history',blob).json
                self.assertEqual(result['digest'],digest)
                self.assertGreaterEqual(result['archive']['completed_with_had'],20000)
                self.assertEqual(self.send('history',blob).json['archive'],result['archive'])
                resp=self.send('calendar',r.encode(dict(value=self.value,at=now())))
                self.assertEqual(resp.json['fused'],1)
                d=self.page()
                self.assertEqual(d['meta']['status'],'本机同步')
                self.assertIn('fusion',d['matches'][0])
                self.assertEqual(self.send('history',b'not compressed').status_code,422)

    def test_no_cron_post_on_timeout(self):
        from backend import cloud_cron_sync as cron
        key=base64.b64encode(self.key.private_bytes_raw()).decode()
        with patch.object(cron.requests,"get",side_effect=TimeoutError),patch.object(cron.requests,"post") as send:
            with self.assertRaises(TimeoutError):
                cron.sync_once(dict(SQ_RELAY_PRIVATE_KEY=key))
            send.assert_not_called()

    def test_cron_signed_round_trip(self):
        from backend import cloud_cron_sync as cron
        from unittest.mock import Mock
        secret=base64.b64encode(self.key.private_bytes_raw()).decode()
        self.assertEqual(cron.sync_once({}),"skipped")
        with self.assertRaises(ValueError):
            cron.sync_once(dict(SQ_RELAY_PRIVATE_KEY=secret,SQ_RELAY_DEST="http://invalid"))
        calls=[]
        def fetch(client,path,params,timeout=4):
            calls.append(path)
            if "Calculator" in path:
                return self.value
            if "Fixed" in path:
                return dict(oddsHistory=dict(hadList=[self.m["had"]]))
            return {}
        def post(url,data,headers,**kwargs):
            self.assertFalse(kwargs["allow_redirects"])
            self.assertNotIn(secret.encode(),data)
            self.assertNotIn(b"never-send",data)
            response=self.send("calendar",data,headers)
            self.assertEqual(response.status_code,200)
            return Mock(status_code=200,json=lambda:response.json)
        with patch.object(cron.Stateless,"_get_json",fetch),patch.object(cron.requests,"post",post):
            self.assertEqual(cron.sync_once(dict(SQ_RELAY_PRIVATE_KEY=secret)),"confirmed 1")
        self.assertEqual(len(set(calls)),5)

    def test_cold_boot_seed_hydration_and_enrichment(self):
        if not enrichment.SEED_5Y.is_file() or not enrichment.SEED_LIVE.is_file():
            self.skipTest('bootstrap seeds not yet generated')
        res=enrichment.hydrate_seed_if_empty()
        self.assertTrue(res['hydrated_5y'])
        self.assertTrue(res['hydrated_live'])
        self.assertLess(enrichment.SEED_5Y.stat().st_size,1100000)
        with closing(hist.connect_history()) as cx:
            self.assertEqual(cx.execute("select count(*) from matches_5y where outcome is not null and mkt_h is not null and (ht_home is null or ht_away is null)").fetchone()[0],0)
        hz=self.client.get('/healthz?detail=1').json
        self.assertGreaterEqual(hz['archive_5y']['completed_with_had'],20000)
        self.assertGreaterEqual(hz['enriched_matches'],1)
        # Also verify relayed enriched details populate fundamentals
        det={
            'odds_history':{'hadList':[{'h':'1.55','d':'3.95','a':'5.10','updateDate':now()[:10],'updateTime':'08:00:00'}]},
            'feature':{'goalAvg':{'homeGoalAvgCnt':2.2,'awayGoalAvgCnt':0.9},'lossGoalAvg':{'homeLossGoalAvgCnt':0.8,'awayLossGoalAvgCnt':1.7}},
            'tables':{'tables':[{'sportteryTeamId':11,'teamShortName':'利物浦','ranking':1,'points':42,'totalLegCnt':17,'winGoalMatchCnt':13,'drawMatchCnt':3,'lossGoalMatchCnt':1}]},
            'injuries':{'home':[{'team':'利物浦','name':'测试球员','no':'5','pos':'后卫','apps':10,'starts':8,'kind':'伤停'}],'away':[]},
        }
        resp=self.send('calendar',r.encode(dict(value=self.value,at=now(),details={str(self.m['matchId']):det})))
        self.assertEqual(resp.status_code,200)
        d=self.page()
        m0=d['matches'][0]
        self.assertEqual(m0['fundamentals']['standings']['home']['rank'],1)
        self.assertEqual(m0['fundamentals']['injuries']['total'],1)
        self.assertTrue(m0['fundamentals']['goals_10']['available'])
        self.assertIn('fusion',m0)
