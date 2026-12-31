"""The tools on the one recording of ontology/examples.ttl: needs nothing but the repository."""

import re

import pytest

from tangology.graph import ROOT


@pytest.fixture
def g(tmp_path, monkeypatch):
    from tangology.graph import load, query
    monkeypatch.setattr(load, "GRAPH_DIR", tmp_path)
    monkeypatch.setattr(load, "STORE", tmp_path / "store")
    monkeypatch.setattr(query, "STORE", tmp_path / "store")
    load.main([ROOT / "ontology" / "examples.ttl"])
    return query.Graph()


def test_example_answers_a_question(g):
    r = g.run("""SELECT ?leader ?matrix WHERE { ?r dcterms:title|rdfs:label ?l ; tgo:leader/foaf:name ?leader ;
                 mo:recorded_as/tgo:matrixNumber ?matrix }""")["rows"]
    assert [[c["v"] for c in row] for row in r] == [["Ricardo Tanturi", "39643"]]


@pytest.mark.parametrize("path", sorted((ROOT / "queries").glob("*.rq")), ids=lambda p: p.stem)
def test_every_query_parses_and_runs(g, path):
    g.run(path.read_text())


def test_load_keeps_an_existing_store(g):
    from tangology.graph import load
    with pytest.raises(SystemExit):
        load.main([ROOT / "ontology" / "examples.ttl"])


def test_page_has_no_script_from_an_iri():
    """The page puts IRIs into attributes, never into inline handlers (an IRI may hold a quote)."""
    page = (ROOT / "src" / "tangology" / "graph" / "page.html").read_text(encoding="utf-8")
    assert not re.search(r"""on\w+="[^"]*' \+""", page)


def test_page_finds_an_entity_by_any_form_of_its_id():
    """A click sends the full IRI, the address bar often a prefixed name."""
    from tangology.graph import BASE
    from tangology.graph.serve import expand
    assert {expand(x) for x in (BASE + "agent/368", "agent:368", "agent/368", f"<{BASE}agent/368>")} == {BASE + "agent/368"}
    assert expand("http://purl.org/ontology/mo/Track") == "http://purl.org/ontology/mo/Track"
