"""Offline paired 11:00 replay. Freeze both sets before opening either answer file."""
import hashlib
import json
import subprocess
import types
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

from backend import fusion
from research.collect import ROOT, STUDY, TZ
from research.protocol import baseline, stamp

BASE = "5801dc0"
REPORT = ROOT / "reports" / "v4_hhad_validation.json"
EXPECTED = {"dev": 200, "valid": 77}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sealed():
    return {p.name: sha(p.read_bytes()) for p in sorted(STUDY.glob("*.json"))
            if p.name.startswith(("dev.", "valid.", "test.", "daily-v1-",
                                  "decision-prior-", "weekend-benchmark-"))}


def original():
    # Execute the exact reviewed v3 fusion rather than an approximation of Old50.
    src = subprocess.check_output(["git", "show", BASE + ":backend/fusion.py"], cwd=ROOT)
    old = types.ModuleType("backend.v3_reference")
    old.__file__ = str(ROOT / "backend" / "fusion.py")
    old.__package__ = "backend"
    exec(compile(src, old.__file__, "exec"), old.__dict__)
    return old


def predict(split, old):
    rows, missing = [], Counter()
    for q in json.loads((STUDY / f"{split}.questions.json").read_bytes()):
        if q["slot"] != "11":
            continue
        if q["reason"] or not all(q["history"].get(k) for k in ("hadList", "hhadList")):
            missing[q["reason"] or "缺双市场"] += 1
            continue
        cutoff = datetime.fromisoformat(q["cutoff"])
        assert all(stamp(t) <= cutoff for ticks in q["history"].values() for t in ticks)
        assert not q.get("feature") and not q.get("tables") and not q.get("injuries")
        pred = {}
        for name, engine in (("v3", old), ("v4", fusion)):
            m, p = baseline(q)
            m["review"] = {"probabilities": p}
            engine.enrich_match_with_fusion(m, q["match"]["leagueId"], cutoff.date().isoformat())
            assert all(s["date"] < m["fusion"]["before_date"] for s in
                       m["fusion"]["same_odds_detail"]["samples"])
            if name == "v4":
                assert m["fusion"]["injury_adjustment"] == dict(available=False, home=0., away=0.)
            probs = {x["code"]: x["model_prob"] for x in m["analysis"]["pools"]["HHAD"]}
            pred[name] = {"HAD": p["fusion"]["HAD"],
                          "HHAD": p["fusion"].get("HHAD", [probs[k] for k in "HDA"])}
        pred["power"] = {k: p["market"][k] for k in ("HAD", "HHAD")}
        rows.append(dict(mid=q["match"]["matchId"], line=m["goal_line"], cutoff=q["cutoff"],
                         history_before=m["fusion"]["before_date"], predictions=pred))
    assert len({r["mid"] for r in rows}) == len(rows)
    return rows, dict(missing)


def metrics(y, p):
    p = np.array(p)
    assert np.isfinite(p).all() and p.min() >= 0 and np.max(abs(p.sum(axis=1)-1)) < .0002
    p /= p.sum(axis=1, keepdims=True)
    truth = np.eye(3)[y]
    bins = np.minimum(9, (10*p[:, 1]).astype(int))
    diff = p[:, 1]-truth[:, 1]
    return dict(brier=float(np.square(p-truth).sum(axis=1).mean()),
                log_loss=float(-np.log(np.maximum(1e-15, p[np.arange(len(y)), y])).mean()),
                draw_ece=float(sum(abs(diff[bins == k].sum()) for k in range(10))/len(y)),
                draw_mean=float(p[:, 1].mean()), draw_observed=float(truth[:, 1].mean()))


def paired_interval(rows, reference):
    """Resample sales dates together, preserving all within-day pairs."""
    def loss(row, model):
        p = np.asarray(row["predictions"][model]["HHAD"])
        y = np.eye(3)[row["actual"]["HHAD"]]
        return np.square(p / p.sum() - y).sum()
    dates = sorted({row["cutoff"][:10] for row in rows})
    groups = [[loss(row, "v4") - loss(row, reference) for row in rows
               if row["cutoff"][:10] == day] for day in dates]
    rng = np.random.default_rng(20261226)
    idx = rng.integers(len(groups), size=(10000, len(groups)))
    values = np.array([sum(g) for g in groups])[idx].sum(axis=1)
    counts = np.array([len(g) for g in groups])[idx].sum(axis=1)
    return dict(days=len(groups), delta=sum(map(sum,groups))/len(rows),
                ci95=np.quantile(values/counts, [.025, .975]).tolist())


def score(split, locked, missing):
    rows = json.loads(locked)
    answers = {x["id"]: x for x in json.loads((STUDY / f"{split}.answers.json").read_bytes())}
    eligible = []
    for row in rows:
        a = answers[row["mid"]]
        if not a["completed"] or not a["ft"]:
            row["excluded"] = a["status"] or "无完赛比分"
            continue
        h, v = map(int, a["ft"].split(":"))
        row["actual"] = {k: int(1-np.sign(h-v+line)) for k, line in
                         (("HAD", 0), ("HHAD", row["line"]))}
        eligible.append(row)
    result = dict(n=len(eligible), predicted=len(rows), missing=missing,
                  total=len(rows)+sum(missing.values()), lock_sha256=sha(locked))
    for pool in ("HAD", "HHAD"):
        y = [r["actual"][pool] for r in eligible]
        result[pool] = {model: metrics(y, [r["predictions"][model][pool] for r in eligible])
                        for model in ("v3", "v4", "power")}
    hh, had = result["HHAD"], result["HAD"]
    result["paired_hhad_brier"] = {ref: paired_interval(eligible, ref) for ref in ("v3","power")}
    result["delta_had"] = had["v4"]["brier"]-had["v3"]["brier"]
    result["gates"] = {"n": len(eligible) == EXPECTED[split], "had": result["delta_had"] <= .0002,
                       **{f"{metric}_vs_{ref}": hh["v4"][metric] < hh[ref][metric]
                          for metric in ("brier", "draw_ece") for ref in ("v3", "power")}}
    print(split, result["n"], result["gates"], result["paired_hhad_brier"])
    return dict(**result, rows=rows)


def main():
    before = sealed()
    baseline_path = ROOT / "backups/m4-5801dc0/sealed.json"
    if baseline_path.exists():
        assert before == {Path(k).name: v for k, v in json.loads(baseline_path.read_bytes()).items()}
    old = original()
    frozen = {}
    for split in EXPECTED:
        rows, missing = predict(split, old)
        frozen[split] = (json.dumps(rows, sort_keys=True, allow_nan=False).encode(), missing)
    scores = {s: score(s, *frozen[s]) for s in EXPECTED}
    after = sealed()
    report = dict(version="v4.0.0", task="M4-CODEX-IMPLEMENTATION", reference=BASE,
                  time=datetime.now(TZ).isoformat(), source="体彩本地缓存 A 级，历史重放，无同期伤停快照",
                  method="11:00 北京时间，赛日前同赔和 Elo，三分类 Brier 求和，平局 ECE 等宽 10 箱。"
                         "两组预测先在内存锁定，随后读取答案。TEST 仅做字节摘要。非独立前瞻盲测。",
                  uncertainty="按销售日整组有放回抽样 10000 次，随机种子 20261226。区间跨 0，不能证明稳定提升。",
                  before=before, after=after, unchanged=before == after,
                  gate_met=before == after and all(all(x["gates"].values()) for x in scores.values()),
                  splits=scores)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+"\n", "utf8")
    if not report["gate_met"]:
        raise SystemExit("验收条件未全部满足，暂停上线并交回审查")


if __name__ == "__main__":
    main()
