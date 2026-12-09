# Four-source lunar load test

Seven native C BPNode/cFS processes exchange BPv7 bundles over six duplex TCPCLv4 loopback connections. The surface nodes have independent input queues, custody databases, and source EIDs. Three send through the orbiter. The fourth joins the network at the Earth ground station. Every data bundle is addressed to the mission receiver at `ipn:50.1`.

| Source or relay | Node EID | Forwards data to |
| --- | --- | --- |
| Surface 1, 2, 3 | `ipn:10.0`, `ipn:11.0`, `ipn:12.0` | Orbiter `ipn:30.0` |
| Surface 4 | `ipn:13.0` | Earth ground station `ipn:40.0` directly |
| Orbiter | `ipn:30.0` | Earth ground station `ipn:40.0` |
| Earth ground station | `ipn:40.0` | Mission receiver `ipn:50.0` |

Each source uses service 1 and the run's test-group BIB and BCB keys. The receiver checks that the security source matches the primary source. Both relays forward without payload keys. The shared keys model one trusted test group. Rotation, source-specific credentials, propagation delay, and orbital mechanics are outside this scenario.

## Build and run

From the Linux integration checkout, use the [five-node prerequisites and Python environment](five-node-video-test.md). Choose a separate build directory. The orbiter needs four simultaneous contacts. The ordinary five-node mission uses three contact slots.

```sh
export LUNAR_BUILD="$HOME/bpsec-lunar-four-build"
export LUNAR_RUN="$(mktemp -d "$HOME/bpsec-lunar-four-XXXXXX")"
python3 demo/five_node.py build --lunar-four --build-dir "$LUNAR_BUILD"

python3 demo/test_lunar_four.py --build-dir "$LUNAR_BUILD" \
  --run-dir "$LUNAR_RUN/baseline" --counts 2 3 4 5
```

To build a backlog at the **orbiter**, increase the three orbital source counts and initially keep the ground station offline. The direct source waits for its first contact during the outage.

```sh
python3 demo/test_lunar_four.py --build-dir "$LUNAR_BUILD" \
  --run-dir "$LUNAR_RUN/orbit" --port-base 38210 --counts 24 24 24 4 \
  --batch 8 --payload-bytes 1024 --withhold ground --hold-seconds 6 --timeout 240
```

To build a backlog at the **ground station**, increase the direct source count and initially keep the mission receiver offline.

```sh
python3 demo/test_lunar_four.py --build-dir "$LUNAR_BUILD" \
  --run-dir "$LUNAR_RUN/ground" --port-base 38220 --counts 8 8 8 48 \
  --interval-ms 200 200 200 0 --batch 8 --payload-bytes 1024 \
  --withhold receiver --hold-seconds 6 --timeout 240
```

Each invocation needs a new run directory. Source arguments are ordered surface 1, 2, 3, then direct. `--counts` accepts 1–4096 data bundles per source, `--payload-bytes` accepts 1–4096 bytes, and `--batch` allows 1–8 ADUs per source tick. Four `--interval-ms` values set the minimum spacing between each source's batches. Zero uses the native feed tick. The outage timer starts when the upstream relay first holds custody. Increase `--timeout` for larger or slower workloads. Tests run until verification succeeds or the transfer timeout expires and retain the node logs and databases.

## Read the results

`manifest.json` lists the workload and expected SHA-256 for every segment. `result.json` appears after the receiver verifies every file and receipt, all seven custody databases drain, and the observed bundle identities match on both paths. Keys 5, 6, and 7 in `unique_ingress_by_source` identify the orbiter, ground station, and mission receiver respectively. Source 13 sends one additional completion bundle after all data arrive. A retransmission of the same bundle counts once in this field.

`sampled_peak_custody` is the largest durable custody row count seen in periodic samples at each node. `custody_before_restoring_contact` records the upstream count just before the withheld process starts. These measurements show where stored bundles accumulate. Elapsed time includes the configured outage and custody drain. Each run directory contains private, disposable endpoint keys.
