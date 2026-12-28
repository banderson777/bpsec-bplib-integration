#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Package a least-privilege, single-target profile of the BPNode COSMOS plugin."""
import argparse
from pathlib import Path
import shutil


def build(source, output):
    """Stage only ground status commands and storage telemetry, keeping original notices."""
    output.mkdir(mode=0o700)
    target = Path('targets/DTNFSW')
    lib = target / 'lib'
    packets = target / 'cmd_tlm'
    (output / lib).mkdir(parents=True)
    (output / packets).mkdir()
    for filename in ('openc3-cosmos-dtnfsw.gemspec', 'README.md', 'Rakefile', 'LICENSE.txt', 'requirements.txt'):
        shutil.copy2(source / filename, output)
    for module in ('dtnfsw_globals', 'dtnfsw_cmd_tlm_list', 'dtnfsw_packet_headers',
                   'unix_time_conversion_epoch_offset', 'protocol_ccsds_checksum', 'protocol_ccsds_length',
                   'dtn_time_raw_conversion', 'dtn_time_formatted_conversion'):
        path = lib / (module + '.rb')
        text = (source / path).read_text().replace("require 'cosmos/", "require 'openc3/")
        (output / path).write_text(text.replace('module Cosmos', 'module OpenC3'))
    command = packets / 'bpnode_eds_cmd_cosmos_intf.txt'
    lines = (source / command).read_text().splitlines()
    selected = [s for s in lines if "'BPNODE_CMD_NOOP'" in s or "'BPNODE_CMD_SEND_STORAGE_HK'" in s]
    if len(selected) != 2:
        raise ValueError('BPNode command dictionary changed')
    (output / command).write_text('\n'.join(selected) + '\n')
    tlm = packets / 'bpnode_eds_storage_tlm_cosmos_intf.txt'
    shutil.copy2(source / tlm, output / tlm)
    (output / 'plugin.txt').write_text("""<% require 'dtnfsw_packet_headers' %>
TARGET DTNFSW MOC
INTERFACE MOC_INT udp_interface.rb 127.0.0.1 1234 2234 nil nil 128 nil nil
  MAP_TARGET MOC
  PROTOCOL WRITE ProtocolCcsdsChecksum
  PROTOCOL WRITE ProtocolCcsdsLength
  PROTOCOL READ LengthProtocol 32 16 7 1 BIG_ENDIAN 0 nil
""")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    build(Path(__file__).resolve().parents[2] / 'bpnode/cosmos', parser.parse_args().output)
