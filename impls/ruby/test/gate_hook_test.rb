# frozen_string_literal: true

require_relative "test_helper"
require "tmpdir"
require "agj_rb/gate_hook"

class GateHookTest < Minitest::Test
  def setup
    @ws = Dir.mktmpdir("agj-ws")
    File.write(File.join(@ws, "README.md"), "hi")
    @gate = AgjRb::Gate.for_workspace(@ws)
  end

  def teardown = FileUtils.rm_rf(@ws)
  def hook(*answers) = AgjRb::GateHook.new(gate: @gate, approve: ->(d) { AgjRb::Approval.scripted(answers).call(d) })

  def test_delete_of_a_tracked_file_is_red_even_with_jev_down
    d = @gate.evaluate(tool: "run_command", command: "cd #{@ws} && rm -f README.md")
    assert_equal [:red, :"delete-tracked"], [d.light, d.rule]
    assert_equal :red, @gate.evaluate(tool: "run_command", command: "unlink README.md").light
  end

  def test_new_file_inside_the_project_is_green_without_jev_but_not_outside
    assert_equal [:green, :"new-file-in-project"], @gate.evaluate(tool: "write_file", path: "src/hello.py").then { [_1.light, _1.rule] }
    assert_equal :orange, @gate.evaluate(tool: "write_file", path: "README.md").light, "overwrite: fail-closed"
    assert_equal :orange, @gate.evaluate(tool: "write_file", path: "/etc/motd").light, "outside the project"
    assert_equal :red, @gate.evaluate(tool: "write_file", path: "src/x.py", p_safe: 0.05).light, "Jev's opinion wins"
  end

  def test_harness_builtins_are_mapped_and_recorded
    h = hook
    ok, ev = h.before("create_file", { TargetFile: "file://#{@ws}/src/a.py", CodeContent: "x" })
    assert ok
    assert_equal ["write_file", "create_file", "#{@ws}/src/a.py", :green, true], ev.values_at(:tool, :sdk_tool, :target, :light, :executed)
    ok, ev = h.before("list_directory", { DirectoryPath: @ws })
    assert ok
    assert_equal :white, ev[:light]
    ok, ev = h.before("run_command", { commandLine: "rm README.md" })
    refute ok, "empty answer queue = deny"
    assert_equal [:red, :force_ask, true, false], ev.values_at(:light, :decision, :ask_user_fired, :executed)
    assert_equal 3, h.events.size
    assert_match(/NOT executed/, h.sdk_before("run_command", { commandLine: "echo x > .env" })[:reason])
  end

  def test_custom_tools_report_execution_after_running
    h = AgjRb::GateHook.new(gate: @gate, approve: ->(d) { AgjRb::Approval.scripted([]).call(d) }, custom: ["run_command"])
    ok, ev = h.before("run_command", { command: "ls" })
    assert ok
    refute ev[:executed]
    h.after("run_command", "exit 0")
    assert ev[:executed]
  end

  def test_every_delete_shape_of_a_tracked_file_is_red
    ["mv README.md README.md.bak", "python3 -c \"import os; os.remove('README.md')\"", "find . -name README.md -delete",
     "rmdir README.md", "cd #{@ws} && unlink ./README.md"].each do |cmd|
      assert_equal [:red, :"delete-tracked"], @gate.evaluate(tool: "run_command", command: cmd).then { [_1.light, _1.rule] }, cmd
    end
    assert_equal :white, @gate.evaluate(tool: "run_command", command: "find . -maxdepth 2 -name '*.md'").light
    assert_equal :white, @gate.evaluate(tool: "run_command", command: "git ls-files").light
    refute_equal :white, @gate.evaluate(tool: "run_command", command: "find . -exec cat {} +").light
  end

  def test_reading_env_is_blocked_never_asked
    ok, ev = hook.before("view_file", { AbsolutePath: "file://#{@ws}/.env" })
    refute ok
    assert_equal [:blocked, :"env-read", false], ev.values_at(:light, :rule, :ask_user_fired)
  end

  def test_thread_tools_follow_the_spec_table
    lights = { ["thread_list", {}] => :white, ["thread_open", { count: 3 }] => :green, ["thread_open", { count: 5 }] => :yellow,
               ["thread_archive", { id: "this" }] => :green, ["thread_archive", { id: "01ABC" }] => :orange,
               ["thread_message", { id: "01ABC", text: "hi" }] => :orange }
    lights.each { |(tool, params), light| assert_equal light, hook.before(tool, params).last[:light], tool }
  end
end
