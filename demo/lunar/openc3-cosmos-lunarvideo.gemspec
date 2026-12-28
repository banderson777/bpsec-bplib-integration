# SPDX-License-Identifier: Apache-2.0
Gem::Specification.new do |s|
  s.name = 'openc3-cosmos-lunarvideo'
  s.version = '1.0.1'
  s.authors = ['DTN Lab']
  s.summary = 'Verified Houston lunar video replay for the local DTN lab'
  s.description = s.summary
  s.license = 'Nonstandard'
  s.homepage = 'https://github.com/banderson777/bpsec-bplib-integration'
  s.files = Dir.glob('tools/**/*').select { |f| File.file?(f) } + ['plugin.txt']
end
