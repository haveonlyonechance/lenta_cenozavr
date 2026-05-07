"""Расшифровывает все 41 поле свежего payload."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from solver_proto import decode_field

ROOT = Path(__file__).parent
ref = json.loads((ROOT / "recon_out" / "ref_payload.json").read_text(encoding="utf-8"))
qs = parse_qs(urlparse(ref["url"]).query)
nonce = qs["nonce"][0]
diff = int(qs["pow"][0])
body = json.loads(ref["post_data"])

print(f"nonce={nonce}, diff={diff}, fields={len(body)}")

decoded_full = {"nonce": nonce, "difficulty": diff, "fields": {}}

for fname in body:
    val = body[fname]
    try:
        prefix, pt_bytes = decode_field(val, nonce, diff)
        try:
            pt_str = pt_bytes.decode("utf-8")
            obj = json.loads(pt_str)
            decoded_full["fields"][fname] = {"prefix": prefix, "plaintext": obj}
            head = json.dumps(obj, ensure_ascii=False)
            if len(head) > 200:
                head = head[:200] + f"...+{len(head)-200}"
            print(f"[{fname:8s}] cipher={len(val):5d}  prefix={prefix}  pt={len(pt_bytes):5d}  {head}")
        except Exception:
            print(f"[{fname:8s}] cipher={len(val):5d}  prefix={prefix}  pt={len(pt_bytes):5d}  (NOT JSON: {pt_bytes[:60]!r})")
    except Exception as exc:
        print(f"[{fname:8s}] DECODE FAIL: {exc}")

out = ROOT / "recon_out" / "ref_payload_decoded_v2.json"
out.write_text(json.dumps(decoded_full, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\nsaved -> {out.relative_to(ROOT)}")
