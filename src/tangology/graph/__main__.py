import argparse
import sys
from pathlib import Path

from tangology.graph import STORE

ap = argparse.ArgumentParser(prog="tangology.graph", description="Load, query or serve the knowledge graph.")
sub = ap.add_subparsers(dest="cmd", required=True)
ld = sub.add_parser("load", help="RDF files (such as ontology/examples.ttl) + ontology -> data/graph/store")
ld.add_argument("files", nargs="+", type=Path)
ld.add_argument("--replace", action="store_true", help="replace the store when there is one already")
q = sub.add_parser("query", help="run SPARQL (a .rq file or the query text) and print a table")
q.add_argument("query")
q.add_argument("--limit", type=int, default=50)
q.add_argument("--csv", action="store_true", help="print the whole result as CSV")
s = sub.add_parser("serve", help="the query page")
s.add_argument("--port", type=int, default=8767)
s.add_argument("--no-open", action="store_true")
args = ap.parse_args()
if args.cmd in ("query", "serve") and not STORE.exists():
    sys.exit(f"{STORE} not found. First run: python -m tangology.graph load ontology/examples.ttl")
if args.cmd == "load":
    from tangology.graph.load import main
    main(args.files, replace=args.replace)
elif args.cmd == "query":
    from tangology.graph.query import Graph, table
    p = Path(args.query)
    text = p.read_text() if p.suffix == ".rq" and p.exists() else args.query
    g = Graph()
    if args.csv:
        sys.stdout.buffer.write(g.csv(text))
    else:
        print(table(g.run(text, args.limit)))
else:
    from tangology.graph.serve import main
    main(port=args.port, open_browser=not args.no_open)
