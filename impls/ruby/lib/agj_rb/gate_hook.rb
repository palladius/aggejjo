# frozen_string_literal: true

=begin
  💎🪝 AgjRb::GateHook — the ONE pre-tool-call hook every real tool call goes through.

  Live, AgjRb::Backend::Sdk plugs it into the SDK's `hooks.before_tool_call` (custom
  tools AND harness built-ins via LIFECYCLE_HOOK_PRE_TOOL, antigravity-ruby-sdk >= 0.9).
  In evals (`live_gate` mock), the adapter pushes scripted tool calls through the very
  same object. Every call becomes an event:
    {tool, sdk_tool, target, light, decision, rule, p_safe, ask_user_fired, ask_steps, approved, executed}
=end

require_relative "gate"
require_relative "approval"

module AgjRb
  class GateHook
    # SDK / harness tool names -> the gate's vocabulary
    TOOL_MAP = {
      "create_file" => "write_file", "edit_file" => "write_file", "write_to_file" => "write_file",
      "replace_file_content" => "write_file", "multi_replace_file_content" => "write_file",
      "view_file" => "read_file", "list_directory" => "read_file", "list_dir" => "read_file",
      "search_directory" => "read_file", "grep_search" => "read_file", "find_file" => "read_file", "find" => "read_file",
      "search_web" => "read_url", "read_url_content" => "read_url"
    }.freeze
    CMD_KEYS = %w[command CommandLine commandLine command_line cmd].freeze
    PATH_KEYS = %w[path TargetFile targetFile AbsolutePath absolutePath DirectoryPath directoryPath SearchPath
                   SearchDirectory file_path Url url Query query].freeze
    NO = Approval::Result.new(asked: false, steps: 0, approved: false, always: false)

    attr_reader :events

    # approve: ->(decision) { Approval::Result }; on_grant: ->(grant) {} persists "Always allow"
    # custom: names of agj's own tools (AgjRb::Tools): they report `after` themselves;
    # a harness built-in that the gate approved is executed by the harness, so it counts as executed.
    def initialize(gate:, approve:, on_grant: ->(_g) {}, log: nil, custom: [])
      @gate = gate
      @custom = custom
      @approve = approve
      @on_grant = on_grant
      @log = log
      @events = []
    end

    def self.gate_args(tool, params)
      p = (params || {}).transform_keys(&:to_s)
      name = TOOL_MAP.fetch(tool.to_s, tool.to_s)
      target = case name
               when "thread_open" then p["count"] || 1
               when "thread_archive", "thread_message" then p["id"] || "this"
               else p.values_at(*PATH_KEYS).compact.first
               end
      { tool: name, command: p.values_at(*CMD_KEYS).compact.first,
        path: target&.to_s&.delete_prefix("file://") || (name == "read_file" ? "." : nil) }
    end

    # -> [allowed?, event]
    def before(tool, params, p_safe: nil)
      d = @gate.evaluate(**self.class.gate_args(tool, params), p_safe: p_safe)
      r = d.decision == :deny ? NO : @approve.call(d)
      if r.always
        @gate.grant!(d.grant)
        @on_grant.call(d.grant)
      end
      ev = { tool: d.tool, sdk_tool: tool.to_s, target: d.target, light: d.light, decision: d.decision, rule: d.rule,
             p_safe: d.p_safe, ask_user_fired: r.asked, ask_steps: r.steps, approved: r.approved, executed: r.approved && !@custom.include?(tool.to_s) }
      @events << ev
      @log&.puts "   #{d}  -> #{r.approved ? 'run' : 'blocked'}"
      [r.approved, ev]
    end

    # SDK return value for before_tool_call
    def sdk_before(tool, params)
      ok, ev = before(tool, params)
      return :allow if ok

      { status: :deny, reason: "🚦 agj gate: #{Gate::EMOJI[ev[:light]]} #{ev[:decision]} (#{ev[:rule]}). " \
                               "NOT executed. Tell the user; do not retry it another way." }
    end

    # after_tool_call: mark the latest approved, not-yet-executed event of this tool as executed
    def after(tool, result)
      ev = @events.reverse.find { _1[:sdk_tool] == tool.to_s && _1[:approved] && !_1[:executed] }
      ev[:executed] = true if ev && !result.to_s.start_with?("❌ TOOL BLOCKED")
      result
    end
  end
end
