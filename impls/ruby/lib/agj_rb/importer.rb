# frozen_string_literal: true

=begin
  💎📥 AgjRb::Importer — `agj-rb import agy [--dry-run] [--allow]` (SPEC "Smart defaults").

  READS agy's `~/.gemini/config/`: deny + ask grants, hooks.json, mcp_config.json and
  skills, and copies them into `~/.agj/config/`. agy `allow` grants are only imported
  with an explicit `--allow` (the REPL asks [y/N]), and still pass the grant guardrails.
  It never writes into `~/.gemini/`; `--dry-run` writes nothing at all.
=end

require "fileutils"
require_relative "home"
require_relative "grants"

module AgjRb
  class Importer
    FILES = %w[hooks.json mcp_config.json].freeze

    def initialize(agy_root: File.expand_path("~/.gemini"), root: Home.root)
      @src = File.join(agy_root, "config")
      @dst = File.join(root, "config")
      @root = root
    end

    def call(dry_run: true, include_allow: false)
      plan = self.plan
      plan[:dry_run] = dry_run
      apply!(plan, include_allow) unless dry_run
      plan
    end

    def plan
      g = Home.read_json(File.join(@src, "config.json")).dig("userSettings", "globalPermissionGrants") || {}
      files = FILES.map { { src: File.join(@src, _1), dest: File.join(@dst, _1) } }.select { File.file?(_1[:src]) }
      skills = Dir[File.join(@src, "skills", "*", "SKILL.md")].map { File.basename(File.dirname(_1)) }.sort
      { grants: { "deny" => Array(g["deny"]), "ask" => Array(g["ask"]) }, allow: Array(g["allow"]).uniq,
        allow_offered: Array(g["allow"]).uniq.size, files: files, skills: skills }
    end

    def report(plan)
      verb = plan[:dry_run] ? "would import (dry-run, nothing written)" : "imported"
      lines = ["📥 agy -> #{@root}: #{verb}"]
      plan[:grants].each { |k, v| lines << "   🎟️ #{k.ljust(5)} grants: #{v.size}" }
      lines << "   🎟️ allow grants: #{plan[:allow_offered]} offered, imported only with --allow (guardrails apply)"
      plan[:files].each { lines << "   📄 #{_1[:src]} -> #{_1[:dest]}#{File.exist?(_1[:dest]) ? ' (exists, kept)' : ''}" }
      lines << "   🧠 skills: #{plan[:skills].empty? ? '(none)' : plan[:skills].join(', ')}"
      lines.join("\n")
    end

    private

    def apply!(plan, include_allow)
      file = File.join(@dst, "config.json")
      cfg = Home.read_json(file)
      g = ((cfg["userSettings"] ||= {})["globalPermissionGrants"] ||= {})
      plan[:grants].each { |k, v| g[k] = Array(g[k]) | v }
      g["allow"] = Array(g["allow"]) | plan[:allow].select { safe_allow?(_1) } if include_allow
      Home.write_json(file, cfg)
      plan[:files].each { |f| FileUtils.cp(f[:src], f[:dest]) unless File.exist?(f[:dest]) }
      plan[:skills].each do |name|
        dest = File.join(@dst, "skills", name)
        FileUtils.mkdir_p(File.dirname(dest)) && FileUtils.cp_r(File.join(@src, "skills", name), dest) unless File.exist?(dest)
      end
    end

    def safe_allow?(grant)
      m = grant.match(Grants::SHAPE) or return false
      m[1] != "command" || Gate.new.grantable?(m[2])
    end
  end
end
