#!/usr/bin/env python3
"""Summarize an OpenAPI 3.x / Swagger 2.0 spec into a compact endpoint inventory for test planning.

Prints Markdown (default) or JSON: API title/version, servers, security schemes, an
operation table (method, path, operationId/summary, tags, auth, documented responses),
and testing signals (operations with no documented 4xx responses, unauthenticated
operations, deprecated operations) that feed the gap register.

JSON specs need only the standard library. YAML specs need PyYAML (pip install pyyaml).

Exit codes: 0 ok · 2 usage / file not found · 3 YAML without PyYAML, or unsupported file
            · 4 parse error or not an OpenAPI/Swagger document
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

METHODS = ["get", "put", "post", "delete", "options", "head", "patch", "trace"]


class SpecError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def load_spec(path: Path):
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    stripped = text.lstrip()
    if path.suffix.lower() == ".json" or stripped[:1] in ("{", "["):
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise SpecError(4, f"invalid JSON: {exc}") from exc
    try:
        import yaml  # type: ignore
    except ImportError as exc:
        raise SpecError(3, "YAML spec needs PyYAML (pip install pyyaml) or a JSON copy of the spec") from exc
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise SpecError(4, f"invalid YAML: {exc}") from exc


def _auth_label(security, schemes):
    if security is None:
        return None
    if security == []:
        return "none"
    names = []
    for requirement in security:
        if not requirement:
            names.append("optional")
            continue
        names.append("+".join(sorted(requirement.keys())))
    return " or ".join(names) if names else "none"


def _scheme_desc(name, s):
    kind = s.get("type", "?")
    if kind == "http":
        return f"{name} (http {s.get('scheme', '')}{' ' + s['bearerFormat'] if s.get('bearerFormat') else ''})"
    if kind == "apiKey":
        return f"{name} (apiKey in {s.get('in', '?')} '{s.get('name', '?')}')"
    if kind == "oauth2":
        flows = s.get("flows") or ({s.get("flow"): {}} if s.get("flow") else {})
        return f"{name} (oauth2: {', '.join(sorted(flows))})"
    if kind == "openIdConnect":
        return f"{name} (openIdConnect)"
    return f"{name} ({kind})"


def summarize(spec, max_ops: int):
    if not isinstance(spec, dict) or not ("openapi" in spec or "swagger" in spec):
        raise SpecError(4, "not an OpenAPI 3.x or Swagger 2.0 document (missing 'openapi'/'swagger' key)")
    info = spec.get("info") or {}
    v3 = "openapi" in spec
    if v3:
        servers = [s.get("url", "") for s in spec.get("servers") or [] if isinstance(s, dict)]
        schemes = (spec.get("components") or {}).get("securitySchemes") or {}
    else:
        base = f"{spec.get('host', '')}{spec.get('basePath', '')}"
        servers = [f"{sch}://{base}" for sch in spec.get("schemes") or ["https"]] if base else []
        schemes = spec.get("securityDefinitions") or {}
    global_security = spec.get("security")
    ops, signals = [], {"no_4xx": [], "unauthenticated": [], "deprecated": []}
    for path, item in sorted((spec.get("paths") or {}).items()):
        if not isinstance(item, dict):
            continue
        for method in METHODS:
            op = item.get(method)
            if not isinstance(op, dict):
                continue
            codes = sorted(str(c) for c in (op.get("responses") or {}).keys())
            security = op.get("security", global_security)
            auth = _auth_label(security, schemes)
            ref = f"{method.upper()} {path}"
            if not any(c.startswith("4") or c.lower() == "default" for c in codes):
                signals["no_4xx"].append(ref)
            if auth in (None, "none") or (auth and "optional" in auth):
                signals["unauthenticated"].append(ref)
            if op.get("deprecated"):
                signals["deprecated"].append(ref)
            ops.append({
                "method": method.upper(),
                "path": path,
                "operation": op.get("operationId") or (op.get("summary") or "")[:80],
                "summary": (op.get("summary") or op.get("description") or "").strip().split("\n")[0][:100],
                "tags": op.get("tags") or [],
                "auth": auth or "unspecified",
                "responses": codes,
                "has_body": bool(op.get("requestBody")) or any(
                    isinstance(p, dict) and p.get("in") in ("body", "formData") for p in op.get("parameters") or []),
                "deprecated": bool(op.get("deprecated")),
            })
    by_method = {}
    for o in ops:
        by_method[o["method"]] = by_method.get(o["method"], 0) + 1
    return {
        "title": info.get("title", "Untitled API"),
        "version": info.get("version", "?"),
        "spec_version": spec.get("openapi") or spec.get("swagger"),
        "servers": servers,
        "security_schemes": [_scheme_desc(n, s) for n, s in sorted(schemes.items()) if isinstance(s, dict)],
        "global_security": _auth_label(global_security, schemes) or "none declared",
        "operation_count": len(ops),
        "by_method": dict(sorted(by_method.items())),
        "tags": sorted({t for o in ops for t in o["tags"]}),
        "operations": ops[:max_ops],
        "truncated": len(ops) > max_ops,
        "signals": signals,
    }


def to_markdown(s) -> str:
    def cell(v):
        return str(v).replace("|", "\\|").replace("\n", " ")

    lines = [
        f"# API Summary: {s['title']} (v{s['version']}) — spec {s['spec_version']}",
        "",
        f"- **Servers:** {', '.join(s['servers']) or 'none declared'}",
        f"- **Security schemes:** {'; '.join(s['security_schemes']) or 'none declared'}",
        f"- **Global security:** {s['global_security']}",
        f"- **Operations:** {s['operation_count']} ("
        + ", ".join(f"{m} {n}" for m, n in s["by_method"].items()) + ")",
        f"- **Tags:** {', '.join(s['tags']) or 'none'}",
        "",
        "| Method | Path | Operation | Tags | Auth | Responses | Body |",
        "|---|---|---|---|---|---|---|",
    ]
    for o in s["operations"]:
        name = o["operation"] + (" (deprecated)" if o["deprecated"] else "")
        lines.append("| " + " | ".join(cell(v) for v in [
            o["method"], o["path"], name or "—", ", ".join(o["tags"]) or "—", o["auth"],
            ", ".join(o["responses"]) or "—", "yes" if o["has_body"] else "no"]) + " |")
    if s["truncated"]:
        lines.append(f"\n_Truncated: showing {len(s['operations'])} of {s['operation_count']} operations "
                     f"(raise --max-ops to see all)._")
    sig = s["signals"]
    lines += ["", "## Testing signals (gap-register candidates)", ""]
    lines.append(f"- **No documented 4xx/default response ({len(sig['no_4xx'])}):** "
                 + (", ".join(sig["no_4xx"][:30]) or "none") + (" …" if len(sig["no_4xx"]) > 30 else ""))
    lines.append(f"- **Unauthenticated or optional auth ({len(sig['unauthenticated'])}):** "
                 + (", ".join(sig["unauthenticated"][:30]) or "none")
                 + (" …" if len(sig["unauthenticated"]) > 30 else ""))
    lines.append(f"- **Deprecated ({len(sig['deprecated'])}):** " + (", ".join(sig["deprecated"]) or "none"))
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="summarize_openapi.py",
        description="Summarize an OpenAPI 3.x / Swagger 2.0 spec (JSON or YAML) into an endpoint inventory.",
        epilog="Exit codes: 0 ok · 2 not found · 3 YAML without PyYAML · 4 parse error / not OpenAPI.",
    )
    ap.add_argument("spec", help="path to the OpenAPI/Swagger file (.json, .yaml, .yml)")
    ap.add_argument("--format", choices=["md", "json"], default="md", help="output format (default md)")
    ap.add_argument("--max-ops", type=int, default=300, help="max operations listed (default 300)")
    args = ap.parse_args(argv)
    path = Path(args.spec).expanduser()
    try:
        if not path.is_file():
            raise SpecError(2, f"spec file not found: {args.spec}")
        summary = summarize(load_spec(path), args.max_ops)
    except SpecError as exc:
        sys.stderr.write(f"summarize_openapi: error: {exc}\n")
        return exc.code
    if args.format == "json":
        sys.stdout.write(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(to_markdown(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
