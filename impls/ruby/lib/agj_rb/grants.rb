# frozen_string_literal: true

=begin
  💎🎟️ AgjRb::Grants — "Always allow" grants, persisted with agy parity.

  Same strings, keys and files as Antigravity, rooted in `~/.agj/` instead of `~/.gemini/`:
    global : config/config.json        -> userSettings.globalPermissionGrants.allow
    project: config/projects/<uuid>.json -> {id, name: <abs path>, permissionGrants: {permissionGrants: {allow}}}

    repo   : <project>/.agents/settings.json -> permissions.{deny,ask}; `allow` is IGNORED
             (a cloned repo can't approve itself)
  `deny` grants feed the gate's ⛔ hook-deny step, `ask` grants make a match at least 🟠.

  Guardrails (stricter than agy): destructive binaries and prefix-defeating shapes
  (`rm`, `git rm`, `dd`, `$(…)`, `xargs`, `sh -c` …) are refused, never written.
=end

require_relative "home"
require_relative "gate"

module AgjRb
  class Grants
    SHAPE = /\A(\w+)\((.+)\)\z/

    def initialize(root: Home.root)
      @dir = File.join(root, "config")
    end

    def allow(project: nil)
      project ? project_grants(project) : global.dig("userSettings", "globalPermissionGrants", "allow") || []
    end

    # Global grants plus the ones of this project: what the gate should honour here.
    def effective(project = Dir.pwd) = (allow | allow(project: project))

    # deny / ask from global config, the agy project file and the repo's .agents/settings.json
    def effective_kind(kind, project = Dir.pwd)
      repo = Home.read_json(File.join(project, ".agents", "settings.json")).dig("permissions", kind) || []
      [global.dig("userSettings", "globalPermissionGrants", kind), project_file(project).last.dig("permissionGrants", "permissionGrants", kind), repo]
        .flat_map { Array(_1) }.uniq
    end

    # Everything the gate needs to honour the grants of this project.
    def gate_kwargs(project = Dir.pwd)
      { grants: effective(project), hook_denies: effective_kind("deny", project), asks: effective_kind("ask", project) }
    end

    def add!(grant, project: nil)
      validate!(grant)
      change(project) { |list| list | [grant] }
    end

    def remove!(grant, project: nil) = change(project) { |list| list - [grant] }

    private

    def validate!(grant)
      m = grant.to_s.match(SHAPE) or raise ArgumentError, "🎟️ not an agy grant: #{grant.inspect} (e.g. command(uv add))"
      return unless m[1] == "command"
      raise ArgumentError, "🎟️ never grantable (guardrail): #{grant}" unless Gate.new.grantable?(m[2])
    end

    def change(project)
      if project
        file, data = project_file(project)
        list = data.dig("permissionGrants", "permissionGrants", "allow") || []
        ((data["permissionGrants"] ||= {})["permissionGrants"] ||= {})["allow"] = yield(list)
        Home.write_json(file, data)
      else
        data = global
        list = data.dig("userSettings", "globalPermissionGrants", "allow") || []
        (((data["userSettings"] ||= {})["globalPermissionGrants"] ||= {}))["allow"] = yield(list)
        Home.write_json(config_file, data)
      end
    end

    def config_file = File.join(@dir, "config.json")
    def global = Home.read_json(config_file)
    def project_grants(project) = project_file(project).last.dig("permissionGrants", "permissionGrants", "allow") || []

    # agy keys projects by uuid and stores the absolute path as `name`.
    def project_file(project)
      name = File.expand_path(project)
      Dir[File.join(@dir, "projects", "*.json")].each do |f|
        data = Home.read_json(f)
        return [f, data] if data["name"] == name
      end
      id = SecureRandom.uuid
      [File.join(@dir, "projects", "#{id}.json"), { "id" => id, "name" => name }]
    end
  end
end
