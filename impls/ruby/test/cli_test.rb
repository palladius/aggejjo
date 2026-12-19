# frozen_string_literal: true

require_relative "test_helper"
require "tmpdir"
require "open3"
require "json"

class CliTest < Minitest::Test
  def setup = (@home = Dir.mktmpdir("agj-home"))
  def teardown = FileUtils.rm_rf(@home)

  def agj(*args)
    out, err, st = Open3.capture3({ "AGJ_HOME" => @home }, RbConfig.ruby, AGJ_RB_BIN, *args)
    [out, err, st.exitstatus]
  end

  def test_threads_round_trip_from_the_command_line
    parent = JSON.parse(agj("threads", "new", "--title", "papa", "--json").first).first
    kids = JSON.parse(agj("threads", "new", "-n", "3", "--parent", parent["id"], "--json").first)
    assert_equal [parent["id"]] * 3, kids.map { _1["parent_id"] }
    agj("threads", "archive", kids.first["id"][-8..])
    assert_equal 3, JSON.parse(agj("threads", "ls", "--json").first).size
    assert_equal 4, JSON.parse(agj("threads", "ls", "--all", "--json").first).size
    agj("threads", "msg", parent["id"], "ciao", "papa", "--from", kids[1]["id"])
    assert_match(/-> #{parent['id'][-8..]}: ciao papa/, agj("threads", "inbox", parent["id"]).first)
    _out, err, code = agj("threads", "archive", "NOPE")
    assert_equal 2, code
    assert_match(/no thread/, err)
  end

  def test_grants_and_guardrails
    assert_equal 0, agj("grants", "add", "command(uv add)").last
    assert_includes agj("grants", "ls").first, "command(uv add)"
    _out, err, code = agj("grants", "add", "command(rm)")
    assert_equal 2, code
    assert_match(/never grantable/, err)
  end
end
