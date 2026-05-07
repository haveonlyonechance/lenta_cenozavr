"""Прототип решателя Qrator validate-challenge (полный pipeline, без браузера)

Алгоритм (qauth_decoded.js):
    1. GET / -> 401, Set-Cookie: qrator_jsr=<nonce>-<qsessid>-<target>
       где target по умолчанию "00"
    2. _t (line 5537): brute-force counter u, минимальный, такой что
       md5_hex(nonce + str(u)).startswith(target). Для target="00" это в среднем 256 итераций
       Найденный u и есть значение pow=<u> в URL валидатора + d в формуле шифра
    3. Для каждого из трёх полей (ua, br, perf) формируется plaintext,
       генерируется свой prefix i = 4 random hex chars (line 5941-5945),
       поле кодируется как v1$<i>$<base64(ee(utf8(json), F(i + nonce + str(d))))> (line 5947).
       F(s)   = md5_hex(utf8(s))                       (line 4317-4318)
       ee(p,k) = repeating-XOR на уровне байт           (line 5592-5604)
    4. POST /__qrator/validate?pow=<u>&nonce=<nonce>&qsessid=<qsessid>
       Body: {"ua": "v1$...", "br": "v1$...", "perf": "v1$..."}
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse


# криптопримитивы из qauth_decoded.js

def F(s: str) -> bytes:
    """qauth_decoded.js:4317  F(t) одним аргументом -> M(T(t)) = hex(md5(utf8(t)))"""
    return hashlib.md5(s.encode("utf-8")).hexdigest().encode("ascii")


def ee(plaintext: bytes, key: bytes) -> bytes:
    """qauth_decoded.js:5592  repeating-key XOR на байтах"""
    klen = len(key)
    return bytes(b ^ key[i % klen] for i, b in enumerate(plaintext))


def encode_field(field_data: Any, prefix: str, nonce: str, difficulty: int) -> str:
    """v1$<prefix>$<b64(ee(utf8(json), F(prefix+nonce+str(diff))))>"""
    u = json.dumps(field_data, separators=(",", ":")).encode("utf-8")
    key = F(prefix + nonce + str(difficulty))
    return f"v1${prefix}$" + base64.b64encode(ee(u, key)).decode("ascii")


def decode_field(value: str, nonce: str, difficulty: int) -> tuple[str, bytes]:
    head, prefix, b64 = value.split("$", 2)
    assert head == "v1", head
    ct = base64.b64decode(b64)
    pt = ee(ct, F(prefix + nonce + str(difficulty)))
    return prefix, pt


def pow_counter(nonce: str, target: str) -> int:
    """qauth_decoded.js:5537 _t - минимальный u >= 1: md5_hex(nonce+str(u)).startswith(target)"""
    u = 0
    while True:
        u += 1
        if hashlib.md5((nonce + str(u)).encode("ascii")).hexdigest().startswith(target):
            return u


def parse_qrator_jsr(cookie_value: str) -> tuple[str, str, str]:
    """qrator_jsr=<nonce>-<qsessid>-<target>  ->  (nonce, qsessid, target)"""
    parts = cookie_value.split("-")
    if len(parts) != 3:
        raise ValueError(f"unexpected qrator_jsr format: {cookie_value!r}")
    return parts[0], parts[1], parts[2]


def random_prefix() -> str:
    return secrets.token_hex(2)  # 4 hex chars


_PERF_TIMING_DELTAS_MS: dict[str, int] = {
    "@get:loadEventEnd": 0,  
    "@get:loadEventStart": 1410,
    "@get:domComplete": 1410,
    "@get:domContentLoadedEventEnd": 1410,
    "@get:domContentLoadedEventStart": 1409,
    "@get:domInteractive": 1409,
    "@get:domLoading": 513,
    "@get:responseEnd": 508,
    "@get:responseStart": 507,
    "@get:requestStart": 384,
    "@get:secureConnectionStart": 223,
    "@get:connectEnd": 383,
    "@get:connectStart": 98,
    "@get:domainLookupEnd": 97,
    "@get:domainLookupStart": 7,
    "@get:fetchStart": 1,
    "@get:redirectEnd": 0,             # 0
    "@get:redirectStart": 0,           # 0
    "@get:unloadEventEnd": 0,          # 0
    "@get:unloadEventStart": 0,        # 0
    "@get:navigationStart": 0,         # = T0
}
_PERF_TIMING_ZERO = {
    "@get:loadEventEnd", "@get:redirectStart", "@get:redirectEnd",
    "@get:unloadEventStart", "@get:unloadEventEnd",
}


def make_ua_plaintext(ua_string: str, time_s: float) -> dict:
    return {"value": ua_string, "time": time_s}


def make_br_plaintext_chrome(time_s: float) -> dict:
    return {
        "value": {
            "isFirefox": False,
            "isChrome": True,
            "isSafari": False,
            "isOpera": False,
            "isIE": False,
            "isEdge": False,
            "isEdgeChromium": False,
            "isBlink": True,
        },
        "time": time_s,
    }


def make_perf_plaintext(t0_ms: int, time_s: float) -> dict:
    """Дамп прототипа Performance API. t0_ms - момент navigationStart"""
    timing = {}
    for key, delta in _PERF_TIMING_DELTAS_MS.items():
        timing[key] = 0 if key in _PERF_TIMING_ZERO else (t0_ms + delta)

    return {
        "value": {
            "@proto:Performance": {
                "@proto:EventTarget": {},
                "@get:interactionCount": 0,
                "@get:eventCounts": {"@proto:EventCounts": {"@get:size": 36}},
                "@get:memory": {
                    "@proto:Object": {
                        "@get:jsHeapSizeLimit": 4294967296,
                        "@get:usedJSHeapSize": 3282604,
                        "@get:totalJSHeapSize": 6275012,
                    }
                },
                "@get:navigation": {
                    "@proto:PerformanceNavigation": {
                        "@val:TYPE_RESERVED": 255,
                        "@val:TYPE_BACK_FORWARD": 2,
                        "@val:TYPE_RELOAD": 1,
                        "@val:TYPE_NAVIGATE": 0,
                        "@get:redirectCount": 0,
                        "@get:type": 0,
                    }
                },
                "@get:timing": {"@proto:PerformanceTiming": timing},
                "@get:onresourcetimingbufferfull": "_n_",
                "@get:timeOrigin": t0_ms,
            }
        },
        "time": time_s,
    }


def build_validate_payload(
    qrator_jsr: str,
    ua_string: str,
    *,
    snapshot_time_s: float | None = None,
    fixed_prefixes: dict[str, str] | None = None,
) -> tuple[str, dict]:

    nonce, qsessid, target = parse_qrator_jsr(qrator_jsr)
    diff = pow_counter(nonce, target)

    sec, ms_part, _ = nonce.split(".", 2)
    cookie_issued_ms = int(sec) * 1000 + int(ms_part)
    if snapshot_time_s is None:
        snapshot_ms = cookie_issued_ms + 1389
    else:
        snapshot_ms = int(round(snapshot_time_s * 1000))
    snapshot_time_s = snapshot_ms / 1000.0
    t0_ms = snapshot_ms - 1587

    fields_pt = {
        "ua": make_ua_plaintext(ua_string, snapshot_time_s),
        "br": make_br_plaintext_chrome(snapshot_time_s),
        "perf": make_perf_plaintext(t0_ms, snapshot_time_s),
    }

    body = {}
    for name, plaintext in fields_pt.items():
        prefix = (fixed_prefixes or {}).get(name) or random_prefix()
        body[name] = encode_field(plaintext, prefix, nonce, diff)

    url = f"https://lenta.com/__qrator/validate?pow={diff}&nonce={nonce}&qsessid={qsessid}"
    return url, body


def main() -> None:
    ref_path = Path(__file__).parent / "recon_out" / "ref_payload.json"
    ref = json.loads(ref_path.read_text(encoding="utf-8"))

    qs = parse_qs(urlparse(ref["url"]).query)
    nonce = qs["nonce"][0]
    qsessid = qs["qsessid"][0]
    diff_url = int(qs["pow"][0])
    body = json.loads(ref["post_data"])

    print(f"nonce      = {nonce}")
    print(f"qsessid    = {qsessid}")
    print(f"diff (URL) = {diff_url}")
    print()

    decoded_all: dict[str, Any] = {"nonce": nonce, "difficulty": diff_url, "fields": {}}
    for fname in ("ua", "br", "perf"):
        prefix, pt_bytes = decode_field(body[fname], nonce, diff_url)
        decoded = json.loads(pt_bytes.decode("utf-8"))
        decoded_all["fields"][fname] = {"prefix": prefix, "plaintext": decoded}
        rt = encode_field(decoded, prefix, nonce, diff_url)
        print(f"[{fname}] prefix={prefix}  len={len(pt_bytes):4d}  roundtrip {'OK' if rt == body[fname] else 'MISMATCH'}")

    out_path = Path(__file__).parent / "recon_out" / "ref_payload_decoded.json"
    out_path.write_text(json.dumps(decoded_all, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"saved decoded -> {out_path.relative_to(Path(__file__).parent)}")
    print()

    cookie = ref["headers"].get("cookie", "")
    qrator_jsr_val = next((p.split("=", 1)[1] for p in cookie.split("; ") if p.startswith("qrator_jsr=")), None)
    print(f"qrator_jsr = {qrator_jsr_val}")
    n2, q2, target = parse_qrator_jsr(qrator_jsr_val)
    assert (n2, q2) == (nonce, qsessid)
    diff_solved = pow_counter(nonce, target)
    print(f"target      = {target!r}")
    print(f"PoW counter = {diff_solved}  (URL says {diff_url})  -> {'OK' if diff_solved == diff_url else 'MISMATCH'}")
    print()

    perf_decoded = decoded_all["fields"]["perf"]["plaintext"]
    snapshot_time_s = perf_decoded["time"]
    fixed_prefixes = {
        "ua":   decoded_all["fields"]["ua"]["prefix"],
        "br":   decoded_all["fields"]["br"]["prefix"],
        "perf": decoded_all["fields"]["perf"]["prefix"],
    }

    url, generated = build_validate_payload(
        qrator_jsr_val, ua_string=decoded_all["fields"]["ua"]["plaintext"]["value"],
        snapshot_time_s=snapshot_time_s, fixed_prefixes=fixed_prefixes,
    )
    print(f"end-to-end URL: {url}")
    print(f"URL match: {url == ref['url']}")
    for fname in ("ua", "br", "perf"):
        match = generated[fname] == body[fname]
        print(f"  {fname}: {'OK' if match else 'MISMATCH'}")
        if not match:

            _, pt_ref = decode_field(body[fname], nonce, diff_url)
            _, pt_gen = decode_field(generated[fname], nonce, diff_url)
            print(f"    ref pt: {pt_ref.decode('utf-8')[:200]}")
            print(f"    gen pt: {pt_gen.decode('utf-8')[:200]}")


if __name__ == "__main__":
    main()
