use agj_gate::Light;
use agj_store::ThreadState;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.iter().any(|a| a == "--ai-help") {
        println!("agj-rs 0.1.0 | commands: chat, threads, gate, grants, import, daemon");
        return;
    }
    println!(
        "🦀🚦 Aggejjo (agj-rs) v0.1.0 — gate={:?}, default_state={:?}",
        Light::White.to_agy_decision(),
        ThreadState::Idle
    );
}
