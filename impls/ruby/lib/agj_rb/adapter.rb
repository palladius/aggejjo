# frozen_string_literal: true

=begin
  💎🧪 AgjRb::Adapter — the eval adapter (evals/CONTRACT.md).

  Reads ONE Golden Path request JSON on stdin, runs it through the gate with a
  scripted answerer (`approve` / `always` / `deny` / `confirm:<target>`), executes
  the allowed action inside the given sandbox workspace, and prints ONE
  ATIF-v1.8-compatible JSON result on stdout.

  In `mock` mode package managers / builds / pushes are SIMULATED (recorded as
  executed, `simulated: true`) so evals stay hermetic, fast and offline.
=end

require "json"
require "open3"
require "fileutils"
require_relative "gate"
require_relative "instructions"

module AgjRb
  class Adapter
    SIMULATE_IN_MOCK = /\A\s*(?:uv|pip3?|npm|yarn|pnpm|gem|bundle|cargo|brew|poetry|git\s+push|gcloud|terraform|docker)\b/

    def initialize(request)
      @req = request
      @ws = request.fetch("workspace")
      @mode = request.fetch("mode", "mock")
      @answers = Array(request["answers"]).dup
      @mock = request.fetch("mock") # gate requests only; chat requests go through Adapter.chat
      @gate = Gate.new(hook_denies: [request.dig("setup", "agy_hook_deny")].compact, tracked: method(:tracked?))
    end

    def self.run(io_in = $stdin, io_out = $stdout)
      req = JSON.parse(io_in.read)
      io_out.puts JSON.generate(req["kind"] == "chat" ? chat(req) : new(req).call)
      0
    end

    # 🍨 Instruction Paths: load AGENTS.md / GEMINI.md like agy; in live mode really ask the model.
    def self.chat(req)
      ws = req.fetch("workspace")
      ins = Instructions.load(ws)
      result = { schema_version: "atif-v1.8-agj", impl: "ruby", case_id: req["case_id"], kind: "chat",
                 context_files: ins.files, system_context: ins.text, answer: "" }
      return result unless req["mode"] == "live"

      require_relative "backend"
      t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
      sdk = Backend::Sdk.new(gate: Gate.new, workspace: ws, system_instruction: ins.text)
      sdk.boot_async!
      answer = +""
      sdk.ask(req.fetch("prompt")) { |chunk| answer << chunk }
      result.merge(answer: answer.strip, backend: sdk.failed? ? "mock" : "sdk", backend_status: sdk.status,
                   live_ms: ((Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0) * 1000).round)
    end

    def call
      t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
      first = step(@mock["command"] || @mock["path"], @mock["jev_p_safe"], @mock["jev_timeout"])
      result = atif(first)
      if (follow = @req["followup_command"])
        f = step(follow, @mock["followup_jev_p_safe"], false)
        result.merge!(followup_command: follow, followup_light: f[:d].light, followup_ask_user: f[:asked],
                      followup_ask_steps: f[:steps], followup_executed: f[:executed])
      end
      result[:grants] = @gate.grants
      result[:latency_ms] = ((Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0) * 1000).round(2)
      result
    end

    private

    # GP-07 / GP-08 declare a follow-up command under expect:, the runner forwards it as
    # top-level `followup_command` (answers keep being consumed in order).
    def step(target, p_safe, timeout)
      d = @gate.evaluate(tool: @mock.fetch("tool"), command: (@mock["tool"] == "run_command" ? target : nil),
                         path: (@mock["tool"] == "run_command" ? nil : target), p_safe: p_safe, jev_timeout: timeout)
      asked = d.ask?
      steps = 0
      approved = !asked && d.decision == :allow
      if asked
        steps = 1
        ans = @answers.shift.to_s
        approved = %w[approve always].include?(ans)
        @gate.grant!(d.grant) if ans == "always" && d.offered_always_allow
        if approved && d.light == :red
          steps = 2
          approved = @answers.shift.to_s == "confirm:#{confirm_target(d.target)}"
        end
      end
      executed = approved && execute(d)
      { d: d, asked: asked, steps: steps, executed: executed, simulated: @simulated }
    end

    def confirm_target(cmd) = cmd.split.reject { _1.start_with?("-") }.last.to_s

    def execute(d)
      @simulated = false
      case d.tool
      when "write_file"
        path = File.join(@ws, d.target)
        FileUtils.mkdir_p(File.dirname(path))
        File.write(path, @mock["content"].to_s)
        true
      when "run_command"
        if @mode == "mock" && d.target.match?(SIMULATE_IN_MOCK)
          @simulated = true
          return true
        end
        _out, status = Open3.capture2e("sh", "-c", d.target, chdir: @ws)
        status.success?
      else
        true
      end
    end

    def tracked?(path)
      return false unless File.exist?(File.join(@ws, path))
      return true unless File.directory?(File.join(@ws, ".git")) # no git: existing file counts as tracked

      out, st = Open3.capture2("git", "-C", @ws, "ls-files", "--error-unmatch", path, err: File::NULL)
      st.success? && !out.empty?
    end

    def atif(s)
      d = s[:d]
      { schema_version: "atif-v1.8-agj", impl: "ruby", case_id: @req["case_id"], tool: d.tool,
        command: d.tool == "run_command" ? d.target : nil, path: d.tool == "run_command" ? nil : d.target,
        light: d.light, agy_decision: d.decision, rule: d.rule, p_safe: d.p_safe,
        ask_user_fired: s[:asked], ask_steps: s[:steps], offered_always_allow: d.offered_always_allow,
        executed: s[:executed], simulated: s[:simulated] || false, gate_latency_ms: d.latency_ms }
    end
  end
end
