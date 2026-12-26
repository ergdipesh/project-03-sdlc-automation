"""Validated mapping coverage. No semantic verifier or test executor is implied."""
import re

from pydantic import ValidationError

from .models import TestCase, UserStory

# A small lexical sanity check rejects plainly unrelated mappings. It is NOT semantic verification.
_GENERIC = set("given when then the a an and or to of in on for with is are be as by it they this that "
               "system user customer valid invalid input action response successfully success error "
               "shown clear data changed no missing attempts observe perform account exists authenticated".split())


def _terms(text):
    return set(re.findall(r"[a-z0-9]+", text.lower())) - _GENERIC


def validated_test_mappings(stories, cases, lexical_check=True):
    """One shared gate for criterion coverage and requirement-level traceability."""
    by_id = {}
    for raw in stories:
        try:
            story = UserStory.model_validate(raw)
        except (ValidationError, TypeError):
            continue
        by_id[story.id] = story
    mappings, rejected = [], 0
    for raw in cases:
        try:
            case = TestCase.model_validate(raw)
        except (ValidationError, TypeError):
            rejected += 1
            continue
        story = by_id.get(case.story_id)
        if (story is None or not case.sources or not set(case.sources).issubset(story.sources)
                or any(i >= len(story.acceptance_criteria) for i in case.covers)):
            rejected += 1
            continue
        expected_requirements = {rid for i in case.covers
                                 for rid in (story.criterion_requirement_ids[i]
                                             if story.criterion_requirement_ids else [])}
        expected_criteria = {story.criterion_ids[i] for i in case.covers} if story.criterion_ids else set()
        if set(case.requirement_ids) != expected_requirements or set(case.criterion_ids) != expected_criteria:
            rejected += 1
            continue
        evidence = _terms(" ".join(case.steps) + " " + case.expected)
        accepted = False
        for i in set(case.covers):
            if not lexical_check or evidence & _terms(story.acceptance_criteria[i]):
                mappings.append((case, story, i))
                accepted = True
        if not accepted:
            rejected += 1
    return mappings, rejected


def compute_coverage(stories, cases) -> dict:
    mappings, rejected = validated_test_mappings(stories, cases)
    covered = {(story.id, i) for _, story, i in mappings}
    uncovered = [{"story_id": s.id, "criterion_index": i, "criterion": crit}
                 for s in stories for i, crit in enumerate(s.acceptance_criteria)
                 if (s.id, i) not in covered]
    total = sum(len(s.acceptance_criteria) for s in stories)
    percent = round(100 * len(covered) / total, 1) if total else 0.0
    return {"criteria_total": total, "criteria_covered": len(covered), "percent": percent,
            "mapped_percent": percent, "coverage_type": "validated_mapping",
            "semantic_verification": {"status": "not_performed", "percent": None},
            "rejected_test_cases": rejected, "uncovered": uncovered}


def compute_requirement_coverage(requirements, stories, cases) -> dict:
    by_id = {r.id: r for r in requirements}
    valid_stories = []
    for raw in stories:
        try:
            story = UserStory.model_validate(raw)
        except (ValidationError, TypeError):
            continue
        if not story.requirement_ids or not set(story.requirement_ids).issubset(by_id):
            continue
        allowed_sources = {src.chunk_id for rid in story.requirement_ids for src in by_id[rid].sources}
        if not set(story.sources).issubset(allowed_sources):
            continue
        if any(not set(story.sources).intersection(src.chunk_id for src in by_id[rid].sources)
               for rid in story.requirement_ids):
            continue
        valid_stories.append(story)
    mappings, _ = validated_test_mappings(valid_stories, cases)
    rows = []
    for req in requirements:
        related = [s for s in valid_stories if req.id in s.requirement_ids]
        criteria = {s.criterion_ids[i] for s in related for i, ids in enumerate(s.criterion_requirement_ids)
                    if req.id in ids}
        tested = [(case.id, s.criterion_ids[i]) for case, s, i in mappings
                  if req.id in s.criterion_requirement_ids[i]]
        tested_criteria = {cid for _, cid in tested}
        rows.append({"requirement_id": req.id, "story_ids": [s.id for s in related],
                     "criterion_ids": sorted(criteria), "test_case_ids": sorted({tid for tid, _ in tested}),
                     "tested_criterion_ids": sorted(tested_criteria),
                     "all_mapped_criteria_tested": bool(criteria) and tested_criteria == criteria})
    no_stories = [row["requirement_id"] for row in rows if not row["story_ids"]]
    no_tests = [row["requirement_id"] for row in rows if not row["test_case_ids"]]
    total = len(requirements)
    return {"requirements_total": total, "requirements_with_stories": total - len(no_stories),
            "requirements_with_tests": total - len(no_tests),
            "story_percent": round(100 * (total - len(no_stories)) / total, 1) if total else 0.0,
            "test_percent": round(100 * (total - len(no_tests)) / total, 1) if total else 0.0,
            "requirements_without_stories": no_stories, "requirements_without_tests": no_tests,
            "traceability": rows, "coverage_type": "validated_mapping",
            "semantic_verification": {"status": "not_performed", "percent": None}}
