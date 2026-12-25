"""Render only existing scored releases, with no model runs or rescoring."""
from .collect import *
from collections import defaultdict
from contextlib import ExitStack
import csv,hashlib

def render():
    with ExitStack() as stack:
        def make(name,headers):
            f=stack.enter_context((ROOT/'reports'/name).open('x',encoding='utf-8-sig',newline=''))
            writer=csv.writer(f)
            writer.writerow(headers.split())
            return writer.writerow
        output=make('逐时点覆盖-2026-12-25.csv','分段 销售日 场次ID 联赛 主队 客队 北京比赛日期 排定开球 预测时段 截点 胜平负赔率年龄分钟 可用情况 开源基准 情报 赛果 赛后分类 赛程出处 赔率出处 赔率采集')
        perf=make('分组评分-2026-12-25.csv','分段 时点 分组 模型 任务 样本量 销售日数 Brier 下界 上界 LogLoss 下界 上界 首位命中率 校准误差')
        reliability=make('校准明细-2026-12-25.csv','分段 时点 分组 模型 任务 首项概率分箱下界 样本量 平均首项概率 实际命中率')
        coverage=make('联赛覆盖-2026-12-25.csv','分段 时点 联赛 完赛数 胜平负有效数 覆盖率')
        for split in ('dev','valid','test'):
            doc=read(STUDY/f'{split}.score.json')
            assert hashlib.sha256((STUDY/f'{split}.locked.json').read_bytes()).hexdigest()==doc['seal']['sha256']
            pred=read(STUDY/f'{split}.locked.json')['predictions']
            questions=read(STUDY/f'{split}.questions.json')
            answers={a['id']:a for a in read(STUDY/f'{split}.answers.json')}
            counts=defaultdict(lambda:[0,0])
            for q,p in zip(questions,pred,strict=True):
                m=q['match'];ans=answers[p['id']]
                if ans['completed']:
                    c=counts[p['slot'],p['league']]
                    c[0]+=1;c[1]+=int(not p['reason'])
                output([split,p['sale'],p['id'],p['league'],m['homeTeam'],m['awayTeam'],m['matchDate'],p['scheduled'],p['slot'],p['cutoff'],p['age_min'],
                        (p['reason'] or '赔率回放') if ans['completed'] else '不计分，保留原始行',p['pb'] or '可预测',p['intel'],'比分 '+ans['ft'],'未核实原因',q['schedule_source'],q['source'],q['retrieved']])
            for (slot,league),(n,ok) in sorted(counts.items()):coverage([split,slot,league,n,ok,round(ok/n,6)])
            for slot,summary in doc['scores'].items():
                for group,models in summary['metrics'].items():
                    for name,tasks in models.items():
                        for pool,s in tasks.items():
                            keys=[split,slot,group,name,pool]
                            if not s['n']:perf(keys+[0]+[None]*9);continue
                            ci=s['ci95'] or [[None,None]]*3
                            perf(keys+[s['n'],s['days'],s['brier'],*ci[0],s['logloss'],*ci[1],s['accuracy'],s['ece']])
                            for k,v in s['calibration'].items():reliability(keys+[int(k)/10,*v])
if __name__=='__main__':render()
