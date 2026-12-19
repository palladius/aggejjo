# frozen_string_literal: true

require_relative "test_helper"
require "tmpdir"
require "agj_rb/grants"

class GrantsTest < Minitest::Test
  def setup = (@home = Dir.mktmpdir("agj-home"))
  def teardown = FileUtils.rm_rf(@home)
  def store = AgjRb::Grants.new(root: @home)
  def config = JSON.parse(File.read(File.join(@home, "config", "config.json")))

  def test_always_allow_is_persisted_in_agy_syntax_and_keys
    store.add!("command(uv add)")
    store.add!("command(uv add)") # idempotent
    assert_equal ["command(uv add)"], config.dig("userSettings", "globalPermissionGrants", "allow")
    assert_equal ["command(uv add)"], store.allow
  end

  def test_project_grants_live_in_projects_uuid_json_like_agy
    store.add!("command(npm install)", project: "/tmp/proj")
    file = Dir[File.join(@home, "config", "projects", "*.json")].first
    data = JSON.parse(File.read(file))
    assert_equal "/tmp/proj", data["name"]
    assert_match(/\A\h{8}-\h{4}-\h{4}-\h{4}-\h{12}\z/, data["id"])
    assert_equal ["command(npm install)"], data.dig("permissionGrants", "permissionGrants", "allow")
    assert_equal ["command(npm install)"], store.allow(project: "/tmp/proj")
    assert_empty store.allow, "project grants do not leak into global"
    store.add!("command(cargo add)", project: "/tmp/proj")
    assert_equal 1, Dir[File.join(@home, "config", "projects", "*.json")].size
  end

  def test_guardrails_never_persist_destructive_or_shape_defeating_grants
    ["command(rm)", "command(git rm)", "command(dd)", "command(sh -c)", "command(xargs)", "garbage"].each do |g|
      assert_raises(ArgumentError, g) { store.add!(g) }
    end
    refute File.exist?(File.join(@home, "config", "config.json"))
  end

  def test_remove_and_keep_other_settings
    store.add!("command(uv add)")
    cfg = config
    cfg["userSettings"]["themeMode"] = "dark"
    File.write(File.join(@home, "config", "config.json"), JSON.generate(cfg))
    store.remove!("command(uv add)")
    assert_empty store.allow
    assert_equal "dark", config.dig("userSettings", "themeMode")
  end

  def test_deny_and_ask_grants_reach_the_gate_and_repo_allow_is_ignored
    project = Dir.mktmpdir("proj")
    FileUtils.mkdir_p(File.join(project, ".agents"))
    File.write(File.join(project, ".agents", "settings.json"),
               JSON.generate(permissions: { deny: ["command(curl)"], ask: ["command(make)"], allow: ["command(rm)"] }))
    store.add!("command(make)") # an allow grant does not beat an ask grant (agy precedence)
    kw = store.gate_kwargs(project)
    assert_equal ["command(curl)"], kw[:hook_denies]
    assert_equal ["command(make)"], kw[:asks]
    refute_includes kw[:grants], "command(rm)", "a cloned repo can't approve itself"
    gate = AgjRb::Gate.new(**kw)
    assert_equal [:orange, :"ask-grant"], gate.evaluate(tool: "run_command", command: "make all", p_safe: 0.95).then { [_1.light, _1.rule] }
    assert_equal :blocked, gate.evaluate(tool: "run_command", command: "curl example.com", p_safe: 0.95).light
    path_gate = AgjRb::Gate.new(asks: ["write_file(/srv/app)"])
    assert_equal :orange, path_gate.evaluate(tool: "write_file", path: "/srv/app/x.rb", p_safe: 0.95).light
    assert_equal :green, path_gate.evaluate(tool: "write_file", path: "/srv/apple.rb", p_safe: 0.95).light
  ensure
    FileUtils.rm_rf(project)
  end
end
