import base64, csv, io, json, hashlib, os, tempfile, unittest, zipfile, sqlite3
from pathlib import Path
from datetime import datetime,timedelta
from unittest.mock import patch,Mock
from contextlib import closing
import app
from backend import personal as p, observatory as o, database as db, decision, daily, history_db as hdb, fusion
from backend.optimizer import generate_daily_plans
from backend.backtester import resolve_winning_codes
from research.collect import RAW, ROOT, STUDY, TZ, read, sale, now
from research.protocol import clean, normalize, stamp, grid_probs
from research.fixtures import football_data
from research.score import metrics
from research import daily_eval

def event(id,kind,amount,ref='',currency='CNY'):
    return dict(id=id,kind=kind,ref=ref,amount=amount,currency=currency,source='更正' if kind=='冲正' else '手工核对',date='2026-12-20',receipt='Alias')

def _synthetic_fixture():
    return dict(
        matchId=990001,matchNum=6001,matchNumStr='周六001',matchDate='2099-01-01',businessDate='2099-01-01',
        matchTime='20:00:00',matchStatus='Selling',leagueId=25,leagueAbbName='英超',leagueAllName='英格兰超级联赛',
        homeTeamId=11,homeTeamAbbName='利物浦',homeTeamAllName='利物浦',awayTeamId=76,awayTeamAbbName='赫尔城',awayTeamAllName='赫尔城',
        backColor='FF0000',homeRank='[1]',awayRank='[15]',isHot=1,
        poolList=[dict(poolCode=c,poolStatus='Selling',bettingSingle=1,bettingAllup=1) for c in ('HAD','HHAD','TTG','CRS','HAFU')],
        had=dict(h='1.45',d='4.10',a='5.50',goalLine='',updateDate='2026-12-25',updateTime='10:00:00'),
        hhad=dict(h='2.35',d='3.45',a='2.45',goalLine='-1',updateDate='2026-12-25',updateTime='10:00:00'),
        ttg={**{f's{i}':'4.50' for i in range(8)},'goalLine':'','updateDate':'2026-12-25','updateTime':'10:00:00'},
        crs={**{k:'9.00' for k,_ in o.SportteryClient.__dict__.get('ALL_CRS_KEYS',[]) or [('s01s00','1:0'),('s02s00','2:0'),('s02s01','2:1'),('s03s00','3:0'),('s03s01','3:1'),('s03s02','3:2'),('s04s00','4:0'),('s04s01','4:1'),('s04s02','4:2'),('s05s00','5:0'),('s05s01','5:1'),('s05s02','5:2'),('s-1sh','胜其它'),('s00s00','0:0'),('s01s01','1:1'),('s02s02','2:2'),('s03s03','3:3'),('s-1sd','平其它'),('s00s01','0:1'),('s00s02','0:2'),('s01s02','1:2'),('s00s03','0:3'),('s01s03','1:3'),('s02s03','2:3'),('s00s04','0:4'),('s01s04','1:4'),('s02s04','2:4'),('s00s05','0:5'),('s01s05','1:5'),('s02s05','2:5'),('s-1sa','负其它')]},'goalLine':'','updateDate':'2026-12-25','updateTime':'10:00:00'},
        hafu={**{k:'5.00' for k in ('hh','hd','ha','dh','dd','da','ah','ad','aa')},'goalLine':'','updateDate':'2026-12-25','updateTime':'10:00:00'},
    )

class V4(unittest.TestCase):
    def test_starters_unique_and_bench(self):
        from backend.injury_impact import injury_impact, adjustments
        a = dict(name=" GK ", no=" 9", apps=12, starts=12, pos="门将", kind="伤停")
        rows = [a, dict(a,name="gk",kind="停赛",starts=8),dict(a,name="bench",starts=0,apps=2),
                dict(a,name="rot",starts=0,apps=3)]
        impact = injury_impact(dict(injuries=dict(home=rows,away=[])),dict(home=dict(played=8)))
        h = impact["home_summary"]
        self.assertEqual((impact["total_raw"],impact["total_effective"],impact["ghost_filtered"]),(4,2,1))
        self.assertEqual((h["team_played"],h["core"][0]["kind"],len(h["rotation"])),(12,"伤停+停赛",1))
        self.assertAlmostEqual(h["core"][0]["weight"],1.4*1.08)
        self.assertEqual(h["ghost"][0]["weight"],0.)
        self.assertEqual(adjustments(impact,0),(0.,0.))
        self.assertEqual(adjustments(injury_impact()),(0.,0.))
        self.assertEqual(rows[0]["kind"],"伤停")

    def test_rounds_and_bounds(self):
        from backend.injury_impact import injury_impact, adjustments
        rows=[dict(name=str(i),no=i,apps=3,starts=3,pos="GK",kind="停赛") for i in range(10)]
        detail=dict(injuries=dict(home=rows,away=[]))
        short=injury_impact(detail)
        long=injury_impact(detail,dict(home=dict(played=23)))
        self.assertTrue(short["home_summary"]["key_gk_out"])
        self.assertFalse(long["home_summary"]["core"])
        self.assertEqual(short["net_home_advantage"],-4.)
        self.assertAlmostEqual(adjustments(short)[1],.07)
        self.assertLess(adjustments(short)[0],0.)

    def test_bvp_market_and_shrinkage(self):
        from backend.quant_engine import build_bvp_dc_score_matrix, build_dc_score_matrix
        import numpy as np
        for pair in ((0,0),(0,1),(1.62,1.21),(4.3,.21)):
            a=build_bvp_dc_score_matrix(*pair)
            self.assertAlmostEqual(a.sum(),1.)
            self.assertTrue((a>=0).all())
        self.assertTrue(np.allclose(build_dc_score_matrix(1,2,-.07),build_bvp_dc_score_matrix(1,2,0)))
        market=fusion.hhad_anchor([dict(code=k,odds=v) for k,v in zip("HDA",[2,3,4])])
        self.assertAlmostEqual(sum(market.values()),1)
        _,weights=fusion.calibrated_hhad(market,{},market)
        self.assertAlmostEqual(weights["market"],.9)
        _,weights=fusion.calibrated_hhad(market,dict(n_eff=80,raw_probs=market),market)
        self.assertAlmostEqual(weights["history"],.09)

    def test_radar_thresholds(self):
        from backend.trap_radar import radar
        opts=[dict(code=k,odds=v,market_prob=.60,model_prob=.59) for k,v in zip("HDA",[4,3,1.68])]
        same=dict(cohorts=dict(all=dict(n=40,rates=[.2,.24,.56])))
        m=dict(analysis=dict(pools=dict(HAD=opts)),away_team="乙",goal_line=1,
               fusion=dict(same_odds_detail=same))
        # 4.0% 5Y gap (>=3.5%) -> 20 points (MEDIUM); 1-goal HHAD draw alone must NOT add fake wolf-crying points
        self.assertEqual(radar(m)["trap_score"],20)
        self.assertEqual(radar(m)["level"],"MEDIUM")
        m["analysis"]["pools"]["HHAD"]=[dict(code="D",model_prob=.27)]
        self.assertEqual(radar(m)["trap_score"],20)
        # Severe 6.0% 5Y gap (30) + weak Elo <65 (25) -> 55 points (HIGH)
        same["cohorts"]["all"]["rates"]=[.2,.26,.54]
        m["fusion"]["strength_detail"]=dict(available=True,away_elo=1530,home_elo=1500)
        self.assertEqual(radar(m)["level"],"HIGH")
        same["cohorts"]["all"]["n"]=39
        m["fusion"]["strength_detail"]=dict(available=False)
        self.assertEqual(radar(m)["level"],"LOW")
        opts[2]["odds"]=1.73
        self.assertIsNone(radar(m))

    def test_cover_and_anchor_exclusions(self):
        from backend.optimizer import evaluate_ticket
        legs=[dict(match_id=i,pool="HAD",code="D",odds=3,model_prob=.5,ev=.5) for i in range(3)]
        self.assertEqual(evaluate_ticket(legs,["3x1"])["expected_prob"],.125)
        self.assertEqual(evaluate_ticket(legs,["3x4"])["expected_prob"],.5)
        now_dt=datetime.now(TZ)
        rows=[dict(match_id=i,trap=dict(level="HIGH"),review=dict(latest=now_dt.isoformat(),
                   scheduled=(now_dt+timedelta(hours=1)).isoformat()),fusion=dict(hhad_weights=None,btts_index=.5),
                   analysis=dict(pools={"HAD":[leg]}),pool_flags=dict(HAD=dict(status="Selling",all_up=True)))
              for i,leg in enumerate(legs[:2])]
        self.assertEqual(daily.build_weekend_combos(rows,now_dt),[])


class Workspace(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'research')
        self.addCleanup(self.tmp.cleanup)
        self.dir=Path(self.tmp.name)
        for obj,k,f in [(p,'DB','personal.db'),(o,'DB','journal.db'),(db,'DB_PATH','sim.db')]:
            swap=patch.object(obj,k,self.dir/f);swap.start();self.addCleanup(swap.stop)
        db.init_db()
        self.c=app.app.test_client()
        self.r=o.listed(read(RAW/'calendar.json')['value'])[0] if (RAW/'calendar.json').exists() else _synthetic_fixture()
        self.r['matchDate']=self.r['businessDate']=str(datetime.now(TZ).date()+timedelta(days=2))
        self.r['matchStatus']='Selling'
        self.s=Mock()
        self.s.session.get.return_value.json.return_value=dict(success=True,value=dict(matchInfoList=[dict(subMatchList=[self.r])]))
        swap=patch.object(app,'client',self.s);swap.start();self.addCleanup(swap.stop)
    def test_live_injury_limits_and_cutoff(self):
        cut=datetime.now(TZ).replace(microsecond=0)
        r=_synthetic_fixture()
        for pool in ("had","hhad","ttg","crs","hafu"):
            r[pool].update(updateDate=cut.date().isoformat(),updateTime=cut.strftime("%H:%M:%S"))
        players=[dict(name=f"G{i}",no=i,pos="门将",apps=16,starts=16,kind="停赛") for i in range(6)]
        def run(at,weight=1):
            det=dict(observed_at=at.isoformat(),injuries=dict(home=players,away=[]))
            m,_=o.observe(r,cut,[],[],{},False,det)
            fusion.enrich_match_with_fusion(m,25,cut.date().isoformat(),dict(w_starter_inj=weight))
            return m
        current=run(cut)
        off=run(cut,0)
        for seconds in (1,-1501):
            blocked=run(cut+timedelta(seconds=seconds))
            self.assertFalse(blocked["fundamentals"]["injuries"]["available"])
            self.assertEqual(blocked["fusion"]["components"]["fusion"],off["fusion"]["components"]["fusion"])
        self.assertTrue(current["fundamentals"]["injuries"]["available"])
        p=current["review"]["probabilities"]["fusion"]["HAD"]
        q=off["review"]["probabilities"]["fusion"]["HAD"]
        self.assertLess(p[0],q[0])
        self.assertLessEqual(max(abs(x-y) for x,y in zip(p,q)),.03500001)
        self.assertAlmostEqual(sum(p),1)
        self.assertAlmostEqual(sum(current["review"]["probabilities"]["fusion"]["HHAD"]),1)

    def test_date_cross(self):
        self.assertEqual(str(sale(dict(matchDate='2026-12-21',matchNum='7001'))),'2026-12-20')
        self.assertEqual(o.deadlines(self.r)['T60'],o.kickoff(self.r)-timedelta(hours=1))
    def test_cutoff(self):
        x=self.r['had']
        later=dict(x,updateTime='23:58:59')
        h,issues=clean({'hadList':[later,x,x,{}]},stamp(x))
        self.assertEqual(len(h['hadList']),1);self.assertTrue(issues)
        self.assertNotIn('result',h['hadList'][0])
        self.assertFalse(clean({'hadList':[x,dict(x,a='2')]},stamp(x))[0]['hadList'])
    def test_handicap(self):
        self.assertEqual([resolve_winning_codes((2,1),None,n)['HHAD'] for n in (-2,-1,1)],['A','D','H'])
        x=dict(self.r['hhad'],goalLine='-0.5')
        self.assertFalse(clean({'hhadList':[x]},stamp(x))[0]['hhadList'])
        self.assertEqual(grid_probs([[1]],-1)['HHAD'],[0,0,1])
    def test_probabilities(self):
        for x in [[],[0,0],[-1,2],[float('nan')]]:
            with self.assertRaises(ValueError):normalize(x)
        self.assertEqual(metrics([]),{'n':0})
        self.assertEqual(metrics([('d',[1,0],0)])['brier'],0)
    def test_old_tickets(self):
        if not (ROOT/'audit-weekend/output19.json').exists():
            self.skipTest('local raw audit-weekend excluded from public repo')
        count=0
        for day in ['19','20']:
            old=read(ROOT/f'audit-weekend/output{day}.json')
            for t in old['daily']['plans']:
                self.assertLess(t['metrics']['expected_ev'],0)
                self.assertEqual(t['metrics']['suggested_stake'],0)
                count+=1
            self.assertEqual(generate_daily_plans(old['matches'],{})['plans'],[])
        self.assertEqual(count,8)
    def test_timeout_cache(self):
        self.s.session.get.side_effect=TimeoutError
        d=self.c.get('/api/dashboard').json
        self.assertEqual(d['meta']['status'],'离线');self.assertEqual(d['meta']['archived'],0)
        self.s.session.get.side_effect=None
        self.assertEqual(self.c.get('/api/dashboard').json['meta']['status'],'在线')
        self.assertEqual(self.c.get('/api/dashboard').json['meta']['status'],'缓存')
        self.assertEqual(self.c.get('/api/dashboard?refresh=1').json['meta']['status'],'在线')
        self.assertEqual(self.s.session.get.call_count,3)
    def test_empty_and_duplicate(self):
        v=self.s.session.get.return_value.json.return_value['value']
        v['matchInfoList'][0]['subMatchList'].append(self.r)
        d=self.c.get('/api/dashboard').json
        self.assertEqual(len(d['matches']),1);self.assertEqual(len(d['meta']['problems']),1)
        v['matchInfoList']=[]
        self.assertEqual(self.c.get('/api/dashboard?refresh=1').json['matches'],[])
    def test_unavailable(self):
        for st in ['Closed','Postponed','']:
            with self.assertRaises(ValueError):o.observe(dict(self.r,matchStatus=st),datetime.now(TZ),[],[],{},False)
        with self.assertRaises(ValueError):o.observe(self.r,o.kickoff(self.r),[],[],{},False)
        # HHAD-only deep-handicap fixtures (e.g. Porto -2) are valid; missing BOTH HAD and HHAD must fail
        hhad_only=dict(self.r,had={},poolList=[x for x in self.r['poolList'] if x['poolCode']!='HAD'])
        res_hh,_=o.observe(hhad_only,datetime.now(TZ),[],[],{},False)
        self.assertTrue(res_hh['review']['hhad_only'])
        self.assertEqual(res_hh['analysis']['pools']['HAD'],[])
        self.assertEqual(len(res_hh['analysis']['pools']['HHAD']),3)
        self.r['poolList']=[x for x in self.r['poolList'] if x['poolCode'] not in ('HAD','HHAD')]
        with self.assertRaises(ValueError):o.observe(self.r,datetime.now(TZ),[],[],{},False)
    def test_evidence(self):
        t=datetime.now(TZ)
        a=dict(kind='事实',origin='A',claim='伤停',observed=now(),published=now(),stance='确认',grade='A')
        tags=o.assess([a,a,dict(a,origin='B',kind='传闻'),dict(a,origin='C',published=(t+timedelta(hours=1)).isoformat())],t)
        self.assertFalse(tags['confirmed']);self.assertEqual(len(tags['evidence']),2)
        self.assertTrue(o.assess([a,dict(a,origin='B',stance='否认')],t)['conflicts'])
        self.assertTrue(o.assess([a,dict(a,origin='C')],t)['confirmed'])
    def test_injuries_are_not_predictions(self):
        source=Mock()
        source.session.get.return_value.json.return_value=dict(success=True,value=dict(home=dict(teamShortName='甲',injuriesAndSuspensionsList=[dict(suspensionFlag=1,personName='球员甲')])))
        o.injuries(source,self.r['matchId'])
        o.injuries(source,self.r['matchId'])
        self.assertEqual(source.session.get.call_count,1)
        result=self.c.get('/api/dashboard').json['matches'][0]
        self.assertFalse(result['review']['evidence'][0]['usable'])
        self.assertEqual(result['analysis']['formula_breakdown']['intel_diff'],0)
    def test_permissions(self):
        db.update_config({'llm_api_key':'dummy-test-value'})
        for url in ('/api/config','/api/dashboard'):
            self.assertNotIn(b'dummy-test-value',self.c.get(url).data)
        self.assertEqual(self.c.get('/api/config',headers={'Host':'bad.invalid'}).status_code,400)
        self.assertEqual(self.c.post('/api/personal',json={},headers={'Origin':'https://bad.invalid'}).status_code,403)
        self.assertEqual(self.c.post('/api/config',json={'llm_api_key':'x'}).status_code,400)
        self.assertEqual(self.c.post('/api/config',json={'dc_rho':100}).status_code,400)
        self.assertEqual(self.c.post('/api/personal',data='test').status_code,415)
    def test_amount_and_private(self):
        self.assertEqual(p.cents('0.10')+p.cents('0.20'),30)
        for bad in ['1e2','-1','0.001',0.1,'NaN','1,000']:
            with self.assertRaises(ValueError):p.cents(bad)
        with self.assertRaises(ValueError):p.commit([dict(event('T','支出','4'),receipt='A12345678900')])
        with self.assertRaises(ValueError):p.commit([dict(event('T','支出','4'),card='')])
    def test_no_double_settlement(self):
        rows=[event('O','期初','100'),event('X','支出','12.34'),event('P','部分返还','1.20','X'),event('S','结算','2.34','X')]
        r=p.commit(rows)
        self.assertEqual(r['balances']['CNY']['closing'],'91.20')
        self.assertEqual(r['balances']['CNY']['settled_net'],'-8.80')
        self.assertEqual(p.commit(rows)['added'],0)
        with self.assertRaises(ValueError):p.commit([event('D','结算','2.34','X')])
        with self.assertRaises(ValueError):p.commit([event('X','支出','35')])
    def test_corrections(self):
        p.commit([event('X','支出','2'),event('S','结算','0','X')])
        with self.assertRaises(ValueError):p.commit([event('R','冲正','0','X')])
        c=p.commit([event('R','冲正','0','S'),event('C','取消','2','X')])
        self.assertEqual(c['tickets']['X']['status'],'取消')
        self.assertEqual(c['balances']['CNY']['net'],'0.00')
        self.assertEqual(len(c['events']),4)
        with self.assertRaises(ValueError):p.commit([event('Rtwo','冲正','0','S')])
    def test_backup(self):
        expected=p.commit([event('A','支出','0.05'),event('B','预算','100','','EUR'),event('C','部分返还','0.02','A')])
        raw=p.export();masked=p.export(True)
        self.assertNotIn('Alias',masked)
        with patch.object(p,'DB',self.dir/'restore.db'):
            for count in [3,0]:
                response=self.c.post('/api/personal/import',json={'csv':raw})
                self.assertEqual(response.json['added'],count)
                self.assertEqual(response.json['balances'],expected['balances'])
                self.assertEqual(response.json['tickets'],expected['tickets'])
            self.assertEqual(self.c.post('/api/personal/import',json={'csv':masked}).status_code,400)
        with self.assertRaises(ValueError):p.commit([event('D','支出','1'),event('E','结算','10','A','USD')])
        self.assertEqual(p.export(),raw)
    def test_sim_isolation(self):
        self.assertEqual(self.c.post('/api/personal',json=event('A','支出','20')).status_code,200)
        self.assertEqual(self.c.get('/api/tickets').json['summary']['total_count'],0)
        m=self.c.get('/api/dashboard').json['matches'][0]
        self.assertEqual(sum(map(len,m['analysis']['pools'].values())),54)
        leg=m['analysis']['pools']['HAD'][0]
        payload=dict(legs=[leg],pass_types=['1x1'],multiple=1)
        self.assertTrue(self.c.post('/api/tickets',json=payload).json['ok'])
        self.s.fetch_recent_results_map.return_value={m['match_id']:dict(sectionsNo999='1:1',sectionsNo1='0:0')}
        for n in [1,0]:self.assertEqual(self.c.post('/api/tickets/settle',json={}).json['settled'],n)
        self.assertEqual(self.c.get('/api/personal').json['balances']['CNY']['net'],'-20.00')
        self.assertEqual(self.c.post('/api/tickets',json=dict(payload,legs=[leg,leg])).status_code,400)
    def test_scheduled(self):
        # Same cutoff polled repeatedly must have just one scheduled forecast.
        deadline=datetime.now(TZ)+timedelta(seconds=40)
        with patch.object(o,'deadlines',return_value={'T60':deadline}):
            for _ in range(2):o.dashboard(self.s,{},True,True)
        with patch.object(o,'deadlines',return_value={'11':deadline-timedelta(minutes=5)}):
            o.dashboard(self.s,{},True,True)
        with closing(o.connect()) as conn:
            self.assertEqual(conn.execute('select slot from forecasts').fetchall(),[('T60',)])
    def test_archive(self):
        self.c.get('/api/dashboard')
        self.assertEqual(self.c.get('/api/dashboard').json['meta']['archived'],1)
        with closing(o.connect()) as conn:
            body,digest=conn.execute('select body,hash from forecasts').fetchone()
            self.assertEqual(hashlib.sha256(body.encode()).hexdigest(),digest)
        self.s.fetch_match_results.return_value=[dict(matchId=self.r['matchId'],matchResultStatus='2',sectionsNo999='1:1')]
        self.assertEqual(o.review_pending(self.s),0)
        with patch.object(o,'now',return_value='2099-12-31T00:00:00+08:00'):
            self.assertEqual(o.review_pending(self.s),1)
            self.assertEqual(o.review_pending(self.s),0)
    def test_external(self):
        s=io.StringIO('Div,HomeTeam,AwayTeam,Date,FTHG,FTAG,AHh\nE0,A,B,26/10/26,1,0,-0.5\n')
        e=football_data(s,{'A':'甲','B':'乙'},'https://www.football-data.co.uk/x.csv',now())
        self.assertEqual(next(iter(e.values()))['ft'],[1,0]);self.assertNotIn('AHh',str(e))
    def test_seals_and_coverage(self):
        if not (STUDY/'dev.questions.json').exists():
            self.skipTest('raw study questions excluded from public repo')
        n=0
        for split in ['dev','valid','test']:
            locked=STUDY/f'{split}.locked.json'
            seal=read(STUDY/f'{split}.manifest.json')
            self.assertEqual(hashlib.sha256(locked.read_bytes()).hexdigest(),seal['sha256'])
            predictions=read(locked)['predictions']
            questions=read(STUDY/f'{split}.questions.json')
            self.assertEqual(len(predictions),len(questions))
            for q,r in zip(questions,predictions):
                self.assertFalse({'sectionsNo999','winFlag','sectionsNo1','matchResultList'} & set(q['match']))
                if q['reason']:continue
                for history in q['history'].values():
                    self.assertTrue(all(stamp(x)<=datetime.fromisoformat(q['cutoff']) for x in history))
                for dist in r['models'].values():
                    for v in dist.values():self.assertAlmostEqual(sum(v),1,places=8)
            scores=read(STUDY/f'{split}.score.json')['scores']
            self.assertEqual(scores['11']['completed'],scores['T60']['completed'])
            n+=scores['11']['completed']
        self.assertEqual(n,518)
    def test_daily_rules(self):
        def row(mid,orig,mkt,age=30,pb=None,conflict=False,odds=None):
            m={'original':{'HAD':orig},'market':{'HAD':mkt}}
            if pb is not None:m['penaltyblog']={'HAD':pb}
            return dict(id=mid,models=m,age_min=age,conflict=conflict,odds=odds)
        self.assertEqual([decision.result(x) for x in ('2:0','1:1','0:3')],[0,1,2])
        with self.assertRaises(ValueError):decision.result('-1:0')
        cases=[
            row(10,[.55,.40,.05],[.50,.30,.20],odds={'H':1.80,'D':3.2,'A':4.5},pb=[.45,.45,.10]),
            row(9,[.55,.40,.05],[.50,.30,.20],pb=[.50,.30,.20]),
            row(11,[.549,.301,.15],[.55,.30,.15]),
            row(12,[.56,.415,.025],[.55,.35,.10]),
            row(13,[.60,.25,.15],[.30,.30,.40]),
            row(14,[.60,.25,.15],[.45,.45,.10]),
            row(15,[.60,.25,.15],[.60,.25,.15],age=1440.1),
            row(16,[.60,.25,.15],[.60,.25,.15],conflict=True),
            row(17,[.70,.20,.10],[.70,.20,.10]),
            row(17,[.70,.20,.10],[.70,.20,.10]),
            row(18,[float('nan'),.5,.5],[.5,.3,.2]),
        ]
        out=decision.choose(cases)
        self.assertEqual(out['qualified'],2)
        self.assertEqual(out['calls']['main'],[9,0])
        self.assertEqual(out['calls']['shadow'],[9,0])
        self.assertEqual(decision.assess(cases[0])['corroborated'],False)
        self.assertAlmostEqual(decision.assess(cases[0])['need'],1/1.80)
        reasons={x['id']:x['reason'] for x in out['skipped']}
        self.assertEqual(reasons[10],'达标，首位概率较低或同分排后')
        self.assertEqual(reasons[11],'最高概率未到 55%')
        self.assertEqual(reasons[12],'前两项相差不足 15 个百分点')
        self.assertEqual(reasons[13],'模型与市场没有唯一共同方向')
        self.assertEqual(reasons[14],'模型与市场没有唯一共同方向')
        self.assertEqual(reasons[15],'赔率超过 24 小时未更新')
        self.assertEqual(reasons[16],'赛前证据有冲突')
        self.assertEqual(reasons[17],'重复编号')
        self.assertEqual(reasons[18],'缺有效胜平负概率')
        # Main uncorroborated falls back to next corroborated eligible for shadow
        out2=decision.choose([row(20,[.70,.20,.10],[.70,.20,.10],pb=[.20,.30,.50]),
                              row(21,[.60,.25,.15],[.60,.25,.15],pb=[.55,.25,.20])])
        self.assertEqual(out2['calls']['main'],[20,0])
        self.assertEqual(out2['calls']['shadow'],[21,0])
    def _cache_offline_match(self, finished=False):
        # Keep this case independent of the dates in the developer's real calendar.
        r = _synthetic_fixture()
        age = timedelta(days=3) if finished else timedelta(minutes=5)
        captured = datetime.now(TZ) - age
        r['matchDate'] = r['businessDate'] = (captured.date() + timedelta(days=1)).isoformat()
        for pool in ('had', 'hhad', 'ttg', 'crs', 'hafu'):
            r[pool].update(updateDate=captured.date().isoformat(), updateTime=captured.strftime('%H:%M:%S'))
        feed = dict(matchInfoList=[dict(subMatchList=[r])])
        with closing(o.connect()) as cx, cx:
            cx.execute('INSERT INTO feeds(at,body) VALUES(?,?)',
                       (captured.isoformat(timespec='seconds'), json.dumps(feed)))
        self.s.session.get.side_effect = TimeoutError
        return r

    def test_offline_finished_calendar_has_no_recommendations(self):
        self._cache_offline_match(finished=True)
        off = self.c.get('/api/dashboard').json
        self.assertEqual(off['meta']['status'], '离线')
        self.assertEqual(off['matches'], [])
        self.assertEqual(off['meta']['dates'], [])
        self.assertEqual(off['decision']['days'], {})
        self.assertEqual(off['decision']['weekend_combos'], [])
        self.assertEqual(off['decision']['stats']['days'], 0)
        self.assertEqual(off['meta']['archived'], 0)

    def test_daily_first_and_tally(self):
        # Empty DB archive call must not fail before daily_first table exists
        ar0=self.c.get('/api/archive').json
        self.assertEqual(ar0['daily_stats']['days'],0)
        # Offline snapshot blocks pick and does not write daily_first
        cached = self._cache_offline_match()
        off=self.c.get('/api/dashboard').json
        day_off = cached['businessDate']
        self.assertEqual(off['meta']['status'], '离线')
        self.assertEqual(off['meta']['dates'], [day_off])
        self.assertIsNone(off['decision']['days'][day_off]['pick'])
        self.assertEqual(off['decision']['stats']['days'],0)
        # Fresh online snapshot with clean un-flagged favorite records daily_first once
        self.s.session.get.side_effect=None
        t_now=datetime.now(TZ)
        upd=(t_now-timedelta(hours=1))
        self.r=_synthetic_fixture()
        self.r['matchDate']=self.r['businessDate']=(t_now.date()+timedelta(days=2)).isoformat()
        for pool in ('had','hhad','ttg','crs','hafu'):
            self.r[pool]=dict(self.r[pool],updateDate=upd.strftime('%Y-%m-%d'),updateTime=upd.strftime('%H:%M:%S'))
        self.r['had']=dict(self.r['had'],h='1.30',d='4.80',a='8.00')
        self.s.session.get.return_value.json.return_value=dict(success=True,value=dict(matchInfoList=[dict(subMatchList=[self.r])]))
        with patch.object(hdb,'HISTORY_DB',self.dir/'no_hist5y.sqlite3'):
            on=self.c.get('/api/dashboard?refresh=1').json
        day=self.r['businessDate']
        d1=on['decision']['days'][day]
        self.assertIsNotNone(d1['pick'])
        self.assertEqual(d1['calls']['main'],[self.r['matchId'],0])
        self.assertFalse(d1['first']['changed'])
        self.assertGreater(datetime.fromisoformat(d1['expires']),datetime.now(TZ))
        self.assertEqual(on['decision']['stats']['days'],1)
        self.assertEqual(on['decision']['stats']['main']['made'],1)
        # Subsequent odds change must not overwrite daily_first, and must flag changed=True
        self.r['had']=dict(self.r['had'],h='2.40',d='3.10',a='2.80',
                           updateDate=t_now.strftime('%Y-%m-%d'),updateTime=t_now.strftime('%H:%M:%S'))
        on2=self.c.get('/api/dashboard?refresh=1').json
        d2=on2['decision']['days'][day]
        self.assertIsNone(d2['pick'])
        self.assertTrue(d2['first']['changed'])
        self.assertEqual(d2['first']['call'],[self.r['matchId'],0])
        # Exact 24h+20s boundary (which rounds to 1440 min) must still be blocked
        old_t=datetime.now(TZ)-timedelta(hours=24,seconds=20)
        self.r['had']=dict(self.r['had'],h='1.30',d='4.80',a='8.00',
                           updateDate=old_t.strftime('%Y-%m-%d'),updateTime=old_t.strftime('%H:%M:%S'))
        on3=self.c.get('/api/dashboard?refresh=1').json
        self.assertIsNone(on3['decision']['days'][day]['pick'])
        self.assertEqual(on3['decision']['days'][day]['skipped'][0]['reason'],'赔率超过 24 小时未更新')
        # Settle review and check tally via /api/archive; also verify no-pick day counts in days
        with closing(o.connect()) as cx,cx:
            fid=cx.execute('SELECT id FROM forecasts WHERE mid=? LIMIT 1',(self.r['matchId'],)).fetchone()[0]
            cx.execute('INSERT INTO reviews VALUES(?,?,?)',(fid,now(),json.dumps({'ft':'2:0'})))
            cx.execute('INSERT INTO daily_first VALUES(?,?,?,?)',(decision.VERSION,'2099-01-01',now(),
                       json.dumps({'calls':{'main':None,'market':[999,0],'shadow':None}})))
        ar=self.c.get('/api/archive').json
        self.assertEqual(ar['daily_stats']['days'],2)
        self.assertEqual(ar['daily_stats']['main'],{'made':1,'n':1,'hits':1,'market':1,'same':1})
    def test_daily_eval_integrity(self):
        if not (STUDY/'prior.json').exists():
            self.skipTest('raw prior.json excluded from public repo')
        saved_calls=read(STUDY/'daily-v1-calls.json')
        saved_eval=read(STUDY/'daily-v1-eval.json')
        for split in ('dev','valid'):
            rebuilt=daily_eval.prepare(split)
            self.assertEqual(rebuilt,saved_calls[split])
            graded=daily_eval.grade(split,rebuilt)
            self.assertEqual(graded['main'],saved_eval[split]['main'])
            self.assertEqual(graded['shadow'],saved_eval[split]['shadow'])
            self.assertEqual(graded['market'],saved_eval[split]['market'])
        prior_doc=read(STUDY/'decision-prior-v1.json')
        self.assertEqual(prior_doc['prior'],hashlib.sha256((STUDY/'prior.json').read_bytes()).hexdigest())
        self.assertEqual(prior_doc['prior'],read(STUDY/'dev.locked.json')['inputs']['prior.json'])
    def test_5y_causality_and_dynamic_weights(self):
        # 1. Verify default base weights match walk-forward learned optimum (0.80, 0.08, 0.08, 0.04)
        bw=fusion.resolve_base_weights({'w_market':0.45,'w_same_odds':0.08,'w_strength_5y':0.08,'w_odds_move':0.08,'w_form':0.14})
        for got,exp in zip(bw,(0.80,0.08,0.08,0.04)):
            self.assertAlmostEqual(got,exp,places=4)
        # 2. Zero-sample sources must reallocate 100% of their weight back to market anchor
        probs,eff_w,rels=fusion.allocate_and_fuse(
            [0.60,0.25,0.15],[0.10,0.10,0.80],0.0,[0.20,0.30,0.50],0.0,[0.33,0.33,0.34],0.0,bw,kappa=120.0,temp=1.0
        )
        self.assertAlmostEqual(eff_w['market'],1.0,places=6)
        self.assertAlmostEqual(probs[0],0.60,places=5)
        # 3. Strict chronological cutoff in temporary 5Y SQLite DB: future/same-day rows must NEVER leak
        tmp_hdb=self.dir/'hist5y.sqlite3'
        with closing(hdb.connect_history(tmp_hdb)) as cx,cx:
            rows=[]
            for idx in range(40):
                dt='2024-05-01' if idx<30 else '2025-06-10'
                score='2:0' if idx<30 else '0:3'
                parsed=hdb.parse_result_row(dict(
                    matchId=50000+idx,matchDate=dt,matchNum='6001',matchNumStr='周六001',
                    leagueId=25,leagueNameAbbr='英超',homeTeamId=11,homeTeam='甲',awayTeamId=76,awayTeam='乙',
                    h='1.50',d='3.80',a='5.20',goalLine='-1',bettingSingle=1,
                    sectionsNo1='1:0',sectionsNo999=score,poolStatus='Payout',matchResultStatus='2'
                ))
                rows.append(parsed)
            cx.executemany(hdb.UPSERT_SQL,rows)
        hdb.invalidate_memory_cache()
        # Query before 2025-06-10 must ONLY see the 30 matches from 2024-05-01 (100% home wins, 0 away wins)
        so_before=hdb.query_same_odds({'H':1.50,'D':3.80,'A':5.20},before_date='2025-06-10',goal_line=-1,single=True,league_id=25,db_path=tmp_hdb)
        self.assertEqual(so_before['corpus_before'],30)
        line = so_before['hhad_same_line']
        self.assertEqual(line['n'],30)
        self.assertAlmostEqual(line['raw_probs']['H'],1)
        self.assertEqual(so_before['score_structure']['top_hafu'][0][0], '胜胜')
        for gl in (0,1):
            other=hdb.query_same_odds({'H':1.50,'D':3.80,'A':5.20},'2025-06-10',goal_line=gl,db_path=tmp_hdb)
            self.assertEqual(other['hhad_same_line']['n'],0)
        self.assertEqual(so_before['cohorts']['all']['counts'],[30,0,0])
        # Query after 2025-06-10 sees all 40 matches ([30, 0, 10])
        so_after=hdb.query_same_odds({'H':1.50,'D':3.80,'A':5.20},before_date='2025-06-11',goal_line=-1,single=True,league_id=25,db_path=tmp_hdb)
        self.assertEqual(so_after['corpus_before'],40)
        self.assertGreater(so_after['hhad_same_line']['raw_probs']['A'],0)
        self.assertEqual(so_after['cohorts']['all']['counts'],[30,0,10])
        # Causal Elo strength before 2025-06-10 reflects 30 home wins (home_elo > away_elo)
        st=hdb.causal_strength_prediction(11,76,before_date='2025-06-10',db_path=tmp_hdb)
        self.assertTrue(st['available'])
        self.assertGreater(st['home_elo'],st['away_elo'])
        # 4. Config endpoint bounds check for new 5Y weight sliders & live dashboard fusion fields
        self.assertEqual(self.c.post('/api/config',json={'w_same_odds':0.10,'w_strength_5y':0.08}).status_code,200)
        self.assertEqual(self.c.post('/api/config',json={'w_same_odds':0.80}).status_code,400)
        dash=self.c.get('/api/dashboard?refresh=1').json
        if hdb.HISTORY_DB.exists():
            f0=dash['matches'][0]['fusion']
            self.assertAlmostEqual(sum(f0['weights_effective'].values()),1.0,places=3)
            self.assertGreater(dash['meta']['archive_5y']['completed_with_had'],15000)
    def test_render_auth_and_healthz(self):
        # 1. Health check and PWA manifest/sw are valid
        with self.c.get('/manifest.webmanifest',headers={'Host':'localhost'}) as r_mf:
            self.assertEqual(r_mf.status_code,200)
        with self.c.get('/sw.js',headers={'Host':'localhost'}) as r_sw:
            self.assertEqual(r_sw.status_code,200)
        with patch.dict(os.environ,{'RENDER':'true','APP_PASSWORD':'my-render-secret'}):
            r_health=self.c.get('/healthz',headers={'Host':'sporttery-quant-pro.onrender.com'})
            self.assertEqual(r_health.status_code,200)
            self.assertTrue(r_health.json['ok'])
            # Unauthenticated dashboard or personal ledger must return 401
            r_unauth=self.c.get('/api/dashboard',headers={'Host':'sporttery-quant-pro.onrender.com'})
            self.assertEqual(r_unauth.status_code,401)
            self.assertIn('Basic',r_unauth.headers.get('WWW-Authenticate',''))
            # Wrong password -> 401
            bad_tok=base64.b64encode(b'admin:wrong').decode()
            self.assertEqual(self.c.get('/api/personal',headers={'Host':'sporttery-quant-pro.onrender.com','Authorization':f'Basic {bad_tok}'}).status_code,401)
            # Valid password -> 200
            ok_tok=base64.b64encode(b'admin:my-render-secret').decode()
            r_ok=self.c.get('/api/personal',headers={'Host':'sporttery-quant-pro.onrender.com','Authorization':f'Basic {ok_tok}'})
            self.assertEqual(r_ok.status_code,200)
            # Internal Kubernetes pod IP probe on /healthz must pass (200), while untrusted external host on API is rejected (400)
            self.assertEqual(self.c.get('/healthz',headers={'Host':'10.204.18.9:10000'}).status_code,200)
            self.assertEqual(self.c.get('/api/dashboard',headers={'Host':'evil.example.com'}).status_code,400)
        # 2. Fail-closed on Render if APP_PASSWORD is forgotten
        with patch.dict(os.environ,{'RENDER':'true','APP_PASSWORD':''}):
            self.assertEqual(self.c.get('/api/personal',headers={'Host':'sporttery-quant-pro.onrender.com'}).status_code,403)
            self.assertEqual(self.c.post('/api/config',json={'w_same_odds':0.1},headers={'Host':'sporttery-quant-pro.onrender.com','Origin':'http://sporttery-quant-pro.onrender.com'}).status_code,403)
        # 3. Clean container without gitignored RAW/calendar.json must degrade gracefully offline
        self.s.session.get.side_effect=TimeoutError
        with patch.object(o,'RAW',self.dir/'no_raw'):
            d_clean=self.c.get('/api/dashboard').json
            self.assertEqual(d_clean['meta']['status'],'离线')
            self.assertEqual(d_clean['matches'],[])
if __name__=='__main__':unittest.main()

