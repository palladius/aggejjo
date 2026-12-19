"""🐍🎟️ agj_py.grants — "Always allow" grants persisted in agy syntax and agy files, under ~/.agj/.

Same files, keys and strings as Antigravity (SPEC "Antigravity Parity"), with ~/.gemini -> ~/.agj:
  global : ~/.agj/config/config.json           userSettings.globalPermissionGrants.{allow,ask,deny}
  project: ~/.agj/config/projects/<uuid>.json  permissionGrants.permissionGrants.{allow,ask,deny}
           (project found by projectResources.resources[].gitFolder.folderUri == file://<project>)
  repo   : <project>/.agents/settings.json     permissions.{deny,ask}; `allow` is IGNORED (a cloned repo
           can't self-approve).
Never writes into ~/.gemini/. Pure stdlib.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import uuid

from agj_py.threads import agj_home

KINDS = ("allow", "ask", "deny")


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def project_uri(project: str | Path) -> str:
    return "file://" + str(Path(project).resolve())


class Grants:
    def __init__(self, project: str | Path, home: str | Path | None = None):
        self.project = str(Path(project).resolve())
        self.home = Path(home) if home else agj_home()
        self.config_path = self.home / "config" / "config.json"

    # --- files -------------------------------------------------------------------------
    def project_path(self, create: bool = False) -> Path | None:
        uri = project_uri(self.project)
        for p in sorted((self.home / "config" / "projects").glob("*.json")):
            res = _read(p).get("projectResources", {}).get("resources", [])
            if any(r.get("gitFolder", {}).get("folderUri", "").rstrip("/") == uri for r in res):
                return p
        if not create:
            return None
        pid = str(uuid.uuid4())
        p = self.home / "config" / "projects" / f"{pid}.json"
        _write(p, {"id": pid, "name": Path(self.project).name,
                   "projectResources": {"resources": [{"gitFolder": {"folderUri": uri}}]},
                   "permissionGrants": {"permissionGrants": {"allow": []}, "v2Migrated": True}})
        return p

    def _global(self) -> dict:
        return _read(self.config_path).get("userSettings", {}).get("globalPermissionGrants", {})

    def _project(self) -> dict:
        p = self.project_path()
        return _read(p).get("permissionGrants", {}).get("permissionGrants", {}) if p else {}

    def _repo(self) -> dict:
        perms = _read(Path(self.project) / ".agents" / "settings.json").get("permissions", {})
        return {k: perms.get(k, []) for k in ("ask", "deny")}  # allow ignored on purpose

    # --- reads ---------------------------------------------------------------------------
    def get(self, kind: str) -> list[str]:
        out: list[str] = []
        for src in (self._project(), self._global(), self._repo()):
            for g in src.get(kind, []) or []:
                if g not in out:
                    out.append(g)
        return out

    def ls(self) -> dict:
        return {"global": {k: self._global().get(k, []) for k in KINDS},
                "project": {k: self._project().get(k, []) for k in KINDS},
                "repo": self._repo(), "project_file": str(self.project_path() or ""), "config": str(self.config_path)}

    # --- writes --------------------------------------------------------------------------
    def add(self, grant: str, scope: str = "project", kind: str = "allow") -> bool:
        return self._edit(grant, scope, kind, add=True)

    def remove(self, grant: str, scope: str = "project", kind: str = "allow") -> bool:
        return self._edit(grant, scope, kind, add=False)

    def _edit(self, grant: str, scope: str, kind: str, add: bool) -> bool:
        if kind not in KINDS or scope not in ("project", "global"):
            raise ValueError(f"bad kind/scope {kind}/{scope}")
        if scope == "global":
            path = self.config_path
            data = _read(path)
            bucket = data.setdefault("userSettings", {}).setdefault("globalPermissionGrants", {})
        else:
            path = self.project_path(create=add)
            if path is None:
                return False
            data = _read(path)
            bucket = data.setdefault("permissionGrants", {}).setdefault("permissionGrants", {})
        items = bucket.setdefault(kind, [])
        if add == (grant in items):
            return False
        items.append(grant) if add else items.remove(grant)
        _write(path, data)
        return True
