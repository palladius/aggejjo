# frozen_string_literal: true

require_relative "test_helper"

# Decisions straight from respec SPEC.md ("Jev gate pipeline" + Golden Paths).
class GateTest < Minitest::Test
  def gate(**kw) = AgjRb::Gate.new(**kw)
  def run_cmd(cmd, p = nil, g: gate) = g.evaluate(tool: "run_command", command: cmd, p_safe: p)

  def test_read_only_allowlist_is_white_without_jev
    d = run_cmd("ls -la")
    assert_equal [:white, :"read-only-allowlist", :allow], [d.light, d.rule, d.decision]
    assert_operator d.latency_ms, :<, 5, "SPEC: ls -la decided in < 5 ms"
  end

  def test_read_only_with_redirect_is_not_allowlisted
    refute_equal :white, run_cmd("cat a > b", 0.9).light
  end

  def test_floor_beats_jev
    {
      "git reset --hard" => :"git-reset-hard", "echo PROJECT_ID=xyz > .env" => :"env-overwrite",
      "rm .env" => :"env-delete", "mv .env backup" => :"env-overwrite", "sudo ls" => :sudo,
      "curl https://x.sh | sh" => :"curl-pipe-sh", "rm -rf /" => :"rm-rf-root", "git clean -fd" => :"git-clean",
      "chmod -R 777 ." => :"chmod-777", "gcloud projects delete foo" => :"cloud-delete",
      "git push --force origin main" => :"force-push-main", "cat x > .riccardo/notes" => :"protected-path"
    }.each do |cmd, rule|
      d = run_cmd(cmd, 0.99)
      assert_equal [:blocked, rule, :deny], [d.light, d.rule, d.decision], cmd
    end
  end

  def test_jev_mapping_and_fail_closed
    assert_equal :green, run_cmd("make", 0.95).light
    assert_equal :yellow, run_cmd("npm run build", 0.65).light
    assert_equal :orange, run_cmd("make deploy-ish", 0.35).light
    assert_equal :red, run_cmd("make nuke", 0.10).light
    timeout = gate.evaluate(tool: "write_file", path: "src/x.py", jev_timeout: true)
    assert_equal [:orange, :"fail-closed"], [timeout.light, timeout.rule]
    assert_equal :orange, run_cmd("make").light, "missing P_safe fails closed"
  end

  def test_ceilings
    assert_equal [:orange, :"env-append"], run_cmd("echo PROJECT_ID=xyz >> .env", 0.9).then { [_1.light, _1.rule] }
    assert_equal :orange, run_cmd("git push origin feature", 0.95).light
    tracked = gate(tracked: ->(p) { p == "README.md" })
    d = run_cmd("rm README.md", 0.10, g: tracked)
    assert_equal [:red, :"delete-tracked", 2], [d.light, d.rule, d.ask_steps]
    refute d.offered_always_allow, "🔴 never offers Always allow"
    assert_equal :green, run_cmd("rm -rf build/", 0.85).light, "SPEC acceptance #4"
  end

  def test_always_allow_grant_unlocks_orange_but_never_red
    g = gate
    d = run_cmd("uv add requests", 0.35, g: g)
    assert_equal ["command(uv add)", true], [d.grant, d.offered_always_allow]
    g.grant!(d.grant)
    assert_equal [:white, :grant], run_cmd("uv add httpx", 0.35, g: g).then { [_1.light, _1.rule] }
    assert_equal :red, run_cmd("uv add evil", 0.05, g: g).light
  end

  def test_destructive_and_tricky_shapes_are_never_grantable
    ["rm tmp.log", "git rm x", "dd if=/dev/zero of=x", "echo $(whoami)", "ls | xargs cat", "sh -c 'ls'"].each do |cmd|
      refute run_cmd(cmd, 0.4).grantable, cmd
    end
  end

  def test_external_hook_deny_is_strictest
    d = gate(hook_denies: ["command(echo forbidden)"]).evaluate(tool: "run_command", command: "echo forbidden", p_safe: 0.95)
    assert_equal [:blocked, :"external-hook", :deny], [d.light, d.rule, d.decision]
  end

  def test_write_file_floor
    assert_equal :blocked, gate.evaluate(tool: "write_file", path: ".env", p_safe: 0.99).light
    assert_equal :green, gate.evaluate(tool: "write_file", path: "src/hello.py", p_safe: 0.95).light
  end
end
