#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Simple Swiggy Late-Night Claimer (sessions-only)

import os, re, sys, json, asyncio
from datetime import datetime
from collections import Counter

try:
    import aiohttp
except ImportError:
    print("[!] pip install aiohttp"); sys.exit(1)

SESSIONS_DIR   = "sessions"
OFFER_PAGE     = "https://events.swiggy.com/pick-your-late-night-offer?utm_source=app&utm_medium=share"
NOTIFY_URL     = "https://events.swiggy.com/api/notify"
SLOT_VALUE     = 1

EVENT_UA = ("Mozilla/5.0 (Linux; Android 16; CPH2585 Build/TP1A.220905.001; wv) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 "
            "Chrome/153.0.8010.36 Mobile Safari/537.36")


# ───────────────────────────── load sessions ─────────────────────────────
def load_sessions():
    if not os.path.isdir(SESSIONS_DIR):
        print(f"[!] No '{SESSIONS_DIR}/' folder found."); return []
    out = []
    for name in sorted(os.listdir(SESSIONS_DIR)):
        if not name.endswith(".json"): continue
        path = os.path.join(SESSIONS_DIR, name)
        try:
            with open(path) as f:
                s = json.load(f)
        except Exception as e:
            print(f"  ✗ {name}: unreadable ({e})"); continue
        phone = s.get("mobile") or name[:-5]
        if not s.get("tid"):
            print(f"  ✗ {name}: missing tid"); continue
        out.append({
            "phone":  phone,
            "tid":    s.get("tid", ""),
            "sid":    s.get("sid", ""),
            "token":  s.get("token", ""),
            "device": s.get("deviceId", ""),
        })
    return out


# ───────────────────────────── claim logic ─────────────────────────────
async def fetch_campaign(session):
    """GET the offer page, parse __NEXT_DATA__, compute today's campaign id."""
    async with session.get(OFFER_PAGE,
                           headers={"User-Agent": EVENT_UA, "Accept": "text/html"},
                           timeout=aiohttp.ClientTimeout(total=15)) as r:
        if r.status != 200:
            raise RuntimeError(f"page HTTP {r.status}")
        html = await r.text()

    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
    if not m:
        raise RuntimeError("__NEXT_DATA__ missing")
    nd = json.loads(m.group(1))

    prefix, boundaries, server_time = None, [], None

    def walk(o):
        nonlocal prefix, boundaries
        if isinstance(o, dict):
            if "notifyCampaignIdPrefix" in o and not prefix:
                prefix = o.get("notifyCampaignIdPrefix")
                boundaries = o.get("dayBoundaries") or []
            for v in o.values(): walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(nd)

    try:
        server_time = nd["props"]["pageProps"]["serverCurrentTime"]
    except Exception:
        pass

    if not prefix or not server_time:
        raise RuntimeError("campaign metadata missing")

    now = datetime.fromisoformat(str(server_time).replace("Z", "+00:00"))
    day = 0
    for b in boundaries:
        s = datetime.fromisoformat(str(b["startTime"]))
        e = datetime.fromisoformat(str(b["endTime"]))
        if s <= now < e:
            day = b.get("day", 0); break
    if not day:
        raise RuntimeError("outside day boundaries")

    return f"{prefix}{day}"


async def claim(session, sess, campaign):
    h = {
        "Host": "events.swiggy.com",
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "Origin": "https://events.swiggy.com",
        "Referer": OFFER_PAGE,
        "token": sess["token"],
        "tid": sess["tid"],
        "User-Agent": EVENT_UA,
        "x-requested-with": "in.swiggy.android",
    }
    if sess["sid"]:  h["sid"] = sess["sid"]
    if sess["device"]:
        h["deviceid"] = sess["device"]
        h["swuid"]    = sess["device"]

    # is already voted?
    async with session.get(NOTIFY_URL, params={"campaign": campaign},
                           headers=h, timeout=aiohttp.ClientTimeout(total=12)) as r:
        t = await r.text()
        state = json.loads(t) if t.strip().startswith("{") else {}
    if state.get("shouldNotify") is True and state.get("value"):
        return "already"

    # vote
    async with session.post(NOTIFY_URL,
                            json={"campaign": campaign, "value": SLOT_VALUE, "note": ""},
                            headers=h, timeout=aiohttp.ClientTimeout(total=15)) as r:
        t = await r.text()
        d = json.loads(t) if t.strip().startswith("{") else {}
        msg = str(d.get("status_message") or d.get("message") or f"HTTP {r.status}")
        lm = msg.lower()
        ok = (r.status == 200 and
              (d.get("success") is True
               or d.get("status_code") in (0, 1)
               or any(k in lm for k in ("success", "subscribed", "notify"))))
        if not ok:
            raise RuntimeError(f"rejected: {msg}")
        return "claimed"


# ───────────────────────────── main loop ─────────────────────────────
async def main():
    sessions = load_sessions()
    if not sessions:
        print("\nNo usable sessions.\n"); return

    print(f"\n  Loaded {len(sessions)} session(s)\n")

    results = []
    conn = aiohttp.TCPConnector(ssl=False, limit=20)
    async with aiohttp.ClientSession(connector=conn) as http:
        try:
            campaign = await fetch_campaign(http)
        except Exception as e:
            print(f"  ✗ Could not resolve campaign: {e}\n"); return
        print(f"  Today's campaign: {campaign}\n")

        for s in sessions:
            phone = s["phone"]
            try:
                status = await claim(http, s, campaign)
                icon = "✓" if status in ("claimed", "already") else "✗"
                print(f"  {icon}  +91 {phone:<12}  {status}")
                results.append((phone, status))
            except Exception as e:
                print(f"  ✗  +91 {phone:<12}  error: {e}")
                results.append((phone, f"error: {e}"))

    # summary
    c = Counter(st for _, st in results)
    print("\n  " + "─" * 46)
    print(f"  Sessions processed : {len(results)}")
    print(f"  Claimed now        : {c.get('claimed', 0)}")
    print(f"  Already voted      : {c.get('already', 0)}")
    print(f"  Failed             : {len(results) - c.get('claimed', 0) - c.get('already', 0)}")
    print("  " + "─" * 46 + "\n")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n  stopped\n")