# SPDX-License-Identifier: Apache-2.0
"""Coalesce observed media receptions by directed link for the COSMOS display."""

import base64
import math
import os
import routing as rt
from collections import defaultdict

from crew.adaptive import atomic


def sequence(numbers):
    """Return the first sequence number and alternating included and missing lengths."""
    iterator = iter(sorted(numbers))
    first = previous = next(iterator)
    runs = [1]
    for current in iterator:
        if current == previous + 1:
            runs[-1] += 1
        else:
            runs.extend([current - previous - 1, 1])
        previous = current
    return first, runs


def reception(rows):
    """Encode local type-14 records for one switch queue, preserving source identity."""
    import cbor2

    streams = defaultdict(set)
    for (source, stamp, number), _ in rows:
        if source not in (10, 11, 12) or stamp != 0 or not 0 <= number < 2**64:
            raise ValueError("unexpected lunar sequence")
        streams[source].add(number)
    entries = [[[2, [source, 0]], *sequence(values)] for source, values in sorted(streams.items())]
    wire = cbor2.dumps([14, {0: entries}])
    return base64.b64encode(wire).decode("ascii")


class Tracker:
    """Observe new switch entries once per scan without modifying the contact plan."""

    def __init__(self):
        """Keep a cursor per edge and only the most recent window of reports."""
        self.offsets = {}
        self.total = 0
        self.previous = {}
        self.scan = 0.0
        self.houston = set()
        self.octets = 0
        self.delivery = 0.0

    def sample(self, work, switch, now, queues, rate, current=None):
        """Export only aggregate telemetry and compact sequence reports, never media."""
        from contact import OMEGA, SITES, downstream
        if rt.CONTINUOUS:
            from contact import geometry

        elapsed = now - switch.t0
        slot = int(elapsed / switch.slot)
        if slot >= len(switch.calendar):
            return
        t, orb, site, _ = switch.calendar[slot]
        epoch = rt.epoch_at(t, elapsed % switch.slot)
        edges = []
        received = 0
        for edge, rows in switch.links.items():
            i, j = edge
            media = switch.readings.get(edge, [])
            previous, start = self.offsets.get(edge, (0, 0))
            count = len(rows) - previous
            if not count:
                continue
            self.offsets[edge] = len(rows), len(media)
            report = None
            if len(media) > start:
                if j == 11:
                    for identity, size in media[start:]:
                        if identity not in self.houston:
                            self.houston.add(identity)
                            received += size
                encode = getattr(getattr(switch, "downlink", None), "reception", None)
                report = encode(j, media[start:], now) if encode else reception(media[start:])
            self.total += int(bool(report))
            edges.append([i, j, count, downstream(i, j), report])
        aux = None
        if getattr(switch, "downlink", None):
            switch.downlink.sample(now, current, queues, edges)
            aux = switch.downlink.snapshot()
        relays = rt.visible(slot) if rt.ACTIVE else (orb,)
        counters = getattr(switch, "path_counts", {})
        routes = []
        for via in (*relays, *((site,) if rt.DIRECT else ())):
            start = int(self.scan / switch.slot)
            totals = []
            for src in (10,11,12):
                key = src, via, site
                count = sum(counters.get((k,src,via,site),0) for k in range(start,slot+1))
                totals.append(count - self.previous.get((start,key),0))
                self.previous[slot,key] = counters.get((slot,src,via,site),0)
            delta = sum(totals)
            routes.append(dict(via=via, suits=[i+1 for i,v in enumerate(totals) if v],
                               mbps=round(8e-6*delta/max(.001,elapsed-self.scan),3)))
        self.previous = {k:v for k,v in self.previous.items() if k[0] == slot}
        if received:
            self.delivery = elapsed
            self.octets += received
        now_mbps = 8e-6*received/max(.001,elapsed-self.scan)
        mean_mbps = 8e-6*self.octets/max(.001,self.delivery)
        self.scan = elapsed
        atomic(work / "network.json", dict(
            relays=rt.RELAYS, spacing=math.degrees(rt.STEP), mode=rt.MODE, engine=rt.ENGINE,
            viewer_fps=int(os.getenv("LUNAR_VIEWER_FPS", "30")),
            routes=routes, radius_km=rt.RADIUS, held=queues.get(3, 0),
            scale=rt.SCALE if rt.CONTINUOUS else None,
            orbit_s=2*math.pi/(OMEGA*rt.SCALE) if rt.CONTINUOUS else None,
            elevations={n:round(geometry(epoch,n,site)[0],1) for n in rt.RELAYS} if rt.CONTINUOUS else {},
            earth_deg=round(geometry(epoch,rt.RELAYS[0],site)[1],1) if rt.CONTINUOUS else None,
            houston=dict(mbps=round(now_mbps,3),mean=round(mean_mbps,3),octets=self.octets),
            aux=aux,
            pass_id=round(switch.t0 * 1000) % 2**32,
            elapsed=round(elapsed, 2), epoch=round(epoch, 2), slot=slot,
            orbiter=orb, station=site, sites=SITES,
            phase=math.degrees(epoch * OMEGA) % 360,
            edges=edges, reports=self.total, queues=queues, flight=switch.pending, rate=rate,
        ))
