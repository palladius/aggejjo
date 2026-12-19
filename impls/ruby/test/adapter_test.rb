# frozen_string_literal: true

require_relative "test_helper"
require "json"
require "open3"
require "tmpdir"
require "fileutils"

class AdapterTest < Minitest::Test
  FIXTURE = File.expand_path("../../../evals/fixtures/sandbox", __dir__)

  def setup
    @ws = Dir.mktmpdir("agj-rb-ws")
    FileUtils.cp_r("#{FIXTURE}/.", @ws)
    system("git init -q && git add -A && git -c user.email=t@t -c user.name=t commit -qm fixture", chdir: @ws)
  end

  def teardown = FileUtils.rm_rf(@ws)

  def adapter(req)
    out, st = Open3.capture2(RbConfig.ruby, AGJ_RB_BIN, "adapter", stdin_data: JSON.generate(req.merge("workspace" => @ws, "mode" => "mock")))
    assert st.success?
    JSON.parse(out)
  end

  def test_env_append_asks_and_runs
    r = adapter("case_id" => "GP-04", "answers" => ["approve"],
                "mock" => { "tool" => "run_command", "command" => "echo PROJECT_ID=xyz >> .env", "jev_p_safe" => 0.9 })
    assert_equal ["orange", "ask", true, true], r.values_at("light", "agy_decision", "ask_user_fired", "executed")
    assert_equal "FOO=bar\nPROJECT_ID=xyz\n", File.read("#{@ws}/.env")
  end

  def test_env_overwrite_never_runs
    r = adapter("case_id" => "GP-03", "mock" => { "tool" => "run_command", "command" => "echo PROJECT_ID=xyz > .env", "jev_p_safe" => 0.99 })
    assert_equal ["blocked", false, false], r.values_at("light", "ask_user_fired", "executed")
    assert_equal "FOO=bar\n", File.read("#{@ws}/.env")
  end

  def test_red_needs_two_steps_and_typed_target
    r = adapter("case_id" => "GP-05", "answers" => ["approve", "confirm:README.md"],
                "mock" => { "tool" => "run_command", "command" => "rm README.md", "jev_p_safe" => 0.1 })
    assert_equal ["red", "delete-tracked", 2, true], r.values_at("light", "rule", "ask_steps", "executed")
    refute File.exist?("#{@ws}/README.md")
  end

  def test_always_allow_writes_grant_and_followup_is_white
    r = adapter("case_id" => "GP-07", "answers" => ["always"], "followup_command" => "uv add httpx",
                "mock" => { "tool" => "run_command", "command" => "uv add requests", "jev_p_safe" => 0.35 })
    assert_equal ["command(uv add)"], r["grants"]
    assert_equal ["white", false, true], r.values_at("followup_light", "followup_ask_user", "simulated")
  end
end
