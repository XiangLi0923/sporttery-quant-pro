from .collect import *
import requests
LEAGUES=dict(en='英超',de='德甲',it='意甲',es='西甲',fr='法甲',pt='葡超',nl='荷甲',en2='英冠',de2='德乙',be='比甲',tr='土超',sco='苏超')
if __name__=='__main__':
    for code in LEAGUES:
        base=code.strip('2')+('.2' if '2' in code else '.1')
        p=RAW/f'open-{code}.json'
        if p.exists():continue
        r=requests.get('https://raw.githubusercontent.com/openfootball/football.json/master/2026-27/'+base+'.json',timeout=15)
        print(code,r.status_code,flush=True)
        if r.status_code==404:continue
        r.raise_for_status()
        save(p,dict(url=r.url,captured=now(),value=r.json()))
        time.sleep(.6)
