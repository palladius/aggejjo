# frozen_string_literal: true

require_relative "test_helper"
require "tmpdir"
require "open3"
require "json"
require "agj_rb/threads"

class ReplTest < Minitest::Test
  def setup = (@home = Dir.mktmpdir("agj-home"))
  def teardown = FileUtils.rm_rf(@home)

  def repl(input)
    out, _st = Open3.capture2e({ "AGJ_HOME" => @home }, RbConfig.ruby, AGJ_RB_BIN, "--mock", stdin_data: input)
    out
  end

  def threads = AgjRb::Threads.new(root: @home).list(state: "all")

  def test_quit_leaves_no_junk_thread
    repl("/quit\n")
    refute File.exist?(File.join(@home, "state.db"))
  end

  def test_multi_turn_threads_switch_and_messages
    out = repl("ciao\ncome va?\n/new 2\n/msg #{'X' * 3}\n/threads\n/quit\n")
    assert_includes out, "earlier you said: ciao", "same session across turns"
    assert_equal 3, threads.size
    first, *kids = threads
    assert_equal "ciao", first["title"], "auto title after the first turn"
    assert_equal [first["id"]] * 2, kids.map { _1["parent_id"] }
    steps = AgjRb::Threads.new(root: @home).transcript(first["id"])
    assert_equal %w[USER_INPUT PLANNER_RESPONSE] * 2, steps.map { _1["type"] }
    out = repl("/switch #{first['id'][-8..]}\n/msg #{kids[0]['id'][-8..]} vai tu\n/switch #{kids[0]['id'][-8..]}\nfatto?\n/quit\n")
    assert_match(/📨 #{first['id'][-8..]} -> #{kids[0]['id'][-8..]}: vai tu/, out, "inbox shown on switch")
    assert_includes out, "message from thread #{first['id'][-8..]}: vai tu", "and delivered to the agent"
  end
end
