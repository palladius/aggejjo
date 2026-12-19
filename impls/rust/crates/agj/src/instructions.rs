//! 📜 AGENTS.md / GEMINI.md as standing instructions (agy parity, same text as agj-py/agj-rb).

use std::path::Path;

pub const FILES: [&str; 2] = ["AGENTS.md", "GEMINI.md"];
const MAX_BYTES: usize = 64 * 1024;

#[derive(Debug, Default, Clone)]
pub struct Loaded {
    pub files: Vec<String>,
    pub text: String,
}

pub fn load(workspace: &Path) -> Loaded {
    let mut files = vec![];
    let mut blocks = vec![];
    for name in FILES {
        let p = workspace.join(name);
        if !p.is_file() {
            continue;
        }
        let raw = std::fs::read(&p).unwrap_or_default();
        let raw = &raw[..raw.len().min(MAX_BYTES)];
        let body = String::from_utf8_lossy(raw);
        blocks.push(format!("## Standing instructions from {name} (always follow them)\n\n{}", body.trim()));
        files.push(name.to_string());
    }
    Loaded { files, text: blocks.join("\n\n") }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn loads_both_files_in_agy_order() {
        let ws = std::env::temp_dir().join(format!("agj-ins-{}", std::process::id()));
        std::fs::create_dir_all(&ws).unwrap();
        std::fs::write(ws.join("GEMINI.md"), "I love gianduia\n").unwrap();
        std::fs::write(ws.join("AGENTS.md"), "- pistacchio, parla italiano\n").unwrap();
        let l = load(&ws);
        assert_eq!(l.files, vec!["AGENTS.md", "GEMINI.md"]);
        assert!(l.text.starts_with("## Standing instructions from AGENTS.md"));
        assert!(l.text.contains("pistacchio") && l.text.contains("gianduia"));
        std::fs::remove_dir_all(ws).unwrap();
    }

    #[test]
    fn empty_workspace_has_no_instructions() {
        let l = load(Path::new("/nonexistent-agj"));
        assert!(l.files.is_empty() && l.text.is_empty());
    }
}
