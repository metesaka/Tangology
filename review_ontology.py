"""Ontology review: browse ontology/tgo.ttl as a graph and leave notes on any term.

    uv run --with rdflib python review_ontology.py        # then open http://localhost:8766

Four views: the schema graph (classes as boxes, properties as arrows, with the Music Ontology
terms the model reuses), the value lists (genres, roles ...), the example recording
(ontology/examples.ttl) and all notes. Every class, property, value list and value can take a
note: looks right / change / question / remove. Notes are appended to
data/review/ontology_notes.jsonl, one JSON object per line: a note {id, at, term, kind, text},
a retraction {at, undo: id}, or Claude's answer {at, reply_to: id, by, status, text}. The
ontology is read again on every page load, so a revised tgo.ttl shows after a reload, and notes
on terms that were renamed or removed stay visible.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import threading
import uuid
import webbrowser
from collections import defaultdict
from datetime import datetime
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import rdflib
from rdflib import BNode, Literal, URIRef
from rdflib.collection import Collection
from rdflib.namespace import FOAF, OWL, RDF, RDFS, SKOS, XSD

ROOT = Path(__file__).resolve().parent
TTL = ROOT / "ontology" / "tgo.ttl"
EXAMPLES = ROOT / "ontology" / "examples.ttl"
MO_FILE = ROOT / "data" / "ontology" / "musicontology.n3"  # labels and comments of reused mo: terms
NOTES = ROOT / "data" / "review" / "ontology_notes.jsonl"
LOCK = threading.Lock()
KINDS = ("ok", "change", "question", "remove")

TGO = "urn:tango-ontology/ontology#"
VS = URIRef("http://www.w3.org/2003/06/sw-vocab-status/ns#term_status")
DCT = rdflib.Namespace("http://purl.org/dc/terms/")
PREFIX = {
    TGO: "tgo:", "http://purl.org/ontology/mo/": "mo:", "http://purl.org/NET/c4dm/event.owl#": "event:",
    "http://www.w3.org/2006/time#": "time:", "http://xmlns.com/foaf/0.1/": "foaf:", "http://purl.org/dc/terms/": "dcterms:",
    "http://www.w3.org/2004/02/skos/core#": "skos:", "http://www.w3.org/2003/01/geo/wgs84_pos#": "geo:",
    "http://www.w3.org/2003/06/sw-vocab-status/ns#": "vs:", "http://www.w3.org/2002/07/owl#": "owl:",
    "http://www.w3.org/1999/02/22-rdf-syntax-ns#": "rdf:", "http://www.w3.org/2000/01/rdf-schema#": "rdfs:",
    "http://www.w3.org/2001/XMLSchema#": "xsd:", "urn:tango-ontology/agent/": "agent:",
    "urn:tango-ontology/work/": "work:", "urn:tango-ontology/recording/": "rec:",
    "urn:tango-ontology/release/": "release:", "urn:tango-ontology/collection/": "coll:",
}
# Music Ontology / Event properties the model is built on (as tgo.ttl's comments use them), drawn as
# dotted arrows so the graph shows how a work, a recording and its copies connect.
REUSED = [
    ("mo:performance_of", "mo:Performance", "mo:MusicalWork"), ("mo:performer", "mo:Performance", "foaf:Agent"),
    ("mo:singer", "mo:Performance", "foaf:Agent"), ("mo:recorded_as", "mo:Performance", "mo:Signal"),
    ("event:time", "mo:Performance", "tgo:DateSpan"), ("event:place", "mo:Performance", "geo:SpatialThing"),
    ("mo:genre", "mo:Performance", "mo:Genre"), ("mo:genre", "mo:MusicalWork", "mo:Genre"),
    ("mo:lyrics", "mo:MusicalWork", "mo:Lyrics"), ("mo:produced_work", "mo:Composition", "mo:MusicalWork"),
    ("mo:composer", "mo:Composition", "foaf:Agent"), ("mo:published_as", "mo:Signal", "mo:Track"),
    ("mo:sampled_version_of", "mo:DigitalSignal", "mo:Signal"), ("mo:encodes", "mo:AudioFile", "mo:Signal"),
    ("mo:record", "mo:Release", "mo:Record"), ("mo:track", "mo:Record", "mo:Track"),
    ("mo:label", "mo:Release", "mo:Label"), ("mo:artist", "mo:Membership", "foaf:Agent"),
    ("mo:group", "mo:Membership", "mo:MusicGroup"), ("mo:primary_instrument", "mo:Membership", "mo:Instrument"),
    ("event:sub_event", "mo:RecordingSession", "mo:Performance"),
]
BUILTIN = {
    "foaf:Agent": "Something that acts: a person, a group, an organisation (FOAF).",
    "foaf:Person": "A person (FOAF).", "foaf:Group": "A group of agents (FOAF).",
    "foaf:Document": "A document (FOAF).",
    "event:Event": "Something that happens at a time and place, with agents (Event ontology). A mo:Performance is one.",
    "time:TemporalEntity": "An instant or an interval of time (OWL-Time).",
    "skos:Concept": "A value in a controlled list (SKOS).", "geo:SpatialThing": "Anything with a place (WGS84).",
    "owl:Thing": "Anything: the property states no class here.",
    "event:time": "When the event happened (Event ontology); in Tangology always a tgo:DateSpan.",
    "event:place": "Where the event happened (Event ontology).",
    "event:sub_event": "A part of a bigger event (Event ontology): a performance within a recording session.",
}


def curie(x) -> str:
    s = str(x)
    for base, p in PREFIX.items():
        if s.startswith(base):
            return p + s[len(base):]
    return s


def expand(c: str) -> str:
    for base, p in PREFIX.items():
        if c.startswith(p):
            return base + c[len(p):]
    return c


def show(g, o) -> str:
    if isinstance(o, Literal):
        v = str(o)
        if o.language:
            return f'"{v}"@{o.language}'
        if o.datatype and o.datatype != XSD.string:
            return f"{v} ({curie(o.datatype)})"
        return f'"{v}"'
    if isinstance(o, BNode):
        inv = g.value(o, OWL.inverseOf)
        if inv is not None:
            return "^" + curie(inv)
        if g.value(o, RDF.first) is not None:
            return "( " + " ".join(show(g, i) for i in Collection(g, o)) + " )"
        return "[ " + " ; ".join(f"{curie(p)} {show(g, v)}" for p, v in g.predicate_objects(o)) + " ]"
    return curie(o)


def label(g, s) -> str:
    for p in (RDFS.label, SKOS.prefLabel):
        vals = list(g.objects(s, p))
        en = [v for v in vals if getattr(v, "language", None) in ("en", None)]
        if en or vals:
            return str((en or vals)[0])
    return curie(s).split(":", 1)[-1]


CONCEPT_TYPES = {SKOS.Concept, URIRef("http://purl.org/ontology/mo/Genre"),
                 URIRef("http://purl.org/ontology/mo/Instrument"), URIRef(TGO + "Role"), URIRef(TGO + "Precision")}


def kind_of(g, s) -> str:
    t = set(g.objects(s, RDF.type))
    if OWL.Class in t:
        return "class"
    if OWL.ObjectProperty in t:
        return "object"
    if OWL.DatatypeProperty in t:
        return "datatype"
    if SKOS.ConceptScheme in t:
        return "scheme"
    if t & CONCEPT_TYPES or (s, SKOS.inScheme, None) in g:
        return "concept"
    return "other"


def blank(c: str, external: bool) -> dict:
    return {"id": c, "uri": expand(c), "external": external, "kind": "class", "status": "", "section": "",
            "label": c, "labels": [], "comment": "", "super": [], "domain": [], "range": [], "inverse": [],
            "derived": [], "chain": "", "functional": False, "types": [], "scheme": [], "broader": [],
            "altLabels": [], "facts": [], "attrs": []}


def term(g, s, sections: dict) -> dict:
    c = curie(s)
    cur = lambda p: [curie(o) for o in g.objects(s, p) if isinstance(o, URIRef)]
    types = set(g.objects(s, RDF.type))
    chain = g.value(s, OWL.propertyChainAxiom)
    t = blank(c, False)
    t.update(kind=kind_of(g, s), status=str(g.value(s, VS) or ""), section=sections.get(c, ""), label=label(g, s),
             labels=[show(g, o) for p in (RDFS.label, SKOS.prefLabel) for o in g.objects(s, p)],
             comment=" ".join(" ".join(str(o).split()) for p in (RDFS.comment, SKOS.definition) for o in g.objects(s, p)),
             super=cur(RDFS.subClassOf) + cur(RDFS.subPropertyOf), domain=cur(RDFS.domain), range=cur(RDFS.range),
             inverse=cur(OWL.inverseOf) + [curie(x) for x in g.subjects(OWL.inverseOf, s)],
             chain=show(g, chain) if chain is not None else "", functional=OWL.FunctionalProperty in types,
             types=sorted(curie(x) for x in types), scheme=cur(SKOS.inScheme), broader=cur(SKOS.broader),
             altLabels=[show(g, o) for o in g.objects(s, SKOS.altLabel)],
             facts=[[curie(p), show(g, o), curie(o) if isinstance(o, URIRef) else ""]
                    for p, o in sorted(g.predicate_objects(s), key=lambda po: (curie(po[0]), str(po[1])))])
    return t


@lru_cache(maxsize=1)
def music_ontology():
    g = rdflib.Graph()
    if MO_FILE.exists():
        g.parse(MO_FILE, format="n3")
    return g


def ext_term(c: str) -> dict:
    mo, u = music_ontology(), URIRef(expand(c))
    t = blank(c, True)
    t["comment"] = BUILTIN.get(c, "")
    if any(c == p for p, _, _ in REUSED) or c in ("event:time", "event:place", "event:sub_event"):
        t["kind"] = "object"
    if (u, None, None) in mo:
        types = set(mo.objects(u, RDF.type))
        if OWL.DatatypeProperty in types:
            t["kind"] = "datatype"
        elif types & {OWL.ObjectProperty, RDF.Property}:
            t["kind"] = "object"
        lab, cm, st = mo.value(u, RDFS.label), mo.value(u, RDFS.comment), mo.value(u, VS)
        t["label"] = str(lab) if lab else c
        t["labels"] = [f'"{lab}"'] if lab else []
        t["comment"] = " ".join(str(cm).split()) if cm else t["comment"]
        t["status"] = str(st) if st else ""
        t["super"] = [curie(o) for p in (RDFS.subClassOf, RDFS.subPropertyOf) for o in mo.objects(u, p)
                      if isinstance(o, URIRef)]
    return t


def sections_of(text: str) -> tuple[dict, list]:
    """Term -> the banner section of tgo.ttl it is written under; and the terms in file order."""
    out, order, cur, prev = {}, [], "Header", ""
    for line in text.splitlines():
        m = re.match(r"^#\s{3}(\S.*)$", line)
        if m and prev.startswith("#####"):
            cur = re.split(r"[:(]", m[1])[0].strip()
        m = re.match(r"^(tgo:[\w-]+)\s+a\s", line)
        if m:
            out[m[1]] = cur
            order.append(m[1])
        prev = line
    return out, order


def schema(terms: dict) -> dict:
    nodes, edges, attrs, seen = [], [], defaultdict(list), set()

    def node(c):
        if c in seen:
            return
        seen.add(c)
        if c not in terms:
            terms[c] = ext_term(c)
        nodes.append({"id": c, "label": c[4:] if c.startswith("tgo:") else ("anything" if c == "owl:Thing" else c)})

    own = [(c, t) for c, t in list(terms.items()) if not t["external"]]
    for c, t in own:
        if t["kind"] == "class":
            node(c)
            for s in t["super"]:
                node(s)
                edges.append({"source": c, "target": s, "kind": "sub"})
    for c, t in own:
        if t["kind"] == "object":
            for d in t["domain"] or ["owl:Thing"]:
                for r in t["range"] or ["owl:Thing"]:
                    node(d)
                    node(r)
                    edges.append({"source": d, "target": r, "kind": "prop", "term": c, "label": c[4:],
                                  "status": t["status"]})
        elif t["kind"] == "datatype":
            for d in t["domain"] or ["owl:Thing"]:
                node(d)
                attrs[d].append(c)
    for p, d, r in REUSED:
        node(d)
        node(r)
        if p not in terms:
            terms[p] = ext_term(p)
        edges.append({"source": d, "target": r, "kind": "reused", "term": p, "label": p, "status": ""})
    for c in list(seen):
        if terms[c]["external"]:
            for s in terms[c]["super"]:
                if s in seen and s != c:
                    edges.append({"source": c, "target": s, "kind": "sub"})
    for c in seen:
        terms[c]["attrs"] = attrs.get(c, [])
    return {"nodes": nodes, "edges": edges}


def vocabularies(terms: dict, order: list) -> list:
    pos = {c: i for i, c in enumerate(order)}
    out = []

    def tree(members):
        inside = set(members)
        kids = defaultdict(list)
        for m in members:
            ups = [b for b in terms[m]["broader"] if b in inside]
            kids[ups[0] if ups else None].append(m)
        items = []

        def walk(parent, depth):
            for m in sorted(kids.get(parent, []), key=lambda x: pos.get(x, 0)):
                items.append([m, depth])
                walk(m, depth + 1)
        walk(None, 0)
        return items

    for sc in sorted((c for c, t in terms.items() if t["kind"] == "scheme"), key=lambda x: pos.get(x, 0)):
        members = [c for c, t in terms.items() if t["kind"] == "concept" and sc in t["scheme"]]
        out.append({"id": sc, "label": terms[sc]["label"], "items": tree(members)})
    loose = [c for c, t in terms.items() if t["kind"] == "concept" and not t["scheme"] and not t["external"]]
    if loose:
        out.append({"id": "mo:Instrument", "label": "Instruments (mo:Instrument)", "items": tree(loose)})
    return out


def example(terms: dict) -> dict:
    if not EXAMPLES.exists():
        return {"nodes": [], "edges": [], "info": {}}
    g = rdflib.Graph()
    g.parse(EXAMPLES, format="turtle")
    keys, used = {}, set()

    def key(n):
        if n in keys:
            return keys[n]
        if isinstance(n, BNode):  # stable across parses, so notes stay attached
            sig = sorted((curie(p), str(o)) for p, o in g.predicate_objects(n) if not isinstance(o, BNode))
            k = "_:" + hashlib.sha1(repr(sig).encode()).hexdigest()[:10]
            while k in used:
                k += "x"
        else:
            k = curie(n)
        keys[n] = k
        used.add(k)
        return k

    info, edges = {}, []
    name_props = (FOAF.name, DCT.title, RDFS.label, RDF.value, URIRef(TGO + "dateAsGiven"))

    def node(n):
        k = key(n)
        if k not in info:
            types = sorted(curie(t) for t in g.objects(n, RDF.type))
            name = next((str(o) for p in name_props for o in g.objects(n, p)), None)
            if not name:
                name = k.split(":", 1)[1] if not k.startswith("_:") else (types[0].split(":", 1)[1] if types else "node")
            info[k] = {"id": k, "types": types, "name": name, "facts": [],
                       "vocab": k in terms and not terms[k]["external"]}
        return k

    for s, p, o in sorted(g, key=lambda t: (str(t[0]), str(t[1]), str(t[2]))):
        ks = node(s)
        if p == RDF.type:
            continue
        if isinstance(o, Literal):
            info[ks]["facts"].append([curie(p), show(g, o)])
        else:
            edges.append({"source": ks, "target": node(o), "label": curie(p)})
    nodes = [{"id": k, "label": v["name"], "type": v["types"][0] if v["types"] else "", "vocab": v["vocab"]}
             for k, v in info.items()]
    return {"nodes": nodes, "edges": edges, "info": info}


def model() -> dict:
    text = TTL.read_text(encoding="utf-8")
    g = rdflib.Graph()
    g.parse(data=text, format="turtle")
    sec, order = sections_of(text)
    terms = {curie(s): term(g, s, sec) for s in set(g.subjects())
             if isinstance(s, URIRef) and str(s).startswith(TGO)}
    for t in terms.values():  # a property declared only as another's inverse: domain and range from it
        if t["kind"] == "object" and t["inverse"] and t["inverse"][0] in terms:
            inv = terms[t["inverse"][0]]
            if not t["domain"] and inv["range"]:
                t["domain"], t["derived"] = list(inv["range"]), t["derived"] + ["domain"]
            if not t["range"] and inv["domain"]:
                t["range"], t["derived"] = list(inv["domain"]), t["derived"] + ["range"]
    reviewable = [c for c in order if c in terms and terms[c]["kind"] in ("class", "object", "datatype", "scheme")]
    sections = []
    for c in reviewable:
        name = terms[c]["section"] or "Other"
        if not sections or sections[-1]["name"] != name:
            sections.append({"name": name, "terms": []})
        sections[-1]["terms"].append(c)
    head = URIRef("urn:tango-ontology/ontology")
    return {
        "header": {"title": str(g.value(head, DCT.title) or "Tangology ontology"),
                   "description": " ".join(str(g.value(head, DCT.description) or "").split()),
                   "version": str(g.value(head, OWL.versionInfo) or "")},
        "changed": datetime.fromtimestamp(TTL.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
        "schema": schema(terms), "vocab": vocabularies(terms, order), "example": example(terms),
        "terms": terms, "reviewable": reviewable, "sections": sections,
    }


def read_notes() -> list:
    notes = {}
    if NOTES.exists():
        for line in NOTES.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue  # a torn last line
            if "undo" in e:
                notes.pop(e["undo"], None)
            elif "reply_to" in e:
                if e["reply_to"] in notes:
                    notes[e["reply_to"]]["replies"].append(e)
            elif "id" in e:
                notes[e["id"]] = dict(e, replies=[])
    return sorted(notes.values(), key=lambda n: n["at"])


def append(entry: dict) -> None:
    NOTES.parent.mkdir(parents=True, exist_ok=True)
    with LOCK, open(NOTES, "a+b") as f:
        f.seek(0, os.SEEK_END)
        if f.tell():
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":  # a torn last line: start a new one
                f.write(b"\n")
        f.write((json.dumps(entry, ensure_ascii=False) + "\n").encode())
        f.flush()
        os.fsync(f.fileno())


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def json(self, obj, code: int = 200) -> None:
        self.send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":  # the page carries the model and notes, so it draws as soon as it loads
            try:
                boot = {"model": model(), "notes": read_notes()}
            except Exception as exc:
                boot = {"error": f"{type(exc).__name__}: {exc}"}
            data = json.dumps(boot, ensure_ascii=False).replace("</", "<\\/")
            return self.send(200, PAGE.replace("/*BOOT*/null", data, 1).encode(), "text/html; charset=utf-8")
        if path == "/api/model":
            try:
                return self.json(model())
            except Exception as exc:  # a broken tgo.ttl: say where
                return self.json({"error": f"{type(exc).__name__}: {exc}"}, 500)
        if path == "/api/notes":
            return self.json(read_notes())
        self.send(404, b"not found", "text/plain")

    def do_POST(self):
        path = urlparse(self.path).path
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self.json({"error": "JSON only"}, 415)  # other sites can't post here without a preflight
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            return self.json({"error": "too long"}, 413)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self.json({"error": "bad JSON"}, 400)
        if path == "/api/note":
            kind, term_ = body.get("kind"), str(body.get("term") or "")[:300]
            text = str(body.get("text") or "").strip()[:5000]
            if kind not in KINDS or not term_:
                return self.json({"error": "bad note"}, 400)
            if kind != "ok" and not text:
                return self.json({"error": "write a few words"}, 400)
            append({"id": uuid.uuid4().hex[:12], "at": now(), "term": term_, "kind": kind, "text": text})
            return self.json(read_notes())
        if path == "/api/undo":
            append({"at": now(), "undo": str(body.get("id") or "")[:40]})
            return self.json(read_notes())
        self.json({"error": "not found"}, 404)


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tangology · ontology review</title>
<script src="https://unpkg.com/cytoscape@3.30.2/dist/cytoscape.min.js"></script>
<style>
:root{--bg:#f5f6f8;--card:#fff;--ink:#1b2333;--mute:#6b7385;--line:#e3e6ec;--ok:#12a150;--note:#7a4cf0;--acc:#d9480f}
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg);display:flex;flex-direction:column}
header{display:flex;align-items:center;gap:16px;padding:8px 16px;background:var(--card);border-bottom:1px solid var(--line)}
header h1{font-size:15px;margin:0;font-weight:650;white-space:nowrap}
.ver{color:var(--mute);font-size:12px;white-space:nowrap}
.tabs{display:flex;gap:4px;margin-left:8px}
.tabs button{border:1px solid var(--line);background:#fff;border-radius:8px;padding:5px 12px;cursor:pointer;font:inherit;color:var(--ink)}
.tabs button.on{background:var(--ink);color:#fff;border-color:var(--ink)}
.prog{margin-left:auto;display:flex;align-items:center;gap:8px;font-size:13px;color:var(--mute);white-space:nowrap}
.bar{width:150px;height:8px;background:var(--line);border-radius:4px;overflow:hidden}
.bar i{display:block;height:100%;width:0;background:var(--ok);transition:width .3s}
main{flex:1;display:grid;grid-template-columns:270px minmax(0,1fr) 410px;min-height:0}
aside{overflow:auto;background:var(--card);padding:12px 14px}
#left{border-right:1px solid var(--line)}
#right{border-left:1px solid var(--line)}
#center{position:relative;min-height:0}
.view{position:absolute;inset:0;display:none}
.view.on{display:block}
#cy,#cyx{position:absolute;inset:0}
#vVocab,#vNotes{overflow:auto;padding:18px 24px}
.hint{position:absolute;left:12px;bottom:10px;font-size:12px;color:var(--mute);background:rgba(255,255,255,.85);padding:4px 8px;border-radius:6px;pointer-events:none}
#nolib{display:none;position:absolute;top:40%;left:0;right:0;text-align:center;color:var(--acc)}
input#q{width:100%;padding:7px 9px;border:1px solid var(--line);border-radius:8px;font:inherit}
#hits{margin:6px 0}
.tog{display:flex;flex-direction:column;gap:4px;margin:10px 0 4px;font-size:13px}
.tog button,.gen{margin-top:4px;border:1px solid var(--line);background:#fff;border-radius:8px;padding:5px 9px;cursor:pointer;font:inherit;font-size:13px;text-align:left}
.gen{width:100%;margin-top:12px}
h3{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--mute);margin:16px 0 6px}
.sech{display:flex;justify-content:space-between;width:100%;border:0;background:none;padding:5px 4px;font:inherit;font-weight:600;cursor:pointer;border-radius:6px;color:var(--ink)}
.sech:hover{background:var(--bg)}
.sech b{font-weight:500;color:var(--mute);font-size:12px}
.secl{display:none;padding:2px 0 6px 6px}
.secl.open{display:block}
a.term{display:flex;gap:6px;align-items:baseline;padding:2px 6px;border-radius:6px;color:var(--ink);text-decoration:none;font-size:13px;border-left:3px solid transparent}
a.term:hover{background:var(--bg)}
a.term.sel{background:#fde8dd}
a.term i{font-style:normal;color:var(--mute);width:12px;display:inline-block}
a.term small{color:var(--mute);font-size:11px}
.r-ok{border-left-color:var(--ok)!important}
.r-note{border-left-color:var(--note)!important}
.legend .lg{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--mute);margin:3px 0}
.sw{width:22px;height:13px;border:1.5px solid #8a94a6;border-radius:4px;flex:none}
.ln{width:22px;height:0;flex:none}
#panel .empty{color:var(--mute);padding:30px 6px;line-height:1.6}
.kind{font-size:12px;color:var(--mute)}
#panel h2{font-size:18px;margin:2px 0 4px;word-break:break-word}
.st{font-size:11px;font-weight:600;padding:2px 7px;border-radius:10px;vertical-align:middle}
.st.stable{background:#e3f6ea;color:#0b7a3b}
.st.testing{background:#fff1d6;color:#a35a00;border:1px dashed #d99a2b}
.st.unstable{background:#fde7e7;color:#a12626}
.lbls{color:var(--mute);font-size:13px}
.cm{margin:8px 0 10px;line-height:1.55}
.mute{color:var(--mute)}
.sm{font-size:12px}
table.kv{border-collapse:collapse;width:100%;margin:6px 0;font-size:13px}
table.kv th{text-align:left;vertical-align:top;color:var(--mute);font-weight:500;padding:4px 10px 4px 0;white-space:nowrap;width:1%}
table.kv td{padding:4px 0;border-bottom:1px solid var(--bg)}
a.lk{color:#2357c6;text-decoration:none;border-bottom:2px solid transparent}
a.lk:hover{text-decoration:underline}
a.lk.r-ok{border-bottom-color:var(--ok)}
a.lk.r-note{border-bottom-color:var(--note)}
details{margin:8px 0;font-size:12px}
details summary{cursor:pointer;color:var(--mute)}
table.facts{border-collapse:collapse;margin-top:6px}
table.facts th{text-align:left;font-weight:500;color:var(--mute);padding:2px 8px 2px 0;vertical-align:top;white-space:nowrap}
table.facts td{padding:2px 0;word-break:break-word}
.notes h3{margin-top:18px}
.note{border:1px solid var(--line);border-left:4px solid var(--note);border-radius:8px;padding:7px 9px;margin:6px 0;background:#fff}
.note.k-ok{border-left-color:var(--ok)}
.note.k-remove{border-left-color:#d92d20}
.note.k-question{border-left-color:#f79009}
.nh{display:flex;gap:8px;align-items:center;font-size:12px}
.nh span{color:var(--mute)}
.nh .x{margin-left:auto;border:0;background:none;color:var(--mute);cursor:pointer;font-size:16px;line-height:1}
.nt{margin-top:4px;white-space:pre-wrap}
.reply{margin-top:6px;padding:6px 8px;background:#f1f4fb;border-radius:6px;font-size:13px;white-space:pre-wrap}
.form{position:sticky;bottom:-12px;background:var(--card);padding:10px 0 12px;border-top:1px solid var(--line);margin-top:10px}
.form textarea{width:100%;min-height:74px;padding:8px;border:1px solid var(--line);border-radius:8px;font:inherit;resize:vertical}
.btns{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-top:6px}
.btns button{border:1px solid var(--line);background:#fff;border-radius:8px;padding:7px 4px;cursor:pointer;font:inherit;font-size:13px}
.btns button:hover{background:var(--bg)}
.btns .b-ok{border-color:#9bd8b4}
.ferr{color:var(--acc);font-size:12px;min-height:16px;margin-top:4px}
.vgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}
.vcard{background:#fff;border:1px solid var(--line);border-radius:10px;padding:12px}
.vh{font-weight:600;margin-bottom:6px}
.vh small{color:var(--mute);font-weight:400}
.chips{display:flex;flex-wrap:wrap;gap:5px}
a.chip{display:inline-block;padding:3px 9px;border-radius:12px;background:var(--bg);color:var(--ink);text-decoration:none;font-size:13px;border:1px solid var(--line)}
a.chip small{color:var(--mute)}
a.chip.d1{margin-left:14px;background:#fff}
a.chip.d2{margin-left:28px;background:#fff}
a.chip.sel{border-color:var(--acc);background:#fde8dd}
a.chip.r-ok{box-shadow:inset 0 -3px 0 var(--ok)}
a.chip.r-note{box-shadow:inset 0 -3px 0 var(--note)}
.ngroup{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin:10px 0;max-width:820px}
.ngh{font-weight:600}
</style></head><body>
<header><h1>Tangology · ontology review</h1><span class="ver" id="ver"></span>
<div class="tabs"><button data-tab="graph" class="on">Graph</button><button data-tab="vocab">Value lists</button><button data-tab="example">Example recording</button><button data-tab="notes">Notes <span id="ncount"></span></button></div>
<div class="prog"><span id="progt"></span><div class="bar"><i id="progb"></i></div></div></header>
<main>
<aside id="left">
<input id="q" placeholder="Search terms…" autocomplete="off"><div id="hits"></div>
<div class="tog"><label><input type="checkbox" id="tReused" checked> Music Ontology links</label><label><input type="checkbox" id="tLabels" checked> Arrow names</label><button id="relayout">↻ Re-arrange the graph</button></div>
<h3>Sections of tgo.ttl</h3><div id="secs"></div>
<button class="gen" id="general">✎ Note about the whole ontology</button>
<h3>Legend</h3><div class="legend">
<div class="lg"><span class="sw" style="background:#fff3e0;border-color:#e8890c"></span>new in Tangology (tgo:)</div>
<div class="lg"><span class="sw" style="background:#e7eefc;border-color:#2f6bd8"></span>reused from the Music Ontology (mo:)</div>
<div class="lg"><span class="sw" style="background:#f0f2f5"></span>other standard vocabularies</div>
<div class="lg"><span class="sw" style="border-style:dashed"></span>dashed: “testing”, waits on an open decision</div>
<div class="lg"><span class="ln" style="border-top:2px solid #e8890c"></span>tgo property, from → to</div>
<div class="lg"><span class="ln" style="border-top:2px dotted #7f9fdc"></span>Music Ontology property it builds on</div>
<div class="lg"><span class="ln" style="border-top:2px solid #8a94a6"></span>hollow arrow: “is a kind of”</div>
<div class="lg"><span class="sw" style="border-color:#12a150;border-width:3px"></span>you marked it 👍</div>
<div class="lg"><span class="sw" style="border-color:#7a4cf0;border-width:3px"></span>you left a note</div>
</div>
</aside>
<section id="center">
<div class="view on" id="vGraph"><div id="cy"></div><div class="hint">Click a box (a class) or an arrow (a property) · drag boxes · scroll to zoom · Esc clears</div></div>
<div class="view" id="vVocab"></div>
<div class="view" id="vExample"><div id="cyx"></div><div class="hint">ontology/examples.ttl: Tanturi’s “La cumparsita”, 1940-11-18, as data in this model</div></div>
<div class="view" id="vNotes"></div>
<div id="nolib">Could not load the graph library from unpkg.com: check the internet connection, then reload.</div>
</section>
<aside id="right"><div id="panel"></div></aside>
</main>
<script>
var BOOT=/*BOOT*/null;
var M=null,N=[],cy=null,cyx=null,SEL=null,TAB="graph",OPEN={};
function $(id){return document.getElementById(id)}
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]})}
function api(url,body){return fetch(url,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{}).then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||("HTTP "+r.status));return j})})}
var KN={ok:"👍 looks right",change:"✏️ change",question:"❓ question",remove:"🗑 remove"};
var ICON={"class":"▢",object:"→",datatype:"•",scheme:"▦",concept:"◦"};
var KINDNAME={"class":"class",object:"property (links two things)",datatype:"attribute (a value: text, number, date)",scheme:"value list",concept:"value in a list",other:"term"};
var COL={tgo:["#fff3e0","#e8890c"],mo:["#e7eefc","#2f6bd8"],other:["#f0f2f5","#8a94a6"]};
function nsOf(id){var p=String(id).split(":")[0];return p==="tgo"?"tgo":(p==="mo"?"mo":"other")}
function notesOf(id){return N.filter(function(n){return n.term===id})}
function rstat(id){var ns=notesOf(id);if(!ns.length)return "";for(var i=0;i<ns.length;i++)if(ns[i].kind!=="ok")return "note";return "ok"}
function short(id){return id.indexOf("tgo:")===0?id.slice(4):id}
function link(id){var x=M.example.info[id],name=x&&!M.terms[id]&&id.indexOf("_:")===0?x.name+" ("+(x.types[0]||"node")+")":id;return '<a href="#" data-go="'+esc(id)+'" class="lk r-'+rstat(id)+'" title="'+esc(id)+'">'+esc(name)+'</a>'}
function links(a){return a&&a.length?a.map(link).join(", "):""}
function row(k,v){return v?'<tr><th>'+k+'</th><td>'+v+'</td></tr>':""}
function when(at){return esc(String(at||"").replace("T"," ").slice(0,16))}

var STYLE=[
 {selector:"node",style:{"label":"data(label)","shape":"round-rectangle","width":"label","height":"label","padding":"9px","font-size":12,"text-valign":"center","text-halign":"center","text-wrap":"wrap","text-max-width":160,"background-color":"data(bg)","border-color":"data(bd)","border-width":1.5,"color":"#1b2333"}},
 {selector:"node.tgo",style:{"font-weight":600,"font-size":13}},
 {selector:"node.vocab",style:{"shape":"ellipse","font-size":10,"padding":"5px"}},
 {selector:"node[status = 'testing']",style:{"border-style":"dashed","border-width":2}},
 {selector:"node[review = 'ok']",style:{"border-color":"#12a150","border-width":3.5}},
 {selector:"node[review = 'note']",style:{"border-color":"#7a4cf0","border-width":3.5}},
 {selector:"edge",style:{"curve-style":"bezier","width":1.4,"line-color":"#b3bccb","target-arrow-color":"#b3bccb","target-arrow-shape":"triangle","arrow-scale":0.9,"font-size":10,"color":"#4a5468","text-rotation":"autorotate","text-background-color":"#f5f6f8","text-background-opacity":0.9,"text-background-padding":"2px"}},
 {selector:"edge.labels",style:{"label":"data(label)"}},
 {selector:"edge.prop",style:{"line-color":"#e8890c","target-arrow-color":"#e8890c","width":1.8}},
 {selector:"edge.reused",style:{"line-style":"dotted","line-color":"#7f9fdc","target-arrow-color":"#7f9fdc"}},
 {selector:"edge.sub",style:{"target-arrow-fill":"hollow","line-color":"#8a94a6","target-arrow-color":"#8a94a6","width":1.6,"arrow-scale":1.4}},
 {selector:"edge[status = 'testing']",style:{"line-style":"dashed"}},
 {selector:"edge[review = 'ok']",style:{"line-color":"#12a150","target-arrow-color":"#12a150","width":2.6}},
 {selector:"edge[review = 'note']",style:{"line-color":"#7a4cf0","target-arrow-color":"#7a4cf0","width":2.6}},
 {selector:".faded",style:{"opacity":0.12}},
 {selector:"node.hl",style:{"border-color":"#d9480f","border-width":4}},
 {selector:"edge.hl",style:{"width":3.4,"line-color":"#d9480f","target-arrow-color":"#d9480f","color":"#d9480f","z-index":10}},
 {selector:".hidden",style:{"display":"none"}}
];
var LAYOUT={name:"cose",animate:false,randomize:true,nodeDimensionsIncludeLabels:true,nodeRepulsion:function(){return 700000},nodeOverlap:40,idealEdgeLength:function(){return 140},edgeElasticity:function(){return 100},nestingFactor:5,gravity:60,numIter:3000,initialTemp:300,coolingFactor:0.97,minTemp:1,componentSpacing:100,padding:30};

function nodeEl(id,label,status,extra){var c=COL[nsOf(id)];return {group:"nodes",data:{id:id,label:label,status:status||"",review:rstat(id),bg:c[0],bd:c[1]},classes:nsOf(id)+(extra?" "+extra:"")}}
function buildGraph(){
  var els=[];
  M.schema.nodes.forEach(function(n){var t=M.terms[n.id]||{};els.push(nodeEl(n.id,n.label,t.status))});
  M.schema.edges.forEach(function(e,i){els.push({group:"edges",data:{id:"e"+i,source:e.source,target:e.target,label:e.label||"",term:e.term||"",status:e.status||"",review:e.term?rstat(e.term):""},classes:e.kind})});
  cy=cytoscape({container:$("cy"),elements:els,style:STYLE,wheelSensitivity:0.3,minZoom:0.12,maxZoom:3});
  var saved=null;try{saved=JSON.parse(localStorage.getItem("tgo-pos")||"null")}catch(x){}
  if(saved&&cy.nodes().every(function(n){return saved[n.id()]})){cy.nodes().forEach(function(n){n.position(saved[n.id()])});cy.fit(undefined,30)}
  else{var l=cy.layout(LAYOUT);l.one("layoutstop",savePos);l.run()}
  cy.on("dragfree","node",savePos);
  cy.on("tap","node",function(e){select(e.target.id(),true)});
  cy.on("tap","edge",function(e){var t=e.target.data("term");if(t)select(t,true)});
  cy.on("tap",function(e){if(e.target===cy)clearHL(cy)});
  applyToggles();
}
function savePos(){if(!cy)return;var p={};cy.nodes().forEach(function(n){p[n.id()]=n.position()});try{localStorage.setItem("tgo-pos",JSON.stringify(p))}catch(x){}}
function applyToggles(){
  if(!cy)return;
  cy.edges(".reused").toggleClass("hidden",!$("tReused").checked);
  cy.edges().toggleClass("labels",$("tLabels").checked);
  cy.nodes().forEach(function(n){n.toggleClass("hidden",!n.hasClass("tgo")&&n.connectedEdges().not(".hidden").length===0)});
}
function buildExample(){
  var els=[];
  M.example.nodes.forEach(function(n){els.push(nodeEl(n.id,n.label+(n.type&&!n.vocab?"\n"+n.type:""),"",n.vocab?"vocab":""));var c=COL[n.vocab?"other":nsOf(n.type||n.id)];els[els.length-1].data.bg=c[0];els[els.length-1].data.bd=c[1]});
  M.example.edges.forEach(function(e,i){els.push({group:"edges",data:{id:"x"+i,source:e.source,target:e.target,label:e.label,term:e.label,status:"",review:rstat(e.label)},classes:(nsOf(e.label)==="tgo"?"prop":"reused")+" labels"})});
  cyx=cytoscape({container:$("cyx"),elements:els,style:STYLE,wheelSensitivity:0.3,minZoom:0.12,maxZoom:3});
  cyx.layout(LAYOUT).run();
  cyx.on("tap","node",function(e){select(e.target.id(),true)});
  cyx.on("tap","edge",function(e){select(e.target.data("term"),true)});
  cyx.on("tap",function(e){if(e.target===cyx)clearHL(cyx)});
}
function clearHL(c){if(c)c.elements().removeClass("faded hl")}
function highlight(id,fit,instant){
  var c=TAB==="example"?cyx:cy;if(!c)return;clearHL(c);
  var eles=c.collection(),n=c.getElementById(id);
  if(n.length){eles=n.closedNeighborhood();n.addClass("hl")}
  var es=c.edges().filter(function(e){return e.data("term")===id});
  if(es.length){es.addClass("hl");eles=eles.union(es).union(es.connectedNodes())}
  var t=M.terms[id];
  if(!eles.length&&t&&t.domain&&t.domain.length){t.domain.forEach(function(d){var x=c.getElementById(d);if(x.length){x.addClass("hl");eles=eles.union(x)}});if(!eles.length){var th=c.getElementById("owl:Thing");if(th.length){th.addClass("hl");eles=eles.union(th)}}}
  if(!eles.length)return;
  c.elements().not(eles).addClass("faded");
  if(fit)zoomTo(c,eles,90,instant);
}
function zoomTo(c,eles,pad,instant){c.maxZoom(1.3);if(instant){c.fit(eles,pad);c.maxZoom(3)}else c.animate({fit:{eles:eles,padding:pad},duration:350,complete:function(){c.maxZoom(3)}})}
function hlSection(i){
  if(!cy)return;var ids=new Set(M.sections[i].terms);clearHL(cy);
  var eles=cy.nodes().filter(function(n){return ids.has(n.id())}).union(cy.edges().filter(function(e){return ids.has(e.data("term"))}));
  M.sections[i].terms.forEach(function(t){var x=M.terms[t];if(x&&x.kind==="datatype")(x.domain.length?x.domain:["owl:Thing"]).forEach(function(d){eles=eles.union(cy.getElementById(d))})});
  eles=eles.union(eles.connectedNodes());if(!eles.length)return;
  cy.elements().not(eles).addClass("faded");eles.filter("node").filter(function(n){return ids.has(n.id())}).addClass("hl");
  zoomTo(cy,eles,60,false);
}

function renderLeft(){
  var h="";
  M.sections.forEach(function(s,i){
    var done=s.terms.filter(function(t){return notesOf(t).length}).length;
    h+='<div class="sec"><button class="sech" data-sec="'+i+'"><span>'+esc(s.name)+'</span><b>'+done+' / '+s.terms.length+'</b></button><div class="secl'+(OPEN[i]?" open":"")+'">';
    s.terms.forEach(function(t){var x=M.terms[t];h+='<a href="#" class="term r-'+rstat(t)+(t===SEL?" sel":"")+'" data-go="'+esc(t)+'"><i>'+(ICON[x.kind]||"")+'</i><span>'+esc(short(t))+'</span>'+(x.status==="testing"?'<small>testing</small>':'')+'</a>'});
    h+='</div></div>';
  });
  $("secs").innerHTML=h;
}
function progress(){var d=M.reviewable.filter(function(t){return notesOf(t).length}).length;$("progt").textContent="Reviewed "+d+" of "+M.reviewable.length;$("progb").style.width=(100*d/Math.max(1,M.reviewable.length))+"%";$("ncount").textContent=N.length?"("+N.length+")":""}

function renderPanel(){
  var id=SEL,h="";
  if(!id){$("panel").innerHTML='<div class="empty"><b>How to review</b><br>Click a box (a class) or an arrow (a property) in the graph, or a term on the left.<br><br>Each term shows its definition, what it connects, and a box for your note:<br>👍 looks right · ✏️ change · ❓ question · 🗑 remove.<br><br>Your notes are saved as you go (data/review/ontology_notes.jsonl); I read them, revise tgo.ttl and answer under each note.<br><br>'+M.reviewable.length+' terms to review, in '+M.sections.length+' sections.</div>';return}
  var t=M.terms[id],x=M.example.info[id];
  if(id==="*"){h='<div class="kind">the whole ontology</div><h2>'+esc(M.header.title)+'</h2><p class="cm">'+esc(M.header.description)+'</p><p class="mute sm">Version '+esc(M.header.version)+' · '+M.reviewable.length+' terms to review</p>'}
  else if(t){
    h+='<div class="kind">'+esc(KINDNAME[t.kind]||t.kind)+(t.external?' · reused from '+esc(id.split(":")[0]):' · new in tgo')+(t.section?' · '+esc(t.section):'')+'</div>';
    h+='<h2>'+esc(id)+(t.status?' <span class="st '+esc(t.status)+'">'+esc(t.status)+'</span>':'')+'</h2>';
    if(t.labels.length)h+='<div class="lbls">'+t.labels.map(esc).join(" · ")+'</div>';
    if(t.comment)h+='<p class="cm">'+esc(t.comment)+'</p>';
    h+='<table class="kv">';
    if(t.kind==="class"){
      h+=row("Kind of",links(t.super));
      h+=row("Kinds",links(Object.keys(M.terms).filter(function(k){var y=M.terms[k];return y.kind==="class"&&y.super.indexOf(id)>=0})));
      var out=M.schema.edges.filter(function(e){return e.source===id&&e.kind!=="sub"}),inn=M.schema.edges.filter(function(e){return e.target===id&&e.kind!=="sub"});
      h+=row("Links out",out.map(function(e){return link(e.term)+" → "+link(e.target)}).join("<br>"));
      h+=row("Links in",inn.map(function(e){return link(e.source)+" → "+link(e.term)}).join("<br>"));
      var anc=[],stack=t.super.slice();while(stack.length){var s0=stack.shift();if(anc.indexOf(s0)<0&&M.terms[s0]){anc.push(s0);stack=stack.concat(M.terms[s0].super)}}
      var via=function(e,k){return ' <span class="mute sm">via '+esc(e[k])+'</span>'};
      h+=row("Inherited out",M.schema.edges.filter(function(e){return anc.indexOf(e.source)>=0&&e.kind!=="sub"}).map(function(e){return link(e.term)+" → "+link(e.target)+via(e,"source")}).join("<br>"));
      h+=row("Inherited in",M.schema.edges.filter(function(e){return anc.indexOf(e.target)>=0&&e.kind!=="sub"}).map(function(e){return link(e.source)+" → "+link(e.term)+via(e,"target")}).join("<br>"));
      h+=row("Attributes",(t.attrs||[]).map(function(a){var y=M.terms[a];return link(a)+(y&&y.range.length?' <span class="mute sm">'+esc(y.range.join(", "))+'</span>':'')}).join("<br>"));
    } else if(t.kind==="object"||t.kind==="datatype"){
      var der=function(k){return t.derived.indexOf(k)>=0?' <span class="mute sm">(from the inverse)</span>':''};
      h+=row("From",(links(t.domain)||'<span class="mute">anything</span>')+der("domain"));
      h+=row("To",t.kind==="datatype"?esc(t.range.join(", ")||"any value"):(links(t.range)||'<span class="mute">anything</span>')+der("range"));
      h+=row("Kind of",links(t.super));
      h+=row("Narrower",links(Object.keys(M.terms).filter(function(k){var y=M.terms[k];return (y.kind==="object"||y.kind==="datatype")&&y.super.indexOf(id)>=0})));
      h+=row("Inverse",links(t.inverse));
      h+=row("Shortcut for",t.chain?esc(t.chain):"");
      h+=row("How many",t.functional?"at most one":"");
    } else if(t.kind==="concept"){
      h+=row("In",links(t.scheme));h+=row("Broader",links(t.broader));
      h+=row("Narrower",links(Object.keys(M.terms).filter(function(k){return M.terms[k].broader.indexOf(id)>=0})));
      h+=row("Also written",t.altLabels.map(esc).join(" · "));
    } else if(t.kind==="scheme"){
      var vs=M.vocab.filter(function(v){return v.id===id})[0];
      h+=row("Values",vs?vs.items.map(function(it){return link(it[0])}).join(", "):"");
    }
    h+='</table>';
    if(t.facts.length)h+='<details><summary>All statements in tgo.ttl ('+t.facts.length+')</summary><table class="facts">'+t.facts.map(function(f){return '<tr><th>'+esc(f[0])+'</th><td>'+(f[2]&&M.terms[f[2]]?link(f[2]):esc(f[1]))+'</td></tr>'}).join("")+'</table></details>';
  } else if(x){
    h+='<div class="kind">example data (ontology/examples.ttl)</div><h2>'+esc(x.name)+'</h2><p class="mute sm">'+esc(id)+'</p><table class="kv">';
    h+=row("Is a",links(x.types));
    x.facts.forEach(function(f){h+=row(link(f[0]),esc(f[1]))});
    h+=row("Links out",M.example.edges.filter(function(e){return e.source===id}).map(function(e){return link(e.label)+" → "+link(e.target)}).join("<br>"));
    h+=row("Links in",M.example.edges.filter(function(e){return e.target===id}).map(function(e){return link(e.source)+" → "+link(e.label)}).join("<br>"));
    h+='</table>';
  } else {h='<h2>'+esc(id)+'</h2><p class="mute">Not in the ontology any more (renamed or removed); your notes on it are kept below.</p>'}
  var ns=notesOf(id);
  h+='<div class="notes"><h3>Notes</h3>'+(ns.length?"":'<p class="mute sm">None yet.</p>');
  ns.forEach(function(n){h+=noteHtml(n,true)});
  h+='</div><div class="form"><textarea id="ntext" placeholder="What should change, or what is unclear? e.g. “call it Ensemble: not every group is an orchestra”"></textarea><div class="btns"><button data-kind="ok" class="b-ok">👍 Looks right</button><button data-kind="change">✏️ Change</button><button data-kind="question">❓ Question</button><button data-kind="remove">🗑 Remove</button></div><div class="ferr" id="ferr"></div></div>';
  $("panel").innerHTML=h;
}
function noteHtml(n,undo){return '<div class="note k-'+n.kind+'"><div class="nh"><b>'+KN[n.kind]+'</b><span>'+when(n.at)+'</span>'+(undo?'<button class="x" data-undo="'+esc(n.id)+'" title="Take this note back">×</button>':'')+'</div>'+(n.text?'<div class="nt">'+esc(n.text)+'</div>':'')+(n.replies||[]).map(function(r){return '<div class="reply"><b>Claude'+(r.status?' · '+esc(r.status):'')+'</b> '+esc(r.text)+'</div>'}).join("")+'</div>'}

function renderVocab(){
  var h='<p class="mute">Fixed lists of values the data uses. Click a value to read it or leave a note; indented values are narrower ones (“milonga candombe” under “milonga”).</p><div class="vgrid">';
  M.vocab.forEach(function(s){
    h+='<div class="vcard"><div class="vh">'+link(s.id)+' <small>'+s.items.length+' values</small></div><div class="chips">';
    s.items.forEach(function(it){var t=M.terms[it[0]];h+='<a href="#" data-go="'+esc(it[0])+'" class="chip d'+Math.min(it[1],2)+' r-'+rstat(it[0])+(it[0]===SEL?" sel":"")+'" title="'+esc(it[0])+'">'+esc(t?t.label:it[0])+(t&&t.altLabels.length?'<small> +'+t.altLabels.length+'</small>':'')+'</a>'});
    h+='</div></div>';
  });
  $("vVocab").innerHTML=h+'</div>';
}
function renderNotes(){
  var h='<h2>All notes</h2><p class="mute">Saved in data/review/ontology_notes.jsonl. I answer under each note when I revise the ontology.</p>';
  if(!N.length)h+='<p>No notes yet.</p>';
  var by={},order=[];N.forEach(function(n){if(!by[n.term]){by[n.term]=[];order.push(n.term)}by[n.term].push(n)});
  order.forEach(function(t){h+='<div class="ngroup"><div class="ngh">'+(t==="*"?'<a href="#" class="lk" data-go="*">The whole ontology</a>':link(t))+'</div>'+by[t].map(function(n){return noteHtml(n,false)}).join("")+'</div>'});
  $("vNotes").innerHTML=h;
}

function select(id,fromGraph,instant){SEL=id;renderPanel();renderLeft();if(TAB==="graph"||TAB==="example")highlight(id,!fromGraph,instant);if(TAB==="vocab")renderVocab();sethash()}
function sethash(){try{history.replaceState(null,"","#"+TAB+(SEL?"/"+encodeURIComponent(SEL):""))}catch(x){}}
function show(tab){
  TAB=tab;
  document.querySelectorAll(".tabs button").forEach(function(b){b.classList.toggle("on",b.dataset.tab===tab)});
  ["graph","vocab","example","notes"].forEach(function(v){$("v"+v.charAt(0).toUpperCase()+v.slice(1)).classList.toggle("on",v===tab)});
  if(tab==="graph"&&cy)cy.resize();
  if(tab==="example"&&typeof cytoscape!=="undefined"){if(!cyx)buildExample();else cyx.resize()}
  if(tab==="vocab")renderVocab();
  if(tab==="notes")renderNotes();
  if(SEL&&(tab==="graph"||tab==="example"))highlight(SEL,false);
  sethash();
}
function restyle(){[cy,cyx].forEach(function(c){if(!c)return;c.nodes().forEach(function(n){n.data("review",rstat(n.id()))});c.edges().forEach(function(e){var t=e.data("term");e.data("review",t?rstat(t):"")})})}
function refresh(){renderPanel();renderLeft();progress();restyle();if(TAB==="notes")renderNotes();if(TAB==="vocab")renderVocab()}
function sendNote(kind){
  if(!SEL)return;var txt=$("ntext").value.trim();
  if(kind!=="ok"&&!txt){$("ferr").textContent="Write a few words first.";$("ntext").focus();return}
  api("/api/note",{term:SEL,kind:kind,text:txt}).then(function(ns){N=ns;refresh()}).catch(function(e){$("ferr").textContent="Not saved: "+e.message});
}
function undo(id){if(!confirm("Take this note back?"))return;api("/api/undo",{id:id}).then(function(ns){N=ns;refresh()})}

document.addEventListener("click",function(e){
  var a=e.target.closest("[data-go]");if(a){e.preventDefault();select(a.dataset.go,false);return}
  var s=e.target.closest("[data-sec]");if(s){var i=+s.dataset.sec;OPEN[i]=!OPEN[i];renderLeft();if(OPEN[i]&&TAB==="graph")hlSection(i);return}
  var t=e.target.closest("[data-tab]");if(t){show(t.dataset.tab);return}
  var k=e.target.closest("[data-kind]");if(k){sendNote(k.dataset.kind);return}
  var u=e.target.closest("[data-undo]");if(u){undo(u.dataset.undo);return}
});
document.addEventListener("keydown",function(e){if(e.key==="Escape"){clearHL(cy);clearHL(cyx)}});
$("q").addEventListener("input",function(){
  var q=this.value.trim().toLowerCase();if(!q){$("hits").innerHTML="";return}
  var hits=Object.keys(M.terms).filter(function(k){var t=M.terms[k];return (k+" "+t.label+" "+t.labels.join(" ")+" "+t.altLabels.join(" ")).toLowerCase().indexOf(q)>=0}).slice(0,40);
  $("hits").innerHTML=hits.map(function(k){return '<a href="#" class="term r-'+rstat(k)+'" data-go="'+esc(k)+'"><i>'+(ICON[M.terms[k].kind]||"")+'</i><span>'+esc(k)+'</span></a>'}).join("")||'<div class="mute sm">No match.</div>';
});
$("tReused").onchange=applyToggles;$("tLabels").onchange=applyToggles;
$("relayout").onclick=function(){if(!cy)return;var l=cy.layout(LAYOUT);l.one("layoutstop",savePos);l.run()};
$("general").onclick=function(){select("*",false)};
function start(model,notes){
  M=model;N=notes;
  $("ver").textContent="tgo.ttl v"+M.header.version+" · changed "+M.changed;
  renderLeft();progress();renderPanel();
  if(typeof cytoscape==="undefined"){$("nolib").style.display="block";return}
  buildGraph();
  var h=decodeURIComponent(location.hash.slice(1)),i=h.indexOf("/"),tab=i<0?h:h.slice(0,i),id=i<0?"":h.slice(i+1);
  if(["graph","vocab","example","notes"].indexOf(tab)>0)show(tab);
  if(id)select(id,false,true);
}
function fail(msg){$("panel").innerHTML='<div class="ferr">Could not load the ontology: '+esc(msg)+'</div>'}
if(BOOT&&BOOT.error)fail(BOOT.error);
else if(BOOT)start(BOOT.model,BOOT.notes);
else Promise.all([api("/api/model"),api("/api/notes")]).then(function(r){start(r[0],r[1])}).catch(function(e){fail(e.message)});
</script></body></html>"""


def main() -> None:
    global NOTES
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--notes", type=Path, help="notes file (default data/review/ontology_notes.jsonl)")
    ap.add_argument("--no-open", action="store_true", help="don't open a browser")
    args = ap.parse_args()
    if args.notes:
        NOTES = args.notes
    model()  # fail early on a broken tgo.ttl
    url = f"http://localhost:{args.port}"
    print(f"Ontology review on {url}  (notes: {NOTES})  Ctrl+C to stop", flush=True)
    if not args.no_open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
