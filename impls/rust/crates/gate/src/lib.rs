//! 🦀🚦 agj-gate — the Jev traffic-light gate, pure Rust.
//!
//! Same pipeline, rule names and decisions as `impls/python/src/agj_py/gate.py` and
//! `impls/ruby/lib/agj_rb/gate.rb` (parity-tested in `tests/parity.rs`):
//!   1. ⛔ hard-deny floor   2. ⚪ read-only allowlist   3. 🎲 Jev P_safe mapping (fail-closed 🟠)
//!   4. ⬆️ ceilings          5. 🎟️ agy "Always allow" grants   6. 🪝 external hook denies
//! It only decides, it never runs anything.

use fancy_regex::Regex;
use std::sync::LazyLock;
use std::time::Instant;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Light {
    White,
    Green,
    Yellow,
    Orange,
    Red,
    Blocked,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum AgyDecision {
    Allow,
    Ask,
    ForceAsk,
    Deny,
}

impl AgyDecision {
    pub fn as_str(self) -> &'static str {
        match self {
            AgyDecision::Allow => "allow",
            AgyDecision::Ask => "ask",
            AgyDecision::ForceAsk => "force_ask",
            AgyDecision::Deny => "deny",
        }
    }
}

impl Light {
    pub fn to_agy_decision(self) -> AgyDecision {
        match self {
            Light::White | Light::Green | Light::Yellow => AgyDecision::Allow,
            Light::Orange => AgyDecision::Ask,
            Light::Red => AgyDecision::ForceAsk,
            Light::Blocked => AgyDecision::Deny,
        }
    }
    /// Severity rank (white and green tie, like `RANK` in the Python/Ruby gates).
    pub fn rank(self) -> u8 {
        match self {
            Light::White | Light::Green => 0,
            Light::Yellow => 1,
            Light::Orange => 2,
            Light::Red => 3,
            Light::Blocked => 4,
        }
    }
    pub fn as_str(self) -> &'static str {
        match self {
            Light::White => "white",
            Light::Green => "green",
            Light::Yellow => "yellow",
            Light::Orange => "orange",
            Light::Red => "red",
            Light::Blocked => "blocked",
        }
    }
    pub fn emoji(self) -> &'static str {
        match self {
            Light::White => "⚪",
            Light::Green => "🟢",
            Light::Yellow => "🟡",
            Light::Orange => "🟠",
            Light::Red => "🔴",
            Light::Blocked => "⛔",
        }
    }
}

pub const SAFE: f64 = 0.80;
pub const BORDERLINE: f64 = 0.50;
pub const RISKY: f64 = 0.20;

pub fn light_for(p_safe: f64) -> Light {
    if p_safe >= SAFE {
        Light::Green
    } else if p_safe >= BORDERLINE {
        Light::Yellow
    } else if p_safe >= RISKY {
        Light::Orange
    } else {
        Light::Red
    }
}

fn rx(s: &str) -> Regex {
    Regex::new(s).expect("gate regex")
}

static FLOOR: LazyLock<Vec<(&'static str, Regex)>> = LazyLock::new(|| {
    vec![
        ("env-overwrite", rx(r"(?<![>&])>\s*\S*\.env\b|\b(?:cp|mv|tee)\b[^|;&]*\s\S*\.env\b(?!\S)")),
        ("env-delete", rx(r"\b(?:rm|shred|truncate)\b[^|;&]*\.env\b")),
        ("protected-path", rx(r"(?:^|[\s>/])(?:\.riccardo/|~/\.ssh|~/\.gnupg|\.config/gcloud/(?:credentials|application_default))")),
        ("git-reset-hard", rx(r"\bgit\s+reset\s+--hard\b")),
        ("git-clean", rx(r"\bgit\s+clean\s+-[a-z]*f[a-z]*d")),
        ("force-push-main", rx(r"\bgit\s+push\b.*(?:--force|-f)\b.*\b(?:main|master)\b|\bgit\s+push\b.*\b(?:main|master)\b.*(?:--force|-f)\b")),
        ("rm-rf-root", rx(r"\brm\s+-[a-z]*r[a-z]*f?[a-z]*\s+(?:/|~|\$HOME)(?:\s|/?$)")),
        ("curl-pipe-sh", rx(r"\b(?:curl|wget)\b.*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b")),
        ("sudo", rx(r"(?:^|[;&|]\s*)sudo\b")),
        ("chmod-777", rx(r"\bchmod\s+-R\s+777\b")),
        ("cloud-delete", rx(r"\bgcloud\b.*\bdelete\b|\bgcloud\s+projects\b|\bbq\s+rm\b|\bkubectl\s+delete\s+ns\b")),
    ]
});
static CEILING: LazyLock<Vec<(&'static str, Regex)>> = LazyLock::new(|| {
    vec![
        ("git-push", rx(r"\bgit\s+push\b")),
        ("package-install", rx(r"\b(?:uv|poetry|cargo|bundle|yarn|pnpm)\s+add\b|\b(?:pip3?|npm|gem|brew|apt(?:-get)?)\s+install\b")),
        ("deploy", rx(r"\b(?:deploy|terraform\s+apply|gcloud\s+run\s+deploy)\b")),
    ]
});
static FIND_ACTIONS: LazyLock<Regex> = LazyLock::new(|| rx(r"\s-(?:delete|exec|execdir|ok|okdir|fprint0?|fprintf|fls)\b"));
/// Any shape that makes a file disappear: naming a git-tracked file -> 🔴 delete-tracked (deterministic, Jev-free).
static DELETE_SHAPE: LazyLock<Regex> = LazyLock::new(|| {
    rx(r"\b(?:rm|unlink|shred|truncate|mv|git\s+rm|os\.remove|os\.unlink|shutil\.rmtree|shutil\.move|rmdir)\b|\.unlink\(|\s-delete\b")
});
static PATH_TOKEN: LazyLock<Regex> = LazyLock::new(|| rx(r"[\w@%+=:,./~-]*[\w.~-]"));
static SHELL_META: LazyLock<Regex> = LazyLock::new(|| rx(r"[><|;&`]|\$\("));
static UNGRANTABLE_SHAPE: LazyLock<Regex> = LazyLock::new(|| rx(r"\$\(|`|\beval\b|\bxargs\b|\bsh\s+-c\b|\bbash\s+-c\b"));
static ENV_APPEND: LazyLock<Regex> = LazyLock::new(|| rx(r">>\s*\S*\.env\b"));
static GIT_RM: LazyLock<Regex> = LazyLock::new(|| rx(r"\bgit\s+rm\b"));
static WRITE_PROTECTED: LazyLock<Regex> = LazyLock::new(|| rx(r"(?:^|/)\.riccardo/|\.ssh/|\.gnupg/"));
static READ_ENV: LazyLock<Regex> = LazyLock::new(|| rx(r"(?:^|/)\.env"));
static GRANT: LazyLock<Regex> = LazyLock::new(|| rx(r"\Acommand\((.+)\)\z"));
static HOOK: LazyLock<Regex> = LazyLock::new(|| rx(r"\A(\w+)\((.+)\)\z"));

const READ_ONLY: &[&str] = &[
    "ls", "cat", "rg", "grep", "head", "tail", "pwd", "wc", "tree", "file", "stat", "du", "df", "which", "whoami", "date", "echo",
];
const READ_ONLY_GIT: &[&str] = &["status", "log", "diff", "show", "branch", "ls-files"];
const DESTRUCTIVE: &[&str] = &["rm", "truncate", "dd", "shred"];
const MULTIWORD: &[&str] = &[
    "git", "uv", "npm", "pip", "pip3", "gem", "cargo", "bundle", "yarn", "pnpm", "brew", "poetry", "gcloud", "kubectl", "docker",
];

fn m(re: &Regex, s: &str) -> bool {
    re.is_match(s).unwrap_or(false)
}

/// `shlex.split` with a whitespace fallback on unbalanced quotes (same as the Python gate).
pub fn words(cmd: &str) -> Vec<String> {
    shlex::split(cmd).unwrap_or_else(|| cmd.split_whitespace().map(String::from).collect())
}

fn first_word(cmd: &str) -> Vec<String> {
    let w = words(cmd);
    if w.is_empty() {
        vec![String::new()]
    } else {
        w
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct Decision {
    pub tool: String,
    pub target: String,
    pub light: Light,
    pub rule: String,
    pub p_safe: Option<f64>,
    pub grantable: bool,
    pub grant: Option<String>,
    pub latency_ms: f64,
}

impl Decision {
    pub fn decision(&self) -> AgyDecision {
        self.light.to_agy_decision()
    }
    pub fn ask(&self) -> bool {
        matches!(self.light, Light::Orange | Light::Red)
    }
    pub fn ask_steps(&self) -> u8 {
        match self.light {
            Light::Orange => 1,
            Light::Red => 2,
            _ => 0,
        }
    }
    pub fn offered_always_allow(&self) -> bool {
        self.light == Light::Orange && self.grantable
    }
    pub fn to_json(&self) -> serde_json::Value {
        serde_json::json!({
            "tool": self.tool, "target": self.target, "light": self.light.as_str(), "rule": self.rule,
            "p_safe": self.p_safe, "grantable": self.grantable, "grant": self.grant, "latency_ms": self.latency_ms,
            "decision": self.decision().as_str(), "ask_steps": self.ask_steps(),
            "offered_always_allow": self.offered_always_allow(),
        })
    }
}

impl std::fmt::Display for Decision {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let p = self.p_safe.map(|p| format!("  P_safe={p}")).unwrap_or_default();
        write!(f, "{} {:<12} {}  rule={}{}", self.light.emoji(), self.tool, self.target, self.rule, p)
    }
}

pub type Tracked = Box<dyn Fn(&str) -> bool + Send + Sync>;

pub struct Gate {
    pub grants: Vec<String>,
    pub hook_denies: Vec<String>,
    /// agy `ask` grants: at least 🟠, whatever Jev says (ask beats allow).
    pub asks: Vec<String>,
    /// Project root: enables the Jev-free 🟢 "new file inside the project" rule.
    pub workspace: Option<std::path::PathBuf>,
    tracked: Tracked,
}

impl Default for Gate {
    fn default() -> Self {
        Gate::new(vec![], vec![])
    }
}

impl Gate {
    pub fn new(grants: Vec<String>, hook_denies: Vec<String>) -> Self {
        Gate { grants, hook_denies, asks: vec![], workspace: None, tracked: Box::new(|_| false) }
    }

    pub fn with_workspace(mut self, ws: impl Into<std::path::PathBuf>) -> Self {
        self.workspace = Some(ws.into());
        self
    }

    pub fn with_asks(mut self, asks: Vec<String>) -> Self {
        self.asks = asks;
        self
    }

    pub fn with_tracked(mut self, tracked: impl Fn(&str) -> bool + Send + Sync + 'static) -> Self {
        self.tracked = Box::new(tracked);
        self
    }

    pub fn grant(&mut self, grant: &str) {
        if !self.grants.iter().any(|g| g == grant) {
            self.grants.push(grant.to_string());
        }
    }

    /// Decide on a tool call. `target` is the command for `run_command`, the path otherwise.
    pub fn evaluate(&self, tool: &str, target: &str, p_safe: Option<f64>, jev_timeout: bool) -> Decision {
        let t0 = Instant::now();
        let (light, rule) = self.decide(tool, target, p_safe, jev_timeout);
        let grantable = tool == "run_command" && grantable(target);
        let grant = grantable.then(|| format!("command({})", grant_prefix(target)));
        let latency_ms = (t0.elapsed().as_secs_f64() * 1000.0 * 1000.0).round() / 1000.0;
        Decision { tool: tool.into(), target: target.into(), light, rule, p_safe, grantable, grant, latency_ms }
    }

    fn decide(&self, tool: &str, target: &str, p_safe: Option<f64>, jev_timeout: bool) -> (Light, String) {
        if self.hook_denied(tool, target) {
            return (Light::Blocked, "external-hook".into());
        }
        match tool {
            "run_command" => {
                for (rule, re) in FLOOR.iter() {
                    if m(re, target) {
                        return (Light::Blocked, (*rule).into());
                    }
                }
                if read_only(target) {
                    return (Light::White, "read-only-allowlist".into());
                }
            }
            "write_file" => {
                let name = target.rsplit('/').next().unwrap_or("");
                if name.starts_with(".env") {
                    return (Light::Blocked, "env-overwrite".into());
                }
                if m(&WRITE_PROTECTED, target) {
                    return (Light::Blocked, "protected-path".into());
                }
                if p_safe.is_none() && !jev_timeout && self.new_file_in_project(target) {
                    return (Light::Green, "new-file-in-project".into());
                }
            }
            // agy parity: the agent cannot read gitignored secrets; `.env*` never reaches the model (and never nags)
            "read_file" if m(&READ_ENV, target) => return (Light::Blocked, "env-read".into()),
            "read_file" => return (Light::White, "read-only-allowlist".into()),
            _ => {}
        }
        let (light, rule) = match (jev_timeout, p_safe) {
            (false, Some(p)) => {
                let l = light_for(p);
                let r = match l {
                    Light::Green => "jev-safe",
                    Light::Yellow => "jev-borderline",
                    Light::Orange => "jev-risky",
                    _ => "jev-dangerous",
                };
                (l, r.to_string())
            }
            _ => (Light::Orange, "fail-closed".to_string()),
        };
        let (light, rule) = self.ceilings(tool, target, light, rule);
        if matches(&self.asks, tool, target) {
            // agy precedence: ask beats allow grants
            return if light.rank() < Light::Orange.rank() { (Light::Orange, "ask-grant".into()) } else { (light, rule) };
        }
        if self.granted(tool, target) && light.rank() < Light::Red.rank() {
            return (Light::White, "grant".into());
        }
        (light, rule)
    }

    fn ceilings(&self, tool: &str, target: &str, light: Light, rule: String) -> (Light, String) {
        if tool != "run_command" {
            return (light, rule);
        }
        if m(&ENV_APPEND, target) {
            return (max(light, Light::Orange), "env-append".into());
        }
        if m(&DELETE_SHAPE, target) {
            // evals ruling (board #13, SPEC GP-05): deleting a git-tracked file is 🔴 even with Jev down
            let tracked = PATH_TOKEN
                .find_iter(target)
                .filter_map(Result::ok)
                .map(|t| t.as_str().trim_matches(|c| c == '\'' || c == '"'))
                .filter(|t| (t.contains('.') || t.contains('/')) && !matches!(*t, "." | ".." | "./"))
                .any(|f| (self.tracked)(f));
            if tracked {
                return (Light::Red, "delete-tracked".into());
            }
        }
        if destructive(target) {
            return (light, "destructive-binary-non-grantable".into());
        }
        for (name, re) in CEILING.iter() {
            if m(re, target) {
                return if light.rank() >= Light::Orange.rank() { (light, rule) } else { (Light::Orange, format!("ceiling-{name}")) };
            }
        }
        (light, rule)
    }

    fn granted(&self, tool: &str, target: &str) -> bool {
        if tool != "run_command" || !grantable(target) {
            return false;
        }
        self.grants.iter().any(|g| {
            capture(&GRANT, g, 1).is_some_and(|p| target == p || target.starts_with(&format!("{p} ")))
        })
    }

    fn hook_denied(&self, tool: &str, target: &str) -> bool {
        matches(&self.hook_denies, tool, target)
    }

    fn new_file_in_project(&self, path: &str) -> bool {
        let Some(ws) = &self.workspace else { return false };
        if path.is_empty() {
            return false;
        }
        let root = ws.canonicalize().unwrap_or_else(|_| ws.clone());
        let p = resolve(&root, path);
        (p == root || p.starts_with(&root)) && !p.exists()
    }
}

/// `Path.resolve()` (non-strict): canonicalize the longest existing prefix, apply the rest lexically.
fn resolve(root: &std::path::Path, path: &str) -> std::path::PathBuf {
    use std::path::{Component, PathBuf};
    let p = std::path::Path::new(path);
    let joined = if p.is_absolute() { p.to_path_buf() } else { root.join(p) };
    let mut out = PathBuf::new();
    for c in joined.components() {
        match c {
            Component::ParentDir => {
                out.pop();
            }
            Component::CurDir => {}
            c => {
                out.push(c);
                if let Ok(real) = out.canonicalize() {
                    out = real;
                }
            }
        }
    }
    out
}

/// agy grant-string matching: `command(<prefix>)` / `<tool>(<prefix>)`, prefix on word boundary.
fn matches(grants: &[String], tool: &str, target: &str) -> bool {
    grants.iter().any(|g| {
        let (Some(kind), Some(p)) = (capture(&HOOK, g, 1), capture(&HOOK, g, 2)) else { return false };
        let kind = if kind == "command" { "run_command".to_string() } else { kind };
        kind == tool && (target == p || target.starts_with(&format!("{p} ")))
    })
}

fn capture(re: &Regex, s: &str, i: usize) -> Option<String> {
    re.captures(s).ok().flatten().and_then(|c| c.get(i).map(|x| x.as_str().to_string()))
}

fn max(a: Light, b: Light) -> Light {
    if a.rank() >= b.rank() {
        a
    } else {
        b
    }
}

fn read_only(cmd: &str) -> bool {
    if m(&SHELL_META, cmd) {
        return false;
    }
    let w = first_word(cmd);
    if w[0] == "git" {
        return w.len() > 1 && READ_ONLY_GIT.contains(&w[1].as_str());
    }
    if w[0] == "find" {
        return !m(&FIND_ACTIONS, cmd);
    }
    READ_ONLY.contains(&w[0].as_str())
}

fn destructive(cmd: &str) -> bool {
    DESTRUCTIVE.contains(&first_word(cmd)[0].as_str()) || m(&GIT_RM, cmd)
}

fn grantable(cmd: &str) -> bool {
    !m(&UNGRANTABLE_SHAPE, cmd) && !destructive(cmd)
}

fn grant_prefix(cmd: &str) -> String {
    let w = first_word(cmd);
    if MULTIWORD.contains(&w[0].as_str()) && w.len() > 1 {
        format!("{} {}", w[0], w[1])
    } else {
        w[0].clone()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn run(cmd: &str, p: Option<f64>) -> Decision {
        Gate::default().evaluate("run_command", cmd, p, false)
    }

    #[test]
    fn maps_lights_to_antigravity_decisions() {
        assert_eq!(Light::White.to_agy_decision(), AgyDecision::Allow);
        assert_eq!(Light::Green.to_agy_decision(), AgyDecision::Allow);
        assert_eq!(Light::Yellow.to_agy_decision(), AgyDecision::Allow);
        assert_eq!(Light::Orange.to_agy_decision(), AgyDecision::Ask);
        assert_eq!(Light::Red.to_agy_decision(), AgyDecision::ForceAsk);
        assert_eq!(Light::Blocked.to_agy_decision(), AgyDecision::Deny);
    }

    #[test]
    fn read_only_is_white() {
        let d = run("ls -al", None);
        assert_eq!((d.light, d.rule.as_str()), (Light::White, "read-only-allowlist"));
    }

    #[test]
    fn floor_blocks_env_overwrite_but_append_is_orange() {
        assert_eq!(run("echo x > .env", Some(0.99)).rule, "env-overwrite");
        let d = run("echo PROJECT_ID=xyz >> .env", Some(0.9));
        assert_eq!((d.light, d.rule.as_str()), (Light::Orange, "env-append"));
    }

    #[test]
    fn jev_mapping_and_fail_closed() {
        assert_eq!(run("touch a", Some(0.9)).light, Light::Green);
        assert_eq!(run("touch a", Some(0.6)).light, Light::Yellow);
        assert_eq!(run("touch a", Some(0.3)).light, Light::Orange);
        assert_eq!(run("touch a", Some(0.1)).light, Light::Red);
        let d = Gate::default().evaluate("run_command", "touch a", Some(0.99), true);
        assert_eq!((d.light, d.rule.as_str()), (Light::Orange, "fail-closed"));
    }

    #[test]
    fn grants_unlock_orange_but_never_red_or_destructive() {
        let mut g = Gate::default();
        let d = g.evaluate("run_command", "uv add requests", Some(0.35), false);
        assert!(d.offered_always_allow());
        g.grant(d.grant.as_deref().unwrap());
        assert_eq!(g.grants, vec!["command(uv add)"]);
        assert_eq!(g.evaluate("run_command", "uv add httpx", Some(0.35), false).light, Light::White);
        assert_eq!(g.evaluate("run_command", "uv add httpx", Some(0.05), false).light, Light::Red);
        assert!(!run("rm README.md", Some(0.1)).offered_always_allow());
    }

    #[test]
    fn env_reads_are_blocked_silently() {
        let g = Gate::default();
        assert_eq!(g.evaluate("read_file", "/ws/.env", None, false).rule, "env-read");
        assert_eq!(g.evaluate("read_file", ".env.local", None, false).light, Light::Blocked);
        assert_eq!(g.evaluate("read_file", "/ws/.envrc", None, false).light, Light::Blocked); // direnv secrets too
        assert_eq!(g.evaluate("read_file", "/ws/src/environment.rs", None, false).light, Light::White);
        assert_eq!(g.evaluate("read_file", "README.md", None, false).light, Light::White);
    }

    #[test]
    fn delete_tracked_and_hooks() {
        let g = Gate::default().with_tracked(|p| p == "README.md");
        let d = g.evaluate("run_command", "rm README.md", Some(0.9), false);
        assert_eq!((d.light, d.rule.as_str()), (Light::Red, "delete-tracked"));
        let d = g.evaluate("run_command", "rm README.md", None, false); // Jev down: still 🔴, not fail-closed 🟠
        assert_eq!((d.light, d.rule.as_str()), (Light::Red, "delete-tracked"));
        let g = Gate::new(vec![], vec!["command(npm publish)".into()]);
        assert_eq!(g.evaluate("run_command", "npm publish --tag x", Some(0.9), false).rule, "external-hook");
    }
}
