"""Benchmark dashboard: a small web server for the listening-model results, for any browser on the network.

    python bench\\dashboard\\serve.py [--port 8088] [--bench D:\\KaraBench]

Serves index.html and /results.json. Each results file is one run:
  - bench\\results-*.jsonl in this repo (the committed runs), and
  - <bench>\\results.jsonl of a run in progress or not committed yet (--bench, optional).
Rows are read again on every request, so a page reload shows new songs as soon as bench.ps1 writes them.
Python standard library only.
"""
import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH_DIR = HERE.parent


def read_rows(path):
    rows = []
    try:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue                      # a row bench.ps1 is still writing
            if isinstance(r, dict) and isinstance(r.get("score"), dict) and "lines" in r["score"]:
                rows.append(r)
    except OSError:
        pass
    return rows


def runs(extra):
    out = []
    for p in sorted(BENCH_DIR.glob("results-*.jsonl"), key=lambda p: (p.stem.replace("-run", "~"), p.stem)):
        name = p.stem[len("results-"):]
        m = re.match(r"(\d{4}-\d{2}-\d{2})(?:-run(\d+))?$", name)
        label = f"{m.group(1)} run {m.group(2) or 1}" if m else name
        out.append({"name": label, "file": p.name, "rows": read_rows(p)})
    if extra:
        p = Path(extra) / "results.jsonl"
        if p.exists():
            out.append({"name": "latest (not committed)", "file": str(p), "rows": read_rows(p)})
    return out


class Handler(BaseHTTPRequestHandler):
    extra = None

    def send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/results.json":
            self.send(200, json.dumps(runs(self.extra)).encode("utf-8"), "application/json")
        else:
            self.send(404, b"not found", "text/plain")

    do_HEAD = do_GET

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8088)
    ap.add_argument("--bench", help="folder of a bench.ps1 run whose results.jsonl is shown too")
    a = ap.parse_args()
    Handler.extra = a.bench
    srv = ThreadingHTTPServer(("0.0.0.0", a.port), Handler)
    print(f"Benchmark dashboard on http://0.0.0.0:{a.port}/", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
