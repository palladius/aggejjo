# frozen_string_literal: true

=begin
  💎🧠 AgjRb::Backend — who answers your messages.

  * Backend::Sdk  — palladius/antigravity-ruby-sdk (Antigravity::Agent) with our Jev
                    gate wired into `hooks.before_tool_call`. Loaded LAZILY, in a
                    background thread, AFTER the prompt is on screen (startup <1s rule).
  * Backend::Mock — offline echo; used with --mock, in tests, or when the SDK or the
                    localharness binary are not available (we never auto-download it
                    behind your back).

  SDK lookup order: $AGJ_SDK_PATH, ~/git/antigravity-ruby-sdk/lib, installed gem.
=end

module AgjRb
  module Backend
    class Mock
      def name = "mock"
      def ready? = true
      def status = "🧸 mock backend (offline echo)"
      def ask(text) = yield("🧸 (mock) you said: #{text}\n")
    end

    # Boots the SDK in a background thread so the REPL prompt never waits for it.
    class Sdk
      attr_reader :status, :boot_ms

      def initialize(gate:, workspace: Dir.pwd, system_instruction: nil)
        @gate = gate
        @workspace = workspace
        @system_instruction = system_instruction
        @status = "⏳ booting Antigravity SDK in background…"
        @agent = nil
        @error = nil
        @mutex = Mutex.new
      end

      def name = "sdk"

      def boot_async!
        @thread = Thread.new do
          Thread.current.priority = -1 # let the REPL draw first
          t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
          boot!
          @boot_ms = ((Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0) * 1000).round
          @status = "🟢 Antigravity SDK v#{Antigravity::VERSION} ready (#{@boot_ms} ms, in background)"
        rescue Exception => e # rubocop:disable Lint/RescueException — never kill the REPL
          @error = e
          @status = "🔌 SDK unavailable (#{e.class}: #{e.message.lines.first&.strip}) -> using mock"
        end
        self
      end

      def ready? = !@agent.nil?
      def failed? = !@error.nil?

      def ask(text, &block)
        @thread&.join # first message waits for the boot, the prompt never does
        return Mock.new.ask(text, &block) if failed?

        @agent.ask(text) { |chunk| block.call(chunk.respond_to?(:content) ? chunk.content.to_s : chunk.to_s) }
      end

      private

      def boot!
        ENV["ANTIGRAVITY_AUTO_DOWNLOAD"] ||= "false" # never download a binary behind the user's back
        add_sdk_to_load_path
        require "antigravity"
        Antigravity::Connection::LocalConnection.find_binary! # fail fast if localharness is missing
        @agent = Antigravity::Agent.new(workspace: @workspace, system_instruction: @system_instruction, auto_logger: false)
        wire_gate(@agent.hooks)
        @agent.connect! # spawn localharness + handshake + session init, still in background
      end

      def add_sdk_to_load_path
        [ENV["AGJ_SDK_PATH"], File.expand_path("~/git/antigravity-ruby-sdk/lib")].compact.each do |p|
          next unless File.exist?(File.join(p, "antigravity.rb"))
          $LOAD_PATH.unshift(p) unless $LOAD_PATH.include?(p)
          return
        end
      end

      # Our gate decides; 🟠/🔴 are denied inside the agent loop (no TTY there), like the
      # SDK's own Jev::AgentGuard. Interactive approval lands with the TUI modals (phase 5).
      def wire_gate(hooks)
        gate = @gate
        hooks.before_tool_call do |tool_name, params|
          params = (params || {}).transform_keys(&:to_s)
          cmd = params.values_at("CommandLine", "command_line", "command", "cmd").compact.first
          path = params.values_at("TargetFile", "path", "file_path").compact.first
          d = gate.evaluate(tool: tool_name.to_s, command: cmd, path: path)
          $stderr.puts "   #{d}"
          d.decision == :allow ? :allow : { status: :deny, reason: "🚦 agj-rb gate: #{d.emoji} #{d.rule}" }
        end
      end
    end
  end
end
