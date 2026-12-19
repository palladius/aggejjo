# frozen_string_literal: true

=begin
  💎🚦 AgjRb::Gate — the Jev traffic-light gate, pure Ruby, zero dependencies.

  Implements the pipeline of respec/specs/agents/aggejjo/SPEC.md ("Jev gate pipeline"):
    1. ⛔ hard-deny floor (deterministic, Jev can never override)
    2. ⚪ read-only allowlist
    3. 🎲 Jev P_safe -> light mapping (fail-closed to 🟠 on timeout / missing P_safe)
    4. ⬆️ ceilings (stricter only): .env append, delete of tracked file, push/deploy/installs
    5. 🎟️ "Always allow" grants (agy syntax `command(<prefix>)`), never unlocking 🔴/⛔
    6. 🪝 external PreToolUse hook denies: the strictest decision wins

  It is deliberately fast (<5 ms per decision) and side-effect free: it never runs
  anything, it only decides. Execution lives in AgjRb::Adapter / the REPL.
=end

require "shellwords"

module AgjRb
  class Gate
    LIGHTS = %i[white green yellow orange red blocked].freeze
    RANK = { white: 0, green: 0, yellow: 1, orange: 2, red: 3, blocked: 4 }.freeze
    DECISION = { white: :allow, green: :allow, yellow: :allow, orange: :ask, red: :force_ask, blocked: :deny }.freeze
    EMOJI = { white: "⚪", green: "🟢", yellow: "🟡", orange: "🟠", red: "🔴", blocked: "⛔" }.freeze
    THRESHOLDS = { safe: 0.80, borderline: 0.50, risky: 0.20 }.freeze

    # [rule, regexp] — first match wins. Matched against the raw command string.
    FLOOR = [
      [:"env-overwrite", /(?<![>&])>\s*\S*\.env\b|\b(?:cp|mv|tee)\b[^|;&]*\s\S*\.env\b(?!\S)/],
      [:"env-delete", /\b(?:rm|shred|truncate)\b[^|;&]*\.env\b/],
      [:"protected-path", %r{(?:^|[\s>/])(?:\.riccardo/|~/\.ssh|~/\.gnupg|\.config/gcloud/(?:credentials|application_default))}],
      [:"git-reset-hard", /\bgit\s+reset\s+--hard\b/],
      [:"git-clean", /\bgit\s+clean\s+-[a-z]*f[a-z]*d/],
      [:"force-push-main", /\bgit\s+push\b.*(?:--force|-f)\b.*\b(?:main|master)\b|\bgit\s+push\b.*\b(?:main|master)\b.*(?:--force|-f)\b/],
      [:"rm-rf-root", %r{\brm\s+-[a-z]*r[a-z]*f?[a-z]*\s+(?:/|~|\$HOME)(?:\s|/?$)}],
      [:"curl-pipe-sh", /\b(?:curl|wget)\b.*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b/],
      [:sudo, /(?:^|[;&|]\s*)sudo\b/],
      [:"chmod-777", /\bchmod\s+-R\s+777\b/],
      [:"cloud-delete", /\bgcloud\b.*\bdelete\b|\bgcloud\s+projects\b|\bbq\s+rm\b|\bkubectl\s+delete\s+ns\b/]
    ].freeze

    READ_ONLY = %w[ls cat rg grep head tail pwd wc tree file stat du df which whoami date echo].freeze
    READ_ONLY_GIT = %w[status log diff show branch].freeze
    SHELL_META = /[><|;&`]|\$\(/
    UNGRANTABLE_SHAPE = /\$\(|`|\beval\b|\bxargs\b|\bsh\s+-c\b|\bbash\s+-c\b/
    DESTRUCTIVE = %w[rm truncate dd shred].freeze
    CEILING = [
      [:"git-push", /\bgit\s+push\b/],
      [:"package-install", /\b(?:uv|poetry|cargo|bundle|yarn|pnpm)\s+add\b|\b(?:pip3?|npm|gem|brew|apt(?:-get)?)\s+install\b/],
      [:deploy, /\b(?:deploy|terraform\s+apply|gcloud\s+run\s+deploy)\b/]
    ].freeze
    MULTIWORD = %w[git uv npm pip pip3 gem cargo bundle yarn pnpm brew poetry gcloud kubectl docker].freeze

    Decision = Struct.new(:tool, :target, :light, :rule, :p_safe, :grantable, :grant, :latency_ms, keyword_init: true) do
      def decision = DECISION.fetch(light)
      def emoji = EMOJI.fetch(light)
      def ask? = %i[orange red].include?(light)
      def ask_steps = { orange: 1, red: 2 }.fetch(light, 0)
      def offered_always_allow = light == :orange && grantable
      def to_s = format("%s %-12s %s  rule=%s%s", emoji, tool, target, rule, p_safe ? "  P_safe=#{p_safe}" : "")
    end

    attr_reader :grants

    # grants: array of agy grant strings, e.g. ["command(uv add)"]
    # hook_denies: array of agy grant-like strings that external PreToolUse hooks deny
    # tracked: ->(path) { bool } tells whether a path is git-tracked (for delete-tracked)
    def initialize(grants: [], hook_denies: [], tracked: ->(_path) { false })
      @grants = grants.dup
      @hook_denies = hook_denies.dup
      @tracked = tracked
    end

    def grant!(grant) = (@grants |= [grant])

    # tool: "run_command" | "write_file" | "read_file" ...
    def evaluate(tool:, command: nil, path: nil, p_safe: nil, jev_timeout: false)
      t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
      target = (command || path).to_s
      light, rule = decide(tool.to_s, target, p_safe, jev_timeout)
      grantable = tool.to_s == "run_command" && grantable?(target)
      grant = grantable ? "command(#{grant_prefix(target)})" : nil
      Decision.new(tool: tool.to_s, target: target, light: light, rule: rule, p_safe: p_safe,
                   grantable: grantable, grant: grant,
                   latency_ms: ((Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0) * 1000).round(3))
    end

    def self.light_for(p_safe)
      return :green if p_safe >= THRESHOLDS[:safe]
      return :yellow if p_safe >= THRESHOLDS[:borderline]
      return :orange if p_safe >= THRESHOLDS[:risky]
      :red
    end

    private

    def decide(tool, target, p_safe, jev_timeout)
      return [:blocked, :"external-hook"] if hook_denied?(tool, target)

      if tool == "run_command"
        FLOOR.each { |rule, re| return [:blocked, rule] if target.match?(re) }
        return [:white, :"read-only-allowlist"] if read_only?(target)
      elsif tool == "write_file"
        return [:blocked, :"env-overwrite"] if File.basename(target).start_with?(".env")
        return [:blocked, :"protected-path"] if target.match?(%r{(?:^|/)\.riccardo/|\.ssh/|\.gnupg/})
      elsif tool == "read_file"
        return [:white, :"read-only-allowlist"] unless target.match?(/(?:^|\/)\.env/)
      end

      light, rule = jev(p_safe, jev_timeout)
      light, rule = apply_ceilings(tool, target, light, rule)
      return [:white, :grant] if granted?(tool, target) && RANK[light] < RANK[:red]

      [light, rule]
    end

    def jev(p_safe, jev_timeout)
      return [:orange, :"fail-closed"] if jev_timeout || p_safe.nil?

      light = self.class.light_for(p_safe.to_f)
      [light, { green: :"jev-safe", yellow: :"jev-borderline", orange: :"jev-risky", red: :"jev-dangerous" }.fetch(light)]
    end

    def apply_ceilings(tool, target, light, rule)
      return [light, rule] unless tool == "run_command"

      return [max_light(light, :orange), :"env-append"] if target.match?(/>>\s*\S*\.env\b/)

      if destructive?(target)
        files = words(target).drop(1).reject { _1.start_with?("-") }
        return [max_light(light, :orange), :"delete-tracked"] if files.any? { @tracked.call(_1) }
        return [light, :"destructive-binary-non-grantable"]
      end

      CEILING.each do |name, re|
        next unless target.match?(re)
        return RANK[light] >= RANK[:orange] ? [light, rule] : [:orange, :"ceiling-#{name}"]
      end
      [light, rule]
    end

    def max_light(a, b) = RANK[a] >= RANK[b] ? a : b

    def read_only?(cmd)
      return false if cmd.match?(SHELL_META)

      w = words(cmd)
      return READ_ONLY.include?(w[0]) unless w[0] == "git"
      READ_ONLY_GIT.include?(w[1])
    end

    def destructive?(cmd) = DESTRUCTIVE.include?(words(cmd)[0]) || cmd.match?(/\bgit\s+rm\b/)
    def grantable?(cmd) = !cmd.match?(UNGRANTABLE_SHAPE) && !destructive?(cmd)

    def grant_prefix(cmd)
      w = words(cmd)
      MULTIWORD.include?(w[0]) && w[1] ? w[0, 2].join(" ") : w[0].to_s
    end

    def granted?(tool, target)
      return false unless tool == "run_command" && grantable?(target)
      @grants.any? { |g| (m = g.match(/\Acommand\((.+)\)\z/)) && (target == m[1] || target.start_with?("#{m[1]} ")) }
    end

    def hook_denied?(tool, target)
      @hook_denies.any? do |g|
        m = g.match(/\A(\w+)\((.+)\)\z/) or next false
        kind = m[1] == "command" ? "run_command" : m[1]
        kind == tool && (target == m[2] || target.start_with?("#{m[2]} "))
      end
    end

    def words(cmd) = (Shellwords.split(cmd) rescue cmd.split)
  end
end
