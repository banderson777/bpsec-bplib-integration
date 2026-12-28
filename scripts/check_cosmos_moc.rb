# SPDX-License-Identifier: Apache-2.0
# Offline check only. No network sockets or command dispatch.
require 'erb'
require 'openc3/version'

root = File.expand_path('../bpnode/cosmos', __dir__)
%w[DTNFSW FLEET].each { |name| $LOAD_PATH.unshift File.join(root, 'targets', name, 'lib') }
context = binding
6.times { |n| context.local_variable_set(:"dtnfsw_intf_ip_#{n + 1}", '127.0.0.1') }
# Exclude commented examples that contain ERB for disabled install variables.
template = File.readlines(File.join(root, 'plugin.txt')).reject { |line| line.lstrip.start_with?('#') }.join
plugin = ERB.new(template).result(context)
targets = plugin.scan(/^\s*TARGET DTNFSW (\S+)/).flatten
abort 'Expected six flight targets and FLEET' unless targets == (1..6).map { |n| "DTNFSW-#{n}" } &&
  plugin.match?(/^TARGET FLEET FLEET$/)
puts "OpenC3 #{OpenC3::VERSION}, offline DTNFSW template review"
files = Dir[File.join(root, 'targets/DTNFSW/cmd_tlm/{bpnode_eds_*,dtn_cla_out}.txt')].sort
abort 'Missing BPNode packet templates' unless files.size >= 8
targets.each_with_index do |name, i|
  cmd = 1234 + i
  tlm = 2234 + i
  pattern = /INTERFACE DTNFSW_#{i+1}_INT udp_interface\.rb &\s+127\.0\.0\.1 &\s+#{cmd} &\s+#{tlm} &\s+nil nil 128 nil nil\s+MAP_TARGET #{Regexp.escape(name)}\b/
  abort "Unexpected mapping for #{name}" unless plugin.match?(pattern)
  context.local_variable_set(:target_name, name)
  text = files.map { |file| ERB.new(File.read(file)).result(context) }.join("\n")
  abort "Unresolved stream IDs for #{name}" if text.include?('error:')
  { 'BPNODE_CMD_NOOP' => '1838', 'BPNODE_STORAGE_HK' => '083A', 'SB_CLA_OUT' => '08B1' }.each do |packet, id|
    abort "Unexpected #{name} #{packet}" unless text.match?(/^(?:COMMAND|TELEMETRY) #{Regexp.escape(name)} #{packet} .*\n\s+APPEND_ID_\w+ CCSDS_STREAMID .*0x#{id}\b/i)
  end
  puts "#{name} cmd=#{cmd} tlm=#{tlm} templates=#{files.size}"
end
legacy = Dir[File.join(root, 'targets/*/lib/*.rb')].select { |f| File.read(f).match?(/^require ['"]cosmos\//) }
warn "Verify legacy imports in the installed runtime: #{legacy.map { |f| File.basename(f) }.sort.join(', ')}" unless legacy.empty?
puts 'Packet template check passed. Runtime, protocols and flight interfaces still require qualification.'
