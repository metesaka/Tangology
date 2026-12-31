"""The knowledge graph in the Tangology ontology (ontology/tgo.ttl), in an Oxigraph store you can
query with SPARQL.

    python -m tangology.graph load ontology/examples.ttl   # RDF files + ontology -> data/graph/store
    python -m tangology.graph query queries/q01-discepolo-lyrics.rq   # or the query text itself
    python -m tangology.graph serve                        # query page on http://localhost:8767

Example questions live in queries/*.rq; prefixes (tgo:, mo:, agent:, work:, rec: ...) are added for you.

Named graphs, which the query page and `query` read as one, all but "outside":
    urn:tango-ontology/graph/music      agents, memberships, works, recordings, releases
    urn:tango-ontology/graph/attested   every source's own date for a recording
    urn:tango-ontology/graph/archive    a personal archive's audio files and their recordings
    urn:tango-ontology/graph/outside    works and recordings outside tango
    urn:tango-ontology/graph/ontology   tgo.ttl
    urn:tango-ontology/graph/mo         the Music Ontology (labels of the reused terms)
Use GRAPH <urn:tango-ontology/graph/outside> { ... } to look there (FROM does not reach it).
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"  # local, not in the repository
GRAPH_DIR = DATA / "graph"
STORE = GRAPH_DIR / "store"
TTL = ROOT / "ontology" / "tgo.ttl"

BASE = "urn:tango-ontology/"
TGO = BASE + "ontology#"
GRAPHS = {k: BASE + "graph/" + k for k in ("music", "attested", "archive", "outside", "ontology", "mo")}
DEFAULT_GRAPHS = [v for k, v in GRAPHS.items() if k != "outside"]  # what a query sees without FROM / GRAPH
PREFIXES = {
    "tgo": TGO, "mo": "http://purl.org/ontology/mo/", "event": "http://purl.org/NET/c4dm/event.owl#",
    "time": "http://www.w3.org/2006/time#", "foaf": "http://xmlns.com/foaf/0.1/", "dcterms": "http://purl.org/dc/terms/",
    "skos": "http://www.w3.org/2004/02/skos/core#", "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#", "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "xsd": "http://www.w3.org/2001/XMLSchema#", "owl": "http://www.w3.org/2002/07/owl#",
    "agent": BASE + "agent/", "work": BASE + "work/", "rec": BASE + "recording/", "release": BASE + "release/",
    "track": BASE + "track/", "file": BASE + "file/", "coll": BASE + "collection/", "place": BASE + "place/",
    "label": BASE + "label/",
}
