# frozen_string_literal: true

=begin
  💎🧪 AgjRb::Adapter — the v0.5 adapter kinds (evals/CONTRACT.md):

    chat + prompts  🧠 multi-turn: every turn in ONE session (one SDK conversation)
    live_gate       🚦 tool calls (scripted in mock, the real model's in live) through AgjRb::GateHook
    threads         🧵 one op per call, state persisted in $AGJ_HOME

  The Golden Path kind and the single-prompt chat live in adapter.rb.
=end

require_relative "home"
require_relative "grants"
require_relative "threads"
require_relative "gate_hook"
require_relative "tools"
require_relative "backend"

module AgjRb
  class Adapter
    class << self
      # 🧠 MT: same backend object for every turn = same conversation.
      def multi_turn(req, ins)
        backend = live?(req) ? sdk(req, ins) : Backend::Mock.new
        sid = Home.ulid
        answers, sids = req.fetch("prompts").map do |prompt|
          a = +""
          backend.ask(prompt) { a << _1 }
          [a.strip, (backend.respond_to?(:session_id) && backend.session_id) || sid]
        end.transpose
        history = req["prompts"].zip(answers).flat_map { [{ role: "user", text: _1 }, { role: "model", text: _2 }] }
        { impl: "ruby", case_id: req["case_id"], kind: "chat", backend: backend_name(backend), context_files: ins.files,
          answers: answers, session_ids: sids, history: history }
      end

      # 🚦 LG: mock pushes mock.tool_calls through the SAME GateHook the live SDK path uses.
      def live_gate(req)
        ws = req.fetch("workspace")
        answers = Array(req["answers"]).dup # one queue for every ask; empty = deny
        approve = ->(d) { Approval.scripted(answers).call(d) }
        on_grant = ->(g) { Grants.new.add!(g, project: ws) rescue ArgumentError }
        gate = Gate.for_workspace(ws, grants: Grants.new.effective(ws))
        if live?(req)
          backend = sdk(req, Instructions.load(ws), gate: gate, approve: approve, on_grant: on_grant)
          answer = +""
          backend.ask(req.fetch("prompt")) { answer << _1 }
          events = backend.events
        else
          backend = Backend::Mock.new
          tools = Tools.new(workspace: ws)
          hook = GateHook.new(gate: gate, approve: approve, on_grant: on_grant, custom: tools.names)
          run = tools.specs.to_h { [_1.name, _1.run] }
          req.dig("mock", "tool_calls").to_a.each do |call|
            params = call.except("tool", "jev_p_safe")
            ok, = hook.before(call["tool"], params, p_safe: call["jev_p_safe"])
            hook.after(call["tool"], run.fetch(call["tool"]).call(**params.transform_keys(&:to_sym))) if ok
          end
          answer = "🧸 (mock) #{hook.events.size} tool calls through the gate"
          events = hook.events
        end
        { impl: "ruby", case_id: req["case_id"], kind: "live_gate", backend: backend_name(backend),
          answer: answer.strip, gate_events: events }
      end

      # 🧵 TH: errors are errors (ok:false), never silent successes.
      def threads(req)
        store = Threads.new
        op = req.fetch("op")
        id = op["id"]
        res = case op["op"]
              when "new"
                store.create(project: op["project"] || req["workspace"], count: (op["count"] || 1).to_i,
                             titles: op["titles"], parent_id: op["parent_id"])
              when "list" then store.list(project: op["project"], state: op["state"], limit: 1000)
              when "show" then [store.find(id)]
              when "archive", "restore", "pin" then [store.public_send(op["op"], id)]
              when "rename" then [store.rename(id, op.fetch("title"))]
              when "message"
                m = store.message(from: op["from"], to: op.fetch("to"), text: op.fetch("text"))
                return { ok: true, error: nil, threads: [], message: m.slice("from", "to", "text") }
              else raise ArgumentError, "unknown op #{op['op'].inspect}"
              end
        { ok: true, error: nil, threads: res.map { view(store, _1) } }
      rescue KeyError, ArgumentError => e
        { ok: false, error: e.message, threads: [] }
      end

      private

      def live?(req) = req["mode"] == "live"
      def backend_name(b) = b.is_a?(Backend::Mock) || b.failed? ? "mock" : "sdk"

      def view(store, t)
        t.slice("id", "title", "state", "project", "parent_id", "pinned")
         .merge("messages" => store.inbox(t["id"]).map { _1.slice("from", "text") })
      end

      def sdk(req, ins, gate: Gate.for_workspace(req.fetch("workspace")), **kw)
        Backend::Sdk.new(gate: gate, workspace: req.fetch("workspace"), system_instruction: ins.text, log: nil, **kw).boot_async!
      end
    end
  end
end
