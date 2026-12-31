# Example queries

The competency questions of `docs/competency-questions.md` in SPARQL. They are written for the full graph, which is
not public: read them as examples of how the ontology is queried. Notes for reading them:

- The files leave out the prefixes, which the tools add: `tgo: mo: event: time: foaf: dcterms: skos: rdfs: xsd:` and the data ones
  `agent: work: rec: release: track: file: label: place:` (e.g. `agent:181` is Carlos Di Sarli).
- All named graphs but `outside` are queried as one; `GRAPH <urn:tango-ontology/graph/attested> { ... }` looks in one.
- Oxigraph gotcha: `GROUP_CONCAT` returns nothing for a group where some rows lack the value (an `OPTIONAL`
  that didn't match); gather the list in its own subquery without `OPTIONAL`, as in q05.
- Shapes to follow: `ontology/examples.ttl` (one recording with everything filled in).
