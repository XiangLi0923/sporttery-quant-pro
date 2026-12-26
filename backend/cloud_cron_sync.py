"""Single-shot five-source upload. No application DB, key file or ledger access."""
import base64
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import requests

from . import enrichment, relay
from .sporttery_client import BASE_URL, HEADERS
from research.collect import now


class Stateless:
    """Use a single bounded request per resource, without SportteryClient's SQLite cache."""
    def __init__(self, deadline):
        self.deadline = deadline

    def _get_json(self, path, params, timeout=4):
        left = self.deadline - time.monotonic()
        if left <= .1:
            raise TimeoutError
        r = requests.get(f"{BASE_URL}/{path}", params=params, headers=HEADERS,
                         timeout=min(left, timeout, 4), allow_redirects=False)
        r.raise_for_status()
        doc = r.json()
        if r.status_code != 200 or not doc.get("success"):
            raise ValueError("体彩接口未确认")
        return doc.get("value") or {}

    def fetch_fixed_bonus(self, mid, force_refresh):
        return self._get_json("getFixedBonusV1.qry", {"clientCode":"3001", "matchId":str(mid)})

    def fetch_match_feature(self, mid, force_refresh):
        return self._get_json("getMatchFeatureV1.qry", {"sportteryMatchId":str(mid), "termLimits":"10"})

    def fetch_match_tables(self, mid, force_refresh):
        return self._get_json("getMatchTablesV1.qry", {"sportteryMatchId":str(mid)})


def sync_once(env):
    secret = env.get("SQ_RELAY_PRIVATE_KEY", "").strip()
    if not secret:
        return "skipped"
    key = relay.Ed25519PrivateKey.from_private_bytes(base64.b64decode(secret, validate=True))
    dest = env.get("SQ_RELAY_DEST", relay.DEST).rstrip("/")
    url = urlsplit(dest)
    if (url.scheme != "https" or not url.hostname or url.username is not None or url.password is not None
            or url.query or url.fragment or url.path != "/api/research-sync"):
        raise ValueError("同步地址必须为 HTTPS 研究端点")
    end = time.monotonic() + 42.
    client = Stateless(end-12.)
    value = relay.calendar(client._get_json("getMatchCalculatorV1.qry",
                            {"poolCode":"had,hhad,crs,ttg,hafu", "channel":"c"}))
    mids = [m["matchId"] for m in relay.obs.listed(value) if m["matchStatus"] == "Selling"]
    if not mids:
        return "empty"
    with ThreadPoolExecutor(max_workers=6) as workers:
        results = workers.map(lambda mid: enrichment.fetch_one_match_detail(client, mid), mids)
        details = {str(d["mid"]): d for d in results}
    if not any(d["odds_history"] for d in details.values()):
        raise ValueError("缺少固定奖金快照")
    at = now()
    blob = relay.encode(dict(at=at, value=value, details=details))
    left = end-time.monotonic()
    if left <= 0 or len(blob) > 4*1024*1024:
        raise TimeoutError
    r = requests.post(dest+"/calendar", data=blob, headers=relay.signed(key, "calendar", blob),
                      timeout=left, allow_redirects=False)
    r.raise_for_status()
    ack = r.json()
    if r.status_code != 200 or ack.get("ok") is not True or ack.get("captured") != at:
        raise ValueError("接收端未确认")
    return f"confirmed {len(details)}"


def main():
    if not os.getenv("SQ_RELAY_PRIVATE_KEY", "").strip():
        print("skipped")
        return 0
    try:
        if sys.argv[1:] == ["--once"]:
            print(sync_once(os.environ))
            return 0
        # A stalled DNS lookup or slow stream cannot hold the scheduled job indefinitely.
        return subprocess.run([sys.executable, "-B", "-m", "backend.cloud_cron_sync", "--once"],
                              timeout=45).returncode
    except Exception as exc:
        print("sync failed", type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
