#!/usr/bin/env python3
"""
REMIX Checker Telegram Bot
/check <number>          — all platforms
/check <platform> <num>  — one platform
/proxy add <url>
/proxy list
/proxy test
"""
import os
import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
from keyboards import start_kb, platform_kb, platforms_list_kb, proxy_menu_kb, proxy_list_kb, back_kb
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

TOKEN = os.environ.get("TG_TOKEN", "")
ADMIN_IDS = set(int(x) for x in os.environ.get("ADMIN_IDS", "").split(",") if x.strip().isdigit())
def is_admin(uid):
    return not ADMIN_IDS or uid in ADMIN_IDS
if not TOKEN:
    raise SystemExit("set TG_TOKEN")

BASE = f"https://api.telegram.org/bot{TOKEN}"
DATA = Path(__file__).parent / "data"
DATA.mkdir(exist_ok=True)
PROXY_FILE = DATA / "proxies.json"
proxies_lock = threading.Lock()

def load_proxies():
    with proxies_lock:
        if PROXY_FILE.exists():
            try:
                return json.loads(PROXY_FILE.read_text())
            except Exception:
                return []
        return []

def save_proxies(lst):
    with proxies_lock:
        PROXY_FILE.write_text(json.dumps(lst, indent=2))

def get_proxy():
    lst = load_proxies()
    live = [p for p in lst if p.get("ok")]
    return (live[0] if live else (lst[0] if lst else {})).get("url")

def norm(m):
    d = "".join(c for c in str(m) if c.isdigit())
    return d[-10:] if len(d) >= 10 else d

# ─── Checkers ────────────────────────────────────────────────────────────
def check_flipkart(mobile, proxy=None):
    try:
        from checkers.flipkart import check_flipkart as _ck
        r = _ck(mobile)
        r["platform"] = "flipkart"
        return r
    except Exception as e:
        return {"status": "ERROR", "error": str(e), "platform": "flipkart"}

def check_zomato(mobile, proxy=None):
    try:
        from checkers.zomato import check_zomato as _ck
        r = _ck(mobile)
        r["platform"] = "zomato"
        return r
    except Exception as e:
        return {"status": "ERROR", "error": str(e), "platform": "zomato"}

def check_swiggy(mobile, proxy=None):
    try:
        m = norm(mobile)
        proxies = {"http": proxy, "https": proxy} if proxy else None
        cookie = os.environ.get("SWIGGY_COOKIE", "")
        headers = {
            "Content-Type": "application/json",
            "Platform": "dweb",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Origin": "https://www.swiggy.com",
            "Referer": "https://www.swiggy.com/",
        }
        if cookie:
            headers["Cookie"] = cookie
        r = requests.post(
            "https://www.swiggy.com/dapi/auth/signin-with-check",
            json={"mobile": m, "password": "", "_csrf": ""},
            headers=headers,
            proxies=proxies, timeout=15, verify=False,
        )
        if r.status_code == 403:
            return {"status": "BLOCKED", "mobile": m, "platform": "swiggy", "note": "set SWIGGY_COOKIE"}
        try:
            data = r.json()
        except Exception:
            return {"status": "ERROR", "mobile": m, "platform": "swiggy", "http": r.status_code}
        reg = (data.get("data") or {}).get("registered")
        if reg is True:
            return {"status": "REGISTERED", "mobile": m, "platform": "swiggy"}
        if reg is False:
            return {"status": "NOT_REGISTERED", "mobile": m, "platform": "swiggy"}
        return {"status": "UNKNOWN", "mobile": m, "platform": "swiggy", "raw": data}
    except Exception as e:
        return {"status": "ERROR", "error": str(e)[:120], "platform": "swiggy"}

import asyncio
import sys

def _run_async(coro):
    try:
        return asyncio.get_event_loop().run_until_complete(coro)
    except RuntimeError:
        return asyncio.run(coro)

def _api_check(module_name, cls_name, mobile):
    try:
        mod = __import__(f"core.{module_name}", fromlist=[cls_name])
        cls = getattr(mod, cls_name)
        client = cls()
        res = client.check_number(mobile)
        if hasattr(res, "registered"):
            if res.registered:
                return {"status": "REGISTERED", "mobile": mobile}
            if res.fresh:
                return {"status": "NOT_REGISTERED", "mobile": mobile}
            return {"status": "UNKNOWN", "mobile": mobile, "error": getattr(res, "error", "")}
        return res if isinstance(res, dict) else {"status": "UNKNOWN", "raw": str(res)}
    except Exception as e:
        return {"status": "ERROR", "mobile": mobile, "error": str(e)[:150]}

def check_myntra(mobile, proxy=None):
    try:
        from checkers.myntra_check import check_myntra as _ck
        return _run_async(_ck(mobile))
    except Exception as e:
        return {"status": "ERROR", "platform": "myntra", "error": str(e)[:120]}

def check_meesho(mobile, proxy=None):
    return _api_check("meesho_api", "MeeshoClient", mobile)

def check_bigbasket(mobile, proxy=None):
    try:
        from core.bigbasket_api import BigBasketChecker
        c = BigBasketChecker()
        return _run_async(c.check_number(mobile))
    except Exception as e:
        return {"status": "ERROR", "platform": "bigbasket", "error": str(e)[:120]}

def check_amazon(mobile, proxy=None):
    try:
        from checkers.amazon_check import check_amazon
        return _run_async(check_amazon(mobile))
    except Exception as e:
        return {"status": "ERROR", "platform": "amazon", "error": str(e)[:120]}

def check_zepto(mobile, proxy=None):
    try:
        from checkers.zepto_check import check_zepto
        return _run_async(check_zepto(mobile))
    except Exception as e:
        return {"status": "ERROR", "platform": "zepto", "error": str(e)[:120]}

CHECKERS = {
    "flipkart": check_flipkart,
    "zomato": check_zomato,
    "swiggy": check_swiggy,
    "myntra": check_myntra,
    "amazon": check_amazon,
    "meesho": check_meesho,
    "bigbasket": check_bigbasket,
    "zepto": check_zepto,
}

def check_all(mobile):
    proxy = get_proxy()
    out = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(fn, mobile, proxy): name for name, fn in CHECKERS.items()}
        for fut in as_completed(futs):
            name = futs[fut]
            try:
                out[name] = fut.result()
            except Exception as e:
                out[name] = {"status": "ERROR", "error": str(e)}
    return out

# ─── Telegram ────────────────────────────────────────────────────────────
def send(chat_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if reply_markup:
        payload["reply_markup"] = json.dumps(reply_markup)
    requests.post(f"{BASE}/sendMessage", json=payload, timeout=15)


def loading(chat_id, text="checking"):
    frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
    msg = requests.post(f"{BASE}/sendMessage", json={"chat_id": chat_id, "text": f"{frames[0]} {text}"}, timeout=10).json()
    mid = msg.get("result", {}).get("message_id")
    return mid

def update_msg(chat_id, mid, text):
    if not mid:
        return
    requests.post(f"{BASE}/editMessageText", json={"chat_id": chat_id, "message_id": mid, "text": text}, timeout=10)

def answer_cb(cb_id, text=""):
    requests.post(f"{BASE}/answerCallbackQuery", json={"callback_query_id": cb_id, "text": text}, timeout=10)


def proxy_kb():
    lst = load_proxies()
    buttons = []
    for p in lst[:10]:
        url = p.get("url", "")
        short = url[:30] + "..." if len(url) > 30 else url
        dot = "🟢" if p.get("ok") else "🔴" if p.get("ok") is False else "⚪"
        buttons.append([{"text": f"{dot} {short}", "callback_data": f"pt:{url[:50]}"}])
    buttons.append([{"text": "➕ Add", "callback_data": "pa"}, {"text": "🔄 Test All", "callback_data": "px"}])
    return {"inline_keyboard": buttons}

def format_results(mobile, results):
    lines = [f"<b>{mobile}</b>"]
    for name, r in results.items():
        st = r.get("status", "?")
        icon = "🟢" if st == "REGISTERED" else "🔴" if st == "NOT_REGISTERED" else "⚪"
        lines.append(f"{icon} {name:<10} {st}")
    return "\n".join(lines)

def platform_kb(mobile):
    buttons = []
    row = []
    for i, name in enumerate(CHECKERS.keys()):
        row.append({"text": name, "callback_data": f"c:{name}:{mobile}"})
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([{"text": "ALL", "callback_data": f"c:all:{mobile}"}])
    return {"inline_keyboard": buttons}

def handle(update):
    msg = update.get("message") or {}
    cb = update.get("callback_query")
    if cb:
        data = cb.get("data", "")
        chat_id = cb["message"]["chat"]["id"]
        answer_cb(cb["id"])
        if data.startswith("c:"):
            _, platform, mobile = data.split(":", 2)
            if platform == "all":
                results = check_all(mobile)
                send(chat_id, format_results(mobile, results))
            else:
                fn = CHECKERS.get(platform)
                if fn:
                    r = fn(mobile, get_proxy())
                    st = r.get("status", "?")
                    icon = "🟢" if st == "REGISTERED" else "🔴" if st == "NOT_REGISTERED" else "⚪"
                    send(chat_id, f"{icon} {platform} · {mobile}\n{st}")
        return
    if not msg:
        return
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    if not text:
        return
    parts = text.split()
    cmd = parts[0].split("@")[0].lower()
    if cmd == "/start":
        kb = {"inline_keyboard": [
            [{"text": "🔍 Check Number", "callback_data": "ask_check"}],
            [{"text": "📡 Proxies", "callback_data": "proxy_menu"}],
            [{"text": "📋 Platforms", "callback_data": "platforms"}],
        ]}
        send(chat_id, "<b>REMIX Checker</b>\n\nsend a number or pick below", reply_markup=start_kb())
    elif cmd == "/check":
        if len(parts) == 2:
            mobile = norm(parts[1])
            if len(mobile) != 10:
                send(chat_id, "need 10-digit")
                return
            mid = loading(chat_id, f"checking {mobile}")
            send(chat_id, f"pick platform for <code>{mobile}</code>", reply_markup=platform_kb(mobile))
            results = check_all(mobile)
            send(chat_id, format_results(mobile, results))
        elif len(parts) == 3:
            platform = parts[1].lower()
            mobile = norm(parts[2])
            fn = CHECKERS.get(platform)
            if not fn:
                send(chat_id, "unknown platform")
                return
            r = fn(mobile, get_proxy())
            st = r.get("status", "?")
            icon = "🟢" if st == "REGISTERED" else "🔴" if st == "NOT_REGISTERED" else "⚪"
            send(chat_id, f"{icon} {platform} · {mobile}\n{st}")
        else:
            send(chat_id, "usage: /check <number> or /check <platform> <number>")
    
    elif cmd == "/late":
        if not is_admin(msg["from"]["id"]):
            send(chat_id, "admin only")
            return
        send(chat_id, "running late-night claim...")
        try:
            import subprocess, sys
            r = subprocess.run([sys.executable, "checkers/swiggy_late.py"], capture_output=True, text=True, timeout=120)
            out = (r.stdout or r.stderr or "no output")[-3000:]
            send(chat_id, f"<pre>{out}</pre>")
        except Exception as e:
            send(chat_id, f"error: {e}")

    elif cmd == "/proxy":
        if not is_admin(msg["from"]["id"]):
            send(chat_id, "admin only")
            return
        if len(parts) < 2:
            send(chat_id, "/proxy add <url>\n/proxy list\n/proxy test")
            return
        sub = parts[1].lower()
        if sub == "add" and len(parts) >= 3:
            url = parts[2]
            lst = load_proxies()
            if not any(p.get("url") == url for p in lst):
                lst.append({"url": url, "ok": None})
                save_proxies(lst)
            send(chat_id, f"added {url}")
        elif sub == "list":
            lst = load_proxies()
            if not lst:
                send(chat_id, "no proxies")
            else:
                lines = [f"{'🟢' if p.get('ok') else '🔴' if p.get('ok') is False else '⚪'} {p['url']}" for p in lst]
                send(chat_id, "proxies", reply_markup=proxy_kb())
        elif sub == "test":
            lst = load_proxies()
            for p in lst:
                try:
                    r = requests.get("https://api.ipify.org?format=json", proxies={"http": p["url"], "https": p["url"]}, timeout=10, verify=False)
                    p["ok"] = r.status_code == 200
                except Exception:
                    p["ok"] = False
            save_proxies(lst)
            send(chat_id, "tested")


def _health_server():
    from http.server import BaseHTTPRequestHandler, HTTPServer
    port = int(os.environ.get("PORT", 10000))
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
        def log_message(self, *a):
            pass
    HTTPServer(("0.0.0.0", port), H).serve_forever()

import threading
threading.Thread(target=_health_server, daemon=True).start()

def main():
    offset = 0
    print("bot polling...")
    while True:
        try:
            r = requests.get(f"{BASE}/getUpdates", params={"offset": offset, "timeout": 30}, timeout=35)
            for u in r.json().get("result", []):
                offset = u["update_id"] + 1
                try:
                    handle(u)
                except Exception as e:
                    print("handle error", e)
        except Exception as e:
            print("poll error", e)
            time.sleep(2)

if __name__ == "__main__":
    main()
