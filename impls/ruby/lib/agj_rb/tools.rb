# frozen_string_literal: true

=begin
  💎🧰 AgjRb::Tools — the tools agj-rb hands to the live agent, every call gated.

  The SDK only runs `before_tool_call` hooks for CUSTOM tools, so the actions that
  matter (shell commands, file writes, threads) are agj-rb custom tools: the gate
  sees every one of them before it runs (AgjRb::GateHook).
=end

require "open3"
require "fileutils"
require "timeout"

module AgjRb
  class Tools
    Spec = Struct.new(:name, :description, :params, :run, keyword_init: true)
    MAX_OUTPUT = 8_000

    def initialize(workspace:, threads: nil, thread_id: -> {})
      @ws = workspace
      @threads = threads
      @thread_id = thread_id
    end

    def names = specs.map(&:name)
    def specs = [run_command, write_file, *(@threads ? thread_specs : [])]

    private

    def run_command
      Spec.new(name: "run_command", description: "Run a shell command in the workspace (every call goes through the agj traffic-light gate). Use it to list, delete, move or run files.",
               params: { command: { type: :string, description: "the shell command, e.g. `ls -al`" } },
               run: ->(command:, **) { sh(command) })
    end

    def write_file
      Spec.new(name: "write_file", description: "Create or overwrite a file in the workspace (gated).",
               params: { path: { type: :string, description: "path relative to the workspace" },
                         content: { type: :string, description: "full file content" } },
               run: lambda { |path:, content: "", **|
                 full = File.expand_path(path, @ws)
                 FileUtils.mkdir_p(File.dirname(full))
                 File.write(full, content)
                 "wrote #{content.bytesize} bytes to #{path}"
               })
    end

    def thread_specs
      [
        Spec.new(name: "thread_list", description: "List the agj threads of this project.", params: {},
                 run: ->(**) { @threads.list(project: @ws).map { _1.slice("id", "title", "state", "parent_id") } }),
        Spec.new(name: "thread_open", description: "Open 1-5 new agj threads (children of this one).",
                 params: { count: { type: :integer, description: "how many (1-5)" } },
                 run: lambda { |count: 1, **|
                   @threads.create(project: @ws, count: count.to_i, parent_id: @thread_id.call).map { _1["id"] }
                 }),
        Spec.new(name: "thread_archive", description: "Archive a thread (id, or \"this\").",
                 params: { id: { type: :string, description: "thread id or \"this\"" } },
                 run: ->(id: "this", **) { @threads.archive(id == "this" ? @thread_id.call : id)["state"] }),
        Spec.new(name: "thread_message", description: "Send a message to another agj thread.",
                 params: { id: { type: :string, description: "target thread id" }, text: { type: :string, description: "message" } },
                 run: ->(id:, text:, **) { @threads.message(from: @thread_id.call, to: id, text: text)["ts"] })
      ]
    end

    def sh(command)
      out, st = Timeout.timeout(120) { Open3.capture2e("sh", "-c", command, chdir: @ws) }
      "exit #{st.exitstatus}\n#{out[0, MAX_OUTPUT]}"
    rescue Timeout::Error
      "⏱️ timed out after 120 s"
    end
  end
end
