# frozen_string_literal: true

require_relative "test_helper"
require "stringio"
require "agj_rb/approval"

class ApprovalTest < Minitest::Test
  def gate = AgjRb::Gate.new(tracked: ->(_) { true })
  def orange = gate.evaluate(tool: "run_command", command: "uv add requests", p_safe: 0.95)
  def red = gate.evaluate(tool: "run_command", command: "rm README.md", p_safe: 0.05)

  def answer(d, *answers, out: nil) = AgjRb::Approval.new(input: ->(_q) { answers.shift }, output: out).call(d)

  def test_allowed_decisions_never_ask
    r = answer(gate.evaluate(tool: "run_command", command: "ls -al"))
    assert_equal [false, 0, true], [r.asked, r.steps, r.approved]
  end

  def test_orange_modal_offers_the_agy_grant_and_defaults_to_deny
    out = StringIO.new
    r = answer(orange, "2", out: out)
    assert_includes out.string, %([2] Always allow "command(uv add)")
    assert_equal [true, 1, true, true], [r.asked, r.steps, r.approved, r.always]
    assert answer(orange, "1").approved
    refute answer(orange, "1").always
    refute answer(orange, "").approved, "Enter = Deny"
    refute answer(orange, nil).approved, "EOF = Deny"
    assert answer(orange, "always").always, "scripted answerer word works too"
  end

  def test_red_needs_two_steps_and_the_typed_target
    out = StringIO.new
    r = answer(red, "1", "README.md", out: out)
    assert_includes out.string, %(Type "README.md" to confirm)
    refute_includes out.string, "Always allow", "🔴 is never grantable"
    assert_equal [true, 2, true, false], [r.asked, r.steps, r.approved, r.always]
    refute answer(red, "1", "readme.md").approved, "exact target only"
    refute answer(red, "1", "").approved
    r = answer(red, "2")
    assert_equal [1, false], [r.steps, r.approved]
    assert AgjRb::Approval.scripted(%w[approve confirm:README.md]).call(red).approved
  end
end
