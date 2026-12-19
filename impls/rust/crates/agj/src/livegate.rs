//! 🪝 SDK tool call -> gate call. Policy is decided in Rust; the worker only forwards `{name, args}`.

use serde_json::Value;

const READ_TOOLS: &[&str] = &[
    "list_directory", "search_directory", "find_file", "view_file", "read_file", "search_web", "read_url_content",
    "thread_list", "ask_question", "finish",
];
const WRITE_TOOLS: &[&str] = &["create_file", "edit_file", "write_file", "write_to_file", "replace_file_content"];
const PATH_KEYS: &[&str] = &[
    "path", "file_path", "AbsolutePath", "TargetFile", "DirectoryPath", "absolute_path", "directory_path", "SearchPath",
    "search_path", "query", "url", "Url", "Query",
];
const CMD_KEYS: &[&str] = &["CommandLine", "command_line", "command", "cmd"];

fn first(args: &Value, keys: &[&str]) -> String {
    keys.iter().find_map(|k| args[*k].as_str().filter(|s| !s.is_empty())).unwrap_or("").to_string()
}

/// (gate tool, target, p_safe). p_safe None = no verdict yet (the Keeper asks the local Jev, else 🟠).
pub fn map_call(name: &str, args: &Value) -> (String, String, Option<f64>) {
    if name == "run_command" {
        return ("run_command".into(), first(args, CMD_KEYS), None);
    }
    if WRITE_TOOLS.contains(&name) {
        return ("write_file".into(), first(args, PATH_KEYS), None);
    }
    if READ_TOOLS.contains(&name) {
        let t = first(args, PATH_KEYS);
        return ("read_file".into(), if t.is_empty() { name.into() } else { t }, None);
    }
    match name {
        // SPEC "Agent tools" lights: list ⚪, open 🟢 if count <= 3 else 🟡, archive 🟢 this / 🟠 others, message 🟠
        "thread_list" => return ("read_file".into(), "thread_list".into(), None),
        "thread_open" => {
            let n = args["count"].as_u64().unwrap_or(1);
            return (name.into(), format!("count={n}"), Some(if n <= 3 { 0.95 } else { 0.6 }));
        }
        "thread_archive" => {
            let id = args["id"].as_str().filter(|s| !s.is_empty()).unwrap_or("this").to_string();
            let p = if matches!(id.as_str(), "this" | "current") { 0.95 } else { 0.3 };
            return (name.into(), id, Some(p));
        }
        "thread_message" => return (name.into(), args["id"].as_str().unwrap_or("").into(), Some(0.3)),
        _ => {}
    }
    let t = first(args, PATH_KEYS);
    (name.into(), if t.is_empty() { name.into() } else { t }, None)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn maps_builtin_tools() {
        assert_eq!(map_call("run_command", &json!({"CommandLine": "rm README.md"})).1, "rm README.md");
        assert_eq!(map_call("create_file", &json!({"path": "/ws/src/hello.py"})).0, "write_file");
        assert_eq!(map_call("list_directory", &json!({"DirectoryPath": "/ws"})), ("read_file".into(), "/ws".into(), None));
        assert_eq!(map_call("finish", &json!({})).1, "finish");
        assert_eq!(map_call("generate_image", &json!({})).0, "generate_image");
        assert_eq!(map_call("thread_open", &json!({"count": 3})).2, Some(0.95));
        assert_eq!(map_call("thread_open", &json!({"count": 5})).2, Some(0.6));
        assert_eq!(map_call("thread_archive", &json!({})).1, "this");
        assert_eq!(map_call("thread_list", &json!({})).0, "read_file");
    }
}
