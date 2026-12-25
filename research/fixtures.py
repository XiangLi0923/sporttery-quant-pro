"""Fixture mapping by competition, names and date only. No score matching."""
from .schedules import LEAGUES
from .collect import RAW, TZ, read, datetime, timedelta, timezone
from functools import lru_cache
import csv
ALIASES={
'en':'伯恩茅斯 阿森纳 维拉 布伦特 布赖顿 切尔西 考文垂 水晶宫 埃弗顿 富勒姆 赫尔城 伊普斯 利兹联 利物浦 曼城 曼联 纽卡斯尔 诺丁汉 桑德兰 热刺',
'de':'科隆 柏林联合 美因茨 勒沃库森 多特蒙德 门兴 法兰克福 奥格斯堡 拜仁 沙尔克04 汉堡 莱红牛 弗赖堡 帕德博恩 埃沃斯堡 不来梅 霍芬海姆 斯图加特',
'it':'AC米兰 蒙扎 佛罗伦萨 罗马 亚特兰大 博洛尼亚 卡利亚里 科莫 国际米兰 弗洛西诺 热那亚 尤文图斯 帕尔马 拉齐奥 那不勒斯 都灵 莱切 萨索洛 乌迪内斯 威尼斯',
'es':'毕尔巴鄂 奥萨苏纳 马竞 阿拉维斯 埃尔切 巴萨 赫塔费 莱万特 马拉加 塞尔塔 拉科 西班牙人 巴列卡诺 贝蒂斯 皇马 桑坦德 皇家社会 塞维利亚 巴伦西亚 比利亚雷',
'fr':'欧塞尔 摩纳哥 昂热 特鲁瓦 洛里昂 勒阿弗尔 勒芒 里尔 尼斯 里昂 马赛 巴黎FC 巴黎圣曼 斯特拉斯 朗斯 布雷斯特 雷恩 图卢兹',
'pt':'维塞乌 葡国民 圣克拉拉 阿马多拉 马里迪莫 卡萨皮亚 阿尔维卡 阿罗卡 法马利康 波尔图 埃斯托里 吉维森特 摩雷伦斯 里奥阿维 本菲卡 布拉加 里斯本 吉马良斯',
'nl':'海牙 阿贾克斯 阿尔克马 格罗宁根 特温特 乌德勒支 费耶诺德 福图纳 前进之鹰 奈梅亨 兹沃勒 埃因霍温 SBV精英 坎布尔 海伦芬 鹿斯巴达 特尔斯达 威廉二世',
'en2':'伯明翰 布莱克本 博尔顿 布里斯托 伯恩利 加的夫 查尔顿 德比郡 林肯城 米堡 米尔沃尔 诺维奇 朴次茅斯 普雷斯顿 女王巡游 谢菲联 南安普敦 斯托克城 斯旺西 沃特福德 西布罗姆 西汉姆联 狼队 雷克斯'}
@lru_cache
def fixtures():
    index={}
    for code,names in ALIASES.items():
        path=RAW/f'open-{code}.json'
        if not path.exists():continue
        data=read(path)
        rows=data['value']['matches']
        teams=sorted(set(x['team1'] for x in rows))
        lookup=dict(zip(teams,names.split(),strict=True))
        for row in rows:
            if not row.get('time') or not '2026-10-25'<=row['date']<='2026-12-25':continue
            zone=timezone(timedelta(hours=0 if code in ('en','en2','pt') else 1))
            when=datetime.fromisoformat(row['date']+'T'+row['time']).replace(tzinfo=zone).astimezone(TZ)
            key=(LEAGUES[code],lookup[row['team1']],lookup[row['team2']],str(when.date()))
            index.setdefault(key,[]).append((when,data['url'],row.get('score',{}).get('ft')))
    return index

def locate(r):
    key=(r['leagueNameAbbr'],r['homeTeam'],r['awayTeam'],r['matchDate'])
    hits=fixtures().get(key,[])
    return hits[0] if len(hits)==1 else (None,None,None)

def football_data(stream,aliases,source,acquired):
    """Authorized CSV only. Results for checking, never join closing odds."""
    if not source.startswith('https://www.football-data.co.uk/') or not datetime.fromisoformat(acquired).tzinfo:
        raise ValueError('需标明 Football-Data 来源及获取时区')
    out={}
    for row in csv.DictReader(stream):
        if not row.get('FTHG') or not row.get('FTAG'):continue
        dt=row['Date']
        d=datetime.strptime(dt,'%d/%m/%Y' if len(dt)==10 else '%d/%m/%y').date()
        k=(row['Div'],str(d),aliases[row['HomeTeam']],aliases[row['AwayTeam']])
        if k in out:raise ValueError('重复赛程')
        out[k]=dict(ft=[int(row['FTHG']),int(row['FTAG'])],source=source,captured=acquired,grade='B')
    return out
