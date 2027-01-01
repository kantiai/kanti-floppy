"""Produce narrow Cloudflare Pages middleware for /floppy/ matching kantiai.com's CSP."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from pathlib import Path


def csp_for_html(page: str) -> str:
    scripts = re.findall(r"<script(?:\s+[^>]*)?>([\s\S]*?)</script>", page)
    hashes = []
    for m in re.finditer(r"<script(\s+[^>]*)?>([\s\S]*?)</script>", page):
        attrs = m.group(1) or ""
        if 'type="application/json"' in attrs or "type='application/json'" in attrs:
            continue
        if 'type="application/ld+json"' in attrs or "type='application/ld+json'" in attrs:
            continue
        digest = base64.b64encode(hashlib.sha256(m.group(2).encode("utf-8")).digest()).decode("ascii")
        hashes.append(f"'sha256-{digest}'")
    assert hashes, "Expected at least one executable inline <script> block"
    src_list = " ".join(hashes)
    return (
        f"default-src 'none'; script-src {src_list} 'wasm-unsafe-eval'; "
        "style-src 'unsafe-inline'; worker-src blob:; img-src data: blob:; "
        "connect-src 'none'; frame-ancestors 'none'; form-action 'none'; "
        "base-uri 'none'; object-src 'none'"
    )


def build_middleware(html_path: Path, out_path: Path, route: str = "floppy") -> str:
    policy = csp_for_html(html_path.read_text(encoding="utf-8"))
    code = f"""// Install at functions/{route}/_middleware.js when staging under kantiai.com's global CSP.
export async function onRequest(context) {{
  const response = await context.next()
  const path = new URL(context.request.url).pathname
  if (!['/{route}/', '/{route}', '/{route}/index.html'].includes(path)) return response
  if (!response.headers.get('content-type')?.includes('text/html')) return response
  const result = new Response(response.body, response)
  result.headers.set('Content-Security-Policy', {json.dumps(policy)})
  return result
}}
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(code, encoding="utf-8")
    return policy
