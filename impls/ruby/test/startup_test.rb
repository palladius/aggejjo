# frozen_string_literal: true

require_relative "test_helper"
require "pty"
require "io/wait"

# ⚡ DEALBREAKER: the prompt must be on screen in < 1000 ms, every single run.
# Measured like a human would feel it: from spawn to the "❯" byte on a real PTY,
# with the REAL backend (SDK booting in background), not the mock.
class StartupTest < Minitest::Test
  BUDGET_MS = 1000
  RUNS = 3

  def time_to_prompt(*cmd)
    t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
    buf = +""
    PTY.spawn(*cmd) do |r, w, pid|
      until buf.include?("❯")
        break unless r.wait_readable(5)
        buf << r.readpartial(4096).force_encoding("UTF-8")
      end
      ms = ((Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0) * 1000).round
      w.write("/quit\r")
      Process.kill("TERM", pid) rescue nil
      return buf.include?("❯") ? ms : Float::INFINITY
    end
  rescue Errno::EIO
    Float::INFINITY
  end

  def test_time_to_first_prompt_under_one_second
    runs = Array.new(RUNS) { time_to_prompt(RbConfig.ruby, AGJ_RB_BIN) }
    puts "\n   ⚡ agj-rb time-to-first-prompt: #{runs.map { "#{_1} ms" }.join(', ')} (budget #{BUDGET_MS} ms)"
    assert runs.all? { _1 < BUDGET_MS }, "DEALBREAKER: prompt took #{runs.max} ms (budget #{BUDGET_MS} ms)"
  end
end
