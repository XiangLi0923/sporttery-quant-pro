import json
import math
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import requests

POSITIVE_KEYWORDS: List[Tuple[str, float, str]] = [
    ("复出", 0.22, "主力复出"),
    ("回归", 0.16, "人员回归"),
    ("满员", 0.20, "阵容齐整"),
    ("全主力", 0.22, "全主力出击"),
    ("连胜", 0.18, "状态火热"),
    ("不败", 0.12, "走势稳健"),
    ("主场龙", 0.20, "主场强势"),
    ("魔鬼主场", 0.18, "主场加成"),
    ("争冠", 0.18, "争冠战意"),
    ("保级", 0.15, "保级死拼"),
    ("德比", 0.10, "德比战意"),
    ("火力", 0.14, "进攻在线"),
    ("零封", 0.14, "防线稳固"),
    ("利好", 0.14, "基本面利好"),
]

NEGATIVE_KEYWORDS: List[Tuple[str, float, str]] = [
    ("伤停", -0.24, "伤停困扰"),
    ("伤缺", -0.26, "主力伤缺"),
    ("缺阵", -0.24, "关键缺阵"),
    ("停赛", -0.22, "红黄牌停赛"),
    ("红牌", -0.22, "红牌停赛"),
    ("受伤", -0.20, "伤病隐患"),
    ("轮换", -0.18, "大面积轮换"),
    ("双赛", -0.15, "赛程密集"),
    ("疲惫", -0.16, "体能吃紧"),
    ("连败", -0.20, "连败低迷"),
    ("换帅", -0.14, "换帅动荡"),
    ("危机", -0.16, "内部危机"),
    ("无欲无求", -0.22, "战意不足"),
    ("提前出线", -0.18, "战意存疑"),
    ("客场虫", -0.18, "客场乏力"),
    ("防线告急", -0.24, "防线受损"),
]


def fetch_news_rss(home_team: str, away_team: str, league: str = "", limit: int = 8) -> List[Dict[str, str]]:
    """Fetch public Chinese football preview / injury news via Bing News RSS."""
    queries = [
        f"{home_team} {away_team} 伤停 预测",
        f"{home_team} {away_team} {league} 前瞻",
    ]
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    items: List[Dict[str, str]] = []
    seen_titles = set()

    for q in queries:
        if len(items) >= limit:
            break
        url = f"https://www.bing.com/news/search?q={quote(q)}&format=rss&setlang=zh-CN"
        try:
            resp = requests.get(url, headers=headers, timeout=6)
            if resp.status_code != 200 or not resp.text.strip():
                continue
            root = ET.fromstring(resp.text)
            for item in root.findall(".//item"):
                title = (item.findtext("title") or "").strip()
                desc = re.sub(r"<[^>]+>", "", (item.findtext("description") or "")).strip()
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "").strip()
                if not title or title in seen_titles:
                    continue
                seen_titles.add(title)
                items.append({"title": title, "summary": desc[:220], "link": link, "pub_date": pub})
                if len(items) >= limit:
                    break
        except Exception:
            continue
    return items


def score_intel_text(
    text: str, home_team: str, away_team: str
) -> Tuple[float, float, List[str]]:
    """Rule-based Chinese football injury/motivation scorer attributing signals to home/away."""
    if not text:
        return 0.0, 0.0, []

    sentences = re.split(r"[。！？；\n,.!?;]+", text)
    h_score = 0.0
    a_score = 0.0
    tags: List[str] = []

    h_keys = {home_team, home_team[:2]} if len(home_team) >= 2 else {home_team}
    a_keys = {away_team, away_team[:2]} if len(away_team) >= 2 else {away_team}

    for sent in sentences:
        s = sent.strip()
        if not s:
            continue
        has_h = any(k and k in s for k in h_keys) or ("主队" in s)
        has_a = any(k and k in s for k in a_keys) or ("客队" in s)

        for kw, val, tag in POSITIVE_KEYWORDS + NEGATIVE_KEYWORDS:
            if kw in s:
                if has_h and not has_a:
                    h_score += val
                    tags.append(f"主:{tag}")
                elif has_a and not has_h:
                    a_score += val
                    tags.append(f"客:{tag}")
                elif has_h and has_a:
                    # Attribute based on nearest team name occurrence
                    hi = max([s.find(k) for k in h_keys if k in s] or [-1])
                    ai = max([s.find(k) for k in a_keys if k in s] or [-1])
                    ki = s.find(kw)
                    if abs(ki - hi) <= abs(ki - ai):
                        h_score += val * 0.8
                        tags.append(f"主:{tag}")
                    else:
                        a_score += val * 0.8
                        tags.append(f"客:{tag}")

    h_score = max(-1.0, min(1.0, round(h_score, 3)))
    a_score = max(-1.0, min(1.0, round(a_score, 3)))
    dedup_tags = list(dict.fromkeys(tags))[:8]
    return h_score, a_score, dedup_tags


def analyze_match_intel(
    match: Dict[str, Any],
    custom_notes: str = "",
    llm_cfg: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Fetch public news + score injury/motivation signals (+ optional OpenAI-compatible LLM)."""
    home = match.get("home_team") or ""
    away = match.get("away_team") or ""
    league = match.get("league") or ""

    news = fetch_news_rss(home, away, league=league, limit=6)
    combined_text = "\n".join(
        [f"{n['title']}。{n['summary']}" for n in news] + ([custom_notes] if custom_notes else [])
    )
    h_score, a_score, tags = score_intel_text(combined_text, home, away)

    llm_summary = ""
    if llm_cfg and llm_cfg.get("llm_api_base") and llm_cfg.get("llm_api_key"):
        try:
            llm_res = _call_optional_llm(match, news, custom_notes, llm_cfg)
            if llm_res:
                h_score = max(-1.0, min(1.0, float(llm_res.get("home_intel_score", h_score))))
                a_score = max(-1.0, min(1.0, float(llm_res.get("away_intel_score", a_score))))
                if llm_res.get("tags"):
                    tags = list(dict.fromkeys(list(llm_res["tags"]) + tags))[:8]
                llm_summary = str(llm_res.get("summary") or "")
        except Exception:
            pass

    notes_out = custom_notes.strip()
    if llm_summary:
        notes_out = f"[AI研判] {llm_summary}" + (f"\n{notes_out}" if notes_out else "")
    elif not notes_out and news:
        notes_out = f"已自动抓取 {len(news)} 条公开赛事资讯，识别信号: " + ("、".join(tags) if tags else "暂无明显伤停异常")

    return {
        "home_intel_score": round(h_score, 3),
        "away_intel_score": round(a_score, 3),
        "intel_tags": tags,
        "news_items": news,
        "intel_notes": notes_out,
    }


def _call_optional_llm(
    match: Dict[str, Any],
    news: List[Dict[str, str]],
    custom_notes: str,
    llm_cfg: Dict[str, str],
) -> Optional[Dict[str, Any]]:
    base = llm_cfg["llm_api_base"].rstrip("/")
    if not base.endswith("/chat/completions"):
        if base.endswith("/v1"):
            url = f"{base}/chat/completions"
        else:
            url = f"{base}/v1/chat/completions"
    else:
        url = base

    prompt = (
        f"请分析竞彩足球赛事：{match.get('league')} {match.get('home_team')} VS {match.get('away_team')}。\n"
        f"竞彩胜平负赔率：{match.get('pools', {}).get('HAD')}，让球({match.get('goal_line_str')})：{match.get('pools', {}).get('HHAD')}。\n"
        f"新闻摘要：{json.dumps(news[:5], ensure_ascii=False)}\n"
        f"补充情报：{custom_notes}\n"
        "请严格返回 JSON，不要带 markdown 代码块，字段为："
        '{"home_intel_score": -1到1浮点数, "away_intel_score": -1到1浮点数, "tags": ["标签1","标签2"], "summary": "60字以内简评"}'
    )
    resp = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {llm_cfg['llm_api_key']}",
            "Content-Type": "application/json",
        },
        json={
            "model": llm_cfg.get("llm_model") or "gpt-4o-mini",
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": "你是专业足球量化情报分析师，只输出严格JSON。"},
                {"role": "user", "content": prompt},
            ],
        },
        timeout=18,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"].strip()
    m = re.search(r"\{[\s\S]*\}", content)
    if m:
        return json.loads(m.group(0))
    return None


def compute_external_odds_metrics(
    jc_had: Dict[str, float],
    ext_h: Optional[float],
    ext_d: Optional[float],
    ext_a: Optional[float],
    multi_bookies: Optional[List[Tuple[float, float, float]]] = None,
) -> Dict[str, Any]:
    """
    Compare Sporttery HAD odds against external market average / Pinnacle odds
    and compute implied probability, value edge, and Kelly variance.
    """
    if multi_bookies and len(multi_bookies) >= 2:
        hs = [b[0] for b in multi_bookies if b[0] > 1.0]
        ds = [b[1] for b in multi_bookies if b[1] > 1.0]
        as_ = [b[2] for b in multi_bookies if b[2] > 1.0]
        if hs and ds and as_:
            ext_h = sum(hs) / len(hs)
            ext_d = sum(ds) / len(ds)
            ext_a = sum(as_) / len(as_)

    if not (ext_h and ext_d and ext_a and ext_h > 1.0 and ext_d > 1.0 and ext_a > 1.0):
        return {"available": False}

    inv_sum = 1.0 / ext_h + 1.0 / ext_d + 1.0 / ext_a
    ext_return_rate = 1.0 / inv_sum
    p_ext = {
        "H": (1.0 / ext_h) / inv_sum,
        "D": (1.0 / ext_d) / inv_sum,
        "A": (1.0 / ext_a) / inv_sum,
    }

    kelly_var = None
    if multi_bookies and len(multi_bookies) >= 2:
        # Variance of Kelly index across bookmakers (k_i = p_avg * odds_i)
        vars_all = []
        for idx, k in enumerate(["H", "D", "A"]):
            ks = [p_ext[k] * b[idx] for b in multi_bookies]
            mean_k = sum(ks) / len(ks)
            vars_all.append(sum((x - mean_k) ** 2 for x in ks) / len(ks))
        kelly_var = round(sum(vars_all) / 3.0, 5)

    edges = {}
    if jc_had and all(k in jc_had for k in ("H", "D", "A")):
        for k in ("H", "D", "A"):
            edges[k] = round(p_ext[k] * jc_had[k] - 1.0, 4)

    return {
        "available": True,
        "ext_odds": {"H": round(ext_h, 3), "D": round(ext_d, 3), "A": round(ext_a, 3)},
        "ext_return_rate": round(ext_return_rate, 4),
        "ext_probs": {k: round(v, 4) for k, v in p_ext.items()},
        "jc_vs_ext_edge": edges,
        "kelly_var": kelly_var,
    }
