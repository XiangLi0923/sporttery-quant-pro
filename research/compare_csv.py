"""Compare authorized Football-Data CSV without modifying any predictions."""
from .collect import *
from .fixtures import football_data
import sys

def compare(csv_path,manifest):
    meta=read(manifest)
    with csv_path.open(encoding='utf-8-sig',newline='') as f:
        source=football_data(f,meta['aliases'],meta['source'],meta['acquired'])
    rows=audience([r for p in RAW.glob('results-*') for r in read(p)['value']['matchResult']])
    checks=[]
    for (div,day,h,a),info in source.items():
        matches=[x for x in rows if x['leagueNameAbbr']==meta['divisions'][div] and x['homeTeam']==h and x['awayTeam']==a and (date.fromisoformat(x['matchDate'])-date.fromisoformat(day)).days in (0,1)]
        if len(matches)!=1:continue
        row=matches[0]
        checks.append(dict(id=row['matchId'],external=info,official=row['sectionsNo999'],same=':'.join(map(str,info['ft']))==row['sectionsNo999']))
    return checks

if __name__=='__main__':
    paths=[(STUDY/'licensed'/x).resolve() for x in sys.argv[1:]]
    if len(paths)!=2 or not all(p.is_relative_to((STUDY/'licensed').resolve()) for p in paths):
        raise SystemExit('仅接受本项目 licensed 目录的 CSV 与来源说明文件')
    checks=compare(*paths)
    save(STUDY/('football-data-'+datetime.now(TZ).strftime('%Y%m%d%H%M%S')+'.json'),dict(at=now(),checks=checks))
    print('匹配',len(checks),'一致',sum(x['same'] for x in checks))
