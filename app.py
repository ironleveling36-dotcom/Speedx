#!/usr/bin/env python3
"""
REMIX Checker Panel — super-fast multi-platform registration checker.
Flipkart, Zomato, Swiggy, Myntra, Amazon, Meesho, BigBasket, Zepto.
Proxy-aware. One-click all platforms.
"""
import json
import os
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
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
    if live:
        return live[0].get("url")
    return lst[0].get("url") if lst else None

# ─── Flipkart (HTTP, fast) ───────────────────────────────────────────────
def check_flipkart(mobile, proxy=None):
    try:
        from checkers.flipkart import check_flipkart as _ck
        # inject proxy if the module supports it; otherwise direct
        return _ck(mobile)
    except Exception as e:
        return {"status": "ERROR", "mobile": mobile, "error": str(e), "platform": "flipkart"}

# ─── Zomato (HTTP fallback) ──────────────────────────────────────────────
def check_zomato(mobile, proxy=None):
    try:
        from checkers.zomato import check_zomato as _ck
        return _ck(mobile)
    except Exception as e:
        return {"status": "ERROR", "mobile": mobile, "error": str(e), "platform": "zomato"}

# ─── Swiggy (lightweight HTTP attempt) ───────────────────────────────────
def check_swiggy(mobile, proxy=None):
    try:
        import requests
        m = "".join(c for c in mobile if c.isdigit())[-10:]
        proxies = {"http": proxy, "https": proxy} if proxy else None
        r = requests.post(
            "https://www.swiggy.com/dapi/auth/signin-with-check",
            json={"mobile": m, "password": "", "_csrf": ""},
            headers={"Content-Type": "application/json", "Platform": "dweb"},
            proxies=proxies, timeout=12, verify=False,
        )
        data = r.json()
        reg = (data.get("data") or {}).get("registered")
        if reg is True:
            return {"status": "REGISTERED", "mobile": m, "platform": "swiggy"}
        if reg is False:
            return {"status": "NOT_REGISTERED", "mobile": m, "platform": "swiggy"}
        return {"status": "UNKNOWN", "mobile": m, "platform": "swiggy", "raw": data}
    except Exception as e:
        return {"status": "ERROR", "mobile": mobile, "error": str(e), "platform": "swiggy"}

# ─── Placeholders for heavier ones (Playwright path) ─────────────────────
def check_myntra(mobile, proxy=None):
    return {"status": "SKIP", "mobile": mobile, "platform": "myntra", "note": "requires ProMyntra API or Playwright"}

def check_amazon(mobile, proxy=None):
    return {"status": "SKIP", "mobile": mobile, "platform": "amazon", "note": "requires Playwright"}

def check_meesho(mobile, proxy=None):
    return {"status": "SKIP", "mobile": mobile, "platform": "meesho", "note": "requires MeeshoClient"}

def check_bigbasket(mobile, proxy=None):
    return {"status": "SKIP", "mobile": mobile, "platform": "bigbasket", "note": "requires saved session"}

def check_zepto(mobile, proxy=None):
    return {"status": "SKIP", "mobile": mobile, "platform": "zepto", "note": "requires Playwright + WAF"}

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

def normalize(m):
    d = "".join(c for c in str(m) if c.isdigit())
    return d[-10:] if len(d) >= 10 else d

@app.route("/")
def index():
    return render_template("panel.html", platforms=list(CHECKERS.keys()))

@app.route("/api/check/<platform>", methods=["POST"])
def api_check_one(platform):
    data = request.get_json(force=True, silent=True) or {}
    mobile = normalize(data.get("mobile", ""))
    if len(mobile) != 10 or mobile[0] not in "6789":
        return jsonify({"status": "ERROR", "error": "invalid 10-digit"})
    fn = CHECKERS.get(platform)
    if not fn:
        return jsonify({"status": "ERROR", "error": "unknown platform"})
    proxy = get_proxy()
    t0 = time.time()
    res = fn(mobile, proxy)
    res["ms"] = int((time.time() - t0) * 1000)
    res["platform"] = platform
    return jsonify(res)

@app.route("/api/check/all", methods=["POST"])
def api_check_all():
    data = request.get_json(force=True, silent=True) or {}
    mobile = normalize(data.get("mobile", ""))
    if len(mobile) != 10 or mobile[0] not in "6789":
        return jsonify({"status": "ERROR", "error": "invalid 10-digit"})
    proxy = get_proxy()
    results = {}
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(fn, mobile, proxy): name for name, fn in CHECKERS.items()}
        for fut in as_completed(futs):
            name = futs[fut]
            try:
                results[name] = fut.result()
            except Exception as e:
                results[name] = {"status": "ERROR", "error": str(e)}
    return jsonify({"mobile": mobile, "ms": int((time.time() - t0) * 1000), "results": results})

@app.route("/api/proxies", methods=["GET"])
def api_proxies_list():
    return jsonify({"proxies": load_proxies()})

@app.route("/api/proxies", methods=["POST"])
def api_proxies_add():
    data = request.get_json(force=True, silent=True) or {}
    url = str(data.get("url", "")).strip()
    if not url:
        return jsonify({"error": "url required"}), 400
    lst = load_proxies()
    if not any(p.get("url") == url for p in lst):
        lst.append({"url": url, "ok": None, "ms": 0, "error": ""})
        save_proxies(lst)
    return jsonify({"proxies": lst})

@app.route("/api/proxies/test", methods=["POST"])
def api_proxies_test():
    data = request.get_json(force=True, silent=True) or {}
    url = str(data.get("url", "")).strip()
    import requests
    t0 = time.time()
    try:
        r = requests.get("https://api.ipify.org?format=json", proxies={"http": url, "https": url}, timeout=12, verify=False)
        ms = int((time.time() - t0) * 1000)
        ok = r.status_code == 200
        err = "" if ok else f"HTTP {r.status_code}"
    except Exception as e:
        ms = int((time.time() - t0) * 1000)
        ok = False
        err = str(e)[:120]
    lst = load_proxies()
    for p in lst:
        if p.get("url") == url:
            p["ok"] = ok
            p["ms"] = ms
            p["error"] = err
    save_proxies(lst)
    return jsonify({"url": url, "ok": ok, "ms": ms, "error": err})

@app.route("/api/proxies/bulk", methods=["POST"])
def api_proxies_bulk():
    data = request.get_json(force=True, silent=True) or {}
    text = str(data.get("text", ""))
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    lst = load_proxies()
    added = 0
    for url in lines:
        if not any(p.get("url") == url for p in lst):
            lst.append({"url": url, "ok": None, "ms": 0, "error": ""})
            added += 1
    save_proxies(lst)
    return jsonify({"added": added, "total": len(lst)})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    app.run(host="0.0.0.0", port=port, debug=False)
