# frozen_string_literal: true

=begin
  💎⌨️ AgjRb::Cli — the non-REPL subcommands (SPEC "Interfaces / CLI").

    agj-rb threads ls [--all|--archived] [--project DIR] [--limit N] [--json]
    agj-rb threads new [-n N] [--title T] [--parent ID] [--project DIR] [--json]
    agj-rb threads archive|restore|pin|unpin ID
    agj-rb threads rename ID TITLE
    agj-rb threads msg ID TEXT [--from ID]      cross-thread message
    agj-rb threads inbox ID [--json]
    agj-rb grants ls|add|rm [GRANT] [--project DIR]   agy syntax, e.g. 'command(uv add)'
    agj-rb import agy [--dry-run] [--allow]

  Lists are bounded (--limit, default 20). Errors exit 2 with a one-line reason.
=end

require "json"

module AgjRb
  module Cli
    module_function

    def run(argv, out: $stdout, err: $stderr)
      cmd, *rest = argv
      send(cmd.to_sym, rest, out)
      0
    rescue KeyError, ArgumentError => e
      err.puts e.message
      2
    end

    def threads(args, out)
      require_relative "threads"
      store = Threads.new
      json = args.delete("--json")
      sub, *rest = args
      res = case sub
            when nil, "ls", "list"
              state = rest.include?("--all") ? "all" : (rest.include?("--archived") ? "archived" : nil)
              store.list(project: opt(rest, "--project"), state: state, limit: (opt(rest, "--limit") || 20).to_i)
            when "new"
              store.create(project: opt(rest, "--project") || Dir.pwd, title: opt(rest, "--title"),
                           count: (opt(rest, "-n") || 1).to_i, parent_id: opt(rest, "--parent"))
            when "archive", "restore", "pin" then store.public_send(sub, rest.fetch(0))
            when "unpin" then store.pin(rest.fetch(0), pinned: false)
            when "rename" then store.rename(rest.fetch(0), rest.drop(1).join(" "))
            when "msg", "message" then store.message(from: opt(rest, "--from"), to: rest.fetch(0), text: rest.drop(1).join(" "))
            when "inbox" then store.inbox(rest.fetch(0))
            else raise ArgumentError, "🧵 unknown: threads #{sub} (ls|new|archive|restore|pin|unpin|rename|msg|inbox)"
            end
      json ? out.puts(JSON.generate(res)) : (res.is_a?(Array) ? res : [res]).each { out.puts line(_1) }
    end

    def grants(args, out)
      require_relative "grants"
      store = Grants.new
      project = opt(args, "--project")
      sub, grant = args
      case sub
      when nil, "ls" then out.puts(store.effective(project || Dir.pwd).then { _1.empty? ? "(no grants)" : _1 })
      when "add" then store.add!(grant.to_s, project: project) && out.puts("🎟️ + #{grant}")
      when "rm" then store.remove!(grant.to_s, project: project) && out.puts("🎟️ - #{grant}")
      else raise ArgumentError, "🎟️ unknown: grants #{sub} (ls|add|rm)"
      end
    end

    def import(args, out)
      raise ArgumentError, "📥 only `import agy` is supported" unless args.first == "agy"

      require_relative "importer"
      imp = Importer.new
      out.puts imp.report(imp.call(dry_run: args.include?("--dry-run"), include_allow: args.include?("--allow")))
    end

    def line(t)
      return "📨 #{t['from'] ? Threads.short(t['from']) : 'user'} -> #{Threads.short(t['to'])}: #{t['text']}" if t.key?("text")

      icon = { "idle" => "💤", "active" => "🟢", "archived" => "🗄️" }.fetch(t["state"], "❔")
      parent = t["parent_id"] ? "  ↳ #{Threads.short(t['parent_id'])}" : ""
      "#{t['pinned'] ? '📌' : '  '} #{icon} #{Threads.short(t['id'])}  #{t['title']}  (#{t['project']})#{parent}"
    end

    # `--flag value` -> value (and removes both from args)
    def opt(args, flag)
      i = args.index(flag) or return nil
      args.delete_at(i)
      args.delete_at(i)
    end
  end
end
