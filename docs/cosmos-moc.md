# OpenC3 COSMOS and the DTN mission operations node

## What already exists

The C BPNode repository contains the
[DTNFSW plugin](../bpnode/cosmos/plugin.txt), its gem specification,
six configurable UDP interfaces, FLEET procedures, packet definitions,
screens and tables. A separate [generic cFS plugin](../cfs-bundle/tools/cfs-cosmos-plugin)
ships with the cFS source. No separate BPLib plugin was found.
BPLib supplies the bundle processing used by BPNode.

The [offline preflight](../scripts/check_cosmos_moc.rb) renders the active
ERB configuration with loopback placeholders, checks the interface map
and renders nine BPNode packet templates for each of six targets. On
AlmaLinux with Ruby 3.3.14 and the local OpenC3 7.3.1-beta0 version
and conversion library files, all 54 template checks passed. The checks
include command NOOP 0x1838, storage housekeeping 0x083A and SB CLA
output 0x08B1. The plugin uses the same base IDs on separate interfaces.
Command ports are 1234 through 1239 and telemetry ports 2234 through 2239.

```bash
ruby -I "$COSMOS_SOURCE/openc3/lib" scripts/check_cosmos_moc.rb
```

This exercise does not start services or send any commands. Four files
use legacy cosmos/ imports. A direct load of protocol_ccsds_length.rb
against the selected OpenC3 protocol files failed to resolve
cosmos/interfaces/protocols/protocol. Check the installed loader and
namespace compatibility for protocol_evs_log.rb and both DTN time
conversions as well. Validate the complete plugin with the chosen
[OpenC3 release](https://docs.openc3.com/docs/configuration/plugins).
The [procedure inventory](standards-review/procedures.csv) records
references and syntax checks only.

## Proposed ground test

1. Give the MOC its own BP endpoint, private persistent storage, contact
   plan and endpoint keys. Start with C BPNode and BPLib. Use the separate
   Rust node as the remote endpoint to verify both directions.
2. Build a dedicated cFS ground profile with command ingest and telemetry
   output, for example ci_lab and to_lab on an isolated test network.
   The five-node demo lists bpnode, bplib and sch_lab. It does not expose
   the plugin's command and telemetry transport. Match processor IDs,
   endianness, memory width, message layouts, subscriptions and ports to
   the mission. The plugin defaults to 32-bit memory and little endian.
3. Connect the COSMOS interface to that local MOC node. Verify read-only
   telemetry first, then one authorized NOOP with command counters and
   event evidence. Keep UDP command ingress isolated. Limit access to
   operators and use authenticated transport and replay protection on
   operational links. A CCSDS checksum alone cannot authorize commands.
4. Bind command and science application services to explicit BP endpoints.
   Inject a test command through the local BP application boundary.
   Verify endpoint authorization and integrity before command dispatch.
   Correlate the command identifier, custody disposition, delivery and
   execution telemetry individually. A custody acknowledgment does not
   establish execution. Test rejection, duplicate delivery, contact
   interruption, restart and storage exhaustion before enabling actuation.
5. Run the mission procedures after reviewing their identifiers and
   target mappings. Qualify the Rust ground interface separately before
   using the C plugin dictionaries with it.

## Space packets and convergence layers

The [C ingress](../bpnode/fsw/src/bpnode_cla_in.c) handles
`BPLib_SB_CLA` by extracting a bundle from cFE Software Bus command
user data. [C egress](../bpnode/fsw/src/bpnode_cla_out.c) wraps a bundle
in a cFE telemetry message. This supports a managed cFS space-packet
path. The Rust cFS example also uses messages for application delivery.

No standalone interoperable Space Packet Protocol CLA was found in either
the C or Rust transport implementations. The [relay comparison](../demo/compare_relays.py)
assigns standalone SPP to ION using a lab FIFO. The paired EPP tests
cover Encapsulation Packet Protocol, a different framing. Before claiming
SPP support, define the APID map, service interface, packet limits,
sequence and segmentation rules, secondary headers and error handling.
Test both directions against an independent SPP peer.
