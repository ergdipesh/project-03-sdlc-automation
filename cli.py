"""CLI: python cli.py ingest sample_docs/*.md ; python cli.py generate "user login" """
import argparse
import json

from sdlc.agents.coordinator import Coordinator

p = argparse.ArgumentParser()
sub = p.add_subparsers(dest="cmd", required=True)
i = sub.add_parser("ingest"); i.add_argument("files", nargs="+"); i.add_argument("--type", default="BRD")
g = sub.add_parser("generate"); g.add_argument("query"); g.add_argument("--max-stories", type=int, default=6)
a = p.parse_args()
c = Coordinator()
if a.cmd == "ingest":
    for f in a.files:
        print(f, "->", c.ingest_file(f, a.type), "chunks")
else:
    r = c.run(a.query, max_stories=a.max_stories)
    print(json.dumps(r.model_dump(), indent=2))
    print(f"\nrun {r.run_id}: {len(r.stories)} stories, {len(r.test_cases)} tests, mapped coverage {r.coverage['percent']}% (not semantically verified)")
