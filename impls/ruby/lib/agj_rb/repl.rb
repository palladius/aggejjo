# frozen_string_literal: true

=begin
  💎⌨️ AgjRb::Repl — the interactive loop, built around ONE rule:

      ⚡ the prompt must be on screen in < 1000 ms (dealbreaker).

  So: print the prompt first, boot the heavy stuff (Antigravity SDK, localharness)
  in a background thread, and only make the FIRST message wait for it.
  `ready_ms` is measured from process start (AGJ_T0, set as the very first line of
  bin/agj-rb) to the moment the prompt is drawn.
=end

require "reline"
require_relative "gate"
require_relative "backend"
require_relative "instructions"

module AgjRb
  class Repl
    PROMPT = "💎 agj-rb ❯ " # evals look for "❯" on a PTY to measure time-to-first-prompt
    HELP = <<~TXT
      Slash commands:
        /gate <cmd> [p=0.42]  dry-run the Jev gate (light, rule, decision, latency)
        /status               backend status and startup timings
        /grants               "Always allow" grants of this session
        /help                 this help
        /quit                 bye (also Ctrl-D)
      Anything else is sent to the agent (Antigravity SDK, or the mock backend).
    TXT

    def initialize(t0:, mock: false, out: $stdout)
      @t0 = t0
      @out = out
      @gate = Gate.new(tracked: ->(path) { system("git", "ls-files", "--error-unmatch", path, out: File::NULL, err: File::NULL) })
      @instructions = Instructions.load(Dir.pwd)
      @backend = mock ? Backend::Mock.new : Backend::Sdk.new(gate: @gate, system_instruction: @instructions.text)
    end

    def run
      @ready_ms = ms_since(@t0)
      @out.puts "💎🚦 Aggejjo agj-rb v#{VERSION}  ⚡ ready in #{@ready_ms} ms  (/help, /quit)"
      @out.puts "   📜 standing instructions: #{@instructions.files.join(', ')}" unless @instructions.empty?
      @backend.boot_async! if @backend.respond_to?(:boot_async!)
      while (line = read_line)
        line = line.strip
        next if line.empty?
        break if %w[/quit /exit /q].include?(line)

        handle(line)
      end
      @out.puts "👋 ciao!"
      0
    end

    private

    def read_line
      return Reline.readline(PROMPT, true) if $stdin.tty?

      @out.print PROMPT
      @out.flush
      $stdin.gets
    end

    def handle(line)
      case line
      when "/help" then @out.puts HELP
      when "/status" then status
      when "/grants" then @out.puts(@gate.grants.empty? ? "(no grants yet)" : @gate.grants)
      when %r{\A/gate\s+(.+)\z} then gate_test(Regexp.last_match(1))
      when %r{\A/} then @out.puts "🤷 unknown command #{line.split.first}, try /help"
      else chat(line)
      end
    end

    def gate_test(arg)
      p_safe = arg[/\s+p=([0-9.]+)\s*\z/, 1]&.to_f
      cmd = arg.sub(/\s+p=[0-9.]+\s*\z/, "")
      d = @gate.evaluate(tool: "run_command", command: cmd, p_safe: p_safe)
      @out.puts "   #{d}  -> #{d.decision}  (#{d.latency_ms} ms)"
    end

    def status
      @out.puts "   ⚡ prompt ready in #{@ready_ms} ms (budget 1000 ms)"
      @out.puts "   #{@backend.status}"
      @out.puts "   📜 instructions: #{@instructions.empty? ? '(no AGENTS.md / GEMINI.md here)' : @instructions.files.join(', ')}"
    end

    def chat(text)
      @backend.ask(text) { |chunk| @out.print(chunk) }
      @out.puts
    rescue Interrupt
      @out.puts "\n⏹️ interrupted"
    rescue StandardError => e
      @out.puts "💥 #{e.class}: #{e.message}"
    end

    def ms_since(t0) = ((Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0) * 1000).round
  end
end
