# SPDX-License-Identifier: Apache-2.0
Gem::Specification.new do |s|
  s.name = 'openc3-cosmos-livevideo'
  s.version = '1.7.0'
  s.authors = ['DTN Lab']
  s.summary = 'Three lunar helmet camera feeds for the local DTN lab'
  s.description = s.summary
  s.license = 'Apache-2.0'
  s.homepage = 'https://github.com/banderson777/bpsec-bplib-integration'
  s.files = Dir.glob('tools/**/*').select { |f| File.file?(f) } + ['plugin.txt']
end
