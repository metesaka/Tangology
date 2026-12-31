# Tangology

A knowledge graph of everything knowable about Argentine tango.

## Vision

Tango has a small, well-bounded and deeply interconnected body of knowledge: a few
thousand works, tens of thousands of recordings, the orchestras, singers, composers and
lyricists behind them, and the dancers, events and places that keep the music alive.
That knowledge is scattered across discographies, collector sites, liner notes and
people's heads. Tangology aims to bring it together in one curated, open, queryable
database.

## What it will contain

**Music** — works, recordings, orchestras, singers, composers, lyricists, sessions,
releases and transfers, with dates, genres, credits and lyrics.

**Audio** — links between the metadata and real audio files: fingerprints, tempo, key,
transfer quality.

**Dance** — performances on video, connected to the dancers, the recording they danced
to and the event where it happened.

**Events** — festivals, marathons, championships and local milongas, with their DJs,
teachers and venues.

## What it will enable

- Organising and tagging a large tango music archive
- A music player that knows the full story behind every recording
- Audio cleaning, remastering and light editing tools
- Tanda building and milonga planning
- An automatic DJ
- Exploring who danced what, where and when

## Approach

- The data is served as an RDF knowledge graph, built on the
  [Music Ontology](https://github.com/motools/musicontology) and extended for tango,
  with SHACL shapes for validation.
- The main graph holds one curated truth. Where sources disagree, the decision and its
  provenance are kept separately.
- The project is also a place to experiment with storage models — relational, RDF and
  property graph — over the same data.

## Try it

The repository holds the ontology, the example queries and the tools, but no data. One recording
with everything filled in (`ontology/examples.ttl`) is enough to try them. The full graph is not published.

```sh
python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
export PYTHONPATH=src
python -m tangology.graph load ontology/examples.ttl    # the example + the ontology -> data/graph/store
python -m tangology.graph serve                         # query page on http://localhost:8767
python -m pytest tests
python review_ontology.py                               # browse the ontology on http://localhost:8766
```

- `ontology/tgo.ttl` — the ontology, `ontology/examples.ttl` — one recording described with it
- `docs/competency-questions.md` — the questions the model has to answer
- `queries/` — those questions in SPARQL
- `src/tangology/graph/` — load, query and serve a graph

## Data and sources

No dataset, lyrics, article text or audio is in this repository. Source names (tango.info, TodoTango,
MusicBrainz, Wikidata, Discogs and others) say whose identifier or date a statement carries. Their
content belongs to them and is under their own terms; this project is not affiliated with any of them.

## Status

Early stage. Data collection and modelling are under way; no data is published yet.
Identifiers start with `urn:tango-ontology/`, a placeholder: they will change once there is a permanent address.

## License

[MIT](LICENSE), for the code and the ontology.
