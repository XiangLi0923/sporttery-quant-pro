"""Local append-only personal journal. All API amounts are decimal strings."""
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
import csv,hashlib,io,json,os,re,sqlite3
from flask import Blueprint,Response,request,jsonify
from research.collect import ROOT,now

bp=Blueprint('personal',__name__)
DB=Path(os.environ.get('SQ_DATA_DIR') or (ROOT/'data'))/'personal.sqlite3'
FIELDS=['id','date','currency','kind','ref','amount','source','receipt']
SOURCES=['手工核对','匿名凭证','公开结果','更正']
KINDS=['期初','预算','支出','部分返还','结算','取消','冲正']
def require(ok,msg):
    if not ok:raise ValueError(msg)

def cents(s):
    require(isinstance(s,str) and re.fullmatch(r'(0|[1-9][0-9]{0,8})(\.[0-9]{1,2})?',s),'金额应非负，最多两位小数，不能用科学计数')
    return int(Decimal(s)*100)

def money(n):return format(Decimal(n)/100,'.2f')

def canonical(e):
    require(isinstance(e,dict) and set(e)==set(FIELDS) and all(type(v)==str for v in e.values()),'字段不符，请使用导出模板')
    for k in ('id','ref','receipt'):
        require((k!='id' and not e[k]) or re.fullmatch('[A-Za-z][a-zA-Z0-9_-]{0,35}',e[k]) and not re.search('[0-9]{7}',e[k]),'仅允许匿名代号，以字母开头，禁止长数字及个人信息')
    require(not re.fullmatch('X[A-P]{16}',e['id']),'该流水号保留给脱敏报表')
    require(e['currency'] in ('CNY','USD','EUR','HKD') and e['kind'] in KINDS and e['source'] in SOURCES,'币种、类型或核对来源无效')
    require(re.fullmatch(r'\d{4}-\d{2}-\d{2}',e['date']) and date.fromisoformat(e['date'])<=date.fromisoformat(now()[:10]),'请输入有效记账日期，不能晚于今天')
    return dict(e,amount=money(cents(e['amount'])))

def reconcile(rows):
    active={}; tickets={}; balances={}; journal=[]; history={}; latest={}
    for e in rows:
        key,cur,kind,ref=[e[k] for k in ['id','currency','kind','ref']]
        n=cents(e['amount'])
        b=balances.setdefault(cur,dict(opening=0,budget=0,paid=0,returned=0,refund=0,settled_net=0))
        before=b['opening']+b['returned']+b['refund']-b['paid']
        if kind=='冲正':
            require(ref in active and active[ref]['currency']==cur and n==0 and e['source']=='更正','冲正需指定同币种的有效流水，金额填 0，来源选更正')
            old=active.pop(ref)
            ticket,prev,deltas=history[ref]
            require(latest[ticket][-1]==ref and e['date']>=old['date'],'请从该笔最近一条记录依次冲正，并检查日期')
            latest[ticket].pop()
            if prev:tickets[ticket]=prev
            else:tickets.pop(ticket,None)
            for k,v in deltas.items():b[k]-=v
        else:
            active[key]=e
            ticket=key if kind=='支出' else (cur,kind) if kind in ('期初','预算') else ref
            prev=tickets.get(ticket)
            deltas={}
            if kind in ('期初','预算'):
                require(not ref and not latest.get(ticket),'每币种仅一笔期初和预算，修改请先冲正')
                deltas['opening' if kind=='期初' else 'budget']=n
            elif kind=='支出':
                require(not ref and n>0,'支出需正金额且不填关联号')
                tickets[key]=dict(currency=cur,date=e['date'],paid=n,returned=0,status='待结算')
                deltas['paid']=n
            else:
                require(prev and prev['currency']==cur and prev['status'] in ('待结算','部分返还'),'找不到未结的同币种支出，或已处理')
                require(e['date']>=prev['date'],'不能早于关联流水')
                if kind=='取消':
                    require(n==prev['paid'] and prev['returned']==0,'取消需填全额退款，已有返还须先冲正')
                    deltas['refund']=n
                else:
                    require(n or kind=='结算','部分返还金额需大于零')
                    deltas['returned']=n
                    if kind=='结算':deltas['settled_net']=prev['returned']+n-prev['paid']
                tickets[ref]=dict(prev,date=e['date'],returned=prev['returned']+n,status='已结算' if kind=='结算' else kind)
            for k,v in deltas.items():b[k]+=v
            history[key]=(ticket,prev,deltas)
            latest.setdefault(ticket,[]).append(key)
        after=b['opening']+b['returned']+b['refund']-b['paid']
        journal.append(dict(e,before=money(before),after=money(after),delta=money(after-before)))
    for e in journal:e['reversed']=e['kind']!='冲正' and e['id'] not in active
    for b in balances.values():
        b['net']=b['returned']+b['refund']-b['paid']
        b['closing']=b['opening']+b['net']
        b.update({k:money(v) for k,v in b.items()})
    for x in tickets.values():
        x.update(paid=money(x['paid']),returned=money(x['returned']))
    return dict(balances=balances,tickets=tickets,events=journal)

def commit(batch=()):
    Path(DB).parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(DB,timeout=6)) as db,db:
        db.execute('CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY,payload TEXT NOT NULL,created TEXT NOT NULL)')
        db.execute('BEGIN IMMEDIATE')
        events={}; stamps={}
        for k,v,t in db.execute('select id,payload,created from events order by rowid'):
            events[k]=json.loads(v);stamps[k]=t
        count=0
        for raw in batch:
            e=canonical(raw)
            k=e['id']
            if k in events:
                require(events[k]==e,'相同流水号内容不同，请用冲正更改')
                continue
            stamps[k]=now()
            db.execute('insert into events values (?,?,?)',(k,json.dumps(e,ensure_ascii=False),stamps[k]))
            events[k]=e
            count+=1
        result=reconcile(events.values())
        for e in result['events']:e['recorded']=stamps[e['id']]
        return dict(result,added=count,ok=True)

def export(redact=False):
    stream=io.StringIO(newline='')
    writer=csv.DictWriter(stream,fieldnames=FIELDS,extrasaction='ignore')
    writer.writeheader()
    for e in commit()['events']:
        if redact:
            e['receipt']=''
            for k in ['id','ref']:
                if e[k]:e[k]='X'+''.join(chr(65+int(x,16)) for x in hashlib.sha256(e[k].encode()).hexdigest()[:16])
        writer.writerow(e)
    return '\ufeff'+stream.getvalue()

@bp.route('/api/personal',methods=['GET','POST'])
def personal():
    if request.method=='GET':return jsonify(commit())
    return jsonify(commit([request.get_json()]))

@bp.get('/api/personal/export')
def download():
    red=request.args.get('mode')!='backup'
    return Response(export(red),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename='+('masked-report.csv' if red else 'private-backup.csv')})

@bp.post('/api/personal/import')
def restore():
    data=request.get_json()['csv'].lstrip('\ufeff')
    reader=csv.DictReader(io.StringIO(data),strict=True)
    require(reader.fieldnames==FIELDS,'请使用完整备份 CSV')
    rows=list(reader)
    require(rows and not any(re.fullmatch('X[A-P]{16}',x.get('id') or '') for x in rows),'不能导入空白或脱敏报表')
    return jsonify(commit(rows))
