# Example queries

SPARQL for the competency questions in `docs/competency-questions.md`. Many ask about particular people and
recordings of the full graph, which is not published; on the example recording most give no rows. Setup: see the
main README.

- Run one: `python -m tangology.graph query queries/q04-di-sarli-rufino-valses.rq` (add `--csv` for all rows).
- Or open the query page: `python -m tangology.graph serve` (lists these files; Ctrl+Enter runs the editor).
- Prefixes are added for you: `tgo: mo: event: time: foaf: dcterms: skos: rdfs: xsd:` and the data ones
  `agent: work: rec: release: track: file: label: place:` (e.g. `agent:181` is Carlos Di Sarli).
- Find an id: the search box on the page, or `SELECT ?a WHERE { ?a foaf:name "Carlos Di Sarli" }`.
- All named graphs but `outside` are queried as one; `GRAPH <urn:tango-ontology/graph/attested> { ... }` looks in one.
- Oxigraph gotcha: `GROUP_CONCAT` returns nothing for a group where some rows lack the value (an `OPTIONAL`
  that didn't match); gather the list in its own subquery without `OPTIONAL`, as in q05.
- Shapes to follow: `ontology/examples.ttl` (one recording with everything filled in).
