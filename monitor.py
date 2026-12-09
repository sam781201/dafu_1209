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
if os.environ.get("TEST_NOTIFY") == "true":
    notify("🍓 草莓大福監控測試成功\n"+URL)
    raise SystemExit(0)
if not 8 <= now.hour < 24:
    print("Outside monitoring hours")
    raise SystemExit(0)
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(locale="zh-TW")
    response = page.goto(URL, wait_until="domcontentloaded", timeout=45000)
    if not response or response.status >= 400: raise SystemExit("Website unavailable; no stock conclusion")
    page.wait_for_timeout(4500)
    body = page.locator("body").inner_text()
    if "草莓大福" not in body: raise SystemExit("Product page not recognized")
    candidates = page.get_by_role("button",name=re.compile(r"^(加入購物車|立即購買|直接購買|立即訂購|加入購物袋)$"))
    available = any(b.is_visible() and b.is_enabled() and b.get_attribute("aria-disabled") != "true" for b in candidates.all())
    sold = bool(re.search(r"售完|已售罄|缺貨",body))
    status = "candidate" if available and not sold else "sold" if sold and not available else "unknown"
    options = page.locator("select:visible option:not([disabled])").all_text_contents()
    dates = sorted(set(x.strip() for x in options if re.search(r"\d{1,2}[/月-]\d{1,2}",x)))
    announcements = sorted(set(line.strip() for line in body.splitlines() if re.search(r"開賣|加開|加碼|釋出|補貨|預購",line) and re.search(r"\d{1,2}[:：月/]|每日|明日|今日",line) and len(line)<350))
    browser.close()
old = json.loads(STATE.read_text()) if STATE.exists() else {}
messages = []
if status == "candidate" and (old.get("status") != status or old.get("dates") != dates):
    messages.append("🍓 偵測到可操作購買按鈕，可能補貨！請立即進官網確認實際庫存。\n取貨選項："+("、".join(dates) or "請在官網確認"))
if "announcements" in old and old["announcements"] != announcements and announcements:
    messages.append("📢 官網開賣公告變更\n"+"\n".join(announcements))
if messages:
    notify("\n\n".join(messages)+"\n檢查時間："+now.strftime("%Y-%m-%d %H:%M")+"（台灣）\n每組5盒，每單上限2組（以官網為準）\n"+URL)
new = {"status":old.get("status","unknown") if status=="unknown" else status,"dates":old.get("dates",[]) if status=="unknown" else dates,"announcements":announcements or old.get("announcements",[])}
STATE.write_text(json.dumps(new,ensure_ascii=False,indent=2)+"\n")
print("Stock classification:",status)
