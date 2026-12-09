import os, json, re, pathlib, urllib.request, urllib.parse, urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

URL = "https://www.wagashi.com.tw/products/strawberry-dafu"
STATE = pathlib.Path("monitor-state.json")
now = datetime.now(ZoneInfo("Asia/Taipei"))
def notify(message):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        raise SystemExit("Configure Telegram secrets first")
    data = urllib.parse.urlencode({"chat_id":chat,"text":message}).encode()
    try:
        with urllib.request.urlopen("https://api.telegram.org/bot"+token+"/sendMessage", data=data, timeout=20) as response:
            if not json.load(response).get("ok"): raise ValueError()
    except urllib.error.HTTPError as exc:
        hints = {400: "Bad request: verify numeric Chat ID and start your own bot", 401: "Unauthorized: invalid Bot Token", 403: "Forbidden: bot blocked or chat not started", 404: "Not found: verify Bot Token", 429: "Rate limited: retry later"}
        raise SystemExit(f"Telegram HTTP {exc.code}: {hints.get(exc.code, 'API request failed')}") from None
    except Exception as exc:
        raise SystemExit("Telegram connection or response failed: " + type(exc).__name__) from None
PRODUCTS = [
    ("five", "五盒組（40顆）", URL, "NT$3,250；每單最多2組"),
    ("single", "單盒組（8顆）", URL+"-1box", "NT$650；每單限1盒"),
]
if os.environ.get("TEST_NOTIFY") == "true":
    notify("🍓 雙商品監控測試成功\n"+"\n".join(name+"："+url for _,name,url,_ in PRODUCTS))
    raise SystemExit(0)
if not 8 <= now.hour < 24:
    print("Outside monitoring hours")
    raise SystemExit(0)
old = json.loads(STATE.read_text()) if STATE.exists() else {}
states = old.get("products", {})
if not states and "status" in old:
    states["five"] = old
errors = []
with sync_playwright() as p:
    browser = p.chromium.launch()
    for key,name,url,limit in PRODUCTS:
        page = browser.new_page(locale="zh-TW")
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=45000)
            if not response or response.status >= 400:
                raise ValueError("Website unavailable")
            page.wait_for_timeout(4500)
            body = page.locator("body").inner_text()
            if "草莓大福" not in body:
                raise ValueError("Product page not recognized")
            candidates = page.get_by_role("button",name=re.compile(r"^(加入購物車|立即購買|直接購買|立即訂購|加入購物袋)$"))
            available = any(b.is_visible() and b.is_enabled() and b.get_attribute("aria-disabled") != "true" for b in candidates.all())
            sold = bool(re.search(r"售完|已售罄|缺貨",body))
            status = "candidate" if available else "sold" if sold else "unknown"
            options = page.locator("select:visible option:not([disabled])").all_text_contents()
            dates = sorted(set(x.strip() for x in options if re.search(r"\d{1,2}[/月-]\d{1,2}",x)))
            announcements = sorted(set(line.strip() for line in body.splitlines() if re.search(r"開賣|加開|加碼|釋出|補貨|預購",line) and re.search(r"\d{1,2}[:：月/]|每日|明日|今日",line) and len(line)<350))
            previous = states.get(key,{})
            messages = []
            if status == "candidate" and (previous.get("status") != status or previous.get("dates") != dates):
                messages.append("🍓 "+name+"：偵測到可操作購買按鈕，可能補貨！請立即確認官網實際庫存。\n取貨選項："+("、".join(dates) or "請在官網確認"))
            if "announcements" in previous and previous["announcements"] != announcements and announcements:
                messages.append("📢 "+name+"：官網開賣公告變更\n"+"\n".join(announcements))
            if messages:
                notify("\n\n".join(messages)+"\n檢查時間："+now.strftime("%Y-%m-%d %H:%M")+"（台灣）\n"+limit+"（以官網為準）\n"+url)
            states[key] = {"status":previous.get("status","unknown") if status=="unknown" else status,"dates":previous.get("dates",[]) if status=="unknown" else dates,"announcements":announcements or previous.get("announcements",[])}
            print(key, "Stock classification:",status)
        except Exception as exc:
            print(key, "Check failed:", type(exc).__name__)
            errors.append(key)
        finally:
            page.close()
    browser.close()
STATE.write_text(json.dumps({"products":states},ensure_ascii=False,indent=2)+"\n")
if errors:
    print("Unverified products:", ", ".join(errors))
if len(errors)==len(PRODUCTS):
    raise SystemExit("Both checks failed")
