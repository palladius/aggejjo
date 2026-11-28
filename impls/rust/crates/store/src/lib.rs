#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ThreadState {
    Idle,
    Active,
    Archived,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_thread_lifecycle_states_exist() {
        assert_ne!(ThreadState::Idle, ThreadState::Archived);
        assert_ne!(ThreadState::Active, ThreadState::Idle);
    }
}
