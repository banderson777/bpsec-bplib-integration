# Collecting reports from native BPNode

Node 5 saves locally addressed status reports and compressed reporting signals
in `bundle-reports` under its runtime directory. Point the viewer at this
directory. BSR files contain gzip-compressed complete wire bundles. CRS files
contain complete wire bundles with the original administrative record payload.
Each reception has its own filename, including retransmissions.

Source and relay nodes default to archiving off. Set `BPNODE_DEMO_SAVE_REPORTS`
to 1 to enable or 0 to disable it. Set `BPNODE_DEMO_REPORT_DIR` to choose the
directory. Its parent must exist. TCPCL sends the final transfer acknowledgment
after successful archive publication. This feature collects received reports.
Report generation and routing must be configured separately.

Run the regression with a built native mission and a fresh scratch directory:

```bash
python3 demo/test_report_archive.py --build-dir "$BPSEC_BUILD" --run-dir "$(mktemp -d)"
```

It checks sink and relay defaults and overrides, unavailable storage,
transit traffic, exact archived bytes, and retention across sink restart.
