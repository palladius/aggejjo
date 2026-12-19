"""🐍📥 agj_py.agy_import — `agj-py import agy [--dry-run] [--allow] [--json]` (SPEC "Smart defaults").

READ-ONLY on ~/.gemini/: reads agy's deny + ask grants (global and per project), hooks.json,
mcp_config.json and skills, and copies them into ~/.agj/. agy `allow` grants are imported only with
an explicit yes (`--allow`, or `[y/N]` on a TTY); the gate's floor and ceilings still apply on top.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil

from agj_py.grants import Grants, _read, _write
from agj_py.threads import agj_home


def agy_config() -> Path:
    return Path(os.environ.get("AGJ_AGY_CONFIG") or Path.home() / ".gemini" / "config")


def plan(src: Path | None = None) -> dict:
    src = src or agy_config()
    g = _read(src / "config.json").get("userSettings", {}).get("globalPermissionGrants", {})
    projects = []
    for p in sorted((src / "projects").glob("*.json")):
        d = _read(p)
        pg = d.get("permissionGrants", {}).get("permissionGrants", {})
        uris = [r.get("gitFolder", {}).get("folderUri", "") for r in d.get("projectResources", {}).get("resources", [])]
        uris = [u for u in uris if u.startswith("file://")]
        if uris and any(pg.get(k) for k in ("allow", "ask", "deny")):
            projects.append({"name": d.get("name", p.stem), "paths": [u[7:] for u in uris],
                             "deny": pg.get("deny", []), "ask": pg.get("ask", []), "allow": pg.get("allow", [])})
    skills = sorted(d.name for d in (src / "skills").iterdir() if (d / "SKILL.md").is_file()) if (src / "skills").is_dir() else []
    mcp = _read(src / "mcp_config.json").get("mcpServers", {})
    return {"source": str(src), "target": str(agj_home() / "config"),
            "global": {"deny": g.get("deny", []), "ask": g.get("ask", []), "allow": g.get("allow", [])},
            "projects": projects, "hooks": (src / "hooks.json").is_file(),
            "mcp_servers": sorted(mcp), "skills": skills}


def summary(p: dict, allow: bool) -> str:
    n_allow = len(p["global"]["allow"]) + sum(len(x["allow"]) for x in p["projects"])
    lines = [f"📥 agy -> agj import plan  ({p['source']} -> {p['target']})",
             f"   ⛔ deny grants : {len(p['global']['deny'])} global + {sum(len(x['deny']) for x in p['projects'])} project",
             f"   🟠 ask grants  : {len(p['global']['ask'])} global + {sum(len(x['ask']) for x in p['projects'])} project",
             f"   🎟️ allow grants: {n_allow} " + ("(WILL be imported: --allow)" if allow else "(skipped: needs --allow / explicit yes)"),
             f"   🪝 hooks.json  : {'yes' if p['hooks'] else 'none'}",
             f"   🔌 MCP servers : {', '.join(p['mcp_servers']) or 'none'}",
             f"   🧠 skills      : {len(p['skills'])}"]
    return "\n".join(lines)


def apply(p: dict, allow: bool = False) -> dict:
    """Copy into ~/.agj/. Never writes to the agy source."""
    src, dst = Path(p["source"]), agj_home() / "config"
    kinds = ("deny", "ask", "allow") if allow else ("deny", "ask")
    added = 0
    g = Grants(agj_home())  # any project: global writes only
    for k in kinds:
        added += sum(g.add(x, scope="global", kind=k) for x in p["global"][k])
    for proj in p["projects"]:
        for path in proj["paths"]:
            pg = Grants(path)
            added += sum(pg.add(x, scope="project", kind=k) for k in kinds for x in proj[k])
    if p["hooks"] and not (dst / "hooks.json").exists():
        shutil.copy2(src / "hooks.json", dst / "hooks.json")
    if p["mcp_servers"]:
        mine = _read(dst / "mcp_config.json")
        servers = mine.setdefault("mcpServers", {})
        for name, cfg in _read(src / "mcp_config.json").get("mcpServers", {}).items():
            servers.setdefault(name, cfg)
        _write(dst / "mcp_config.json", mine)
    for s in p["skills"]:
        shutil.copytree(src / "skills" / s, dst / "skills" / s, dirs_exist_ok=True, symlinks=True)
    return {"grants_added": added, "skills": len(p["skills"]), "mcp_servers": len(p["mcp_servers"])}


def run(args: list[str], interactive: bool) -> int:
    if not args or args[0] != "agy":
        print("usage: agj-py import agy [--dry-run] [--allow] [--json]")
        return 2
    p = plan()
    allow = "--allow" in args
    if "--dry-run" in args:
        print(json.dumps({**p, "dry_run": True, "import_allow": allow}, ensure_ascii=False) if "--json" in args else
              summary(p, allow) + "\n   (dry run: nothing written)")
        return 0
    print(summary(p, allow))
    if not allow and interactive and (p["global"]["allow"] or any(x["allow"] for x in p["projects"])):
        allow = input("   Import agy ALLOW grants too? [y/N] ").strip().lower() in ("y", "yes", "s", "si", "sì")
    r = apply(p, allow)
    print(f"   ✅ imported: {r['grants_added']} grants, {r['skills']} skills, {r['mcp_servers']} MCP servers")
    return 0
