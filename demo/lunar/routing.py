# SPDX-License-Identifier: Apache-2.0
"""Shared native Moonbase policy and accelerated near-side contact geometry."""

import ctypes
import math
import os
from functools import lru_cache
from pathlib import Path

RELAY_IDS = (4, 5, 6, 14, 15, 16)
ALL_EIDS = dict(zip(RELAY_IDS, (40,41,42,45,46,47)))
COUNT = int(os.getenv("LUNAR_RELAYS", "3"))
MODE = os.getenv("LUNAR_ROUTING", "legacy")
ENGINE = os.getenv("LUNAR_ENGINE", "c")
TOLERANCE = int(os.getenv("LUNAR_FLOW_TOLERANCE_MS", "100"))
if (COUNT not in range(1,7) or MODE not in ("legacy","single","multi","hybrid")
        or ENGINE not in ("c","rust") or not 0 <= TOLERANCE <= 10000
        or MODE == "legacy" and COUNT != 3):
    raise ValueError("invalid lunar routing profile")
ACTIVE = MODE != "legacy"
CONTINUOUS = ACTIVE and os.getenv("LUNAR_CONTINUOUS", "1") == "1"
SCALE = int(os.getenv("LUNAR_TIME_SCALE", "3600"))
if not 1 <= SCALE <= 5400:
    raise ValueError("invalid orbital time scale")
TICK = 0.10
RELAYS = RELAY_IDS[:COUNT]
DIRECT = MODE == "hybrid"
INGRESS = RELAYS + ((3,) if DIRECT else ())
RADIUS = 7000.0 if ACTIVE else 2037.4
OMEGA = math.sqrt(4902.8 / RADIUS**3) - 2 * math.pi / (27.32 * 86400)
STEP = math.radians(90 if COUNT == 2 and not CONTINUOUS else 360 / COUNT)


def phase(orb):
    """Orbital phase offset relative to the first spacecraft."""
    return RELAYS.index(orb) * STEP


@lru_cache(maxsize=4096)
def window(slot):
    """Reserve only paths clearing both elevation masks throughout this clock tick."""
    from contact import SITES, geometry

    start = slot * TICK * SCALE
    # Reserve a 30 ms margin for the bounded serializer and the final packet.
    epochs = (start, ((slot+1) * TICK + .030) * SCALE)
    # The near-side base has Earth overhead. Pick the best antenna, even during
    # relay outages. At the supported rates an entire tick clears the 10° mask.
    elevation = {s:min(geometry(t, RELAYS[0], s)[1] for t in epochs) for s in SITES}
    site = max(elevation, key=elevation.get)
    if elevation[site] < 10:
        raise ValueError("no station clears the ground mask")
    heights = {n:min(geometry(t, n, site)[0] for t in epochs) for n in RELAYS}
    visible_ids = sorted((n for n in RELAYS if heights[n] >= 10), key=heights.get, reverse=True)
    chosen = tuple(visible_ids[:1 if MODE == "single" else 2])
    return start, chosen, site, elevation[site]


def epoch_at(start, offset):
    """Scale geometry alone. Packets, queues, clocks and retry timers use wall seconds."""
    return start + offset * (SCALE if CONTINUOUS else 1)


def earth_clear(epoch, orb):
    """Check whether the segment from the orbiter to Earth clears the lunar limb."""
    phi = epoch * OMEGA - phase(orb)
    x, y = RADIUS * math.cos(phi), RADIUS * math.sin(phi)
    return x >= 0 or abs(y) * 384400 / math.hypot(384400-x, y) > 1737.4


def visible(slot):
    """Reserve one or two overhead paths, cycling the primary across all relays."""
    if CONTINUOUS:
        return window(slot)[1]
    i = slot % COUNT
    if MODE == "single" or COUNT == 1:
        return (RELAYS[i],)
    if COUNT == 6:
        i = (2*slot + (slot//3)%2) % COUNT
    return RELAYS[i], RELAYS[(i+1) % COUNT]


@lru_cache(maxsize=16)
def campaign(day):
    """Advance to actual overlapping arcs with Earth elevation above the site mask."""
    from contact import geometry

    if CONTINUOUS:
        return tuple((t, ids[0] if ids else None, site, elev)
                     for t, ids, site, elev in (window(4*day+i) for i in range(4)))
    previous = campaign(day-1)[-1][0] if day else -60
    rows = []
    for index, station in enumerate((7, 10, 8, 9)):
        relays = visible(day*4+index)
        angle = phase(relays[0])
        if len(relays) == 2:
            angle = STEP/2 if COUNT == 2 else angle + STEP/2
        epoch = angle / OMEGA
        period = 2*math.pi/OMEGA
        epoch += max(0, math.ceil((previous+60-epoch)/period))*period
        for _ in range(128):
            elevations = [geometry(epoch, r, station)[:2] for r in relays]
            if all(moon >= 11 and earth >= 20 for moon,earth in elevations):
                break
            epoch += period
        else:
            raise ValueError("no shared contact above both elevation masks")
        previous = epoch
        rows.append((epoch, relays[0], station, elevations[0][1]))
    return tuple(rows)


def direct_delay(epoch, site):
    """Near-side Moonbase to a visible ground antenna, in seconds."""
    from contact import DAY, LIGHT, SITES

    lat, lon = map(math.radians,SITES[site])
    cosz = math.cos(lat) * math.cos(math.radians(-106 - 360*epoch/DAY) - lon)
    distance = 384400 - 1737.4
    if cosz <= 6371/distance:
        raise ValueError("Earth occludes station")
    return math.hypot(distance-6371*cosz,6371*math.sqrt(1-cosz*cosz))/LIGHT


@lru_cache(maxsize=2)
def policy(language):
    """Load one of the two isolated native contact selectors."""
    if language not in ("c","rust"):
        raise ValueError("unknown routing implementation")
    f = ctypes.CDLL(str(Path(__file__).resolve().parent / f"route_{language}.so")).lunar_route
    f.argtypes = [ctypes.POINTER(ctypes.c_uint64),ctypes.c_uint32,ctypes.c_uint32,ctypes.c_uint64]
    f.restype = ctypes.c_uint32
    return f


def choose(slot, site, stream, now, free):
    """Choose among authorized contacts only, using observed serializer backlogs."""
    options = visible(slot) + ((site,) if DIRECT else ())
    if not options:
        return None
    waits = (ctypes.c_uint64*len(options))(
        *(max(0,round(1e6*(free.get((3,n),0)-now))) for n in options))
    selected = policy(ENGINE)(waits,len(options),stream,TOLERANCE*1000)
    if selected >= len(options):
        raise ValueError("native policy returned an invalid route")
    return options[selected]
