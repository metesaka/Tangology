# Competency questions

Draft for review. Each question is something the graph must be able to answer. The model in
the last section is derived only from these, so cutting or adding a question changes it.

## Conventions

Prefixes: `mo:` Music Ontology, `event:` Event ontology, `time:`/`tl:` OWL-Time and Timeline,
`foaf:`, `dcterms:`, `skos:`. `tgo:` marks a **proposed tango extension**; every `mo:` term
below was checked against `musicontology.n3` (GitHub motools/musicontology).

Facts about MO that shape the model:

- `mo:Performance`, `mo:Recording`, `mo:RecordingSession`, `mo:Composition`, `mo:ReleaseEvent`
  are **events** (`event:Event`), so date, place and agents hang on them (`event:time`,
  `event:place`, `mo:performer`, `mo:singer`, `mo:conductor`, `mo:engineer`).
- Chain: `mo:MusicalWork` <-`mo:performance_of`- `mo:Performance` -`mo:recorded_as`->
  `mo:Signal` -`mo:published_as`-> `mo:Track` <-`mo:track`- `mo:Record` <-`mo:record`-
  `mo:Release`. Label via `mo:label`, catalogue via `mo:catalogue_number`, barcode `mo:ean`.
- MO has **no** lyricist, arranger, leader, estribillista or translation property.
  (`mo:Arrangement` exists as an event with `mo:arrangement_of`; `mo:Arranger` is a class.
  `mo:translation` is mentioned in comments but is not a defined term.) These are `tgo:`.
- Only `mo:Composition` has `mo:composer` and `mo:produced_work`.
- `mo:genre` takes an event (Performance, Composition...) to a `mo:Genre`; `mo:bpm`, `mo:key`
  apply to work, performance or signal; `mo:duration` (ms) to track or signal.
- Remasters/transfers: `mo:derived_from` (Signal to Signal) and `mo:remaster_of` exist.

Texts (lyrics, translations, articles) belong to their authors and publishers: a published graph
links to them, and this repository contains none.

---

## A. Music core

**Q1. Which tangos did Enrique Santos Discépolo write words for, and who composed the music?**
Also: "all works by composer X". Serves: archive organisation, tagger, discovery.
Needs: `mo:MusicalWork`, `mo:Composition`, `mo:composer`, `mo:produced_work`, `tgo:lyricist`,
`foaf:name`, `mo:genre`.
```sparql
SELECT ?work ?title ?composer WHERE {
  ?w a mo:MusicalWork ; dcterms:title ?title ; tgo:lyricist ?l .
  ?l foaf:name "Enrique Santos Discépolo" .
  ?c mo:produced_work ?w ; mo:composer/foaf:name ?composer .
}
```

**Q2. Show every recorded version of "Cambalache" (and of "El choclo"), by orchestra, singer and date.**
Serves: player "other versions", side-by-side comparison. Needs: `mo:performance_of`,
`mo:Performance`, `mo:performer`, `mo:singer`, `tgo:leader`, `event:time`.
```sparql
SELECT ?orq ?singer ?date WHERE {
  ?perf mo:performance_of ?w ; event:time/tgo:earliest ?date ; tgo:leader ?orq .
  ?w dcterms:title "Cambalache" .
  OPTIONAL { ?perf mo:singer ?singer }
} ORDER BY ?date
```

**Q3. Given any external ID (TIWC, TodoTango work id, MBID, QID, ISWC, ISRC), which entity is it, and what other IDs does it have?**
Serves: entity resolution, tagger, matching imported data. Needs: `owl:sameAs` is too strong;
use `dcterms:identifier`-style `tgo:externalId` (scheme + value), `mo:iswc`, `mo:isrc`,
`mo:musicbrainz_guid`.
```sparql
SELECT ?e ?scheme ?id WHERE {
  ?x tgo:externalId [ tgo:scheme "TIWC" ; rdf:value "T0370004979" ] ; ^tgo:about ?e .
  ?e tgo:externalId [ tgo:scheme ?scheme ; rdf:value ?id ] }
```

## B. Credits and roles

**Q4. Which valses did Carlos Di Sarli record with Roberto Rufino, in date order?**
Serves: discovery, tanda builder, "missing recordings". Needs: `mo:Performance`, `tgo:leader`,
`mo:singer`, `mo:genre`/`tgo:Vals`, `event:time`.
```sparql
SELECT ?title ?date WHERE {
  ?p tgo:leader ?o ; mo:singer ?s ; mo:genre tgo:genre-vals ;
     mo:performance_of/dcterms:title ?title ; event:time/tgo:earliest ?date .
  ?o foaf:name "Carlos Di Sarli" . ?s foaf:name "Roberto Rufino" .
} ORDER BY ?date
```

**Q5. Who sang and who played in Troilo's orchestra year by year (e.g. singers 1941-1950; bandoneonists; the 1944 line-up)?**
Serves: orchestra timelines, quizzes, "now playing" credits. Needs: `tgo:Orchestra` (sub of
`mo:MusicGroup`), `mo:Membership` (event with agent + time) or per-performance
`mo:performer`, `mo:instrument`/`mo:Instrument`, `tgo:role`.
```sparql
SELECT ?singer (MIN(?d) AS ?first) (MAX(?d) AS ?last) WHERE {
  ?p tgo:leader/foaf:name "Aníbal Troilo" ; mo:singer ?s ; event:time/tgo:earliest ?d .
  ?s foaf:name ?singer } GROUP BY ?singer ORDER BY ?first
```

**Q6. Which singers recorded with more than one orchestra, and which recordings are credited estribillista (refrain singer) rather than soloist?**
Serves: discovery, tanda quality ("same singer, different orchestra"), quizzes. Needs:
`mo:singer`, `tgo:estribillista` (sub-property of `mo:singer`), `tgo:leader`.
```sparql
SELECT ?s (COUNT(DISTINCT ?o) AS ?n) WHERE {
  ?p mo:singer ?s ; tgo:leader ?o } GROUP BY ?s HAVING (COUNT(DISTINCT ?o) > 1)
```

**Q7. Who arranged this recording / which arrangements did Julián Plaza make?**
Serves: rich now-playing, discovery. Needs: `mo:Arrangement`, `mo:arrangement_of`,
`mo:arranged_in`, `mo:Arranger`, `event:agent`.
```sparql
SELECT ?work WHERE { ?a a mo:Arrangement ; event:agent ?x ; mo:arrangement_of ?work .
  ?x foaf:name "Julián Plaza" }
```

## C. Recordings

**Q8. When, where and for which label was this recording made, how long is it, and what are its disc and matrix numbers?**
Example: Caló / Arrieta "Cambalache", 25 Apr 1947, Buenos Aires, Odeon 30017, matrix 16417.
Serves: tagger, now playing, transfer comparison. Needs: `mo:Performance`/`mo:Recording`,
`event:time`, `event:place`, `mo:Signal`, `mo:duration`, `mo:label`, `tgo:discNumber`,
`tgo:matrixNumber`, `mo:isrc`.
```sparql
SELECT ?date ?place ?label ?disc ?matrix ?dur WHERE {
  ?p mo:performance_of/dcterms:title "Cambalache" ; tgo:leader/foaf:name "Miguel Caló" ;
     event:time/tgo:earliest ?date ; event:place/rdfs:label ?place ;
     mo:recorded_as ?sig . ?sig mo:duration ?dur ; tgo:matrixNumber ?matrix ;
     tgo:discNumber ?disc ; tgo:issuedOn/mo:label/rdfs:label ?label }
```

**Q9. Which recordings have an uncertain date, and what is the best range for each?**
Examples seen in the data: `1959--1960`, `1971`, `?`. Serves: curation review queue,
filters ("before 1955"), era queries. Needs: date with precision and bounds:
`tgo:earliest`, `tgo:latest`, `tgo:datePrecision` (day|month|year|range|unknown),
`tgo:dateSource`.
```sparql
SELECT ?p ?e ?l WHERE { ?p event:time [ tgo:earliest ?e ; tgo:latest ?l ] .
  FILTER (?l - ?e > "P1D"^^xsd:duration) }
```

**Q10. Give me the discography of D'Arienzo on Victor, ordered by date, with catalogue numbers.**
Serves: archive "what I don't own", renamer, discography browse. Needs: `mo:label`,
`mo:Release`, `mo:catalogue_number`, `mo:Record`, `mo:track`, `mo:track_number`, `tgo:Disc`
(78 rpm side, with disc number and side).
```sparql
SELECT ?date ?title ?disc WHERE { ?p tgo:leader/foaf:name "Juan D'Arienzo" ;
  event:time/tgo:earliest ?date ; mo:performance_of/dcterms:title ?title ;
  tgo:issuedOn ?d . ?d tgo:discNumber ?disc ; mo:label/rdfs:label "Victor" }
ORDER BY ?date
```

## D. Sessions and transfers

**Q11. Which recordings were made in the same session (same orchestra, same day), and what was the order?**
Example: everything D'Arienzo recorded on 1947-06-19. Sessions are derived by grouping
(leader, date, place); matrix numbers give the order where known. Serves: now playing ("recorded the same day as..."), session reconstruction,
tanda by session. Needs: `mo:RecordingSession`, `event:sub_event`, `event:time`,
`event:place`, `tgo:leader`.
```sparql
SELECT ?d (COUNT(?p) AS ?n) WHERE { ?s a mo:RecordingSession ; tgo:leader ?o ;
  event:time/tgo:earliest ?d ; event:sub_event ?p . ?o foaf:name "Juan D'Arienzo" }
GROUP BY ?s ?d
```

**Q12. In which releases and transfers does this recording appear, and how do they differ (source disc, speed, pitch, restoration)?**
Example: the 1947 Caló "Cambalache" on the 1992 EMI Odeon CD "Juan Tango" and on other CDs.
Serves: best-transfer chooser, audio cleaning, player. Needs: `mo:Signal` (the master) and
derived signals via `mo:derived_from`, `mo:remaster_of`; `tgo:Transfer` (activity: source
item, engineer, speed, pitch, date); `mo:Track`, `mo:Record`, `mo:Release`, `mo:label`,
`mo:ean`, `mo:published_as`.
```sparql
SELECT ?rel ?ean ?date WHERE { ?perf mo:recorded_as ?master .
  ?sig mo:derived_from* ?master ; mo:published_as ?t . ?r mo:track ?t .
  ?rel mo:record ?r ; mo:ean ?ean ; dcterms:issued ?date }
```

## E. Genres and eras

**Q13. How many tangos, valses and milongas did each orchestra record per decade?**
Serves: archive stats, tanda planning, quizzes. Needs: `mo:genre`, `skos:Concept` scheme
`tgo:Genre` (tango, vals, milonga, candombe, ...), `tgo:leader`, `event:time`.
```sparql
SELECT ?o ?decade ?g (COUNT(*) AS ?n) WHERE { ?p tgo:leader ?o ; mo:genre ?g ;
  event:time/tgo:earliest ?d . BIND (FLOOR(YEAR(?d)/10)*10 AS ?decade) }
GROUP BY ?o ?decade ?g
```

**Q14. What are the style periods of an orchestra (Di Sarli of the 1930s vs 1950s; D'Arienzo with Echagüe vs Biagi) and which period does a recording belong to?**
Serves: tanda builder "same era", mixed-era checker, learning. Needs: `tgo:StylePeriod`
(orchestra, start, end, label, optional defining pianist/singer/label), `tgo:inPeriod`
(derived from date).
```sparql
SELECT ?per WHERE { ?p tgo:inPeriod ?per ; mo:performance_of/dcterms:title "Bahía Blanca" }
```

## F. Lyrics, translations and stories

**Q15. Show the lyrics of the work being played, with its lyricist, and who first recorded it.**
Serves: rich now playing. Needs: `mo:Lyrics`, `mo:lyrics`, `dcterms:language`, `rdf:value`
(text), `tgo:lyricist`, `dcterms:rights`/source.
```sparql
SELECT ?text WHERE { ?w dcterms:title "Cambalache" ; mo:lyrics ?l .
  ?l dcterms:language "es" ; rdf:value ?text }
```

**Q16. Which English (or French, German) translations exist for this song, and who made them?**
Serves: now playing, lyrics explorer. Needs: `mo:Lyrics` (translation as a derived
expression), `tgo:translationOf`, `dcterms:language`, `dcterms:creator`, `dcterms:source`.
```sparql
SELECT ?lang ?creator ?src WHERE { ?t tgo:translationOf/^mo:lyrics ?w ;
  dcterms:language ?lang ; dcterms:creator ?creator ; dcterms:source ?src .
  ?w dcterms:title "Cambalache" }
```

**Q17. What is the story behind this song or this person (anecdote, origin, first performance, biography)?**
Serves: now playing, discovery. Needs: `tgo:Story`/`tgo:Article` with `tgo:about`
(work, person, orchestra), `dcterms:language`, `dcterms:source`, `rdf:value` or URL.
```sparql
SELECT ?a ?lang ?src WHERE { ?a a tgo:Story ; tgo:about ?w ; dcterms:language ?lang ;
  dcterms:source ?src . ?w dcterms:title "Cambalache" }
```

**Q18. Which songs share a theme or contain lunfardo words (e.g. "gil", "mina", "cafetín")?**
Serves: lyrics explorer, learning. Needs: `tgo:theme` (SKOS), `tgo:LunfardoTerm`
(`skos:prefLabel`, gloss, language), `tgo:usesTerm` from Lyrics.
```sparql
SELECT ?title WHERE { ?l tgo:usesTerm/skos:prefLabel "gil"@es ; ^mo:lyrics/dcterms:title ?title }
```

## G. A personal archive

**Q19. Which recording is this audio file (path, tags, duration, fingerprint)?**
Serves: archive matcher, tagger, renamer. Needs: `mo:AudioFile`, `mo:MusicalItem`,
`mo:encodes` (to Signal), `mo:duration`, `mo:sample_rate`, `tgo:fingerprint`
(Chromaprint), `tgo:fileHash`, `tgo:path`, `tgo:matchConfidence`.
```sparql
SELECT ?rec ?conf WHERE { ?f tgo:fileHash "ab12..." ; tgo:matchedTo ?m .
  ?m tgo:recording ?rec ; tgo:matchConfidence ?conf }
```

**Q20. What do I not own: which Di Sarli / Rufino recordings are missing from my archive?**
Also "orchestras where I have fewer than half of the known recordings". Serves: missing
report, collecting. Needs: Q4 plus `tgo:matchedTo`; closed-world negation in SPARQL
(`FILTER NOT EXISTS`) or done in SQL.
```sparql
SELECT ?title WHERE { ?p tgo:leader/foaf:name "Carlos Di Sarli" ; mo:singer/foaf:name "Roberto Rufino" ;
  mo:performance_of/dcterms:title ?title ; mo:recorded_as ?sig .
  FILTER NOT EXISTS { ?f mo:encodes ?sig } }
```

**Q21. Among my duplicate files of one recording, which is the best transfer, and which have wrong speed or pitch?**
Serves: duplicate chooser, cleaning, remastering. Needs: `mo:encodes`, `tgo:snr`,
`tgo:bandwidthHz`, `tgo:pitchDeviationCents`, `tgo:loudnessLUFS`, `tgo:qualityScore`,
link to Transfer (Q12).
```sparql
SELECT ?f ?q WHERE { ?f mo:encodes ?sig ; tgo:qualityScore ?q .
  ?perf mo:recorded_as ?sig ; mo:performance_of/dcterms:title "Bahía Blanca" } ORDER BY DESC(?q)
```

## H. DJ, tanda and milonga planning

**Q22. Give me candidate tracks for a tanda: same orchestra, same singer, similar year and tempo, danceable, not already played tonight.**
Serves: tanda builder, automatic DJ. Needs: `mo:Performance`, `tgo:leader`, `mo:singer`,
`event:time`, `mo:bpm`, `mo:genre`, `mo:duration`, `tgo:energy` (audio), `tgo:danceability`
(user-curated), `tgo:playedIn` (Q25).
```sparql
SELECT ?p ?bpm WHERE { ?p tgo:leader ?o ; mo:singer ?s ; mo:genre tgo:genre-tango ;
  mo:bpm ?bpm ; event:time/tgo:earliest ?d .
  FILTER (YEAR(?d) BETWEEN 1940 AND 1944 && ?bpm BETWEEN 58 AND 66) }
```

**Q23. Is this tanda coherent: same orchestra and singer, no mixed eras, tempo within 5%, ends well?**
Serves: tanda quality checker. Needs: `tgo:Tanda` (ordered `rdf:List`/`tgo:position`),
`tgo:TandaType`, `tgo:contains`, plus Q22 properties.
```sparql
SELECT ?t WHERE { ?t a tgo:Tanda ; tgo:contains ?a, ?b .
  ?a tgo:leader ?o1 . ?b tgo:leader ?o2 . FILTER (?o1 != ?o2) }
```

**Q24. Plan a milonga: order of tanda types (TTVTTM...), orchestra variety, and an energy arc, without repeating an orchestra back to back.**
Serves: milonga planner, automatic DJ. Needs: `tgo:MilongaSet`/`tgo:Playlist`, `tgo:Tanda`,
`tgo:position`, `tgo:energy`, `tgo:cortina` (`mo:Track` flagged), `tgo:TandaType`.
```sparql
SELECT ?pos ?type ?o WHERE { ?set tgo:hasTanda ?t . ?t tgo:position ?pos ; tgo:tandaType ?type ;
  tgo:contains/tgo:leader ?o } ORDER BY ?pos
```

**Q25. What have I played, where and when, and which tracks or orchestras do I overplay?**
Serves: set history and statistics. Needs: `tgo:Play` (track/recording, time, event or
milonga, DJ), `event:time`, `tgo:playedAt`.
```sparql
SELECT ?o (COUNT(*) AS ?n) WHERE { ?play tgo:recording/tgo:leader ?o ; tgo:dj ?me }
GROUP BY ?o ORDER BY DESC(?n)
```

## I. Videos and dancers

**Q26. Who has danced to this recording, and what does this couple dance to?**
Serves: video/dancer linking, "popularity" signal. Needs: `tgo:Video`, `tgo:DancedPerformance`
(a `mo:Performance`-like event: couple, time, event), `tgo:Dancer` (sub of `foaf:Person`),
`tgo:Couple`, `tgo:danceTo` (the Signal/recording), `tgo:confidence`.
```sparql
SELECT ?couple ?video WHERE { ?d tgo:danceTo ?sig ; tgo:couple ?couple ; tgo:video ?video .
  ?perf mo:recorded_as ?sig ; mo:performance_of/dcterms:title "Bahía Blanca" }
```

**Q27. How did a partnership evolve (when did two dancers start and stop dancing together, where, to what)?**
Serves: couple timelines, style explorer. Needs: `tgo:Couple`, `tgo:memberOf` with `event:time`
(similar to `mo:Membership`), `tgo:style` (SKOS: salon, milonguero, nuevo, escenario).
```sparql
SELECT ?d (MIN(?t) AS ?first) (MAX(?t) AS ?last) WHERE { ?c tgo:member ?x, ?d .
  ?v tgo:couple ?c ; event:time/tgo:earliest ?t } GROUP BY ?c ?d
```

## J. Events

**Q28. Who taught and who DJed at this festival or marathon across its editions?**
Serves: event history, community graph. Needs: `tgo:EventSeries`, `tgo:Edition`
(sub of `mo:Festival` / `event:Event`), `event:place`, `event:time`, `tgo:Venue`,
`tgo:organiser`, `tgo:roleAtEvent` (qualified: agent + role + edition), `tgo:DJ`.
```sparql
SELECT ?year ?dj WHERE { ?ed tgo:inSeries/rdfs:label "Mundial de Tango" ;
  event:time/tgo:year ?year ; tgo:participation [ tgo:agent ?dj ; tgo:role tgo:role-dj ] }
```

**Q29. Which events are near Berlin in the next two weeks, and which of their DJs play Di Sarli?**
Serves: travel planner, calendar. Needs: `event:place` with `geo:lat/long`, `event:time`,
`tgo:Edition`, plus Q25 history.
```sparql
SELECT ?e WHERE { ?e a tgo:Edition ; event:place/geo:lat ?lat ; event:time/tgo:earliest ?d .
  FILTER (?d > NOW() && ?lat > 52.3 && ?lat < 52.7) }
```

---

## Minimal model implied by these questions

### Count by area
A music core 3, B credits 4, C recordings 3, D sessions/transfers 2, E genres/eras 2,
F lyrics/translations/stories 4, G archive 3, H DJ 4, I videos/dancers 2, J events 2 = 29.

### Reused (verified in musicontology.n3, Event ontology, FOAF, DC, SKOS)

Classes: `mo:MusicalWork`, `mo:Composition`, `mo:Performance`, `mo:Recording`,
`mo:RecordingSession`, `mo:Signal`, `mo:Track`, `mo:Record`, `mo:Release`, `mo:Label`,
`mo:Lyrics`, `mo:Genre`, `mo:Instrument`, `mo:MusicArtist`, `mo:SoloMusicArtist`,
`mo:MusicGroup`, `mo:Membership`, `mo:Arrangement`, `mo:AudioFile`, `mo:Festival`,
`event:Event`, `foaf:Person`/`foaf:Agent`, `skos:Concept`/`skos:ConceptScheme`.

Properties: `mo:performance_of`, `mo:performer`, `mo:singer`, `mo:conductor`, `mo:composer`,
`mo:produced_work`, `mo:recorded_as`, `mo:produced_signal`, `mo:published_as`, `mo:track`,
`mo:record`, `mo:track_number`, `mo:label`, `mo:catalogue_number`, `mo:ean`, `mo:isrc`,
`mo:iswc`, `mo:musicbrainz_guid`, `mo:genre`, `mo:duration`, `mo:bpm`, `mo:key`, `mo:lyrics`,
`mo:instrument`, `mo:arrangement_of`, `mo:derived_from`, `mo:remaster_of`, `mo:encodes`,
`mo:sample_rate`, `mo:member`, `mo:origin`, `event:time`, `event:place`, `event:agent`,
`event:sub_event`, `event:factor`/`event:product`, `foaf:name`, `dcterms:title`,
`dcterms:language`, `dcterms:creator`, `dcterms:source`, `dcterms:issued`, `rdf:value`.

### New `tgo:` (proposed)

Classes: `tgo:Orchestra` (sub of `mo:MusicGroup`), `tgo:Transfer`, `tgo:Disc` (78 rpm side),
`tgo:StylePeriod`, `tgo:Story`, `tgo:LunfardoTerm`, `tgo:Tanda`, `tgo:MilongaSet`/`tgo:Play`,
`tgo:Video`, `tgo:Dancer`, `tgo:Couple`, `tgo:DancedPerformance`, `tgo:EventSeries`,
`tgo:Edition`, `tgo:Venue`, `tgo:Participation`, `tgo:Match` (file-to-recording link).

Properties: `tgo:lyricist` (work), `tgo:leader` (performance/orchestra),
`tgo:estribillista` (sub of `mo:singer`), `tgo:role`, `tgo:earliest`/`tgo:latest`/
`tgo:datePrecision`, `tgo:discNumber`, `tgo:matrixNumber`, `tgo:issuedOn`, `tgo:externalId`
(scheme + value), `tgo:translationOf`, `tgo:about`, `tgo:inPeriod`, `tgo:usesTerm`, `tgo:theme`,
file/audio (`tgo:fileHash`, `tgo:fingerprint`, `tgo:path`, `tgo:qualityScore`,
`tgo:pitchDeviationCents`), `tgo:matchedTo`, `tgo:matchConfidence`, tanda/set (`tgo:contains`,
`tgo:position`, `tgo:tandaType`, `tgo:energy`, `tgo:danceability`), dance/event
(`tgo:danceTo`, `tgo:couple`, `tgo:video`, `tgo:inSeries`, `tgo:participation`,
`tgo:organiser`). Genre and style values are `tgo:` SKOS concepts (tango, vals, milonga,
candombe...; salon, milonguero, nuevo, escenario).

### Not answerable yet
Arrangers (Q7), the estribillista distinction (Q6), style periods as data (Q14), transfer details such
as source disc, speed and engineer (Q12), themes and lunfardo (Q18), audio features (Q21-Q24), tandas,
sets and their history (Q23-Q25), videos, dancers and couples (Q26-Q27), events (Q28-Q29).

### Decided

- **Orchestras are entities** (decision 1 below: option b). An orchestra is a group that
  performs. A person is a member of an orchestra, or leads it; `tgo:leads` is a
  sub-property of `tgo:memberOf`, so "Juan D'Arienzo" finds every recording of the
  orchestras he led, and line-up questions use `memberOf`. Memberships can carry dates
  and an instrument or role (singer).
- **Pseudonyms are the same person.** One person entity per human; the names they used
  (pseudonym, real name, other spellings) are name variants on the person, handled in the
  ontology, not separate entities.
- **A re-recording is a new recording; copies are "tracks"** (decision 2). One recording =
  one `mo:Performance` (work, leader / orchestra, singers, day) recorded as one master
  `mo:Signal`. Release tracks, TodoTango streams, 78 transfers and archive files are copies
  of that master, ranked by sound quality (`tgo:qualityRank`) once the audio pass measures
  them; a bad copy is set aside, not deleted.
- **Dates are spans with a placeholder** (decision 3). `tgo:earliest` is the value the rest
  of the system sorts and filters by; `tgo:latest` and `tgo:datePrecision` say how much is
  known; `tgo:dateAsGiven` keeps the source's own text ("1959--1960"), and every other
  source's date is kept too (`tgo:attestedTime`), so a question about a date can be
  answered with what each source said. The chosen date is the most precise one.

### Provisional choices

Each is marked `vs:term_status "testing"` in `ontology/tgo.ttl` and can still change.

- **People by role**: `tgo:Composer`, `tgo:Lyricist`, `tgo:Singer`, `tgo:Leader`, `tgo:Musician`,
  `tgo:Arranger`. One person is as many as apply.
- **Accompanists are not leaders**: musicians backing a singer when no one leads are
  `tgo:accompanist` (Gardel's guitarists).
- **Birth and death** are date spans like recording dates (`tgo:birth`, `tgo:death`).
- **A second opinion on a date**: `tgo:confirmedBy` / `tgo:contradictedBy` name a source not used
  to choose the date that agrees with it or not.
- **Documents as links**: a biography is `tgo:about` its subject, a story `dcterms:references` what
  it mentions; title, language and page, no text.

### Open modelling decisions

Decisions 1-3 are settled, see "Decided"; the numbers are kept because `ontology/tgo.ttl` refers to them.

4. **Transfers.** One `mo:Signal` per recording (master) with derived signals per transfer
   (`mo:derived_from`), versus one per release track. Is a transfer an entity with its own
   source disc and settings, or just a property of the release?
5. **Roles.** Sub-properties of `mo:performer` (`tgo:leader`, `tgo:estribillista`) versus one
   qualified `tgo:Credit` node (agent, role, instrument, optional time). Sub-properties are
   simpler to query; credit nodes handle "who played bandoneon" and role changes.
6. **Style periods and eras.** Stored curated periods versus derived from
   date ranges only. Who maintains them, and is a period an orchestra attribute or a
   general (Golden Age 1935-1955) vocabulary, or both?
7. **Session as entity vs derived.** Create `mo:RecordingSession` only where sources state
   it, or always group by (leader, date, place)?
8. **Lyrics and translations.** Links only for now. If text in the public domain is added: one `mo:Lyrics` per language edition with `tgo:translationOf`, or a lyric
   expression with multiple language values? Lyrics are tied to the work, not to a
   recording, but recordings often change the text (cut verses, estribillo sung).
9. **Genre granularity.** Is genre a property of the work, the recording, or both (a vals
   recorded as a milonga; "tango-canción", "tango milonga", "milonga candombe")? How many
   levels in the SKOS tree?
10. **Where dance and event data attach.** Dancers/couples/events as separate sub-graphs
    linked only through `mo:Signal`, so the music graph can be built and published first.
