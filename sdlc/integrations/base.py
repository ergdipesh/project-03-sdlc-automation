import csv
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
    """Writes what WOULD be sent to Jira/TestRail into data/exports/ - safe default for demos."""
    name = "mock"

    def __init__(self, out_dir: Path):
        self.out = Path(out_dir)
        self.out.mkdir(parents=True, exist_ok=True)

    def push_stories(self, run):
        items = [{"key": f"MOCK-{s.id}", **s.model_dump()} for s in run.stories]
        (self.out / f"{run.run_id}_stories.json").write_text(json.dumps(items, indent=2))
        return [{"id": i["id"], "key": i["key"]} for i in items]

    def push_test_cases(self, run):
        items = [{"key": f"MOCK-{c.id}", **c.model_dump()} for c in run.test_cases]
        (self.out / f"{run.run_id}_test_cases.json").write_text(json.dumps(items, indent=2))
        return [{"id": i["id"], "key": i["key"]} for i in items]


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return buf.getvalue()
