from research.collect import *
from collections import Counter,defaultdict
F=STUDY/'futmetrix'
u=read(F/'index.json')['links']
slots=defaultdict(list)
for link in u:
 m=re.fullmatch('(.+)-vs-(.+)-(2026-..-..)-(....)',link.split('/')[-1])
 if m:
  h,a,d,t=m.groups()
  dt=datetime.strptime(d+t,'%Y-%m-%d%H%M').replace(tzinfo=timezone.utc).astimezone(TZ)
  slots[str(dt.date())].append((h,a,dt,link))
qs=[q for sp in ('dev','valid','test') for q in read(STUDY/f'{sp}.questions.json') if q['slot']=='T60']

import csv, time, sys
from backend.quant_engine import power_devig
from backend.observatory import listed,kickoff
import requests,bs4
from research.fixtures import ALIASES
names={}
def add(chinese,slugs):
    names.update(zip(chinese.split(),slugs.split(),strict=True))
add(ALIASES['en'],'bournemouth arsenal aston-villa brentford brighton chelsea coventry crystal-palace everton fulham hull-city ipswich leeds liverpool manchester-city manchester-united newcastle nottingham-forest sunderland tottenham')
add(ALIASES['de'],'1-fc-koln union-berlin fsv-mainz-05 bayer-leverkusen borussia-dortmund borussia-monchengladbach eintracht-frankfurt fc-augsburg bayern-munchen fc-schalke-04 hamburger-sv rb-leipzig sc-freiburg sc-paderborn-07 sv-elversberg werder-bremen 1899-hoffenheim vfb-stuttgart')
add(ALIASES['es'],'athletic-club osasuna atletico-madrid alaves elche barcelona getafe levante malaga celta-vigo deportivo-la-coruna espanyol rayo-vallecano real-betis real-madrid racing-santander real-sociedad sevilla valencia villarreal')
add(ALIASES['it'],'ac-milan monza fiorentina as-roma atalanta bologna cagliari como inter frosinone genoa juventus parma lazio napoli torino lecce sassuolo udinese venezia')
add(ALIASES['fr'],'auxerre monaco angers estac-troyes lorient le-havre le-mans lille nice lyon marseille paris-fc paris-saint-germain strasbourg lens stade-brestois-29 rennes toulouse')
add('东京FC 东京绿茵 京都 冈山绿雉 千叶市原 名古屋鲸 大阪樱花 大阪钢巴 川崎前锋 广岛三箭 柏太阳神 横滨水手 水户蜀葵 浦和红钻 清水鼓动 町田泽维 神户胜利 长崎航海 鹿岛鹿角','fc-tokyo tokyo-verdy kyoto-sanga fagiano-okayama jef-united-chiba nagoya-grampus cerezo-osaka gamba-osaka kawasaki-frontale sanfrecce-hiroshima kashiwa-reysol yokohama-f-marinos mito-hollyhock urawa shimizu-s-pulse machida-zelvia vissel-kobe v-varen-nagasaki kashima')
add('仁川联 光州FC 全北现代 安养FC 富川FC 江原FC 济州SK 蔚山现代 金泉尚武 首尔FC','incheon-united gwangju-fc jeonbuk-motors fc-anyang bucheon-fc-1995 gangwon-fc jeju-united-fc ulsan-hyundai-fc gimcheon-sangmu-fc fc-seoul')
add('圣吉联合 奈梅亨 奥林匹亚 奥莫尼亚 安德莱 布斯巴达 本菲卡 格风暴 比亚韦 比尔森 波兹南 萨迪纳摩 贝西克塔 费伦茨 阿尔克马','union-st-gilloise nec-nijmegen olympiakos-piraeus omonia-nicosia anderlecht sparta-praha benfica sturm-graz jagiellonia plzen lech-poznan dinamo-zagreb besiktas ferencvarosi-tc az-alkmaar')
add('圣保罗 巴竞技 布拉干RB 帕梅拉斯 弗鲁米嫩 格雷米奥 沙佩科 科林蒂安 米拉索尔 米竞技 维多利亚 达伽马 里莫','sao-paulo atletico-paranaense rb-bragantino palmeiras fluminense gremio chapecoense-sc corinthians mirassol atletico-mg vitoria vasco-da-gama remo')
add('洛杉矶FC 洛城银河 新英格兰 迈国际 盐湖城 奥兰多 辛辛那提 西雅图 哥伦布 夏洛特FC 温哥华','los-angeles-fc los-angeles-galaxy new-england-revolution inter-miami real-salt-lake orlando-city-sc fc-cincinnati seattle-sounders columbus-crew charlotte vancouver-whitecaps')
def find(h,a,d):
    hits=[(t,url) for home,away,t,url in slots[d] if home==names.get(h) and away==names.get(a)]
    return hits[0] if len(hits)==1 else (None,None)
def archive():
    stats=Counter()
    with (F/'排期核对.csv').open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow('场次 销售日 联赛 主队 客队 北京比赛日 已有排期 链接推定排期 说明 来源'.split())
        for q in qs:
            r=q['match'];h,a=r['homeTeam'],r['awayTeam']
            dt,url=find(h,a,r['matchDate'])
            if r['matchId'] in [2042599,2043058]:status='取消或无效'
            elif not dt:status='未匹配'
            elif not q['scheduled']:status='新增候选'
            elif dt.isoformat()==q['scheduled']:status='两源一致'
            else:status='两源冲突'
            stats[status]+=1
            w.writerow([r['matchId'],q['sale'],r['leagueNameAbbr'],h,a,r['matchDate'],q['scheduled'],dt.isoformat() if dt else '',status,url])
    print(stats)
def sample():
    calendar=read(RAW/'calendar.json')
    for row in listed(calendar['value']):
        mid=row['matchId']
        dt,url=find(row['homeTeamAbbName'],row['awayTeamAbbName'],row['matchDate'])
        path=F/f'preview-{mid}.json'
        if not dt or dt!=kickoff(row) or path.exists():continue
        assert re.fullmatch(r'https://www\.futmetrix\.com/zh/matches/[a-z0-9-]+',url)
        time.sleep(1.2)
        resp=requests.get(url,timeout=15)
        resp.raise_for_status()
        at=now()
        soup=bs4.BeautifulSoup(resp.content,'html.parser',from_encoding='utf8')
        events=[json.loads(x.get_text()) for x in soup.select('script[type="application/ld+json"]')]
        game=next(x for x in events if x.get('@type')=='SportsEvent')
        require_time=datetime.fromisoformat(game['startDate'])
        assert require_time==dt and dt>datetime.fromisoformat(at) and '赛前预告' in soup.title.text
        n=soup.find('h3',string='胜率预测')
        if not n:print('no forecast',mid);continue
        probs=list(map(int,re.findall(r'(\d+)%',n.parent.get_text(' ',strip=True))))
        assert len(probs)==3 and 99<=sum(probs)<=101
        had=row['had']
        market=power_devig({k:float(had[k]) for k in 'hda'})[0]
        data=dict(mid=mid,league=row['leagueAbbName'],home=row['homeTeamAbbName'],away=row['awayTeamAbbName'],sale=row['businessDate'],scheduled=dt.isoformat(),url=url,
            observed=at,grade='C',published=None,raw_pct=probs,total=sum(probs),normalized=[v/sum(probs) for v in probs],
            reference_market=[market[k] for k in 'hda'],market_source=calendar['url'],market_captured=calendar['captured'],
            datePublished_seen=any('datePublished' in x for x in events))
        save(path,data)
        print(mid,game['name'],probs,at,flush=True)
if __name__=='__main__':
    if 'online' in sys.argv:sample()
    else:archive()
