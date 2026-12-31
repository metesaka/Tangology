"""Running SPARQL on the store, shared by the CLI (python -m tangology.graph query) and the query page."""

from __future__ import annotations

import threading
import unicodedata
import re

import pyoxigraph as ox

from tangology.graph import BASE, DEFAULT_GRAPHS, PREFIXES, STORE

XSD_STRING = "http://www.w3.org/2001/XMLSchema#string"
LABEL_PREDICATES = ("http://www.w3.org/2000/01/rdf-schema#label", "http://xmlns.com/foaf/0.1/name",
                    "http://www.w3.org/2004/02/skos/core#prefLabel", "http://purl.org/dc/terms/title")
SEARCH_KINDS = ("agent/", "work/", "recording/", "release/", "label/", "place/", "collection/")
DEFAULT = [ox.NamedNode(g) for g in DEFAULT_GRAPHS]  # every graph but "outside", read as one


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s)).strip()


class Graph:
    """The read-only store, reopened when a new load replaces it."""

    def __init__(self):
        self._lock = threading.Lock()
        self._key = None
        self._store = None
        self._index = None

    @property
    def store(self) -> ox.Store:
        st = STORE.stat()
        key = (st.st_ino, st.st_mtime_ns)
        with self._lock:
            if key != self._key:
                self._store, self._key, self._index = ox.Store.read_only(str(STORE)), key, None
            return self._store

    def query(self, q: str):
        return self.store.query(q, prefixes=PREFIXES, default_graph=DEFAULT)

    def run(self, q: str, limit: int = 2000) -> dict:
        """Run a query; SELECT gives vars + rows of terms, ASK a boolean, CONSTRUCT/DESCRIBE s-p-o rows."""
        res = self.query(q)
        if isinstance(res, ox.QueryBoolean):
            return {"boolean": bool(res)}
        if isinstance(res, ox.QuerySolutions):
            names = [v.value for v in res.variables]
            rows, more = [], False
            for sol in res:
                if len(rows) >= limit:
                    more = True
                    break
                rows.append([term(sol[n]) for n in names])
        else:
            names, rows, more = ["subject", "predicate", "object"], [], False
            for t in res:
                if len(rows) >= limit:
                    more = True
                    break
                rows.append([term(t.subject), term(t.predicate), term(t.object)])
        return {"vars": names, "rows": rows, "more": more}

    def csv(self, q: str) -> bytes:
        res = self.query(q)
        if isinstance(res, ox.QuerySolutions):
            return res.serialize(format=ox.QueryResultsFormat.CSV)
        if isinstance(res, ox.QueryBoolean):
            return f"boolean\r\n{str(bool(res)).lower()}\r\n".encode()
        return "\r\n".join(",".join(csv_cell(x.value) for x in (t.subject, t.predicate, t.object)) for t in res).encode()

    def sparql_json(self, q: str) -> tuple[bytes, str]:
        """Standard SPARQL results (for outside tools pointed at /sparql)."""
        res = self.query(q)
        if isinstance(res, (ox.QuerySolutions, ox.QueryBoolean)):
            return res.serialize(format=ox.QueryResultsFormat.JSON), "application/sparql-results+json"
        return res.serialize(format=ox.RdfFormat.TURTLE), "text/turtle"

    def labels(self, iris) -> dict:
        """IRI -> a human label (rdfs:label, foaf:name, skos:prefLabel or dcterms:title; English first)."""
        out = {}
        st = self.store
        for i in iris:
            best = None
            for p in LABEL_PREDICATES:
                for qd in st.quads_for_pattern(ox.NamedNode(i), ox.NamedNode(p), None, None):
                    o = qd.object
                    if isinstance(o, ox.Literal):
                        rank = 0 if o.language in (None, "en") else 1
                        if best is None or rank < best[0]:
                            best = (rank, o.value)
                if best and best[0] == 0:
                    break
            if best:
                out[i] = best[1]
        return out

    def entity(self, iri: str, cap: int = 60) -> dict:
        """Everything said about one IRI: outgoing statements (fragment nodes like #date unfolded one
        level), and incoming statements grouped by property with counts and a sample."""
        st = self.store
        node = ox.NamedNode(iri)

        def outgoing(n, depth):
            rows = []
            for qd in st.quads_for_pattern(n, None, None, None):
                o = qd.object
                row = {"p": qd.predicate.value, "o": term(o), "g": graph_name(qd.graph_name)}
                if depth and isinstance(o, ox.NamedNode) and "#" in o.value and o.value.split("#")[0] == iri.split("#")[0] \
                        and o.value != iri:
                    row["nested"] = outgoing(o, depth - 1)
                rows.append(row)
                if len(rows) >= 2000:
                    break
            return rows

        out = outgoing(node, 1)
        incoming = {}
        for qd in st.quads_for_pattern(None, None, node, None):
            k = qd.predicate.value
            b = incoming.setdefault(k, {"p": k, "count": 0, "sample": []})
            b["count"] += 1
            if len(b["sample"]) < cap:
                b["sample"].append(term(qd.subject))
        want = {iri} | {r["p"] for r in out} | {b["p"] for b in incoming.values()}
        for r in out:
            want |= iris_in(r)
        for b in incoming.values():
            want |= {t["v"] for t in b["sample"] if t["t"] == "iri"}
        return {"iri": iri, "out": out, "in": sorted(incoming.values(), key=lambda b: -b["count"]),
                "labels": self.labels(want)}

    def search(self, text: str, limit: int = 30) -> list:
        """Agents, works, recordings, releases, labels and places whose name contains the words."""
        self.store
        if self._index is None:
            weight = {}  # how much points at it: recordings for people and works
            for sol in self.query("SELECT ?a (COUNT(*) AS ?n) WHERE { ?x mo:performer|tgo:composer|tgo:lyricist|"
                                  "mo:performance_of ?a } GROUP BY ?a"):
                weight[sol["a"].value] = int(sol["n"].value)
            self._weight = weight
            idx = []
            for p in ("rdfs:label", "foaf:name", "tgo:nameVariant", "tgo:altTitle"):
                for sol in self.query(f"SELECT ?s ?l WHERE {{ ?s {p} ?l }}"):
                    s = sol["s"].value
                    if s.startswith(BASE) and s[len(BASE):].startswith(SEARCH_KINDS) and "#" not in s:
                        idx.append((fold(sol["l"].value), sol["l"].value, s))
            self._index = idx
        words = fold(text).split()
        if not words:
            return []
        hits, phrase = {}, " ".join(words)
        for f, label, s in self._index:
            if all(w in f for w in words):
                kind = s[len(BASE):].split("/")[0]
                # exact name, then starts with the words, then has them as a phrase, then has them anywhere
                fit = 0 if f == phrase else 1 if f.startswith(phrase + " ") else 2 if f" {phrase} " in f" {f} " else 3
                # whole words first, people before works before recordings, then the one more
                # recordings point at ("pugliese": Osvaldo before Beba), the closer fit, the shorter name
                score = (fit == 3, {"agent": 0, "work": 1, "recording": 2}.get(kind, 3), -self._weight.get(s, 0),
                         fit, len(f))
                if s not in hits or score < hits[s][0]:
                    hits[s] = (score, label, kind)
        best = sorted(hits.items(), key=lambda kv: kv[1][0])[:limit]
        labels = self.labels([s for s, _ in best])
        return [{"iri": s, "match": label, "label": labels.get(s, label), "kind": kind} for s, (_, label, kind) in best]


def graph_name(g) -> str | None:
    v = getattr(g, "value", None)
    return v.rsplit("/", 1)[-1] if v else None


def iris_in(row) -> set:
    s = {row["o"]["v"]} if row["o"]["t"] == "iri" else set()
    for r in row.get("nested", ()):
        s |= {r["p"]} | iris_in(r)
    return s


def term(t) -> dict | None:
    if t is None:
        return None
    if isinstance(t, ox.NamedNode):
        return {"t": "iri", "v": t.value}
    if isinstance(t, ox.BlankNode):
        return {"t": "bnode", "v": t.value}
    if isinstance(t, ox.Literal):
        d = {"t": "lit", "v": t.value}
        if t.language:
            d["lang"] = t.language
        elif t.datatype.value != XSD_STRING:
            d["dt"] = t.datatype.value
        return d
    return {"t": "other", "v": str(t)}


def csv_cell(v: str) -> str:
    return '"' + v.replace('"', '""') + '"' if any(c in v for c in ',"\r\n') else v


def short(iri: str) -> str:
    best = None
    for p, ns in PREFIXES.items():
        if iri.startswith(ns) and (best is None or len(ns) > len(PREFIXES[best])):
            best = p
    return f"{best}:{iri[len(PREFIXES[best]):]}" if best else f"<{iri}>"


def table(result: dict, width: int = 48) -> str:
    """A query result as plain text for the terminal."""
    if "boolean" in result:
        return str(result["boolean"]).lower()
    cells = [[("" if c is None else short(c["v"]) if c["t"] == "iri" else c["v"]).replace("\n", " ")[:width]
              for c in row] for row in result["rows"]]
    widths = [max([len(v)] + [len(r[i]) for r in cells]) for i, v in enumerate(result["vars"])]
    line = lambda r: "  ".join(v.ljust(w) for v, w in zip(r, widths)).rstrip()
    out = [line(result["vars"]), line(["-" * w for w in widths])] + [line(r) for r in cells]
    if result["more"]:
        out.append("... more rows (raise --limit)")
    return "\n".join(out)
