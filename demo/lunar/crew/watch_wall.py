# SPDX-License-Identifier: Apache-2.0
"""Exercise the 13-node wall in an isolated local Firefox session via Marionette."""

import json
import os
import pathlib
import re
import signal
import socket
import subprocess
import tempfile
import time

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
            cmd("Navigate", url="http://127.0.0.1:2900/")

            def js(code):
                """Read the local player state."""
                return cmd(
                    "ExecuteScript", script=code, args=[], newSandbox=True, sandbox=None
                )["value"]

            time.sleep(4)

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
            assert js("return document.querySelectorAll('#nodes g').length") == 13
            assert js("return [...document.querySelectorAll('canvas')].map(c=>[c.width,c.height])") == [[1920,1080]]*3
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
                return {frames:[...document.querySelectorAll('.feed')].map(e=>Number(e.dataset.displayed||0)),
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
                    cmd("ElementClick", id=elem("#detail summary"))
                if len(observations) % 8 == 0:
                    print(sample,flush=True)
            assert first and not expanded and len(sites)==4 and len(pairs)>=4
            assert min(sample["frames"]) > 30 and sample["count"] and sample["lines"]
            link = js("return document.querySelector('#rows a').href")
            assert link.startswith("data:application/cbor;base64,")
            if duration >= 205:
                assert len({r["pass"] for r in observations if r["pass"]}) >= 2
            js("const f=document.querySelector('#filter'); f.value='2'; f.dispatchEvent(new Event('change'));")
            assert js("return !!document.querySelector('#rows tr') && [...document.querySelectorAll('#rows td:nth-child(2)')].every(x=>x.textContent.includes('Rover'))")
            cmd("ElementClick", id=elem("#toggle"))
            assert js("return document.querySelector('#summary').textContent") == "Disconnected"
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
