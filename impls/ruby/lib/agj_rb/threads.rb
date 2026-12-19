# frozen_string_literal: true

=begin
  💎🧵 AgjRb::Threads — programmable threads (SPEC "Thread model"), in `<home>/state.db`.

  Same SQLite schema as agj-py and agj-rs (one ~/.agj, three harnesses, shared threads):
    threads(id, title, project, state, pinned, parent_id, model, save_dir, created_at, updated_at)
    thread_messages(id, thread_id, from_thread, text, ts, delivered)
    current_thread(project, thread_id)
  Lifecycle: new -> idle <-> active -> archived -> (restore) idle. Nothing is deleted in v1.

  Every id argument accepts the full id, a unique prefix or suffix. The short form is
  the LAST 8 chars (random bits): the first 8 of a ULID are just the timestamp and
  collide when threads are spawned together (`new -n 3`).
  Rows are Hashes with String keys; `sqlite3` is required lazily (never on the ⚡ path).
=end

require_relative "home"

module AgjRb
  class Threads
    MAX_SPAWN = 5
    SCHEMA = <<~SQL
      CREATE TABLE IF NOT EXISTS threads (
        id TEXT PRIMARY KEY, title TEXT, project TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'idle',
        pinned INTEGER NOT NULL DEFAULT 0, parent_id TEXT, model TEXT, save_dir TEXT,
        created_at REAL NOT NULL, updated_at REAL NOT NULL);
      CREATE TABLE IF NOT EXISTS thread_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL, from_thread TEXT,
        text TEXT NOT NULL, ts REAL NOT NULL, delivered INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE IF NOT EXISTS current_thread (project TEXT PRIMARY KEY, thread_id TEXT NOT NULL);
    SQL

    def self.short(id) = id.to_s[-8..]

    def initialize(root: Home.root)
      @root = root
    end

    # Always returns an Array of the new threads, in order (SPEC: `threads new -n 3`).
    def create(project: Dir.pwd, title: nil, count: 1, parent_id: nil, titles: nil, model: nil)
      raise ArgumentError, "count must be 1..#{MAX_SPAWN}" unless (1..MAX_SPAWN).cover?(count)

      parent_id &&= find(parent_id)["id"]
      ids = Array.new(count) do |i|
        id = Home.ulid
        now = Time.now.to_f
        db.execute("INSERT INTO threads VALUES (?,?,?,?,?,?,?,?,?,?)",
                   [id, titles&.[](i) || title || "thread #{Threads.short(id)}", File.expand_path(project.to_s), "idle", 0,
                    parent_id, model, File.join(@root, "brain", id), now, now])
        id
      end
      ids.map { find(_1) }
    end

    # state: "idle" | "active" | "archived" | "all"; default hides archived threads. 📌 first.
    def list(project: nil, state: nil, limit: 20)
      sql = +"SELECT * FROM threads WHERE 1=1"
      args = []
      (sql << " AND project = ?") && args << File.expand_path(project) if project
      if state == "all" then nil
      elsif state then (sql << " AND state = ?") && args << state
      else sql << " AND state != 'archived'"
      end
      rows(db.execute("#{sql} ORDER BY pinned DESC, created_at, rowid LIMIT ?", [*args, limit]))
    end

    def find(id)
      key = id.to_s.strip.upcase
      raise KeyError, "🧵 no thread #{id.inspect}" if key.empty?

      hits = rows(db.execute("SELECT * FROM threads WHERE id = ?", [key]))
      hits = rows(db.execute("SELECT * FROM threads WHERE id LIKE ? OR id LIKE ?", ["#{key}%", "%#{key}"])) if hits.empty?
      raise KeyError, "🧵 no thread #{id.inspect}" if hits.empty?
      raise KeyError, "🧵 ambiguous thread id #{id.inspect} (#{hits.size} matches)" if hits.size > 1

      hits.first
    end

    def archive(id)
      db.execute("DELETE FROM current_thread WHERE thread_id = ?", [find(id)["id"]])
      update(id, "state" => "archived")
    end
    # the REPL's current thread (shared `current_thread` table: agj-py resolves "this" with it)
    def activate(id)
      t = update(id, "state" => "active")
      db.execute("INSERT OR REPLACE INTO current_thread (project, thread_id) VALUES (?, ?)", [t["project"], t["id"]])
      t
    end
    def pin(id, pinned: true) = update(id, "pinned" => pinned ? 1 : 0)
    def rename(id, title) = update(id, "title" => title)

    def restore(id)
      raise ArgumentError, "🧵 thread #{id} is not archived" unless find(id)["state"] == "archived"

      update(id, "state" => "idle")
    end

    def message(from:, to:, text:)
      sender = from && find(from)["id"]
      target = find(to)["id"]
      db.execute("INSERT INTO thread_messages (thread_id, from_thread, text, ts) VALUES (?,?,?,?)", [target, sender, text, Time.now.to_f])
      { "from" => sender, "to" => target, "text" => text }
    end

    def inbox(id) = messages(find(id)["id"], "")

    # Messages not yet handed to the agent of this thread; marks them delivered.
    def take_inbox(id)
      tid = find(id)["id"]
      messages(tid, " AND delivered = 0").tap { db.execute("UPDATE thread_messages SET delivered = 1 WHERE thread_id = ?", [tid]) }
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

    private

    def db
      @db ||= begin
        require "sqlite3"
        FileUtils.mkdir_p(@root)
        SQLite3::Database.new(File.join(@root, "state.db"), results_as_hash: true).tap do |d|
          d.busy_timeout = 5000 # several agj sessions (any language) may share ~/.agj
          d.execute_batch(SCHEMA)
        end
      end
    end

    def rows(result) = result.map { |r| r.merge("pinned" => r["pinned"] == 1) }

    def messages(tid, where)
      db.execute("SELECT * FROM thread_messages WHERE thread_id = ?#{where} ORDER BY id", [tid])
        .map { { "ts" => _1["ts"], "from" => _1["from_thread"], "to" => tid, "text" => _1["text"] } }
    end

    def update(id, changes)
      tid = find(id)["id"]
      sets = changes.keys.map { "#{_1} = ?" }.join(", ")
      db.execute("UPDATE threads SET #{sets}, updated_at = ? WHERE id = ?", [*changes.values, Time.now.to_f, tid])
      find(tid)
    end
  end
end
