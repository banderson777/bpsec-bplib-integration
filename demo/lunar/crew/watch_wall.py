# SPDX-License-Identifier: Apache-2.0
"""Exercise the 13-node wall in an isolated local Firefox session via Marionette."""

import json
import math
import os
import pathlib
import re
import signal
import socket
import subprocess
import tempfile
import time

def check_blackout(js, cmd, elem):
    """Follow an actual one-spacecraft contact through set, backlog and rise."""
    js("""let r=document.querySelector('#relays');r.value='1';
          r.dispatchEvent(new Event('change'));
          document.querySelector('#routing').value='single'""")
    cmd("ElementClick", id=elem("#toggle"))
    start = time.monotonic()
    rows = []
    while time.monotonic()-start < int(os.getenv("WALL_CHECK_SECONDS", "34")):
        time.sleep(.4)
        row = js("""
            const q=s=>document.querySelector(s);
            return {state:q('#connected').textContent, paths:q('#paths').textContent,
                    beams:document.querySelectorAll('.beam').length,
                    source:[...document.querySelectorAll('.feed')].map(e=>Number(e.dataset.frame||0)),
                    pass:q('.feed').dataset.epoch||''};
        """)
        row["s"] = round(time.monotonic()-start, 2)
        rows.append(row)
    cmd("ElementClick", id=elem("#toggle"))
    assert js("return document.querySelector('#summary').textContent") == "Disconnected"
    blocked = [i for i,r in enumerate(rows) if r["state"] == "No line of sight"]
    assert blocked and all(not rows[i]["beams"] for i in blocked)
    assert any(re.search(r"[1-9][0-9]* Moonbase offers", rows[i]["paths"]) for i in blocked)
    connected = [i for i,r in enumerate(rows) if r["beams"] == 1]
    assert connected and any(connected[0] < i < connected[-1] for i in blocked)
    assert min(rows[-1]["source"]) > 0
    pathlib.Path(os.environ["T"], "wall-check.json").write_text(json.dumps(rows,indent=2)+"\n")
    print("PASS blackout", len(blocked), "samples without contact", flush=True)


def check_motion(samples):
    """Measure the displayed geometry and distinguish released and active contacts."""
    sites = {7: "White Sands", 8: "Germany", 9: "Spain", 10: "Canberra"}
    distances = []
    previous = None
    for row in samples:
        if not row["link"]:
            previous = None
            continue
        assert row["beams"] in (2,3) and len(row["linked"]) == row["beams"]+1
        assert set(row["link"]).issubset(row["linked"]) and "3" in row["linked"]
        assert row["direct"] and row["rates"] == row["beams"] and row["locked"]
        orb, site = map(int, row["link"])
        assert row["route"].startswith(f"Orbiter {orb - 3} + ")
        assert row["route"].endswith(f"Direct → {sites[site]}")
        points = row["points"]
        assert math.dist(points[orb - 4], row["endpoints"][:2]) < .01
        assert row["endpoints"][2:] == [848, {7: 58, 8: 125, 9: 193, 10: 258}[site]]
        for i, point in enumerate(points):
            assert abs(math.dist(point, [555, 174]) - 103) < .01
            assert abs(math.dist(point, points[i-1]) - math.sqrt(3)*103) < .01
        if previous and row["pass"] and previous["pass"] == row["pass"]:
            x, y = points[0]
            a, b = previous["points"][0]
            sweep = math.atan2(174-y, x-555) - math.atan2(174-b, a-555)
            distances.append(math.degrees(math.remainder(sweep, 2*math.pi)) / (row["s"] - previous["s"]))
        previous = row
    assert len(distances) >= 6 and abs(sum(distances) / len(distances) - 360/samples[-1]["period"]) < 2.5
    print("Degrees per second", round(sum(distances) / len(distances), 2), flush=True)


with tempfile.TemporaryDirectory(prefix="moc-web-check-") as d:
    path = pathlib.Path(d)
    (path / "user.js").write_text(
        'user_pref("marionette.port", 0);\nuser_pref("browser.shell.checkDefaultBrowser", false);\nuser_pref("app.update.auto", false);\n'
    )
    with open(path / "out", "w+") as log:
        proc = subprocess.Popen(
            [
                "firefox",
                "--headless",
                "--no-remote",
                "--profile",
                d,
                "--marionette",
                "about:blank",
            ],
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
        try:
            for i in range(90):
                time.sleep(0.15)
                log.seek(0)
                m = re.search(
                    r"Marionette\s+INFO\s+Listening on port (\d+)", log.read()
                )
                if m:
                    break
                if proc.poll() is not None:
                    break
            if not m:
                log.seek(0)
                print(log.read()[-750:])
                raise RuntimeError("Firefox not available")
            s = socket.create_connection(("127.0.0.1", int(m[1])), timeout=10)
            r = s.makefile("rb")

            def recv():
                """Read one framed response from the local driver."""
                n = b""
                while (b := r.read(1)) != b":":
                    if not b:
                        raise EOFError()
                    n += b
                return json.loads(r.read(int(n)))

            recv()

            def cmd(action, **args):
                """Run a Firefox WebDriver command."""
                data = json.dumps([0, 1, "WebDriver:" + action, args]).encode()
                s.sendall(str(len(data)).encode() + b":" + data)
                a = recv()
                if a[2]:
                    raise RuntimeError(action + " failed")
                return a[3]

            cmd("NewSession")
            cmd("SetWindowRect",width=1450,height=1100)
            panel = os.getenv("WALL_SCENARIO") == "1"
            cmd("Navigate", url="http://127.0.0.1:46882/" if panel else "http://127.0.0.1:2900/")

            def js(code):
                """Read the local player state."""
                return cmd(
                    "ExecuteScript", script=code, args=[], newSandbox=True, sandbox=None
                )["value"]

            time.sleep(4)

            if panel:
                assert js("return document.querySelectorAll('#rows tr').length") == 13
                js("""
                    const el=id=>document.getElementById(id);
                    for(const [id,value] of [['suits',0],['relays',1],['seconds',1]]){
                        el(id).value=value;
                        el(id).dispatchEvent(new Event('change'));
                    }
                    document.querySelector('#mocs input[value=ESA]').click();
                    document.querySelector('#mocs input[value=NASA]').click();
                    document.querySelector('#rows tr button').click();
                    el('quota').value=8;
                    el('every').click();
                    document.querySelector('#clas input[name=send][value=UDPCL]').click();
                    document.querySelector('#clas input[name=send][value=TCPCLv4]').click();
                    document.querySelector('#clas input[name=receive][value=UDPCL]').click();
                    document.querySelector('#rates input[name=rx][data-band="S-band"]').value=5;
                    el('apply').click();
                    el('launch').click();
                """)
                for _ in range(70):
                    time.sleep(.5)
                    if js("return document.querySelector('#stage').textContent") == "complete":
                        if js("return document.querySelectorAll('#results tr').length") == 9:
                            break
                else:
                    raise RuntimeError("Scenario did not complete the eight-node ESA run")
                js("document.querySelector('#used').closest('details').open=true")
                assert js("return document.querySelector('#used').textContent.includes('UDPCL')")
                assert js("return document.querySelector('#results').innerText.includes(' / 8')")
                print("PASS scenario launch")
                cmd("DeleteSession")
                raise SystemExit(0)

            def elem(selector):
                """Return the ID of a visible selector."""
                return next(
                    iter(
                        cmd("FindElement", using="css selector", value=selector)[
                            "value"
                        ].values()
                    )
                )

            cmd(
                "ElementSendKeys",
                id=elem("input[type=password]"),
                text=(pathlib.Path.home() / "dtn-moc/operator.password")
                .read_text()
                .strip(),
            )
            js(
                "[...document.querySelectorAll('button')].find(x=>x.innerText.trim().toLowerCase()==='login').click()"
            )
            time.sleep(6)
            print(
                js(
                    "let e=[...document.querySelectorAll('*')].find(e=>e.children.length==0&&e.innerText==='Live Video');if(e){e.click();return true}return false;"
                )
            )
            time.sleep(3)
            frame = cmd("FindElement", using="css selector", value="iframe")["value"]
            cmd("SwitchToFrame", element=frame)
            print("Live Video in COSMOS", flush=True)
            assert js("return document.querySelector('#toggle').textContent") == "Start simulation"
            if os.getenv("WALL_AGENCY") == "1":
                cmd("ElementClick",id=elem("#agency"))
                frame = cmd("FindElement",using="css selector",value="#agencyPanel")["value"]
                cmd("SwitchToFrame",element=frame)
                time.sleep(1)
                assert js("return document.querySelector('#stage') !== null")
                js("""
                    window.drawStats = {};
                    new MutationObserver(entries=>{
                      for(const item of entries){
                        const key=item.target.dataset.key;
                        if(!key || !item.target.closest('#streams'))continue;
                        const count=+item.target.dataset.draws;
                        if(count===1)window.drawStats[key]=[];
                        if(window.drawStats[key])window.drawStats[key].push(performance.now());
                      }
                    }).observe(document.querySelector('#streams'),{subtree:true,attributes:true,attributeFilter:['data-draws']});
                """)
                print("Agency ready",flush=True)
                rows = []
                for _ in range(240):
                    time.sleep(.35)
                    row = js("""
                        return {state:document.querySelector('#stage').textContent,
                          status:document.querySelector('#progress').textContent,
                          panels:[...document.querySelectorAll('figure')].map(p=>[
                              p.dataset.key,Number(p.dataset.frame||0),Number(p.dataset.draws||0)])}
                    """)
                    if row["state"] == "failed":
                        raise RuntimeError("Agency run failed")
                    if row["state"]=="running" or rows:
                        rows.append(row)
                    if rows and row["state"]=="complete" and js("""
                        return [...document.querySelectorAll('figure b')].every(x=>x.textContent==='Ended')
                    """):
                        break
                rows[-1]['draws']=js("return window.drawStats")
                rows[-1]['trace']=js("return Object.fromEntries([...document.querySelectorAll('figure')].map(p=>[p.dataset.key,p.trace]))")
                js("document.querySelector('#counts').open=true")
                time.sleep(.2)
                rows[-1]["display"]=js("""
                    return {images:[...document.querySelectorAll('figure canvas')].map(i=>[
                                 !!i.getContext('2d'),i.width,i.height]),
                            routes:[...document.querySelectorAll('#routes div')].map(i=>i.textContent),
                            totals:[1,2,3,4].map(i=>[...document.querySelectorAll('#accepted tr')]
                                 .reduce((n,tr)=>n+Number(tr.cells[i].textContent),0))}
                """)
                assert rows[-1]["display"]["images"]==[[True,1920,1080]]*3
                assert len(rows[-1]["display"]["routes"])==3
                assert sum(rows[-1]["display"]["totals"][:3])==rows[-1]["display"]["totals"][3]>0
                pathlib.Path(os.environ["T"],"agency-wall.json").write_text(json.dumps(rows,indent=2)+"\n")
                assert rows and rows[-1]["state"]=="complete"
                assert {x[0] for x in rows[-1]["panels"]}=={"1-11","12-17","13-18"}
                assert any(r["state"]=="running" and len(r["panels"])==3 and
                           all(x[2]>3 for x in r["panels"]) for r in rows)
                print("PASS agency video",rows[-1]["panels"],flush=True)
                cmd("DeleteSession")
                raise SystemExit(0)
            for count in range(1,7):
                visible = js("let r=document.querySelector('#relays');r.value='"+str(count)+"';"
                             "r.dispatchEvent(new Event('change'));return document.querySelectorAll('#nodes > g').length")
                assert visible == 10+count
            if os.getenv("WALL_BLACKOUT") == "1":
                check_blackout(js, cmd, elem)
                cmd("DeleteSession")
                raise SystemExit(0)
            js("let r=document.querySelector('#relays');r.value='3';r.dispatchEvent(new Event('change'));"
               "document.querySelector('#engine').value='rust'")
            assert js("return document.querySelector('#routing').value") == "hybrid"
            assert js("return [...document.querySelectorAll('canvas')].map(c=>[c.width,c.height])") == [[1920,1080]]*3
            assert js("return document.querySelectorAll('.beam').length") == 0
            js("let v=document.querySelector('#orbitMode');v.value='slow';v.dispatchEvent(new Event('change'))")
            cmd("ElementClick", id=elem("#toggle"))
            start = time.monotonic()
            observations = []
            sites = set()
            pairs = set()
            first = None
            expanded = False
            duration = int(os.getenv("WALL_CHECK_SECONDS","34"))
            while time.monotonic() - start < duration:
                time.sleep(1)
                sample = js("""
                const q=s=>document.querySelector(s);
                const points=[4,5,6].map(id=>{
                  const m=q('[data-node="'+id+'"]').transform.baseVal.getItem(0).matrix;
                  return [m.e,m.f];
                });
                const beam=q('.beam');
                return {period:Number(q('#map').dataset.period),reportsMoving:document.querySelectorAll('.flow.report').length,
                  telemetryMoving:document.querySelectorAll('.flow.telemetry').length,
                  received:q('#reportCount').textContent,telemetry:q('#telemetryCount').textContent,
                  goodput:q('#goodput').textContent,
                  direct:!!q('.beam.direct'),rates:document.querySelectorAll('#paths b').length,
                  locked:q('#relays').disabled&&q('#routing').disabled&&q('#engine').disabled,
                  nodes:document.querySelectorAll('#samples tr').length,points, link:beam?[beam.dataset.from,beam.dataset.to]:null,
                  endpoints:beam?['x1','y1','x2','y2'].map(k=>Number(beam.getAttribute(k))):[],
                  linked:[...document.querySelectorAll('.inContact')].map(n=>n.dataset.node),
                  lost:q('#lost').textContent, beams:document.querySelectorAll('.beam').length,
                  frames:[...document.querySelectorAll('.feed')].map(e=>Number(e.dataset.displayed||0)),
                  source:[...document.querySelectorAll('.feed')].map(e=>Number(e.dataset.frame||0)),
                  pass:q('.feed').dataset.epoch||'',
                  route:q('#route').textContent,status:q('#summary').textContent,
                  lines:document.querySelectorAll('.flow').length,
                  reports:q('#reports').textContent, count:document.querySelectorAll('#rows tr').length};
                """)
                sample["s"] = round(time.monotonic() - start, 2)
                observations.append(sample)
                if sample["lines"]:
                    pairs.add(sample["route"])
                    sites.add(sample["route"].split(" → ")[-1])
                if min(sample["frames"]) and not first:
                    first = sample
                    print("First frames", sample, flush=True)
                    cmd("ElementClick", id=elem(".feed:nth-child(2)"))
                    expanded = True
                if first and expanded and sample["s"] > first["s"] + 3:
                    assert all(b > a for a,b in zip(first["frames"],sample["frames"]))
                    cmd("ElementClick", id=elem(".feed:nth-child(2)"))
                    expanded = False
                    if os.getenv("WALL_SCREENSHOT"):
                        import base64

                        js("window.scrollTo(0,0)")
                        image = cmd("TakeScreenshot", id=elem("main"), full=False)["value"]
                        pathlib.Path(os.environ["T"], "wall.png").write_bytes(base64.b64decode(image))
                    # The animated map can move the summary between scroll and hit test.
                    # Activate the actual disclosure control and verify it is open.
                    assert js("""
                    const d=document.querySelector('#detail');
                    d.querySelector('summary').click();
                    return d.open;
                    """)
                if len(observations) % 8 == 0:
                    print(sample,flush=True)
            assert first and not expanded and len(sites)==4 and len(pairs)>=4
            assert min(sample["frames"]) > 30 and sample["count"] and sample["lines"]
            check_motion(observations)
            assert {2,3} <= {s["rates"] for s in observations}
            assert any("Mbps" in s["goodput"] and "0.00 avg" not in s["goodput"] for s in observations)
            assert any(s['reportsMoving'] and s['telemetryMoving'] for s in observations)
            assert max(s['nodes'] for s in observations) == 12
            assert js("return document.querySelector('#reportMode').value === 'houston'")
            assert js("return [...document.querySelectorAll('#rows td:nth-child(2)')].every(x=>x.textContent.endsWith('Houston'))")
            js("const m=document.querySelector('#reportMode');m.value='local';m.dispatchEvent(new Event('change'))")
            assert js("return [...document.querySelectorAll('#rows td:nth-child(2)')].some(x=>x.textContent.includes('Moonbase'))")
            js("let v=document.querySelector('#orbitMode');v.value='model';v.dispatchEvent(new Event('change'))")
            time.sleep(.25)
            assert js("""
            const b=document.querySelector('.beam');
            if(!b)return false;
            const m=document.querySelector('[data-node="'+b.dataset.from+'"]').transform.baseVal.getItem(0).matrix;
            return Math.abs(Number(b.getAttribute('x1'))-m.e)<.1
                && Math.abs(Number(b.getAttribute('y1'))-m.f)<.1;
            """)
            link = js("return document.querySelector('#rows a').href")
            assert link.startswith("data:application/cbor;base64,")
            if duration >= 205:
                assert len({r["pass"] for r in observations if r["pass"]}) >= 2
            js("const f=document.querySelector('#filter'); f.value='2'; f.dispatchEvent(new Event('change'));")
            assert js("return !!document.querySelector('#rows tr') && [...document.querySelectorAll('#rows td:nth-child(2)')].every(x=>x.textContent.includes('Rover'))")
            cmd("ElementClick", id=elem("#toggle"))
            assert js("return document.querySelector('#summary').textContent") == "Disconnected"
            assert js("return !document.querySelector('.beam,.inContact,.flow')")
            assert js("return !document.querySelector('#relays').disabled")
            print("PASS", sorted(pairs), flush=True)
            pathlib.Path(os.environ['T'], "wall-check.json").write_text(json.dumps(observations,indent=2)+"\n")
            cmd("DeleteSession")
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
