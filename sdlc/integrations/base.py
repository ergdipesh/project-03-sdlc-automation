import csv
import hashlib
import io
import json
from abc import ABC, abstractmethod
from pathlib import Path

from ..models import RunResult


class Connector(ABC):
    name = "base"

    @abstractmethod
    def push_stories(self, run: RunResult) -> list[dict]: ...

    @abstractmethod
    def push_test_cases(self, run: RunResult) -> list[dict]: ...


class MockConnector(Connector):
    """Generic classroom mock retained for API compatibility."""
    name = "mock"

    def __init__(self, out_dir: Path):
        self.out = Path(out_dir)
        self.out.mkdir(parents=True, exist_ok=True)

    def _push(self, run, kind):
        from ..persistence import write_json
        items = getattr(run, kind)
        output = []
        for artifact in items:
            digest = hashlib.sha256(artifact.model_dump_json().encode()).hexdigest()
            key = "MOCK-" + digest[:16].upper()
            write_json(self.out / (key + ".json"), {"key": key, "run_id": run.run_id, "kind": kind,
                                                      "artifact": artifact.model_dump()})
            output.append({"id": artifact.id, "key": key})
        return output

    def push_stories(self, run):
        return self._push(run, "stories")

    def push_test_cases(self, run):
        return self._push(run, "test_cases")


class MockJiraConnector(Connector):
    """Write Jira-shaped story records to the local mock Jira JSON store."""
    name = "mock_jira"

    def __init__(self, out_dir: Path):
        self.out = Path(out_dir) / "jira"
        self.out.mkdir(parents=True, exist_ok=True)

    def push_stories(self, run):
        from ..persistence import write_json

        output = []
        for story in run.stories:
            record = {
                "platform": "jira",
                "run_id": run.run_id,
                "issue_type": "Story",
                "project_key": "MOCK",
                "summary": story.title,
                "description": {
                    "narrative": f"As a {story.as_a}, I want {story.i_want}, so that {story.so_that}.",
                    "acceptance_criteria": story.acceptance_criteria,
                },
                "requirement_ids": story.requirement_ids,
                "criterion_ids": story.criterion_ids,
                "sources": story.sources,
            }
            digest = hashlib.sha256(story.model_dump_json().encode()).hexdigest()
            key = "MOCK-JIRA-" + digest[:12].upper()
            write_json(self.out / (key + ".json"), {"key": key, "kind": "stories", "artifact": record})
            output.append({"id": story.id, "key": key})
        return output

    def push_test_cases(self, run):
        raise NotImplementedError("Mock Jira publishes stories only.")


class MockTestRailConnector(Connector):
    """Write TestRail-shaped case records to the local mock TestRail JSON store."""
    name = "mock_testrail"

    def __init__(self, out_dir: Path):
        self.out = Path(out_dir) / "testrail"
        self.out.mkdir(parents=True, exist_ok=True)

    def push_stories(self, run):
        raise NotImplementedError("Mock TestRail publishes test cases only.")

    def push_test_cases(self, run):
        from ..persistence import write_json

        output = []
        for case in run.test_cases:
            record = {
                "platform": "testrail",
                "run_id": run.run_id,
                "section_id": "MOCK",
                "title": case.title,
                "preconditions": case.preconditions,
                "steps": case.steps,
                "expected": case.expected,
                "story_id": case.story_id,
                "requirement_ids": case.requirement_ids,
                "criterion_ids": case.criterion_ids,
            }
            digest = hashlib.sha256(case.model_dump_json().encode()).hexdigest()
            key = "MOCK-TR-" + digest[:12].upper()
            write_json(self.out / (key + ".json"), {"key": key, "kind": "test_cases", "artifact": record})
            output.append({"id": case.id, "key": key})
        return output


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return buf.getvalue()
