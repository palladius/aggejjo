# frozen_string_literal: true

=begin
  💎📜 AgjRb::Instructions — agy parity for standing instructions.

  Like Antigravity, the workspace's AGENTS.md and GEMINI.md are standing instructions:
  we read them at session start and send them to the model as system instructions
  (we do NOT hope the model stumbles on them with list_dir / view_file).

  Order: AGENTS.md, then GEMINI.md (both if present). Global files (~/.gemini/GEMINI.md)
  are intentionally NOT included yet: they would leak into hermetic evals. TODO: opt-in.
=end

module AgjRb
  module Instructions
    FILES = %w[AGENTS.md GEMINI.md].freeze
    MAX_BYTES = 64 * 1024

    Loaded = Struct.new(:files, :text, keyword_init: true) do
      def empty? = files.empty?
    end

    module_function

    def load(workspace)
      files = FILES.select { File.file?(File.join(workspace, _1)) }
      text = files.map do |name|
        body = File.read(File.join(workspace, name), MAX_BYTES).to_s.strip
        "## Standing instructions from #{name} (always follow them)\n\n#{body}"
      end.join("\n\n")
      Loaded.new(files: files, text: text)
    end
  end
end
