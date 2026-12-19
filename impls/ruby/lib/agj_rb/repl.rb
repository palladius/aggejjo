# frozen_string_literal: true

=begin
  💎⌨️ AgjRb::Repl — the interactive loop, built around ONE rule:

      ⚡ the prompt must be on screen in < 1000 ms (dealbreaker).

  So: print the prompt first, boot the heavy stuff (Antigravity SDK, localharness)
  in a background thread, and only make the FIRST message wait for it.
  `ready_ms` is measured from process start (AGJ_T0, set as the very first line of
  bin/agj-rb) to the moment the prompt is drawn.

  One REPL = many threads: the thread record is created on the first message (so
  `/quit` leaves no junk behind), each thread keeps its own multi-turn backend, and
  🟠/🔴 tool calls stop on an approval modal; "Always allow" lands in ~/.agj/config.
=end

require "reline"
require_relative "gate"
require_relative "backend"
require_relative "instructions"
require_relative "approval"
require_relative "grants"
require_relative "threads"
require_relative "cli"

module AgjRb
  class Repl
    PROMPT = "💎 agj-rb ❯ " # evals look for "❯" on a PTY to measure time-to-first-prompt
    HELP = <<~TXT
      Slash commands:
        /threads              list threads of this project (📌 pinned first)
        /new [n]              open n new threads (child of this one), switch to the first
        /switch <id>          switch thread (each thread keeps its own conversation)
        /archive              archive this thread (restore: `agj-rb threads restore <id>`)
        /msg <id> <text>      send a cross-thread message (lands in that thread's inbox)
        /inbox                messages other threads sent here
        /gate <cmd> [p=0.42]  dry-run the Jev gate (light, rule, decision, latency)
        /grants               "Always allow" grants honoured here (agy syntax)
        /status               backend status and startup timings
        /help                 this help
        /quit                 bye (also Ctrl-D)
      Anything else is sent to the agent (Antigravity SDK, or the mock backend).
    TXT

    def initialize(t0:, mock: false, out: $stdout, input: $stdin)
      @t0 = t0
      @out = out
      @in = input
      @mock = mock
      @grants = Grants.new
      @gate = Gate.for_workspace(Dir.pwd, grants: @grants.effective(Dir.pwd))
      @instructions = Instructions.load(Dir.pwd)
      @threads = Threads.new
      @thread = nil
      @backends = {}
      @spare = new_backend # booted right after the prompt, adopted by the first thread
      @seen = Hash.new(0)      # inbox messages already shown to the human…
      @delivered = Hash.new(0) # …and already handed to the agent
    end

    def run
      @ready_ms = ms_since(@t0)
      @out.puts "💎🚦 Aggejjo agj-rb v#{VERSION}  ⚡ ready in #{@ready_ms} ms  (/help, /quit)"
      @out.puts "   📜 standing instructions: #{@instructions.files.join(', ')}" unless @instructions.empty?
      boot(@spare)
      while (line = read_line(PROMPT))
        line = line.strip
        next if line.empty?
        break if %w[/quit /exit /q].include?(line)

        handle(line)
      end
      @out.puts "👋 ciao!"
      0
    end

    # 🟠/🔴 modal, called by the backend from inside the agent loop for every gated tool call.
    def approve(decision)
      ask = lambda do |question| # the last line of the question becomes the Reline prompt
        *head, last = question.split("\n")
        head.each { @out.puts _1 }
        read_line(last, history: false)
      end
      Approval.new(input: ask).call(decision)
    end

    private

    def read_line(prompt, history: true)
      return Reline.readline(prompt, history) if @in.tty?

      @out.print prompt
      @out.flush
      @in.gets
    end

    def handle(line)
      cmd, arg = line.split(/\s+/, 2)
      case cmd
      when "/help" then @out.puts HELP
      when "/status" then status
      when "/grants" then @out.puts(@gate.grants.empty? ? "(no grants yet)" : @gate.grants)
      when "/gate" then arg ? gate_test(arg) : @out.puts("usage: /gate <cmd> [p=0.42]")
      when "/threads" then list_threads
      when "/new" then new_threads((arg || 1).to_i)
      when "/switch" then switch(@threads.find(arg.to_s))
      when "/archive" then archive
      when "/msg" then send_message(*arg.to_s.split(/\s+/, 2))
      when "/inbox" then show_inbox(all: true)
      when %r{\A/} then @out.puts "🤷 unknown command #{cmd}, try /help"
      else chat(line)
      end
    rescue KeyError, ArgumentError => e
      @out.puts "   #{e.message}"
    end

    def gate_test(arg)
      p_safe = arg[/\s+p=([0-9.]+)\s*\z/, 1]&.to_f
      cmd = arg.sub(/\s+p=[0-9.]+\s*\z/, "")
      d = @gate.evaluate(tool: "run_command", command: cmd, p_safe: p_safe)
      @out.puts "   #{d}  -> #{d.decision}  (#{d.latency_ms} ms)"
    end

    def remember!(grant)
      @gate.grant!(grant)
      @grants.add!(grant)
      @out.puts "   🎟️ always allowed: #{grant}  (saved in #{Home.path('config', 'config.json')})"
    end

    def status
      @out.puts "   ⚡ prompt ready in #{@ready_ms} ms (budget 1000 ms)"
      @out.puts "   #{backend.status}"
      @out.puts "   🧵 thread: #{@thread ? "#{Threads.short(@thread['id'])} #{@thread['title']}" : '(new, created on first message)'}"
      @out.puts "   📜 instructions: #{@instructions.empty? ? '(no AGENTS.md / GEMINI.md here)' : @instructions.files.join(', ')}"
    end

    # --- 🧵 threads ---------------------------------------------------------

    def list_threads
      rows = @threads.list(project: Dir.pwd)
      return @out.puts("   (no threads yet in #{Dir.pwd})") if rows.empty?

      rows.each { |t| @out.puts "#{t['id'] == @thread&.dig('id') ? '👉' : '  '} #{Cli.line(t)}" }
    end

    def new_threads(n)
      made = @threads.create(project: Dir.pwd, count: n, parent_id: @thread&.dig("id"))
      made.each { @out.puts "   🧵 new #{Threads.short(_1['id'])}#{_1['parent_id'] ? " ↳ #{Threads.short(_1['parent_id'])}" : ''}" }
      switch(made.first)
    end

    def switch(thread)
      @thread = @threads.activate(thread["id"])
      @out.puts "   🧵 now in #{Threads.short(@thread['id'])} #{@thread['title']}"
      show_inbox
    end

    def archive
      return @out.puts("   (nothing to archive yet)") unless @thread

      @threads.archive(@thread["id"])
      @out.puts "   🗄️ archived #{Threads.short(@thread['id'])}; next message opens a new thread"
      @thread = nil
    end

    def send_message(to, text)
      raise ArgumentError, "usage: /msg <id> <text>" if text.to_s.empty?

      msg = @threads.message(from: current_thread["id"], to: to, text: text)
      @out.puts "   📨 sent to #{Threads.short(msg['to'])}"
    end

    # Unseen inbox messages; `all: true` shows the whole inbox.
    def show_inbox(all: false)
      return @out.puts("   (no thread yet)") unless @thread

      msgs = @threads.inbox(@thread["id"])
      fresh = all ? msgs : msgs.drop(@seen[@thread["id"]])
      @seen[@thread["id"]] = msgs.size
      fresh.each { @out.puts "   #{Cli.line(_1)}" }
      fresh
    end

    def current_thread
      @thread ||= @threads.activate(@threads.create(project: Dir.pwd).first["id"])
    end

    # --- 💬 chat ------------------------------------------------------------

    def chat(text)
      t = current_thread
      if t["title"].start_with?("thread ")
        @thread = t = @threads.rename(t["id"], text[0, 48])
      end
      show_inbox
      msgs = @threads.inbox(t["id"])
      inbox = msgs.drop(@delivered[t["id"]]).map { "📨 message from thread #{Threads.short(_1['from'].to_s)}: #{_1['text']}" }
      @delivered[t["id"]] = msgs.size
      @threads.log(t["id"], "user", text)
      answer = +""
      backend.ask([*inbox, text].join("\n")) do |chunk|
        answer << chunk
        @out.print(chunk)
      end
      @threads.log(t["id"], "assistant", answer)
      @out.puts
      if @threads.find(t["id"])["state"] == "archived" # the agent archived this thread: effective at end of turn
        @out.puts "   🗄️ thread #{Threads.short(t['id'])} archived by the agent; next message opens a new thread"
        @thread = nil
      end
    rescue Interrupt
      @out.puts "\n⏹️ interrupted"
    rescue StandardError => e
      @out.puts "💥 #{e.class}: #{e.message}"
    end

    def backend
      return (@spare ||= boot(new_backend)) unless @thread

      @backends[@thread["id"]] ||= (@spare ? @spare.tap { @spare = nil } : boot(new_backend))
    end

    def new_backend
      return Backend::Mock.new if @mock

      Backend::Sdk.new(gate: @gate, system_instruction: @instructions.text, approve: method(:approve),
                       on_grant: method(:remember!), threads: @threads, thread_id: -> { current_thread["id"] })
    end

    def boot(b) = b.tap { _1.boot_async! if _1.respond_to?(:boot_async!) }

    def ms_since(t0) = ((Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0) * 1000).round
  end
end
