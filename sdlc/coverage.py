"""Validated mapping coverage. No semantic verifier or test executor is implied."""
import re

from pydantic import ValidationError

from .models import TestCase

# A small lexical sanity check rejects plainly unrelated mappings. It is NOT semantic verification.
_GENERIC = set("given when then the a an and or to of in on for with is are be as by it they this that "
               "system user customer valid invalid input action response successfully success error "
               "shown clear data changed no missing attempts observe perform account exists authenticated".split())


def _terms(text):
    return set(re.findall(r"[a-z0-9]+", text.lower())) - _GENERIC


def compute_coverage(stories, cases) -> dict:
    by_id = {s.id: s for s in stories}
    covered, rejected = set(), 0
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
        evidence = _terms(" ".join(case.steps) + " " + case.expected)
        accepted = False
        for i in set(case.covers):
            # Test titles/source ids alone are not evidence of relevance.
            if evidence & _terms(story.acceptance_criteria[i]):
                covered.add((story.id, i))
                accepted = True
        if not accepted:
            rejected += 1
    uncovered = [{"story_id": s.id, "criterion_index": i, "criterion": crit}
                 for s in stories for i, crit in enumerate(s.acceptance_criteria)
                 if (s.id, i) not in covered]
    total = sum(len(s.acceptance_criteria) for s in stories)
    percent = round(100 * len(covered) / total, 1) if total else 0.0
    return {"criteria_total": total, "criteria_covered": len(covered), "percent": percent,
            "mapped_percent": percent, "coverage_type": "validated_mapping",
            "semantic_verification": {"status": "not_performed", "percent": None},
            "rejected_test_cases": rejected, "uncovered": uncovered}
