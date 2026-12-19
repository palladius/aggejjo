# frozen_string_literal: true

=begin
  💎🙋 AgjRb::Approval — the 🟠 / 🔴 approval modal, styled like agy's prompt (SPEC gate step 8).

    🟠 ask       : [1] Allow once  [2] Always allow "command(uv add)"  [3] Deny   (default Deny)
    🔴 force_ask : [1] Allow  [2] Deny, then  ⚠️ Are you sure? Type "<target>" to confirm:

  One class for humans and evals: `input` is any ->(question) { answer or nil }.
  The REPL reads a line from the TTY; the eval adapter replays the scripted answerer
  (`approve` / `always` / `deny` / `confirm:<target>`). Anything unexpected = Deny.
=end

module AgjRb
  class Approval
    Result = Struct.new(:asked, :steps, :approved, :always, keyword_init: true)
    ONCE = %w[1 a y yes once approve allow].freeze
    ALWAYS = %w[2 always].freeze

    def self.scripted(answers) = new(input: ->(_q) { answers.shift })

    def initialize(input:, output: nil)
      @input = input
      @out = output
    end

    def call(d)
      return Result.new(asked: false, steps: 0, approved: d.decision == :allow, always: false) unless d.ask?

      d.light == :red ? red(d) : orange(d)
    end

    private

    def orange(d)
      grant = d.offered_always_allow ? %(  [2] Always allow "#{d.grant}") : ""
      ans = choice("#{d.emoji} #{d.tool} #{d.target}  (#{d.rule})\n   [1] Allow once#{grant}  [3] Deny ❯ ")
      Result.new(asked: true, steps: 1, approved: ans != :deny, always: ans == :always && d.offered_always_allow)
    end

    def red(d)
      ans = choice("#{d.emoji} #{d.tool} #{d.target}  (#{d.rule}, never grantable)\n   [1] Allow  [2] Deny ❯ ", two: :deny)
      return Result.new(asked: true, steps: 1, approved: false, always: false) if ans == :deny

      typed = ask(%(   ⚠️ Are you sure? Type "#{d.confirm_target}" to confirm: ))
      Result.new(asked: true, steps: 2, approved: [d.confirm_target, "confirm:#{d.confirm_target}"].include?(typed), always: false)
    end

    # :once | :always | :deny  (the default, for anything unexpected)
    def choice(question, two: :always)
      ans = ask(question)
      return two if ans == "2"
      return :always if ans == "A" || ALWAYS.include?(ans.downcase)
      ONCE.include?(ans.downcase) ? :once : :deny
    end

    def ask(question)
      @out&.print(question)
      @out&.flush
      @input.call(question).to_s.strip
    end
  end
end
