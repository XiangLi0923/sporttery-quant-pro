import os, csv, hmac, time, threading, webbrowser, re, zlib
from contextlib import closing
from pathlib import Path
from flask import Flask, Response, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
from backend import database as db, observatory as obs, personal, daily, relay, history_db as hdb, enrichment
from backend.backtester import settle_pending_tickets
from backend.optimizer import evaluate_ticket, PASS_TYPE_MAP
from backend.sporttery_client import SportteryClient
from backend.personal import require
from research.collect import STUDY, read, now

def _trusted_hosts():
    hosts=["localhost","127.0.0.1"]
    if os.environ.get("RENDER") or os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
        hosts.append(".onrender.com")
    if os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
        hosts.append(os.environ["RENDER_EXTERNAL_HOSTNAME"].strip())
    for h in (os.environ.get("ALLOWED_HOSTS") or "").split(","):
        if h.strip():hosts.append(h.strip())
    return list(dict.fromkeys(hosts))

class DynamicHostRequest(Flask.request_class):
    @property
    def trusted_hosts(self):
        if os.environ.get("RENDER"):
            if self.path=="/healthz":
                return None
            raw_host=(self.headers.get("host") or "").split(":")[0].strip()
            if re.fullmatch(r"(10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+|192\.168\.\d+\.\d+)",raw_host):
                return None
        return _trusted_hosts()

app=Flask(__name__,static_folder="static")
app.request_class=DynamicHostRequest
app.config.update(MAX_CONTENT_LENGTH=4*1024*1024)
if os.environ.get("RENDER") or os.environ.get("TRUSTED_PROXY")=="1":
    app.wsgi_app=ProxyFix(app.wsgi_app,x_for=1,x_proto=1,x_host=1)
app.register_blueprint(personal.bp)
client=SportteryClient()
list_tickets=db.list_tickets
db.init_db()
if os.environ.get("RENDER")=="true" and os.environ.get("SQ_SKIP_HYDRATE")!="1":
    enrichment.hydrate_seed_if_empty()
limits={"w_market":(.1,.8),"w_same_odds":(0,.35),"w_strength_5y":(0,.35),"w_poisson":(.05,.6),"w_form":(0,.4),"w_odds_move":(0,.3),"w_intel":(0,.3),"dc_rho":(-.18,.06),"home_advantage":(1,1.3),"ht_goal_share":(.38,.50)}
def config():
    cfg=db.get_config()
    response={k:cfg[k] for k in limits}
    response["w_starter_inj"]=max(0.,min(1.,float(os.environ.get("SQ_W_STARTER_INJ","1"))))
    return response

@app.get("/healthz")
def healthz():
    if request.args.get("detail")=="1":
        with closing(obs.connect()) as cx:
            has_feed=cx.execute("select at from feeds order by id desc limit 1").fetchone()
            enr_cnt=cx.execute("select count(*) from sqlite_master where type='table' and name='match_details'").fetchone()[0]
            det_rows=cx.execute("select count(*) from match_details").fetchone()[0] if enr_cnt else 0
        return jsonify(ok=True,status="up",archive_5y=hdb.get_archive_summary(),
                       latest_feed=has_feed[0] if has_feed else None,enriched_matches=det_rows)
    return jsonify(ok=True,status="up")

@app.before_request
def guard():
    _=request.host
    if request.path=="/healthz":
        return None
    if request.endpoint=="sync_ingest" and request.method=="POST":
        # Authentication is performed on the raw signed bytes before decoding.
        return None
    pwd=os.environ.get("APP_PASSWORD","").strip()
    if pwd:
        auth=request.authorization
        given=auth.password if auth and auth.password is not None else ""
        if not hmac.compare_digest(given.encode("utf8"),pwd.encode("utf8")):
            return Response("需要访问口令",401,{"WWW-Authenticate":'Basic realm="Sporttery Quant Pro"'})
    elif os.environ.get("RENDER")=="true" and (request.method!="GET" or request.path.startswith("/api/personal")):
        return jsonify(ok=False,error="云端未配置 APP_PASSWORD，已禁止敏感读写"),403
    if request.headers.get("Sec-Fetch-Site")=="cross-site" or request.headers.get("Origin",request.host_url[:-1])!=request.host_url[:-1]:
        return jsonify(ok=False,error="仅限同源操作"),403
    if relay.receiver() and (request.path.startswith("/api/personal") or
                             (request.method in ("POST","DELETE") and request.path!="/api/ticket/evaluate")):
        return jsonify(ok=False,error="云端为研究只读模式，记账、录入与设置请用本机"),403
    if request.method=="POST" and not request.is_json:
        return jsonify(ok=False,error="请使用页面表单"),415

@app.after_request
def protect(r):
    r.headers.update({"X-Frame-Options":"DENY","Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","Content-Security-Policy":"default-src 'self'; script-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; manifest-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'"})
    return r

@app.errorhandler(Exception)
def error(e):
    if isinstance(e,HTTPException):return jsonify(ok=False,error="请求无效或内容过大"),e.code
    if isinstance(e,(ValueError,KeyError,TypeError,AttributeError,csv.Error)):
        return jsonify(ok=False,error=str(e) if isinstance(e,ValueError) and re.match('[一-龥]',str(e)) else '请检查填写内容、日期和文件格式'),400
    app.logger.error("request failed %s",type(e).__name__)
    return jsonify(ok=False,error="服务暂不可用，请检查网络或本地数据"),503

@app.get("/")
def index():return send_from_directory(app.static_folder,"index.html")

@app.post("/api/research-sync/<kind>")
def sync_ingest(kind):
    try:
        receipt=relay.accept(kind,request.headers,request.get_data(cache=False))
    except PermissionError:
        return jsonify(ok=False,error="拒绝未授权或过期同步"),403
    except (ValueError,KeyError,TypeError,IndexError,OverflowError,zlib.error):
        return jsonify(ok=False,error="快照校验失败"),422
    if kind=="calendar":
        # Exercise the same filter, odds reconstruction and fusion as the page.
        # This is not a user visit or a manually locked prediction.
        data=obs.dashboard(client,config(),timer=True)
        receipt.update(usable=len(data["matches"]),excluded=len(data["meta"]["problems"]),
                       fused=sum(bool(m.get("fusion")) for m in data["matches"]),
                       status=data["meta"]["status"])
    return jsonify(receipt)

@app.get("/api/dashboard")
def dashboard():
    data=obs.dashboard(client,config(),request.args.get("refresh")=="1")
    try:
        daily.attach(data)
    except Exception as exc:
        app.logger.error("daily unavailable %s",type(exc).__name__)
        data["decision"]=None
    return jsonify(data)

@app.get("/api/parlay-builder")
def parlay_builder():
    data=obs.dashboard(client,config(),False)
    daily.attach(data)
    target=request.args.get("date") or None
    from backend.parlay_builder import build_smart_parlays
    from datetime import datetime
    from research.collect import TZ
    plans=build_smart_parlays(data.get("matches") or [], datetime.now(TZ), target_date=target)
    return jsonify(ok=True,date=target,plans=plans)

@app.get("/favicon.ico")
def icon():return send_from_directory(app.static_folder,"icon.svg",mimetype="image/svg+xml")

@app.get("/manifest.webmanifest")
def pwa_manifest():return send_from_directory(app.static_folder,"manifest.webmanifest",mimetype="application/manifest+json")

@app.get("/sw.js")
def pwa_sw():
    resp=send_from_directory(app.static_folder,"sw.js",mimetype="application/javascript")
    resp.headers["Service-Worker-Allowed"]="/"
    return resp

@app.route("/api/config",methods=["GET","POST"])
def settings():
    if request.method=="POST":
        data=request.get_json()
        require(isinstance(data,dict) and set(data)<=set(limits),"只允许修改公式参数")
        for k,v in data.items():
            require(type(v) in (float,int) and limits[k][0]<=v<=limits[k][1],"权重越界")
        db.update_config(data)
    return jsonify(ok=True,config=config())

@app.post("/api/match/<int:mid>/evidence")
def evidence(mid):
    require(mid in [r["match_id"] for r in obs.dashboard(client,config())["matches"]],"场次不可用")
    obs.note(mid,request.get_json())
    return jsonify(ok=True)

@app.post("/api/match/<int:mid>/injuries")
def injuries(mid):
    dash=obs.dashboard(client,config())
    require(dash['meta']['status']!='离线' and mid in [r['match_id'] for r in dash['matches']],'请先刷新可用的在线赛程')
    return jsonify(ok=True,message=obs.injuries(client,mid))

@app.get("/api/backtest")
def backtest():
    split=request.args.get("split","test")
    require(split in ("dev","valid","test"),"未知时段")
    import hashlib
    doc=read(STUDY/f"{split}.score.json")
    if doc['seal']['sha256']!=hashlib.sha256((STUDY/f"{split}.locked.json").read_bytes()).hexdigest():
        return jsonify(ok=False,error="预测文件与封存摘要不一致，已停止展示"),409
    return jsonify(ok=True,**doc)

@app.route("/api/archive",methods=["GET","POST"])
def archive():
    if request.method=="POST":
        added=obs.review_pending(client)
        try:hdb.sync_recent_history(client,days=10)
        except Exception:pass
        return jsonify(ok=True,added=added)
    with closing(obs.connect()) as cx:
        rows=cx.execute("select f.id,mid,slot,f.at,f.hash,r.body from forecasts f left join reviews r on f.id=r.fid order by f.id desc limit 150").fetchall()
        tags=cx.execute("select mid,category,url,at from tags order by id desc").fetchall()
        daily_stats=daily.tally(cx)
    return jsonify(ok=True,rows=rows,tags=tags,daily_stats=daily_stats)

@app.post("/api/classify")
def classify():
    data=request.get_json()
    mid=int(data['id'])
    require(data['category'] in ['红牌','伤退','意外进球','球队关系待核','战术','其他'],'未知分类')
    require(re.fullmatch(r'https://[a-zA-Z0-9./_%~-]{5,240}',data['url']),'需提供公开来源网址')
    with closing(obs.connect()) as cx,cx:
        require(cx.execute('select 1 from forecasts f join reviews r on f.id=r.fid where mid=?',(mid,)).fetchone() or any(a['id']==mid and a['completed'] for split in ('dev','valid','test') for a in read(STUDY/f'{split}.answers.json')),'仅限已核对赛果')
        cx.execute('insert into tags(mid,at,category,url) values(?,?,?,?)',(mid,now(),data['category'],data['url']))
    return jsonify(ok=True)

def simulate(body):
    legs=body.get("legs") or body.get("selections") or []
    pt=body.get("pass_types") or []
    mult=body.get("multiple",1)
    require(0<len(legs)<=16 and type(mult)==int and 1<=mult<=9999 and len(pt)<=15 and all(x in PASS_TYPE_MAP for x in pt),"模拟选项、过关方式或倍数无效")
    dash=obs.dashboard(client,config())
    require(dash["meta"]["status"]!="离线","离线时只读，无法创建模拟记录")
    idx={(m['match_id'],pool,x['code']):x for m in dash['matches'] for pool,opts in m['analysis']['pools'].items() for x in opts}
    keys=[(x['match_id'],x['pool'],x['code']) for x in legs]
    require(len(set(keys))==len(keys) and len({k[0] for k in keys})<=8,"重复或超过 8 场")
    require(all(k in idx and idx[k]['odds']==x['odds'] and idx[k]['goal_line']==x['goal_line'] for k,x in zip(keys,legs)),"赔率、让球或可用状态变化，请刷新重选")
    legs=[idx[k] for k in keys]
    require(all(m['pool_flags'][pool]['all_up'] for m in dash['matches'] for mid,pool,_ in keys if m['match_id']==mid and any(t!='1x1' for t in pt)),'部分玩法暂不可组合')
    by_mid={m['match_id']:m for m in dash['matches']}
    ev=evaluate_ticket(legs,pt,mult,0,0,matches_by_id=by_mid)
    return legs,ev

@app.post("/api/ticket/evaluate")
def evaluate():return jsonify(ok=True,result=simulate(request.get_json())[1])

@app.route("/api/tickets",methods=["GET","POST"])
def tickets():
    if request.method == "GET":
        tickets = list_tickets()
        settled = [t for t in tickets if t["status"] in ("WON", "LOST")]
        total_stake = sum(float(t["stake"]) for t in tickets)
        settled_stake = sum(float(t["stake"]) for t in settled)
        total_return = sum(float(t["actual_return"] or 0.0) for t in settled)
        total_profit = round(total_return - settled_stake, 2)
        wins = sum(1 for t in settled if t["status"] == "WON")
        roi = round((total_profit / settled_stake) * 100.0, 2) if settled_stake > 0 else 0.0
        win_rate = round((wins / len(settled)) * 100.0, 1) if settled else 0.0

        # Cumulative equity curve for settled tickets
        curve = []
        cum = 0.0
        for t in reversed(settled):
            cum = round(cum + float(t["profit"] or 0.0), 2)
            curve.append({"id": t["id"], "date": (t["settled_at"] or t["created_at"])[:10], "profit": cum})

        return jsonify(
            {
                "ok": True,
                "tickets": tickets,
                "summary": {
                    "total_count": len(tickets),
                    "pending_count": sum(1 for t in tickets if t["status"] == "PENDING"),
                    "settled_count": len(settled),
                    "wins": wins, "profitable": sum(t["profit"] > 0 for t in settled),
                    "win_rate": win_rate,
                    "total_stake": round(total_stake, 2),
                    "settled_stake": round(settled_stake, 2),
                    "total_return": round(total_return, 2),
                    "total_profit": total_profit,
                    "roi": roi,
                    "curve": curve,
                },
            }
        )


    body=request.get_json()
    legs,ev=simulate(body)
    require(ev.get('valid'),ev.get('error','选项无效'))
    title=body.get('title') or '手工模拟'
    require(re.fullmatch(r'[\w /+()（）.-]{1,60}',title),'请使用简短匿名标题')
    dup_id=db.find_recent_duplicate_ticket(body.get('pass_types') or [],body.get('multiple',1),legs,15)
    require(dup_id is None,'相同模拟方案刚刚已保存，请勿重复提交')
    tid=db.create_ticket(dict(ev,title=title,tier='custom',legs=legs,note='手工模拟'))
    return jsonify(ok=True,ticket_id=tid,evaluation=ev)

@app.delete("/api/tickets/<int:tid>")
def remove_ticket(tid):
    db.delete_ticket(tid)
    return jsonify(ok=True,deleted=tid)

@app.post("/api/tickets/settle")
def settle():
    with obs.LOCK:
        res=settle_pending_tickets(client)
        try:hdb.sync_recent_history(client,days=10)
        except Exception:pass
        return jsonify(ok=True,**res)

_WORKER_LOCK=threading.Lock()
_WORKER_STARTED=False
def _background_entry():
    if os.environ.get("SQ_SKIP_HYDRATE")!="1":
        enrichment.hydrate_seed_if_empty()
    time.sleep(3)
    try:
        summary=hdb.get_archive_summary()
        if not relay.receiver() and summary.get("completed_with_had",0)<5000:
            app.logger.info("Bootstrapping 5-year Sporttery football archive in background...")
            hdb.sync_five_years(progress=True)
    except Exception as exc:
        app.logger.warning("5-year bootstrap warning: %s",obs.failure(exc))
    obs.scheduler(config)

def start_background_workers():
    global _WORKER_STARTED
    with _WORKER_LOCK:
        if _WORKER_STARTED:return
        _WORKER_STARTED=True
    threading.Thread(target=_background_entry,daemon=True).start()
    if relay.sender():
        threading.Thread(target=relay.run,daemon=True).start()

if os.environ.get("RENDER")=="true" or os.environ.get("SQ_AUTO_WORKER")=="1":
    start_background_workers()

if __name__=="__main__":
    port=int(os.environ.get("PORT","5058"))
    host=os.environ.get("HOST","0.0.0.0" if os.environ.get("RENDER") else "127.0.0.1")
    from werkzeug.serving import make_server
    server=make_server(host,port,app,threaded=True)
    url=f"http://{host}:{port}/"
    print(f"Sporttery Quant Pro  {url}",flush=True)
    start_background_workers()
    if os.environ.get("SQ_OPEN")=="1":webbrowser.open(f"http://127.0.0.1:{port}/")
    server.serve_forever()
