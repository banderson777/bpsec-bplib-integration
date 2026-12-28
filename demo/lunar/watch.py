# SPDX-License-Identifier: Apache-2.0
"""Exercise the live tool in an isolated local Firefox session via Marionette."""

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
                if proc.poll() != None:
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
                    "let e=[...document.querySelectorAll('*')].find(e=>e.children.length==0&&e.innerText==='Lunar Live');if(e){e.click();return true}return false;"
                )
            )
            time.sleep(3)
            frame = cmd("FindElement", using="css selector", value="iframe")["value"]
            cmd("SwitchToFrame", element=frame)
            cmd("ElementClick", id=elem("#live"))
            work = pathlib.Path(os.environ["T"]) / os.environ["LIVE_RUN"]
            readings = []
            start = time.monotonic()
            while time.monotonic() - start < 100:
                time.sleep(0.1)
                result = js(
                    "let v=document.querySelector('video');let q=v.getVideoPlaybackQuality();return [v.currentTime,q.totalVideoFrames,q.droppedVideoFrames,v.ended,Number(v.dataset.waits||0),v.error?.code,document.querySelector('#status').textContent]"
                )
                if result[5]:
                    raise ValueError(result)
                if (work / "release.time").exists():
                    elapsed = time.monotonic() - float(
                        (work / "release.time").read_text()
                    )
                    readings.append([round(elapsed, 4)] + result[:5])
                    if len(readings) % 40 == 0:
                        print(readings[-1], flush=True)
                if result[3]:
                    break
            if not readings or not result[3]:
                raise TimeoutError("playback")
            first = next(r[0] for r in readings if r[1] > 0 and r[2] > 0)
            stats = dict(
                first_s=first,
                end_s=readings[-1][0],
                media_s=result[0],
                frames=result[1],
                dropped=result[2],
                waits=result[4],
                max_sample_gap_s=max(
                    b[0] - a[0] for a, b in zip(readings, readings[1:])
                ),
            )
            print(stats, flush=True)
            (work / "browser.json").write_text(
                json.dumps(dict(stats, samples=readings), indent=2) + "\n"
            )
            cmd("DeleteSession")
        finally:
            if proc.poll() == None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
