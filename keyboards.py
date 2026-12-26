"""Inline keyboards for REMIX Checker bot."""

PLATFORMS = [
    ("flipkart", "🛍 Flipkart"),
    ("zomato", "🍽 Zomato"),
    ("swiggy", "🟠 Swiggy"),
    ("myntra", "📦 Myntra"),
    ("amazon", "🟡 Amazon"),
    ("meesho", "🛒 Meesho"),
    ("bigbasket", "🧺 BigBasket"),
    ("zepto", "🟣 Zepto"),
]


def start_kb():
    return {"inline_keyboard": [
        [{"text": "🔍 Check Number", "callback_data": "ask_check"}],
        [{"text": "📡 Proxies", "callback_data": "proxy_menu"},
         {"text": "📋 Platforms", "callback_data": "platforms"}],
        [{"text": "⚡ Check ALL", "callback_data": "ask_all"}],
    ]}


def platform_kb(mobile: str):
    buttons = []
    row = []
    for key, label in PLATFORMS:
        row.append({"text": label, "callback_data": f"c:{key}:{mobile}"})
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([{"text": "⚡ ALL PLATFORMS", "callback_data": f"c:all:{mobile}"}])
    buttons.append([{"text": "🔙 Back", "callback_data": "start"}])
    return {"inline_keyboard": buttons}


def platforms_list_kb():
    buttons = []
    row = []
    for key, label in PLATFORMS:
        row.append({"text": label, "callback_data": f"info:{key}"})
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([{"text": "🔙 Back", "callback_data": "start"}])
    return {"inline_keyboard": buttons}


def proxy_menu_kb():
    return {"inline_keyboard": [
        [{"text": "📋 List", "callback_data": "proxy_list"},
         {"text": "🔄 Test All", "callback_data": "proxy_test"}],
        [{"text": "➕ Add Proxy", "callback_data": "proxy_add"}],
        [{"text": "🔙 Back", "callback_data": "start"}],
    ]}


def proxy_list_kb(proxies: list):
    buttons = []
    for p in proxies[:12]:
        url = p.get("url", "")
        short = url[:28] + "…" if len(url) > 28 else url
        dot = "🟢" if p.get("ok") else "🔴" if p.get("ok") is False else "⚪"
        buttons.append([{"text": f"{dot} {short}", "callback_data": f"pt:{url[:40]}"}])
    buttons.append([
        {"text": "➕ Add", "callback_data": "proxy_add"},
        {"text": "🔄 Test", "callback_data": "proxy_test"},
    ])
    buttons.append([{"text": "🔙 Back", "callback_data": "proxy_menu"}])
    return {"inline_keyboard": buttons}


def back_kb(target="start"):
    return {"inline_keyboard": [[{"text": "🔙 Back", "callback_data": target}]]}
