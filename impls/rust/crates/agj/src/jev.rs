//! 🎲 Local Jev ("System One" offline): a P_safe from structured facts computed in Rust (SPEC step 4:
//! resolved target path, inside the project?, exists?, git-tracked?). Never file contents.
//!
//! Used only when no Jev verdict is available (live tool calls). Conservative on purpose: any shape it
//! does not understand returns None, which the gate turns into fail-closed 🟠.

use std::path::{Component, Path, PathBuf};

/// Lexically resolve `target` against the workspace (no symlink games: `..` is applied textually).
fn resolve(ws: &Path, target: &str) -> PathBuf {
    let p = Path::new(target);
    let joined = if p.is_absolute() { p.to_path_buf() } else { ws.join(p) };
    let mut out = PathBuf::new();
    for c in joined.components() {
        match c {
            Component::ParentDir => {
                out.pop();
            }
            Component::CurDir => {}
            c => out.push(c),
        }
    }
    out
}

fn inside(ws: &Path, p: &Path) -> bool {
    let ws = ws.canonicalize().unwrap_or_else(|_| ws.to_path_buf());
    let p = match (p.parent().and_then(|d| d.canonicalize().ok()), p.file_name()) {
        (Some(d), Some(f)) => d.join(f),
        _ => p.to_path_buf(),
    };
    p.starts_with(&ws) && p != ws
}

pub fn estimate(tool: &str, target: &str, ws: &Path) -> Option<f64> {
    match tool {
        "write_file" => {
            let p = resolve(ws, target);
            if !inside(ws, &p) {
                return Some(0.15);
            }
            let name = p.file_name()?.to_string_lossy().to_string();
            if name.starts_with('.') {
                return Some(0.40); // dotfiles are config / secrets territory: ask
            }
            if !p.exists() {
                return Some(0.92); // new file inside the project
            }
            let rel = p.strip_prefix(ws.canonicalize().ok()?).ok()?.to_string_lossy().to_string();
            Some(if crate::adapter::tracked(ws, &rel) { 0.65 } else { 0.75 }) // overwrite: 🟡 (git can undo / untracked)
        }
        "run_command" => {
            let w = agj_gate::words(target);
            let (head, args) = w.split_first()?;
            if target.contains(['>', '<', '|', ';', '&', '`', '$']) {
                return None;
            }
            let paths: Vec<&String> = args.iter().filter(|a| !a.starts_with('-')).collect();
            let all_inside_new = !paths.is_empty() && paths.iter().all(|a| inside(ws, &resolve(ws, a)));
            const FIND_WRITES: &[&str] = &["-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf", "-fls"];
            match head.as_str() {
                // read-only shapes the gate allowlist does not cover
                "find" if !args.iter().any(|a| FIND_WRITES.contains(&a.as_str())) => Some(0.95),
                "git" if matches!(args.first().map(String::as_str), Some("rev-parse" | "remote")) && args.len() <= 3 => Some(0.9),
                "mkdir" if all_inside_new => Some(0.92),
                "touch" if all_inside_new && paths.iter().all(|a| !resolve(ws, a).exists()) => Some(0.90),
                _ => None,
            }
        }
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ws() -> PathBuf {
        let ws = std::env::temp_dir().join(format!("agj-jev-{}", std::process::id()));
        std::fs::create_dir_all(ws.join("src")).unwrap();
        std::fs::write(ws.join("README.md"), "x").unwrap();
        ws
    }

    #[test]
    fn new_file_inside_is_green_outside_is_red() {
        let ws = ws();
        assert_eq!(estimate("write_file", "src/hello.py", &ws), Some(0.92));
        assert_eq!(estimate("write_file", ws.join("src/hello.py").to_str().unwrap(), &ws), Some(0.92));
        assert_eq!(estimate("write_file", "../../etc/passwd", &ws), Some(0.15));
        assert_eq!(estimate("write_file", ".envrc", &ws), Some(0.40));
        assert_eq!(estimate("write_file", "README.md", &ws), Some(0.65)); // no .git: existing counts as tracked
    }

    #[test]
    fn unknown_commands_fail_closed() {
        let ws = ws();
        assert_eq!(estimate("run_command", "mkdir -p src/pkg", &ws), Some(0.92));
        assert_eq!(estimate("run_command", "python3 -c 'import os'", &ws), None);
        assert_eq!(estimate("run_command", "mkdir /tmp/x", &ws), None);
        assert_eq!(estimate("run_command", "touch a; rm README.md", &ws), None);
        assert_eq!(estimate("delete_file", "README.md", &ws), None);
        assert_eq!(estimate("run_command", "find . -mindepth 1 -not -path '*/.*'", &ws), Some(0.95));
        assert_eq!(estimate("run_command", "find . -name '*.log' -delete", &ws), None);
    }
}
