from .collect import *

def main():
    c=SportteryClient()
    day=date(2026,8,1)
    while day<date(2026,10,22):
        end=min(date(2026,10,21),day+timedelta(days=13))
        n=1
        while True:
            p=RAW/f'prior-{day}-{n}.json'
            if not p.exists():
                time.sleep(1.5)
                r=c.session.get(BASE_URL+'/getUniformMatchResultV1.qry',params=dict(matchBeginDate=str(day),matchEndDate=str(end),leagueId='',pageSize=100,pageNo=n,isFix=0,matchPage=1,pcOrWap=1),timeout=15)
                r.raise_for_status()
                assert r.json()['success']
                save(p,dict(value=r.json()['value'],url=r.url,captured=now()))
            if n>=int(read(p)['value']['pages']):break
            n+=1
        day=end+timedelta(days=1)
    rows=[r for p in RAW.glob('prior-*') for r in read(p)['value']['matchResult']]
    assert all(r['matchDate']<'2026-10-22' for r in rows)
    data=sorted([[r['matchDate'],r['leagueId'],str(r['homeTeamId']),str(r['awayTeamId']),*map(int,r['sectionsNo999'].split(':'))] for r in rows if r['poolStatus']=='Payout' and re.fullmatch(r'\d+:\d+',r['sectionsNo999'])])
    save(STUDY/'prior.json',data)
    print(len(data))
if __name__=='__main__':main()
