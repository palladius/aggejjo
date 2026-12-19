# frozen_string_literal: true

require_relative "test_helper"
require "tmpdir"
require "agj_rb/threads"

class ThreadsTest < Minitest::Test
  def setup
    @home = Dir.mktmpdir("agj-home")
    @store = AgjRb::Threads.new(root: @home)
  end

  def teardown = FileUtils.rm_rf(@home)

  def test_new_creates_idle_threads_persisted_under_home
    t = @store.create(project: "/tmp/p", title: "first").first
    assert_equal 26, t["id"].size
    assert_equal "idle", t["state"]
    assert_nil t["parent_id"]
    assert_equal File.join(@home, "brain", t["id"]), t["save_dir"]
    assert File.file?(File.join(@home, "state.db")), "same SQLite store as agj-py / agj-rs"
    assert_equal ["first"], AgjRb::Threads.new(root: @home).list.map { _1["title"] }
  end

  def test_multi_spawn_with_parent_id
    parent = @store.create(project: "/tmp/p").first
    kids = @store.create(project: "/tmp/p", count: 3, parent_id: parent["id"], titles: %w[a b c])
    assert_equal 3, kids.size
    assert_equal [parent["id"]] * 3, kids.map { _1["parent_id"] }
    assert_equal %w[a b c], kids.map { _1["title"] }
    assert_raises(ArgumentError) { @store.create(project: "/tmp/p", count: 6) }
    assert_raises(KeyError) { @store.create(project: "/tmp/p", parent_id: "NOPE") }
  end

  def test_archive_restore_hide_and_show
    a = @store.create(project: "/tmp/p", title: "a").first
    @store.create(project: "/tmp/q", title: "b")
    @store.archive(AgjRb::Threads.short(a["id"])) # short id works
    assert_equal ["b"], @store.list.map { _1["title"] }
    assert_equal ["a"], @store.list(state: "archived").map { _1["title"] }
    assert_equal %w[a b], @store.list(state: "all").map { _1["title"] }.sort
    assert_equal "idle", @store.restore(a["id"])["state"]
    assert_raises(ArgumentError, "restore of a non-archived thread is an error") { @store.restore(a["id"]) }
    assert_equal ["a"], @store.list(project: "/tmp/p").map { _1["title"] }
  end

  def test_pin_rename_and_limit
    a = @store.create(project: "/tmp/p", title: "a").first
    @store.create(project: "/tmp/p", count: 3)
    @store.pin(a["id"])
    @store.rename(a["id"], "renamed")
    assert_equal "renamed", @store.list.first["title"], "pinned threads come first"
    assert_equal 2, @store.list(limit: 2).size
  end

  def test_cross_thread_message_lands_in_the_inbox
    a = @store.create(project: "/tmp/p", title: "a").first
    b = @store.create(project: "/tmp/p", title: "b").first
    @store.message(from: a["id"], to: b["id"], text: "ciao da a")
    inbox = @store.inbox(b["id"])
    assert_equal 1, inbox.size
    assert_equal({ "from" => a["id"], "to" => b["id"], "text" => "ciao da a" }, inbox.first.slice("from", "to", "text"))
    assert_empty @store.inbox(a["id"])
    assert_equal ["ciao da a"], @store.take_inbox(b["id"]).map { _1["text"] }
    assert_empty @store.take_inbox(b["id"]), "delivered once"
    assert_equal 1, @store.inbox(b["id"]).size, "but kept in the inbox"
  end

  def test_unknown_or_ambiguous_ids_raise
    assert_raises(KeyError) { @store.archive("ZZZZ") }
  end
end
