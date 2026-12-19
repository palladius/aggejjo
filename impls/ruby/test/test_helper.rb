# frozen_string_literal: true

require "minitest/autorun"
$LOAD_PATH.unshift File.expand_path("../lib", __dir__)
require "agj_rb/version"
require "agj_rb/gate"

AGJ_RB_BIN = File.expand_path("../bin/agj-rb", __dir__)
