# SPDX-License-Identifier: Apache-2.0
"""Loopback-only standalone scenario editor. One fixed runner at a time."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import secrets
import tempfile

from crew import flight
from pathlib import Path
import subprocess
import sys
import threading

from scenario import default, validate

HERE = Path(__file__).resolve().parent
ADDRESS = "127.0.0.1:46882"
lock = threading.Lock()
status = {"state":"idle"}


frames = tempfile.TemporaryDirectory(prefix="agency-frames-")
views = Path(frames.name)


def launch(config, full, run):
    """Stream verified results from a fresh process so module globals never cross runs."""
    global status
    try:
        for image in views.glob("*.frame"):
            image.unlink()
        command = [sys.executable,"-B",HERE/"scenario.py"]
        if full:
            command = flight.command()+command+["--flight"]
        with subprocess.Popen(command+["-"],stdin=subprocess.PIPE,env=dict(os.environ,AGENCY_VIDEO=str(views)),
                              stdout=subprocess.PIPE,text=True) as runner:
            runner.stdin.write(json.dumps(config))
            runner.stdin.close()
            latest = {}
            for line in runner.stdout:
                latest = json.loads(line)
                with lock:
                    status = dict(state="running",config=config,result=latest,flight=full,run=run)
            if runner.wait() or latest.get("integrity")!="ok" or latest.get("config")!=config:
                raise RuntimeError("Run failed or incomplete. See the lunar-scenarios user service log.")
        with lock:
            status = dict(state="complete",config=config,result=latest,flight=full,run=run)
    except Exception as exc:
        with lock:
            status = dict(state="failed",config=config,error=str(exc))


class Handler(BaseHTTPRequestHandler):
    """Reject cross-origin launches, arbitrary file paths and overlapping campaigns."""

    # Keep same-origin frame polling on reusable loopback connections.
    protocol_version="HTTP/1.1"
    disable_nagle_algorithm=True
    timeout=5

    def reply(self, code, value):
        """Return a bounded local response and prevent stale status."""
        self.close_connection=True
        html = isinstance(value,bytes)
        body = value if html else json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Connection","close")
        self.send_header("Content-Type",("text/html" if html else "application/json")+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        parents = "http://127.0.0.1:2900 'self'" if self.path=="/video" else "'none'"
        self.send_header("Content-Security-Policy","default-src 'self'; img-src 'self' blob:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors "+parents+"; base-uri 'none'")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        """Serve the standalone panel and configuration without COSMOS dependencies."""
        if self.headers.get("Host")!=ADDRESS:
            return self.reply(403,{})
        if self.path=="/":
            return self.reply(200,(HERE/"scenario.html").read_bytes())
        if self.path=="/video":
            return self.reply(200,(HERE/"agency.html").read_bytes())
        if self.path=="/agencies":
            return self.reply(200,json.loads((HERE/"lunar-agencies.json").read_text()))
        match = re.fullmatch(r"/frame/([0-9a-f]{16})/(1|12|13)-(11|17|18)/(\d{1,5})",self.path)
        if match and self.headers.get("Sec-Fetch-Site")=="same-origin":
            token,source,dest,previous = match.groups()
            with lock:
                if status.get("run")!=token or not status.get("flight") or not status.get("result"):
                    return self.reply(404,{})
                try:
                    image = (views/f"{source}-{dest}.frame").read_bytes()
                except FileNotFoundError:
                    image = b""
            frame = int.from_bytes(image[:4],"big")
            fresh = frame>int(previous)
            self.send_response(200 if fresh else 204)
            self.send_header("Content-Type","image/jpeg")
            self.send_header("X-Frame",str(frame))
            self.send_header("Cache-Control","no-store")
            if fresh:
                self.send_header("Content-Length",str(len(image)-4))
            self.end_headers()
            if fresh:
                try:
                    self.wfile.write(image[4:])
                except (BrokenPipeError,ConnectionResetError):
                    pass
            return
        if self.path=="/default":
            return self.reply(200,default())
        if self.path=="/status":
            with lock:
                current=status
            return self.reply(200,current)
        self.reply(404,{})

    def do_POST(self):
        """Allow a same-origin JSON launch after schema validation."""
        global status
        if (self.headers.get("Host")!=ADDRESS or self.headers.get("Origin")!="http://"+ADDRESS
                or self.path not in ("/launch","/flight","/validate") or self.headers.get_content_type()!="application/json"
                or self.headers.get("Transfer-Encoding")):
            return self.reply(403,{"error":"Use the local scenario panel"})
        try:
            self.connection.settimeout(5)
            size=int(self.headers.get("Content-Length","0"))
            if not 1<=size<=16384:
                raise ValueError("Invalid request size")
            config=json.loads(self.rfile.read(size))
            validate(config)
        except (ValueError,RecursionError,TimeoutError) as exc:
            return self.reply(400,{"error":str(exc)})
        if self.path=="/validate":
            return self.reply(200,{"valid":True})
        with lock:
            busy=status["state"]=="running"
            if not busy:
                run=secrets.token_hex(8)
                full=self.path=="/flight"
                status=dict(state="running",config=config,flight=full,run=run)
                threading.Thread(target=launch,args=(config,full,run),daemon=True).start()
        if busy:
            return self.reply(409,{"error":"A campaign is already running"})
        self.reply(202,{"state":"running"})

    def log_message(self, *args):
        """Keep polling traffic out of the user journal."""


if __name__=="__main__":
    ThreadingHTTPServer(("127.0.0.1",46882),Handler).serve_forever()
