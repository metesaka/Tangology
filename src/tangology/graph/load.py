"""RDF files + ontology -> data/graph/store: a small graph to try the queries and the query page on."""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

from pyoxigraph import NamedNode, RdfFormat, Store

from tangology.graph import GRAPH_DIR, GRAPHS, STORE, TTL


def main(files: list[Path], replace: bool = False) -> None:
    if STORE.exists() and not replace:
        sys.exit(f"{STORE} exists already: add --replace to build it anew from these files")
    t0 = time.time()
    tmp = GRAPH_DIR / "store.new"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    store = Store(str(tmp))
    for f, graph in [(f, "music") for f in files] + [(TTL, "ontology")]:
        fmt = RdfFormat.from_extension(f.suffix.lstrip(".")) or RdfFormat.TURTLE
        store.load(path=str(f), format=fmt, to_graph=None if fmt.supports_datasets else NamedNode(GRAPHS[graph]))
    store.flush()
    counts = {r["g"].value.rsplit("/", 1)[-1]: int(r["n"].value) for r in store.query(
        "SELECT ?g (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } } GROUP BY ?g")}
    del store
    if STORE.exists():
        shutil.rmtree(STORE)
    tmp.rename(STORE)
    (GRAPH_DIR / "stats.json").write_text(json.dumps(
        {"built": time.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": round(time.time() - t0), "graphs": counts}, indent=1))
    print(f"{sum(counts.values()):,} statements -> {STORE}")
