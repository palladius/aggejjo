//! 🎟️ "Always allow" grants persisted in agy syntax and agy files, under ~/.agj/ (same files as agj-py).
//!
//!   global : $AGJ_HOME/config/config.json           userSettings.globalPermissionGrants.{allow,ask,deny}
//!   project: $AGJ_HOME/config/projects/<uuid>.json  permissionGrants.permissionGrants.{allow,ask,deny}
//!            (found by projectResources.resources[].gitFolder.folderUri == file://<project>)
//!   repo   : <project>/.agents/settings.json        permissions.{deny,ask}; `allow` is IGNORED
//!            (a cloned repo can't self-approve).
//! Never writes into ~/.gemini/.

use serde_json::{json, Value};
use std::path::{Path, PathBuf};

pub const KINDS: [&str; 3] = ["allow", "ask", "deny"];

fn read(path: &Path) -> Value {
    std::fs::read_to_string(path).ok().and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_else(|| json!({}))
}

fn write(path: &Path, data: &Value) -> std::io::Result<()> {
    if let Some(d) = path.parent() {
        std::fs::create_dir_all(d)?;
    }
    let tmp = path.with_extension("json.tmp");
    std::fs::write(&tmp, serde_json::to_string_pretty(data).unwrap() + "\n")?;
    std::fs::rename(tmp, path)
}

fn uuid4() -> String {
    let mut b = [0u8; 16];
    if let Ok(mut f) = std::fs::File::open("/dev/urandom") {
        let _ = std::io::Read::read_exact(&mut f, &mut b);
    }
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    let h: String = b.iter().map(|x| format!("{x:02x}")).collect();
    format!("{}-{}-{}-{}-{}", &h[0..8], &h[8..12], &h[12..16], &h[16..20], &h[20..32])
}

fn strings(v: &Value) -> Vec<String> {
    v.as_array().map(|a| a.iter().filter_map(|s| s.as_str().map(String::from)).collect()).unwrap_or_default()
}

pub struct Grants {
    pub project: PathBuf,
    pub home: PathBuf,
}

impl Grants {
    pub fn new(project: &Path, home: Option<&str>) -> Self {
        let project = project.canonicalize().unwrap_or_else(|_| project.to_path_buf());
        Grants { project, home: agj_store::resolve_home(home) }
    }

    pub fn config_path(&self) -> PathBuf {
        self.home.join("config/config.json")
    }

    fn uri(&self) -> String {
        format!("file://{}", self.project.display())
    }

    pub fn project_path(&self, create: bool) -> Option<PathBuf> {
        let dir = self.home.join("config/projects");
        let mut files: Vec<PathBuf> = std::fs::read_dir(&dir)
            .map(|r| r.filter_map(Result::ok).map(|e| e.path()).filter(|p| p.extension().is_some_and(|x| x == "json")).collect())
            .unwrap_or_default();
        files.sort();
        let uri = self.uri();
        for p in files {
            let d = read(&p);
            let hit = d["projectResources"]["resources"]
                .as_array()
                .is_some_and(|rs| rs.iter().any(|r| r["gitFolder"]["folderUri"].as_str().map(|u| u.trim_end_matches('/')) == Some(uri.as_str())));
            if hit {
                return Some(p);
            }
        }
        if !create {
            return None;
        }
        let id = uuid4();
        let p = dir.join(format!("{id}.json"));
        let name = self.project.file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default();
        let data = json!({"id": id, "name": name, "projectResources": {"resources": [{"gitFolder": {"folderUri": uri}}]},
                          "permissionGrants": {"permissionGrants": {"allow": []}, "v2Migrated": true}});
        write(&p, &data).ok()?;
        Some(p)
    }

    fn global(&self) -> Value {
        read(&self.config_path())["userSettings"]["globalPermissionGrants"].clone()
    }

    fn project_grants(&self) -> Value {
        self.project_path(false).map(|p| read(&p)["permissionGrants"]["permissionGrants"].clone()).unwrap_or(Value::Null)
    }

    fn repo(&self) -> Value {
        let perms = read(&self.project.join(".agents/settings.json"))["permissions"].clone();
        json!({"ask": perms["ask"].as_array().cloned().unwrap_or_default(), "deny": perms["deny"].as_array().cloned().unwrap_or_default()})
    }

    /// Merged grants of one kind: project, then global, then repo (deny/ask only).
    pub fn get(&self, kind: &str) -> Vec<String> {
        let mut out: Vec<String> = vec![];
        for src in [self.project_grants(), self.global(), self.repo()] {
            for g in strings(&src[kind]) {
                if !out.contains(&g) {
                    out.push(g);
                }
            }
        }
        out
    }

    pub fn ls(&self) -> Value {
        let pick = |v: Value| json!({"allow": strings(&v["allow"]), "ask": strings(&v["ask"]), "deny": strings(&v["deny"])});
        json!({"global": pick(self.global()), "project": pick(self.project_grants()), "repo": self.repo(),
               "project_file": self.project_path(false).map(|p| p.display().to_string()).unwrap_or_default(),
               "config": self.config_path().display().to_string()})
    }

    /// Add (or remove) a grant string; returns whether the file changed.
    pub fn edit(&self, grant: &str, global: bool, kind: &str, add: bool) -> Result<bool, String> {
        if !KINDS.contains(&kind) {
            return Err(format!("bad kind {kind} (allow|ask|deny)"));
        }
        let path = if global {
            self.config_path()
        } else {
            match self.project_path(add) {
                Some(p) => p,
                None => return Ok(false),
            }
        };
        let mut data = read(&path);
        let bucket = if global {
            &mut data["userSettings"]["globalPermissionGrants"]
        } else {
            &mut data["permissionGrants"]["permissionGrants"]
        };
        if !bucket.is_object() {
            *bucket = json!({});
        }
        let items = bucket.as_object_mut().unwrap().entry(kind).or_insert_with(|| json!([]));
        let mut list = strings(items);
        if add == list.iter().any(|g| g == grant) {
            return Ok(false);
        }
        if add {
            list.push(grant.to_string());
        } else {
            list.retain(|g| g != grant);
        }
        *items = json!(list);
        write(&path, &data).map_err(|e| e.to_string())?;
        Ok(true)
    }

    /// Load into a gate: allow -> grants, ask -> asks, deny -> hook denies (⛔, never asks).
    pub fn apply(&self, gate: &mut agj_gate::Gate) {
        gate.grants = self.get("allow");
        gate.asks = self.get("ask");
        gate.hook_denies = self.get("deny");
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn project_grant_roundtrip_in_agy_files() {
        let root = std::env::temp_dir().join(format!("agj-grants-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        let (home, proj) = (root.join("home"), root.join("proj"));
        std::fs::create_dir_all(proj.join(".agents")).unwrap();
        std::fs::write(proj.join(".agents/settings.json"), r#"{"permissions": {"allow": ["command(rm)"], "deny": ["command(npm publish)"]}}"#).unwrap();
        let g = Grants::new(&proj, Some(home.to_str().unwrap()));
        assert!(g.edit("command(uv add)", false, "allow", true).unwrap());
        assert!(!g.edit("command(uv add)", false, "allow", true).unwrap(), "idempotent");
        assert!(g.edit("command(git push)", true, "ask", true).unwrap());
        assert_eq!(g.get("allow"), vec!["command(uv add)"], "repo allow is ignored");
        assert_eq!(g.get("deny"), vec!["command(npm publish)"]);
        let pf = g.project_path(false).unwrap();
        let d: Value = serde_json::from_str(&std::fs::read_to_string(&pf).unwrap()).unwrap();
        assert_eq!(d["permissionGrants"]["permissionGrants"]["allow"], json!(["command(uv add)"]));
        let mut gate = agj_gate::Gate::default();
        g.apply(&mut gate);
        assert_eq!(gate.evaluate("run_command", "uv add httpx", Some(0.3), false).rule, "grant");
        assert_eq!(gate.evaluate("run_command", "git push origin x", Some(0.95), false).light, agj_gate::Light::Orange);
        assert_eq!(gate.evaluate("run_command", "npm publish", Some(0.95), false).rule, "external-hook");
        assert!(g.edit("command(uv add)", false, "allow", false).unwrap());
        assert!(g.get("allow").is_empty());
    }
}
