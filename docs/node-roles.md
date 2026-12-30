# Configuring a BPNode worker in C

The C integration combines the [BPLib](../bplib) protocol stack, the [BSL bridge](../integration/bplib_bsl_security.h), cFS and the [BPNode application](../bpnode). Select the role from local configuration. Ground, space and cloud relays use the same forwarding logic. A relay's contact plan, storage, peer identity and availability distinguish those deployments.

## Build and test

Use a Linux host with Git, CMake, Ninja or Make, a C toolchain, pkg-config, rsync, Python 3, SQLite, Jansson and OpenSSL development files. Start with the [package list and native setup](../README.md#quick-start--run-a-five-node-transfer).

```bash
git clone --recurse-submodules https://github.com/banderson777/bpsec-bplib-integration.git
cd bpsec-bplib-integration
bash scripts/bootstrap.sh --check
bash scripts/bootstrap.sh --native-test
```

Use the matching BPNode commit recorded in the parent repository. Updating one checkout independently can leave the cFS application without its new BSL symbols. After provisioning the native cFS and BSL builds, select the transport options for the integration harness. Set `CFS_BUILD` to the absolute cFS build directory, for example `$PWD/build/native/cfs`. See [AlmaLinux evidence and prerequisites](rvtm/README.md).

```bash
cmake -S integration -B build/role-check -DCFS_BUILD="$CFS_BUILD" \
  -DBPNODE_ENABLE_LTP=ON -DBPNODE_ENABLE_EPP=ON -DBPNODE_ENABLE_SPP=ON
cmake --build build/role-check -j2
ctest --test-dir build/role-check --output-on-failure
bash scripts/check_flow_wire.sh ../bpsec-bplib-rust build/role-check
```

The last command requires a sibling Rust checkout with a populated Cargo cache. It runs a local two-way wire check with public test keys. Never install those keys for live traffic. For the full cFS application use the [native launch instructions](../README.md#run-the-five-node-mode-in-separate-terminal-sessions). For a graphical mission use the [scenario guide](user-guide.md).

## Select the service and security policy

At the library boundary call `BPLib_BSL_FlowPath(text, slot, &path)` and check for zero before using the result. The text order is **source, destination, optional relay**. Use canonical decimal IDs in 1 through 4294967295, without spaces, signs, leading zeros or duplicates. Slot numbers select the local cFS workspace. They are independent of network node and LTP engine numbers.

* For a direct link set `BPNODE_FLOW_PATH=101,4021` and use slots 1 and 5.
* For one intermediate node set `BPNODE_FLOW_PATH=101,4021,77` and use slots 1, 2 and 5. This sends application traffic from ipn:101.1 through node 77 to ipn:4021.1. Administrative traffic uses service 0.
* For this BPNode adapter set `BPNODE_DEMO_LTP=1`, `BPNODE_DEMO_SECURITY_PROFILE=bcb`, a common `BPNODE_DEMO_PORT_BASE` and the per-process `BPNODE_DEMO_NODE` slot. Do not combine a numeric path with `BPNODE_ROVER_FLOW`, a named topology or manual destination overrides.

| Setting | Source | Relay | Destination |
|---|---|---|---|
| BPNODE_DEMO_NODE | 1 | 2 | 5 |
| BPNODE_LTP_ENGINE_ID | 801 | 802 | 803 |
| BPNODE_LTP_PEER_0 | 802 | 801 | 802 |
| BPNODE_LTP_PEER_1 | omit | 803 | omit |
| video.key in private working directory | payload key | absent | same payload key |
| BPNODE_DEMO_LTP_UPSTREAM_BIB_KEY_FILE | omit | hop 1 file | hop 2 file |
| BPNODE_DEMO_LTP_DOWNSTREAM_BIB_KEY_FILE | hop 1 file | hop 2 file | omit |

For a direct contact change the two peer settings to 803 and 801 respectively and provision a single matching hop key. Engine IDs identify adjacent LTP processes. They do not replace BP addresses. Use the [role-aware contact setup](../bpnode/fsw/src/bpnode_demo.c) and [engine selection](../bpnode/fsw/src/bpnode_ltp.c) to review the configured workspace.

The demo contact adapter binds to loopback. Reserve the port base through base + 15, staying below 65536. For deployment on distinct hosts use the native contact table and real interface addresses. The mixed-language check exercises wire compatibility independent of these socket settings.

The bridge owns one active profile per process. Initialize it once with `BPLib_BSL_FlowInit` before starting worker threads. Supply exactly 32 AES key bytes at endpoints and a distinct 64-byte integrity key for each active side. Pass NULL for absent sides. The relay has no payload key. It forwards the protected data under local admission policy and uses its adjacent keys for custody signals. Stop workers and call `BPLib_BSL_SecurityClose` before changing profiles. The historical filename video.key is part of the lab adapter's interface.

## Configure by deployment

| Deployment | Setup and checks |
|---|---|
| Source | Attach the producing application to slot 1. Provision input and durable custody storage. Keep an offer until the downstream custodian confirms acceptance. |
| Space relay | Use slot 2 with separate upstream and downstream links. Plan for the longest blackout, account for link delays and size persistent storage for the backlog. |
| Ground relay | Use slot 2 with the receiving interface and return path mapped to the right contact. Test the slower side, queue limits and recovery after backhaul loss. |
| Cloud | Choose the slot by function. Use private networking, unique port bindings and a persistent volume per worker. Keep one owner for each writable store. Recheck loss and restart on the selected platform. |
| Destination | Attach the consuming application at slot 5. Install the endpoint key, verify authenticated delivery and inspect durable publication and duplicate handling. |

Set `BPNODE_LTP_CHECKPOINT_TIMEOUT_MS=1000` and `BPNODE_LTP_REPORT_TIMEOUT_MS=1000` for the lab's one-second LTP timers. Tune the [bounded session window](alma-rover-pipeline.md) and store budget for deployment. The [shared contact policy](../integration/contact_policy.h) schedules three byte-weighted queues with a reserve for index 2. Call once per dispatched packet and carry forward the returned debt. The legacy scheduler entry point remains available.

## Limits and troubleshooting

This numeric adapter supports a directed pair with zero or one intermediate custodian. Multi-hop mission topologies still use separate route and contact configurations. To co-locate different roles use separate workspaces, sockets, stores and workers. The role settings above augment a prepared native runtime. They do not generate cFS startup files or simulate physical contacts.

For configuration rejection, check slot membership, key size and direction, both engine pairs, and conflicting preset options. For a stalled sender, distinguish an LTP report from the reverse custody signal. Check stored pending work and peer authorization before changing a timer. The numeric C profile was exercised at the parser, key and encrypted wire boundaries. The new cFS adapter compiled with native flags. A full numeric C cFS flight run and deployment-specific acceptance remain open.

See [Rust node roles](https://github.com/banderson777/bpsec-bplib-rust/blob/main/docs/node-roles.md), [standards evidence](rvtm/README.md) and [NPR 7150.2D class views](https://github.com/banderson777/bpsec-bplib-rust/tree/main/docs/assurance).
