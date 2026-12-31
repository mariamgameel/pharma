"""Writes the API descriptions Swagger shows, from the code itself. Run after changing an API: python api-docs/build.py

The back office needs only Python. The four services are included when their packages are installed; otherwise their last files stay.
"""

from __future__ import annotations

import ast
import importlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
APP = ROOT / "nexus_pharmacy"
TYPES = {"str": "string", "int": "integer", "float": "number", "bool": "boolean", "dict": "object", "list": "array"}
SERVICES = {"eta": ("eta-service", 8010), "saudi": ("saudi-service", 8020), "ai": ("ai-service", 8030), "eu": ("eu-service", 8040)}
ERRORS = {
    "403": {"description": "Not signed in, not allowed, or the till is not connected."},
    "417": {"description": "Refused. The reason is in `_server_messages`."},
}


def schema(annotation: ast.expr | None) -> dict:
    names = [p.strip() for p in (ast.unparse(annotation) if annotation else "").split("|")]
    options = [{"type": TYPES[n.split("[")[0]]} for n in names if n.split("[")[0] in TYPES]
    for o in options:
        if o["type"] == "array":
            o["items"] = {}
    return {} if not options else options[0] if len(options) == 1 else {"anyOf": options}


def roles_of(function: ast.FunctionDef, module) -> str:
    """The first role check in the function, as names."""
    found = re.search(r"\b(require_role|require_till_or|only_for)\((?:list\()?(\w+)", ast.unparse(function))
    roles = getattr(module, found[2], None) if found else None
    if not roles:
        return ""
    note = " A connected till may call it before anyone signs in." if found[1] == "require_till_or" else ""
    return f"\n\n**Needs one of these roles:** {', '.join(sorted(roles))}.{note}"


def operation(function: ast.FunctionDef, module, tag: str, guest: bool) -> dict:
    args = function.args.args
    defaults = [None] * (len(args) - len(function.args.defaults)) + list(function.args.defaults)
    properties, required = {}, []
    for arg, default in zip(args, defaults):
        properties[arg.arg] = schema(arg.annotation)
        if default is None:
            required.append(arg.arg)
        elif isinstance(default, ast.Constant) and default.value is not None:
            properties[arg.arg]["default"] = default.value
    doc = ast.get_docstring(function) or ""
    body = {"type": "object", "properties": properties, **({"required": required} if required else {})}
    return {
        "tags": [tag],
        "summary": (doc.splitlines() or [function.name.replace("_", " ").capitalize()])[0],
        "description": doc + ("\n\n**No sign-in:** it checks a code, token or signature itself." if guest else roles_of(function, module)),
        "operationId": f"{tag}.{function.name}",
        "requestBody": {"required": bool(required), "content": {"application/json": {"schema": body}}},
        "responses": {
            "200": {"description": "The answer is in `message`.", "content": {"application/json": {"schema": {
                "type": "object", "properties": {"message": schema(function.returns)}}}}},
            **ERRORS,
        },
        **({"security": []} if guest else {}),
    }


def back_office() -> tuple[dict, dict]:
    sys.path.insert(0, str(APP))
    paths, public = {}, {}
    for path in sorted((APP / "nexus_pharmacy" / "api").glob("*.py")):
        source = path.read_text(encoding="utf-8")
        functions = {n.name: n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)}
        for options, name in re.findall(r"= frappe\.whitelist\((.*?)\)\((\w+)\)", source):
            module = importlib.import_module(f"nexus_pharmacy.api.{path.stem}")
            call = operation(functions[name], module, path.stem, "allow_guest" in options)
            if name.startswith("public_") and path.stem == "integrations":
                public[f"/api/v1/{name.removeprefix('public_')}"] = {"post": {**call, "tags": ["Public API"], "security": [{"key": []}],
                    "summary": f"List {name.removeprefix('public_')}", "description": "The key must be allowed to read this kind of data."}}
            else:
                paths[f"/api/method/nexus_pharmacy.api.{path.stem}.{name}"] = {"post": call}
    office = {
        "openapi": "3.1.0",
        "info": {"title": "Back office (ERPNext app)", "version": "1", "description":
            "Every call the pharmacy app adds to ERPNext. All are POST with JSON; the answer is in `message`.\n\n"
            "Tills go through their own web server, which adds the shared token. They also send `X-Till-Device` (this till's key) "
            "and `X-Till-Session` (who is signed in)."},
        "servers": [{"url": "http://127.0.0.1:8080", "description": "Local Docker"}],
        "security": [{"token": []}],
        "components": {"securitySchemes": {
            "token": {"type": "apiKey", "in": "header", "name": "Authorization", "description": "`token API_KEY:API_SECRET` of an ERPNext user"}}},
        "paths": paths,
    }
    outside = {
        "openapi": "3.1.0",
        "info": {"title": "Public API (other systems)", "version": "1", "description":
            "Read items, stock, orders and sales. An owner makes the key on the Company form in the back office."},
        "servers": [{"url": "http://127.0.0.1:5174", "description": "Local Docker"}],
        "components": {"securitySchemes": {"key": {"type": "apiKey", "in": "header", "name": "X-Pharmacy-Key"}}},
        "paths": public,
    }
    return office, outside


def save(name: str, spec: dict) -> None:
    (HERE / f"{name}.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{name}: {len(spec['paths'])} addresses")


if __name__ == "__main__":
    office, outside = back_office()
    save("office", office)
    save("public", outside)
    for name, (folder, port) in SERVICES.items():
        # Each in its own process: they are all called "app". In memory, so no database file is left behind.
        env_code = "import os,json;os.environ.update(dict.fromkeys(['ETA_DB_PATH','SAUDI_DB_PATH','EU_DB_PATH'],':memory:'));"
        run = subprocess.run([sys.executable, "-c", env_code + "from app.main import app;print(json.dumps(app.openapi()))"],
                             cwd=ROOT / folder, capture_output=True, text=True, encoding="utf-8")
        if run.returncode:
            print(f"{name}: not updated ({run.stderr.strip().splitlines()[-1]})")
            continue
        save(name, {**json.loads(run.stdout.splitlines()[-1]), "servers": [{"url": f"http://127.0.0.1:{port}", "description": "Local Docker"}]})
