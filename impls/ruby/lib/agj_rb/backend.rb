# frozen_string_literal: true

=begin
  💎🧠 AgjRb::Backend — who answers your messages.

  * Backend::Sdk  — palladius/antigravity-ruby-sdk (Antigravity::Agent), ONE session per
                    backend (multi-turn), agj custom tools (AgjRb::Tools) with our Jev
                    gate in `hooks.before_tool_call`: 🟠/🔴 go to `approve` (the REPL
                    modal, or the eval's scripted answerer). Every decision is recorded
                    in `decisions` ({tool, target, light, decision, approved, executed}). Loaded LAZILY, in a
                    background thread, AFTER the prompt is on screen (startup <1s rule).
  * Backend::Mock — offline echo; used with --mock, in tests, or when the SDK or the
                    localharness binary are not available (we never auto-download it
                    behind your back).

  SDK lookup order: $AGJ_SDK_PATH, ~/git/antigravity-ruby-sdk/lib, installed gem.
=end

require_relative "approval"

module AgjRb
  module Backend
    class Mock
      def initialize = (@turns = [])
      def name = "mock"
      def ready? = true
      def status = "🧸 mock backend (offline echo, #{@turns.size} turns)"
      def decisions = []

      # Multi-turn: remembers the whole session, like the real agent does.
      def ask(text)
        @turns << text
        earlier = @turns.size > 1 ? "  (turn #{@turns.size}; earlier you said: #{@turns[0..-2].join(' | ')})" : ""
        yield("🧸 (mock) you said: #{text}#{earlier}\n")
      end
    end

    # Non-TTY default (SPEC): 🟠/🔴 are never approved without a human or a script.
    DENY_ASKS = ->(d) { Approval.scripted([]).call(d) }

    # Boots the SDK in a background thread so the REPL prompt never waits for it.
    class Sdk
      attr_reader :status, :boot_ms, :hook

      def initialize(gate:, workspace: Dir.pwd, system_instruction: nil, approve: DENY_ASKS, on_grant: ->(_g) {},
                     tools: nil, threads: nil, thread_id: -> {}, log: $stderr)
        @gate = gate
        @workspace = workspace
        @system_instruction = system_instruction
        @approve = approve
        @on_grant = on_grant
        @tools = tools
        @threads = threads     # 🧵 gives the agent thread_list / thread_open / thread_archive / thread_message
        @thread_id = thread_id
        @log = log
        @status = "⏳ booting Antigravity SDK in background…"
        @agent = nil
        @error = nil
      end

      def name = "sdk"
      def events = @hook ? @hook.events : []
      def session_id = @agent&.conversation_id

      def boot_async!
        @thread = Thread.new do
          Thread.current.priority = -1 # let the REPL draw first
          t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
          boot!
          @boot_ms = ((Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0) * 1000).round
          @status = "🟢 Antigravity SDK v#{Antigravity::VERSION} ready (#{@boot_ms} ms, in background, model #{@agent.model})"
        rescue Exception => e # rubocop:disable Lint/RescueException — never kill the REPL
          @error = e
          @status = "🔌 SDK unavailable (#{e.class}: #{e.message.lines.first&.strip}) -> using mock"
        end
        self
      end

      def ready? = !@agent.nil?
      def failed? = !@error.nil?

      # Same agent, same conversation: every call is one more turn of ONE session.
      def ask(text, &block)
        @thread&.join # first message waits for the boot, the prompt never does
        return (@mock ||= Mock.new).ask(text, &block) if failed?

        @agent.ask(text) { |chunk| block.call(chunk.respond_to?(:content) ? chunk.content.to_s : chunk.to_s) }
      end

      def close! = @agent&.close!

      private

      def boot!
        ENV["ANTIGRAVITY_AUTO_DOWNLOAD"] ||= "false" # never download a binary behind the user's back
        add_sdk_to_load_path
        require "antigravity"
        require "json"
        require_relative "tools"
        require_relative "gate_hook"
        Antigravity::Connection::LocalConnection.find_binary! # fail fast if localharness is missing
        @tools ||= Tools.new(workspace: @workspace, threads: @threads, thread_id: @thread_id)
        @hook = GateHook.new(gate: @gate, approve: @approve, on_grant: @on_grant, log: @log, custom: @tools.names)
        @agent = Antigravity::Agent.new(workspace: @workspace, system_instruction: @system_instruction, auto_logger: false)
        register_tools(@agent)
        @agent.hooks.before_tool_call { |tool, params| @hook.sdk_before(tool, params) }
        @agent.connect! # spawn localharness + handshake + session init, still in background
      end

      def add_sdk_to_load_path
        [ENV["AGJ_SDK_PATH"], File.expand_path("~/git/antigravity-ruby-sdk/lib")].compact.each do |p|
          next unless File.exist?(File.join(p, "antigravity.rb"))
          $LOAD_PATH.unshift(p) unless $LOAD_PATH.include?(p)
          return
        end
      end

      # agj tools run only after the hook said yes; they report back so the event says executed.
      def register_tools(agent)
        @tools.specs.each do |t|
          agent.register_tool(Antigravity::Tool::Dynamic.new(t.name, description: t.description, params: t.params) do |**kw|
            res = t.run.call(**kw)
            @hook.after(t.name, res.is_a?(String) ? res : JSON.generate(res))
          end)
        end
      end
    end
  end
end
