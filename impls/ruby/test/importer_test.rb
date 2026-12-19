# frozen_string_literal: true

require_relative "test_helper"
require "tmpdir"
require "digest"
require "agj_rb/importer"

class ImporterTest < Minitest::Test
  def setup
    @agy = Dir.mktmpdir("agy")
    @home = Dir.mktmpdir("agj-home")
    FileUtils.rm_rf(@home) # must not exist before a real import
    cfg = { "userSettings" => { "globalPermissionGrants" => {
      "allow" => ["command(uv add)", "command(rm)", "read_file(/tmp)"],
      "ask" => ["command(git push)"], "deny" => ["command(curl)"]
    } } }
    write(@agy, "config/config.json", JSON.generate(cfg))
    write(@agy, "config/hooks.json", '{"PreToolUse":[]}')
    write(@agy, "config/mcp_config.json", '{"mcpServers":{}}')
    write(@agy, "config/skills/demo/SKILL.md", "---\nname: demo\n---\n")
  end

  def teardown = FileUtils.rm_rf([@agy, @home])
  def write(root, rel, body) = FileUtils.mkdir_p(File.dirname(File.join(root, rel))) && File.write(File.join(root, rel), body)
  def digest(root) = Dir[File.join(root, "**", "*")].sort.map { File.file?(_1) ? Digest::SHA1.file(_1).hexdigest : _1 }
  def importer = AgjRb::Importer.new(agy_root: @agy, root: @home)

  def test_dry_run_is_read_only_and_reports_the_plan
    before = digest(@agy)
    plan = importer.call(dry_run: true)
    assert_equal before, digest(@agy), "never writes into ~/.gemini"
    refute File.exist?(@home), "dry-run writes nothing into ~/.agj either"
    assert_equal ["command(curl)"], plan[:grants]["deny"]
    assert_equal ["command(git push)"], plan[:grants]["ask"]
    assert_equal 3, plan[:allow_offered], "allow grants are only offered, never imported by default"
    assert_equal %w[hooks.json mcp_config.json], plan[:files].map { File.basename(_1[:dest]) }
    assert_equal ["demo"], plan[:skills]
    assert_includes importer.report(plan), "dry-run"
  end

  def test_real_import_copies_deny_ask_and_only_safe_allow_on_request
    importer.call(dry_run: false, include_allow: true)
    cfg = JSON.parse(File.read(File.join(@home, "config", "config.json")))
    g = cfg.dig("userSettings", "globalPermissionGrants")
    assert_equal ["command(curl)"], g["deny"]
    assert_equal ["command(git push)"], g["ask"]
    assert_equal ["command(uv add)", "read_file(/tmp)"], g["allow"], "guardrails drop command(rm)"
    assert File.file?(File.join(@home, "config", "hooks.json"))
    assert File.file?(File.join(@home, "config", "skills", "demo", "SKILL.md"))
  end

  def test_missing_agy_is_fine
    plan = AgjRb::Importer.new(agy_root: File.join(@agy, "nope"), root: @home).call(dry_run: true)
    assert_empty plan[:grants]["deny"]
    assert_empty plan[:files]
  end
end
