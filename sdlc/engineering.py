"""Generate and approve development artifacts in a project-local workspace."""
import ast
import difflib
import re
import time
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import Field

from .agents.base import BaseAgent
from .agents.prompts import DELIVERY_PROMPTS
from .integrations.github import draft_pull_request, mock_pull_request
from .memory import ShortTermMemory
from .models import Text, ValidatedModel
from .persistence import identifier, read_json, write_json
from .test_runner import run_tests

Stage = Literal["design", "development", "review", "tests"]
STAGES = ("design", "development", "review", "tests")
SAMPLE = Path(__file__).resolve().parents[1] / "sample_app"


class Design(ValidatedModel):
    architecture: Text = Field(max_length=6000)


class Development(ValidatedModel):
    files: dict[str, str] = Field(min_length=1, max_length=8)


class Review(ValidatedModel):
    findings: list[Text] = Field(max_length=20)


class Trace(ValidatedModel):
    criterion_id: Text
    scenario: Literal["positive", "negative", "edge"]
    test: Text


class TestScripts(Development):
    trace: list[Trace] = Field(min_length=1, max_length=120)


SCHEMAS = {"design": Design, "development": Development, "review": Review, "tests": TestScripts}


def _upstream(bench, project, run):
    state = bench.state(project, run)
    approvals = {}
    for kind in ("requirements", "stories"):
        items = state["run"][kind]
        approvals[kind] = {
            item["id"]: state["approvals"][f"{kind}:{item['id']}"]["time"]
            for item in items if bench._is_approved(state, kind, item["id"])
        }
    requirements, stories = state["run"]["requirements"], state["run"]["stories"]
    facts = {"requirements": requirements, "stories": stories}
    blockers = []
    if bench.impact(project, state)["requirement_ids"]:
        blockers.append("Source documents changed. Generate a new workflow snapshot.")
    if not requirements or len(approvals["requirements"]) != len(requirements):
        blockers.append("Approve every requirement in the Approvals tab.")
    if not stories or len(approvals["stories"]) != len(stories):
        blockers.append("Approve every user story in the Approvals tab.")
    return facts, {"revision": state["revision"], "approvals": approvals}, blockers


def _path(bench, project, run):
    return bench.path(project) / "engineering" / f"{identifier(run)}.json"


def get(bench, project, run):
    with bench.project_lock(project):
        return _load(bench, project, run)[0]


def _load(bench, project, run):
    facts, upstream, blockers = _upstream(bench, project, run)
    path = _path(bench, project, run)
    workflow = read_json(path) if path.exists() else {
        "revision": 0, "stages": {}, "upstream": upstream, "history": [], "publications": [],
    }
    if workflow["upstream"] != upstream or (blockers and workflow["stages"]):
        workflow.update(upstream=upstream, stages={}, revision=workflow["revision"] + 1)
        workflow["history"].append({"action": "upstream_changed", "at": time.time()})
        write_json(path, workflow)
    return {**workflow, "blockers": blockers}, facts


def _ready(workflow, expected, preceding):
    if workflow["revision"] != expected:
        raise ValueError("Delivery changed. Refresh before retrying.")
    if workflow["blockers"]:
        raise ValueError(" ".join(workflow["blockers"]))
    for stage in preceding:
        if workflow["stages"].get(stage, {}).get("status") != "approved":
            raise ValueError(f"Approve the {stage} stage first")


def _sample():
    return {path.name: path.read_text(encoding="utf-8") for path in sorted(SAMPLE.iterdir())
            if path.is_file() and (path.suffix == ".py" or path.name == "README.md")}


def _criteria(facts):
    return {
        criterion: {"requirement_ids": links, "story_id": story["id"]}
        for story in facts["stories"]
        for criterion, links in zip(story["criterion_ids"], story["criterion_requirement_ids"])
    }


def _check(stage, payload, facts):
    artifact = SCHEMAS[stage].model_validate(payload).model_dump()
    if stage in {"development", "tests"}:
        methods = set()
        for name, source in artifact["files"].items():
            if (not re.fullmatch(r"[a-z][a-z0-9_]{0,49}\.py", name)
                    or name.startswith("test_") != (stage == "tests")
                    or not 0 < len(source) <= 16000):
                raise ValueError("Use bounded, flat Python source filenames and test_*.py for tests")
            try:
                syntax = ast.parse(source)
            except (SyntaxError, ValueError) as error:
                raise ValueError(f"Invalid Python source in {name}") from error
            methods.update(node.name for node in ast.walk(syntax)
                           if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"))
        if stage == "tests":
            trace = artifact["trace"]
            criteria = _criteria(facts)
            if {row["criterion_id"] for row in trace} != criteria.keys():
                raise ValueError("Traceability must cover every approved acceptance criterion")
            if ({row["scenario"] for row in trace} != {"positive", "negative", "edge"}
                    or any(row["test"] not in methods for row in trace)):
                raise ValueError("Link existing test methods and include positive, negative and edge scenarios")
    return artifact


def _mock(stage, facts, repository):
    if stage == "design":
        return {"architecture": "Classroom example for the intake BRD. Extend intake.validate to require a "
                                "nonblank description alongside title. Check scope against the selected run."}
    if stage == "development":
        return {"files": {"intake.py": repository["intake.py"].split("    title =")[0] +
                         '    return [key for key in ("title", "description")\n'
                         '            if not isinstance(payload.get(key), str) or not payload[key].strip()]\n'}}
    if stage == "review":
        return {"findings": ["Offline checklist only. Compare the intake change with every approved criterion."]}
    cases = {
        "positive": ("test_complete", '{"title": "Example", "description": "Details"}', "[]"),
        "negative": ("test_missing_description", '{"title": "Example"}', '["description"]'),
        "edge": ("test_whitespace", '{"title": " Example ", "description": " "}', '["description"]'),
    }
    source = "import unittest\nfrom intake import validate\n\n\nclass IntakeTests(unittest.TestCase):\n"
    for method, expression, expected in cases.values():
        source += f"    def {method}(self):\n        self.assertEqual(validate({expression}), {expected})\n\n"
    return {"files": {"test_intake.py": source}, "trace": [
        {"criterion_id": criterion, "scenario": scenario, "test": case[0]}
        for criterion in _criteria(facts) for scenario, case in cases.items()
    ]}


def operate(bench, project, run, request, actor):
    with bench.project_lock(project):
        workflow, facts = _load(bench, project, run)
        stage, action = request.stage, request.action
        index = STAGES.index(stage)
        _ready(workflow, request.revision, STAGES[:index])
        stages = workflow["stages"]
        entry = stages.get(stage)
        if action == "generate":
            repository = _sample() if stage == "design" else stages["design"]["repository"]
            coordinator = bench.coordinator(project)
            mock = coordinator.s.llm_provider.lower() == "mock"
            if mock:
                payload = _mock(stage, facts, repository)
            else:
                agent = BaseAgent(coordinator.llm, ShortTermMemory(), coordinator.long)
                agent.name = "delivery_" + stage
                context = {key: stages[key]["artifact"] for key in STAGES[:index]}
                payload = agent._ask(
                    stage, DELIVERY_PROMPTS[stage], "",
                    {**facts, "repository": repository, "upstream_artifacts": context},
                    SCHEMAS[stage],
                ).model_dump()
            entry = {"artifact": _check(stage, payload, facts), "mode": "mock" if mock else "LLM",
                     "status": "draft"}
            if stage == "design":
                entry["repository"] = repository
        elif not entry:
            raise ValueError("Generate this stage first")
        elif action == "edit":
            entry.update(artifact=_check(stage, request.artifact, facts), status="draft", mode="edited")
            entry.pop("result", None)
        elif action == "execute":
            if stage != "tests":
                raise ValueError("Only test scripts can be executed")
            source = _source(stages)
            result = run_tests({**source, **entry["artifact"]["files"]})
            outcomes = dict(re.findall(r"^(test_\w+) \([^\n]+\) \.\.\. (ok|FAIL|ERROR)$",
                                       result["output"], flags=re.MULTILINE))
            result["outcomes"] = outcomes
            missing = sorted({row["test"] for row in entry["artifact"]["trace"]
                              if outcomes.get(row["test"]) != "ok"})
            result["unreported_tests"] = missing
            if result["passed"] and missing:
                result.update(passed=False, status="missing_tests")
            entry.update(result=result, status="draft")
        else:
            if action == "approve" and stage == "tests" and not entry.get("result", {}).get("passed"):
                raise ValueError("Run the current test scripts successfully before approving")
            entry["status"] = "approved" if action == "approve" else "rejected"
        if stage == "development":
            repository = stages["design"]["repository"]
            entry["diffs"] = {
                filename: "".join(difflib.unified_diff(
                    repository.get(filename, "").splitlines(keepends=True), source.splitlines(keepends=True),
                    fromfile="before/" + filename, tofile="after/" + filename,
                )) for filename, source in entry["artifact"]["files"].items()
            }
        for downstream in STAGES[index + 1:]:
            stages.pop(downstream, None)
        if stage == "tests":
            entry["traceability"] = [{**row, **_criteria(facts)[row["criterion_id"]]}
                                     for row in entry["artifact"]["trace"]]
        stages[stage] = entry
        workflow["revision"] += 1
        workflow["history"].append({"stage": stage, "action": action, "actor": actor, "at": time.time()})
        write_json(_path(bench, project, run), workflow)
        return workflow


def _source(stages):
    baseline = stages["design"]["repository"]
    return {**{name: value for name, value in baseline.items() if name.endswith(".py")},
            **stages["development"]["artifact"]["files"]}


def publish(bench, project, run, request, actor):
    import hashlib
    import json

    with bench.project_lock(project):
        workflow, _ = _load(bench, project, run)
        _ready(workflow, request.revision, STAGES)
        stages = workflow["stages"]
        if not stages["tests"].get("result", {}).get("passed"):
            raise ValueError("Passing isolated test results are required")
        files = {**_source(stages), **stages["tests"]["artifact"]["files"]}
        digest = hashlib.sha256(json.dumps([project, files], sort_keys=True).encode()).hexdigest()[:32]
        bundle = {"id": digest, "files": files}
        if request.mode == "mock":
            result = mock_pull_request(bench.path(project), bundle)
        else:
            result = draft_pull_request(bundle)
        publication = {**result, "bundle_id": digest, "mode": request.mode}
        existing = next((entry for entry in workflow["publications"]
                         if all(entry[key] == publication[key] for key in ("mode", "repository", "branch"))), None)
        if existing is None:
            workflow["publications"].append(publication)
            workflow["history"].append({"action": "publish", "actor": actor, "at": time.time(),
                                        "mode": request.mode, "bundle_id": digest})
        elif existing != publication:
            existing.update(publication)
        write_json(_path(bench, project, run), workflow)
        return workflow
