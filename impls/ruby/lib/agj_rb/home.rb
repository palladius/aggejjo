# frozen_string_literal: true

=begin
  💎🏠 AgjRb::Home — where agj-rb keeps its state: `~/.agj/` (or `$AGJ_HOME`).

  Mirrors `~/.gemini/` (SPEC "Storage"): config/config.json, config/projects/,
  brain/<thread-id>/, plus agj-only runtime files (state.db, shared with agj-py / agj-rs). Never `~/.gemini/`.
=end

require "json"
require "fileutils"
require "securerandom"
require "time"

module AgjRb
  module Home
    module_function

    def root = File.expand_path(ENV.fetch("AGJ_HOME", "~/.agj"))
    def path(*parts) = File.join(root, *parts)

    def read_json(file, default = {})
      File.file?(file) ? JSON.parse(File.read(file)) : default
    rescue JSON::ParserError
      default
    end

    # Atomic write (tmp + rename) so a crash never leaves half a JSON behind.
    def write_json(file, data)
      FileUtils.mkdir_p(File.dirname(file))
      tmp = "#{file}.#{Process.pid}.tmp"
      File.write(tmp, "#{JSON.pretty_generate(data)}\n")
      File.rename(tmp, file)
      data
    end

    CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

    # ULID: 48-bit ms timestamp + 80 random bits, Crockford base32, sortable by time.
    def ulid(now_ms = (Time.now.to_r * 1000).to_i)
      n = (now_ms << 80) | SecureRandom.random_number(1 << 80)
      Array.new(26) { |i| CROCKFORD[(n >> (5 * (25 - i))) & 31] }.join
    end
  end
end
