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

    def _push(self, run, kind):
        from ..persistence import write_json
        items = getattr(run, kind)
        output = []
        for artifact in items:
            import hashlib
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


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return buf.getvalue()
