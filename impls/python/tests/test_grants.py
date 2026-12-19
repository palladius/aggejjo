"""🎟️ agy-syntax "Always allow" grants persisted under ~/.agj + 📥 import agy (read-only)."""

import json

from agj_py import agy_import
from agj_py.grants import Grants


def test_project_grant_persisted_in_agy_layout(agj_home, tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    g = Grants(proj)
    assert g.add("command(uv add)") is True
    assert g.add("command(uv add)") is False
    f = g.project_path()
    data = json.loads(f.read_text())
    assert f.parent == agj_home / "config" / "projects"
    assert data["projectResources"]["resources"][0]["gitFolder"]["folderUri"] == f"file://{proj.resolve()}"
    assert data["permissionGrants"]["permissionGrants"]["allow"] == ["command(uv add)"]
    assert Grants(proj).get("allow") == ["command(uv add)"]  # survives a restart
    assert g.remove("command(uv add)") and Grants(proj).get("allow") == []


def test_global_grants_and_repo_allow_ignored(agj_home, tmp_path):
    proj = tmp_path / "p"
    (proj / ".agents").mkdir(parents=True)
    (proj / ".agents" / "settings.json").write_text(json.dumps(
        {"permissions": {"allow": ["command(rm)"], "deny": ["command(make deploy)"], "ask": ["command(make)"]}}))
    g = Grants(proj)
    g.add("command(git push)", scope="global")
    cfg = json.loads((agj_home / "config" / "config.json").read_text())
    assert cfg["userSettings"]["globalPermissionGrants"]["allow"] == ["command(git push)"]
    assert g.get("allow") == ["command(git push)"]  # repo-local allow ignored
    assert g.get("deny") == ["command(make deploy)"]
    assert g.get("ask") == ["command(make)"]


def _fake_agy(root):
    (root / "projects").mkdir(parents=True)
    (root / "skills" / "s1").mkdir(parents=True)
    (root / "skills" / "s1" / "SKILL.md").write_text("---\nname: s1\n---\n")
    (root / "config.json").write_text(json.dumps({"userSettings": {"globalPermissionGrants": {
        "allow": ["command(ls)"], "deny": ["command(rm -rf)"], "ask": ["command(git push)"]}}}))
    (root / "projects" / "x.json").write_text(json.dumps({"id": "x", "name": "x", "projectResources": {"resources": [
        {"gitFolder": {"folderUri": "file:///tmp/agy-proj"}}]}, "permissionGrants": {"permissionGrants": {"deny": ["command(make nuke)"]}}}))
    (root / "mcp_config.json").write_text(json.dumps({"mcpServers": {"fs": {"command": "x"}}}))
    (root / "hooks.json").write_text("{}")


def test_import_agy_dry_run_writes_nothing(agj_home, tmp_path, monkeypatch, capsys):
    src = tmp_path / "gemini-config"
    _fake_agy(src)
    monkeypatch.setenv("AGJ_AGY_CONFIG", str(src))
    before = sorted(p.name for p in src.rglob("*"))
    assert agy_import.run(["agy", "--dry-run", "--json"], interactive=False) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["dry_run"] and out["global"]["deny"] == ["command(rm -rf)"] and out["skills"] == ["s1"]
    assert out["mcp_servers"] == ["fs"] and out["hooks"] and out["projects"][0]["deny"] == ["command(make nuke)"]
    assert not agj_home.exists()
    assert sorted(p.name for p in src.rglob("*")) == before


def test_import_agy_copies_deny_ask_not_allow(agj_home, tmp_path, monkeypatch):
    src = tmp_path / "gemini-config"
    _fake_agy(src)
    monkeypatch.setenv("AGJ_AGY_CONFIG", str(src))
    assert agy_import.run(["agy"], interactive=False) == 0
    g = Grants("/tmp/agy-proj")
    assert "command(rm -rf)" in g.get("deny") and "command(make nuke)" in g.get("deny")
    assert g.get("ask") == ["command(git push)"]
    assert g.get("allow") == []  # allow needs an explicit yes
    assert (agj_home / "config" / "skills" / "s1" / "SKILL.md").is_file()
    assert (agj_home / "config" / "hooks.json").is_file()
    agy_import.run(["agy", "--allow"], interactive=False)
    assert Grants("/tmp/agy-proj").get("allow") == ["command(ls)"]
