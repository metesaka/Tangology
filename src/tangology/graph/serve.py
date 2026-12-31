"""Local query page for the knowledge graph: example questions, a SPARQL editor, results with
readable names, an entity browser, and a notes box for the shortcomings you find.

    python -m tangology.graph serve [--port 8767] [--no-open]

GET  /                 the page (?run=<example file> or ?entity=<curie or iri> opens with one loaded)
POST /api/query        {"query"} -> {"vars", "rows", "more", "labels", "ms"} | {"boolean"} | {"error"}
POST /api/csv          {"query"} -> the full result as CSV
GET  /api/entity?iri=  statements about one IRI;  GET /api/search?q=  entities by name
GET  /sparql?query=    a standard SPARQL endpoint (JSON results) for outside tools
GET  /api/notes;  POST /api/note {"text", "query"?, "entity"?} -> data/review/graph_notes.jsonl (append-only)
The store is opened read-only (SPARQL UPDATE fails) and reopened when a load replaces it.
"""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from tangology.graph import BASE, DATA, GRAPH_DIR, PREFIXES, ROOT
from tangology.graph.query import Graph

QUERIES = ROOT / "queries"
NOTES = DATA / "review" / "graph_notes.jsonl"
PAGE = Path(__file__).with_name("page.html")
G = Graph()
LOCK = threading.Lock()


def examples() -> list:
    """queries/*.rq, each titled by its first comment line."""
    out = []
    for p in sorted(QUERIES.glob("*.rq")):
        text = p.read_text(encoding="utf-8")
        title = next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.startswith("#")), p.stem)
        out.append({"file": p.name, "title": title, "query": text, "group": "Example questions"})
    return out


def read_notes() -> list:
    if not NOTES.exists():
        return []
    out = []
    for ln in NOTES.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def append(entry: dict) -> None:
    NOTES.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, open(NOTES, "a+b") as f:
        f.seek(0, os.SEEK_END)
        if f.tell():
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":  # a torn last line from a crash: start a fresh one
                f.write(b"\n")
        f.write((json.dumps(entry, ensure_ascii=False) + "\n").encode())
        f.flush()
        os.fsync(f.fileno())


def expand(x: str) -> str:
    x = x.strip().strip("<>")
    if x.startswith(("http://", "https://", "urn:")):
        return x
    p, sep, local = x.partition(":")
    if sep and p in PREFIXES:
        return PREFIXES[p] + local
    return BASE + x


def run(q: str) -> dict:
    t = time.time()
    try:
        res = G.run(q)
    except Exception as e:  # syntax errors and the like go back to the page
        return {"error": str(e)}
    if "rows" in res:
        iris = {c["v"] for row in res["rows"] for c in row if c and c["t"] == "iri"}
        res["labels"] = G.labels(list(iris)[:5000])
    res["ms"] = round((time.time() - t) * 1000)
    return res


def stats() -> dict:
    f = GRAPH_DIR / "stats.json"
    return json.loads(f.read_text()) if f.exists() else {}


def page(params: dict) -> str:
    boot = {"examples": examples(), "prefixes": PREFIXES, "stats": stats(), "notes": read_notes()}
    if params.get("run"):
        ex = next((e for e in boot["examples"] if e["file"] == params["run"][0]), None)
        if ex:
            boot["preload"] = {"file": ex["file"], "query": ex["query"], "result": run(ex["query"])}
    if params.get("entity"):
        boot["entity"] = G.entity(expand(params["entity"][0]))
    return PAGE.read_text(encoding="utf-8").replace(
        "/*BOOT*/null", json.dumps(boot, ensure_ascii=False).replace("</", "<\\/"))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def json(self, obj, code: int = 200):
        self.send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/":
                self.send(200, page(q).encode(), "text/html; charset=utf-8")
            elif u.path == "/api/entity" and q.get("iri"):
                self.json(G.entity(expand(q["iri"][0])))
            elif u.path == "/api/search":
                self.json(G.search(q.get("q", [""])[0]))
            elif u.path == "/api/notes":
                self.json(read_notes())
            elif u.path == "/api/examples":
                self.json(examples())
            elif u.path == "/sparql" and q.get("query"):
                body, ctype = G.sparql_json(q["query"][0])
                self.send(200, body, ctype)
            else:
                self.json({"error": "not found"}, 404)
        except Exception as e:
            self.json({"error": str(e)}, 400)

    def do_POST(self):
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.json({"error": "send JSON"}, 415)  # a plain form post from another site can't do this
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except ValueError:
            return self.json({"error": "bad JSON"}, 400)
        u = urlparse(self.path).path
        if u == "/api/query":
            return self.json(run(body.get("query", "")))
        if u == "/api/csv":
            try:
                return self.send(200, G.csv(body.get("query", "")), "text/csv; charset=utf-8",
                                 {"Content-Disposition": 'attachment; filename="query.csv"'})
            except Exception as e:
                return self.json({"error": str(e)}, 400)
        if u == "/api/note":
            text = str(body.get("text", "")).strip()
            if not text:
                return self.json({"error": "empty note"}, 400)
            entry = {"id": secrets.token_hex(6), "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "text": text}
            for k in ("query", "entity"):
                if body.get(k):
                    entry[k] = str(body[k])
            append(entry)
            return self.json({"note": entry})
        self.json({"error": "not found"}, 404)


def main(port: int = 8767, open_browser: bool = True) -> None:
    G.store  # fail early if the graph was never built
    threading.Thread(target=lambda: G.search("warm up"), daemon=True).start()  # build the name index
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://localhost:{port}/"
    print(f"Tangology graph: {url}  (notes -> {NOTES})")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
