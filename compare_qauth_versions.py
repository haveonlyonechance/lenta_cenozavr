"""Сравнение поведения двух версий qauth.js (старый сохранённый vs свежескачанный)"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from curl_cffi import requests

from solver_proto import decode_field

ROOT = Path(__file__).parent
RECON = ROOT / "recon_out"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36")


def get_fresh_cookie() -> str:
    s = requests.Session(impersonate="chrome131")
    s.headers.update({"User-Agent": UA, "Accept-Language": "ru-RU,ru;q=0.9"})
    r = s.get("https://lenta.com/")
    print(f"  GET / -> {r.status_code}")
    cookie = s.cookies.get("qrator_jsr")
    print(f"  qrator_jsr = {cookie}")
    if not cookie:
        raise SystemExit("no qrator_jsr cookie")
    return cookie


def fetch_live_qauth(out_path: Path) -> None:
    s = requests.Session(impersonate="chrome131")
    s.headers.update({"User-Agent": UA})
    r = s.get("https://lenta.com/__qrator/qauth.js")
    out_path.write_text(r.text, encoding="utf-8")
    print(f"  saved live qauth.js: {len(r.text)} bytes -> {out_path.name}")


def run_solve_js(cookie: str, qauth_path: Path) -> dict:
    cmd = ["node", str(ROOT / "solve.js"), cookie, str(qauth_path)]
    print(f"  $ {' '.join(cmd)}")
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT), timeout=60)
    print(f"stderr tail")
    for line in proc.stderr.splitlines()[-20:]:
        print(f"  | {line}")
    if proc.returncode != 0:
        raise SystemExit(1)
    return json.loads(proc.stdout.strip())


def analyze(label: str, captured: dict, nonce: str) -> None:
    print(f"[{label}]")
    print(f"  url   : {captured['url']}")
    qs = parse_qs(urlparse(captured["url"]).query)
    diff = int(qs["pow"][0])
    print(f"  diff  : {diff}")
    body = json.loads(captured["body"])

    candidates_c = {
        "from-cookie": nonce,
        "empty (jsdom-bug)": "",
    }
    for fname in ("ua", "br", "perf"):
        v = body.get(fname)
        if not v:
            print(f"  [{fname}] missing")
            continue
        print(f"  [{fname}] cipher len={len(v)}")
        for label_c, c in candidates_c.items():
            try:
                prefix, pt = decode_field(v, c, diff)
                try:
                    obj = json.loads(pt.decode("utf-8"))
                    head = json.dumps(obj, ensure_ascii=False)
                    if len(head) > 350:
                        head = head[:350] + f"...+{len(head)-350}"
                    print(f"    [c={label_c}] OK prefix={prefix} pt_len={len(pt)} JSON: {head}")
                    break  
                except Exception:
                    print(f"    [c={label_c}] decoded but not JSON: {pt[:60]!r}")
            except Exception as exc:
                print(f"    [c={label_c}] DECODE-FAIL: {exc}")


def main() -> None:
    print("[1] Fresh cookie")
    cookie = get_fresh_cookie()
    nonce = cookie.split("-")[0]

    print("\n[2] Fetch live qauth.js")
    live_path = RECON / "qauth_live.js"
    fetch_live_qauth(live_path)

    print("\n[3] Run solve.js on saved qauth.js (the one our decoder is based on)")
    cap_old = run_solve_js(cookie, RECON / "qauth.js")

    print("\n[4] Run solve.js on qauth_live.js (fresh download)")
    cap_new = run_solve_js(cookie, live_path)

    analyze("OLD qauth.js", cap_old, nonce)
    analyze("LIVE qauth.js", cap_new, nonce)

    print("summary")
    print(f"  cookie nonce: {nonce}")
    old_diff = parse_qs(urlparse(cap_old["url"]).query)["pow"][0]
    new_diff = parse_qs(urlparse(cap_new["url"]).query)["pow"][0]
    print(f"  pow (old)   : {old_diff}")
    print(f"  pow (new)   : {new_diff}")
    print(f"  matches?    : {old_diff == new_diff}")


if __name__ == "__main__":
    main()
