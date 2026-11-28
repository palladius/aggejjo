#[derive(Debug, Clone, Copy, PartialEq, Eq)]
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

impl Light {
    pub fn to_agy_decision(self) -> AgyDecision {
        match self {
            Light::White | Light::Green | Light::Yellow => AgyDecision::Allow,
            Light::Orange => AgyDecision::Ask,
            Light::Red => AgyDecision::ForceAsk,
            Light::Blocked => AgyDecision::Deny,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn maps_lights_to_antigravity_decisions() {
        assert_eq!(Light::White.to_agy_decision(), AgyDecision::Allow);
        assert_eq!(Light::Green.to_agy_decision(), AgyDecision::Allow);
        assert_eq!(Light::Yellow.to_agy_decision(), AgyDecision::Allow);
        assert_eq!(Light::Orange.to_agy_decision(), AgyDecision::Ask);
        assert_eq!(Light::Red.to_agy_decision(), AgyDecision::ForceAsk);
        assert_eq!(Light::Blocked.to_agy_decision(), AgyDecision::Deny);
    }
}
