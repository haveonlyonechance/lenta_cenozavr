from __future__ import annotations

import argparse
import json
import sys
import time
from urllib.parse import quote, urlsplit

from patchright.sync_api import sync_playwright


MOSCOW_CITY = {
    "centerLat": "55.75322", "centerLng": "37.622552",
    "id": 1, "isDefault": True, "mainDomain": False,
    "name": "Москва и МО", "slug": "moscow",
}
MOSCOW_TK124 = {
    "t": "pickup", "ids": True,
    "ma": {
        "i": 3149, "a": "0124", "t": "ТК124",
        "af": "Москва, 7-я Кожуховская улица, 9 (ТРЦ Мозаика)",
        "ri": 1, "mt": "HM", "s": False,
    },
}


def _build_proxy_config(proxy: str) -> dict:
    """Chromium игнорирует user:pass@ в --proxy-server, поэтому креды отдаём
    отдельными полями. Принимаем `http://u:p@host:port`, `host:port:user:pass`
    и просто `host:port`."""
    raw = proxy.strip()
    if "://" not in raw:
        parts = raw.split(":")
        if len(parts) == 4:
            host, port, user, pwd = parts
            return {"server": f"http://{host}:{port}", "username": user, "password": pwd}
        raw = "http://" + raw

    parsed = urlsplit(raw)
    host = parsed.hostname or ""
    server = f"{parsed.scheme}://{host}"
    if parsed.port:
        server += f":{parsed.port}"
    cfg: dict = {"server": server}
    if parsed.username:
        cfg["username"] = parsed.username
    if parsed.password:
        cfg["password"] = parsed.password
    return cfg


def _preset_cookies():
    return [
        {"name": "App_Cache_City", "value": quote(json.dumps(MOSCOW_CITY, ensure_ascii=False, separators=(",", ":")), safe=""),
         "domain": ".lenta.com", "path": "/"},
        {"name": "App_Cache_CitySlug", "value": "moscow", "domain": ".lenta.com", "path": "/"},
        {"name": "App_Cache_MissionAddressMode",
         "value": quote(json.dumps(MOSCOW_TK124, ensure_ascii=False, separators=(",", ":")), safe=""),
         "domain": ".lenta.com", "path": "/"},
    ]


def solve(proxy: str | None, headless: bool, timeout_s: float = 60.0) -> dict:
    with sync_playwright() as p:
        launch_opts = {
            "channel": "chrome",
            "headless": headless,
            "no_viewport": True,
        }
        ctx_opts = {
            "locale": "ru-RU",
            "timezone_id": "Europe/Moscow",
        }
        if proxy:
            ctx_opts["proxy"] = _build_proxy_config(proxy)

        ctx = p.chromium.launch_persistent_context(
            user_data_dir="", 
            **launch_opts,
            **ctx_opts,
        )
        try:

            ctx.add_cookies(_preset_cookies())
            page = ctx.new_page()
            page.goto("https://lenta.com/", wait_until="domcontentloaded", timeout=int(timeout_s * 1000))

            user_agent = page.evaluate("() => navigator.userAgent")

            deadline = time.time() + timeout_s
            jsid = None
            while time.time() < deadline:
                cookies = ctx.cookies()
                jsid = next((c for c in cookies if c["name"] == "qrator_jsid"), None)
                if jsid:
                    break
                time.sleep(0.3)

            if not jsid:
                raise RuntimeError("qrator_jsid not received within timeout")

            try:
                page.goto("https://lenta.com/catalog/kolbasa-sosiski-754/",
                          wait_until="domcontentloaded", timeout=int(timeout_s * 1000))

                time.sleep(3)
            except Exception as exc:
                print(f"[warn] catalog navigate: {exc}", file=sys.stderr)

            cookie_dict = {
                c["name"]: c["value"] for c in ctx.cookies()
                if c.get("domain", "").endswith("lenta.com")
            }
            return {"cookies": cookie_dict, "user_agent": user_agent}
        finally:
            ctx.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--proxy", default="", help="proxy URL (http://... or socks5://...)")
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--headless", action="store_true")
    args = ap.parse_args()

    try:
        result = solve(args.proxy or None, args.headless, args.timeout)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1

    json.dump(result, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
