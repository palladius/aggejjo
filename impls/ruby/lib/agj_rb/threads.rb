# frozen_string_literal: true

=begin
  💎🧵 AgjRb::Threads — programmable threads (SPEC "Thread model").

  A thread is a JSON record {id (ULID), title, project, state, pinned, parent_id,
  model, save_dir, created_at, updated_at} kept in `<home>/threads.json`.
  Lifecycle: new -> idle <-> active -> archived -> (restore) idle. Nothing is ever
  deleted in v1. Cross-thread messages land in `<home>/brain/<id>/inbox.jsonl`.

  Every id argument accepts a unique prefix or suffix. The short form is the LAST 8
  chars (random bits): the first 8 of a ULID are just the timestamp and collide when
  threads are spawned together (`new -n 3`).
=end

require_relative "home"

module AgjRb
  class Threads
    STATES = %w[idle active archived].freeze
    MAX_SPAWN = 5

    def initialize(root: Home.root)
      @root = root
      @file = File.join(root, "threads.json")
    end

    # Always returns an Array of the new threads, in order (SPEC: `threads new -n 3`).
    def create(project: Dir.pwd, title: nil, count: 1, parent_id: nil, titles: nil, model: nil)
      raise ArgumentError, "count must be 1..#{MAX_SPAWN}" unless (1..MAX_SPAWN).cover?(count)

      mutate do |all|
        parent_id &&= find_in(all, parent_id)["id"]
        made = Array.new(count) do |i|
          id = Home.ulid
          now = Time.now.utc.iso8601
          { "id" => id, "title" => titles&.[](i) || title || "thread #{Threads.short(id)}", "project" => File.expand_path(project.to_s),
            "state" => "idle", "pinned" => false, "parent_id" => parent_id, "model" => model,
            "save_dir" => File.join(@root, "brain", id), "created_at" => now, "updated_at" => now }
        end
        all.concat(made)
        made
      end
    end

    # state: "idle" | "active" | "archived" | "all"; default hides archived threads.
    def list(project: nil, state: nil, limit: 20)
      all.each_with_index
         .select { |t, _| state == "all" || (state ? t["state"] == state : t["state"] != "archived") }
         .select { |t, _| project.nil? || t["project"] == File.expand_path(project) }
         .sort_by { |t, i| [t["pinned"] ? 0 : 1, i] }
         .first(limit).map(&:first)
    end

    def self.short(id) = id[-8..]
    def find(id) = find_in(all, id)
    def archive(id) = update(id, "state" => "archived")
    def restore(id)
      raise ArgumentError, "🧵 thread #{id} is not archived" unless find(id)["state"] == "archived"

      update(id, "state" => "idle")
    end
    def activate(id) = update(id, "state" => "active")
    def pin(id, pinned: true) = update(id, "pinned" => pinned)
    def rename(id, title) = update(id, "title" => title)

    def message(from:, to:, text:)
      sender = from && find(from)["id"]
      target = find(to)
      msg = { "ts" => Time.now.utc.iso8601(3), "from" => sender, "to" => target["id"], "text" => text }
      FileUtils.mkdir_p(target["save_dir"])
      File.open(File.join(target["save_dir"], "inbox.jsonl"), "a") { _1.puts(JSON.generate(msg)) }
      msg
    end

    # agy-compatible transcript: <save_dir>/.system_generated/logs/transcript.jsonl
    def log(id, role, text)
      dir = File.join(find(id)["save_dir"], ".system_generated", "logs")
      FileUtils.mkdir_p(dir)
      step = { "created_at" => Time.now.utc.iso8601(3), "source" => role == "user" ? "USER_EXPLICIT" : "MODEL",
               "type" => role == "user" ? "USER_INPUT" : "PLANNER_RESPONSE", "content" => text }
      File.open(File.join(dir, "transcript.jsonl"), "a") { _1.puts(JSON.generate(step)) }
    end

    def transcript(id)
      file = File.join(find(id)["save_dir"], ".system_generated", "logs", "transcript.jsonl")
      File.file?(file) ? File.readlines(file, chomp: true).map { JSON.parse(_1) } : []
    end

    def inbox(id)
      file = File.join(find(id)["save_dir"], "inbox.jsonl")
      File.file?(file) ? File.readlines(file, chomp: true).map { JSON.parse(_1) } : []
    end

    private

    def all = Home.read_json(@file, { "threads" => [] }).fetch("threads")

    def update(id, changes)
      mutate { |all| find_in(all, id).merge!(changes, "updated_at" => Time.now.utc.iso8601) }
    end

    # Read-modify-write under an exclusive lock, so parallel agj-rb sessions don't clobber each other.
    def mutate
      FileUtils.mkdir_p(@root)
      File.open("#{@file}.lock", File::RDWR | File::CREAT) do |lock|
        lock.flock(File::LOCK_EX)
        threads = all
        result = yield(threads)
        Home.write_json(@file, { "threads" => threads })
        result
      end
    end

    def find_in(threads, id)
      key = id.to_s.upcase
      hits = threads.select { _1["id"].start_with?(key) || _1["id"].end_with?(key) }
      raise KeyError, "🧵 no thread #{id.inspect}" if id.to_s.empty? || hits.empty?
      raise KeyError, "🧵 ambiguous thread id #{id.inspect} (#{hits.size} matches)" if hits.size > 1

      hits.first
    end
  end
end
