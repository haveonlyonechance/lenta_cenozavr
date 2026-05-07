import json
import time
from pathlib import Path

from curl_cffi import requests as cf
from patchright.sync_api import sync_playwright

OUT = Path(__file__).parent / "recon_out"

captured = None

def on_request(req):
    global captured
    if "/__qrator/validate" in req.url:
        captured = {
            "url": req.url,
            "method": req.method,
            "headers": dict(req.headers),
            "post_data": req.post_data,
            "cookies_at_send": None,
        }

print("1) Снимаю payload через patchright")
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        user_data_dir=str(OUT / "udd_ref"),
        channel="chrome",
        headless=False,
        no_viewport=True,
        locale="ru-RU",
        timezone_id="Europe/Moscow",
    )
    page = ctx.new_page()
    page.on("request", on_request)
    page.goto("https://lenta.com/", wait_until="domcontentloaded", timeout=60_000)
    time.sleep(8)
    cookies_browser = ctx.cookies()
    qrator_jsr = next((c["value"] for c in cookies_browser if c["name"] == "qrator_jsr"), None)
    captured["cookies_at_send"] = {c["name"]: c["value"] for c in cookies_browser if c["name"].startswith("qrator")}
    ctx.close()

if not captured:
    print("FATAL: не удалось перехватить validate")
    raise SystemExit(1)

print(f"  url={captured['url']}")
print(f"  body_len={len(captured['post_data'] or '')}")
print(f"  qrator куки во время отправки: {captured['cookies_at_send']}")


(OUT / "ref_payload.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")


print("2) Воспроизведение через curl_cffi")
sess = cf.Session(impersonate="chrome131")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")
sess.headers.update({"User-Agent": UA, "Accept-Language": "ru-RU,ru;q=0.9"})


r0 = sess.get("https://lenta.com/", timeout=15, allow_redirects=False)
print(f"  GET / -> {r0.status_code}, наш qrator_jsr={sess.cookies.get_dict().get('qrator_jsr')}")


sess.cookies.clear()
for k, v in captured["cookies_at_send"].items():
    sess.cookies.set(k, v, domain=".lenta.com")
print(f"  после подмены: {sess.cookies.get_dict()}")


r = sess.post(
    captured["url"],
    data=captured["post_data"],
    headers={
        "Content-Type": "application/json",
        "Accept": "*/*",
        "Origin": "https://lenta.com",
        "Referer": "https://lenta.com/",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
    },
    timeout=15,
    allow_redirects=False,
)
print(f"  POST /__qrator/validate -> {r.status_code} len={len(r.content)} server={r.headers.get('server')!r}")
print(f"  set-cookie={r.headers.get('set-cookie')!r}")
print(f"  cookies after: {sess.cookies.get_dict()}")
print(f"  body[:200]={r.text[:200]!r}")
