"""CLI for ingestion, requirement extraction/analysis and requirements-first generation."""
import argparse
import json
from pathlib import Path

from pydantic import TypeAdapter

from sdlc.agents.base import LLMResponseError
from sdlc.agents.coordinator import Coordinator
from sdlc.models import Requirement, RequirementAnalysisReport


def processing_options(parser, default_mode):
    parser.add_argument("query", nargs="?", help="Required in query mode; omit in document mode")
    parser.add_argument("--mode", choices=["query", "document"], default=default_mode)
    parser.add_argument("--doc", help="Exact name of an ingested document")
    parser.add_argument("--doc-type", choices=["BRD", "PRD", "Test", "Other"])
    parser.add_argument("--k", type=int, default=8)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    ingest = commands.add_parser("ingest")
    ingest.add_argument("files", nargs="+")
    ingest.add_argument("--type", default="BRD", choices=["BRD", "PRD", "Test", "Other"])
    extract = commands.add_parser("extract", help="Extract original requirements and report review findings")
    processing_options(extract, "document")
    extract.add_argument("--no-analyze", action="store_true")
    analyze = commands.add_parser("analyze", help="Analyze a saved extraction JSON report or requirement list")
    analyze.add_argument("report")
    generate = commands.add_parser("generate")
    processing_options(generate, "query")
    generate.add_argument("--max-stories", type=int, default=6)
    generate.add_argument("--refinement-rounds", type=int, default=2)
    args = parser.parse_args()
    try:
        coordinator = Coordinator()
        if args.cmd == "ingest":
            for file in args.files:
                print(file, "->", coordinator.ingest_file(file, args.type), "chunks")
        elif args.cmd == "analyze":
            data = json.loads(Path(args.report).read_text(encoding="utf-8-sig"))
            requirements = TypeAdapter(list[Requirement]).validate_python(data["requirements"] if isinstance(data, dict) else data)
            if not requirements:
                raise ValueError("At least one requirement is needed for analysis")
            report = RequirementAnalysisReport(**coordinator.analyze_requirements(requirements))
            print(report.model_dump_json(indent=2))
        else:
            filters = {key: value for key, value in (("doc", args.doc), ("doc_type", args.doc_type)) if value}
            if args.cmd == "extract":
                report = coordinator.extract_requirements(args.query, args.k, filters, args.mode, not args.no_analyze)
                print(report.model_dump_json(indent=2))
            else:
                run = coordinator.run(args.query, args.max_stories, args.k, filters, args.refinement_rounds, args.mode)
                print(run.model_dump_json(indent=2))
                print(f"\nrun {run.run_id}: {len(run.requirements)} requirements, {len(run.stories)} stories, "
                      f"{len(run.test_cases)} tests, mapped criterion coverage {run.coverage['percent']}% "
                      "(not semantically verified)")
    except (ValueError, OSError, LLMResponseError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
