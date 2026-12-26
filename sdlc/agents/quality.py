"""A separate model-assisted semantic review; mock judgments never claim verification."""
from pydantic import Field
from ..models import ValidatedModel, Text
from ..coverage import validated_test_mappings
from .base import BaseAgent


class Judgment(ValidatedModel):
    test_id: Text
    verified: bool = Field(strict=True)
    reason: Text


class Judgments(ValidatedModel):
    judgments: list[Judgment]


class QualityReviewAgent(BaseAgent):
    name = "QualityReviewAgent"

    def run(self, run):
        mappings, _ = validated_test_mappings(run.stories, run.test_cases, lexical_check=False)
        rows = []
        for story in run.stories:
            for i, criterion in enumerate(story.acceptance_criteria):
                cases = [case for case, owner, index in mappings if owner.id == story.id and index == i]
                if self.settings.llm_provider.lower() == "mock":
                    rows.append(dict(criterion_id=story.criterion_ids[i], status="not_verified", test_ids=[],
                                     reason="Offline mock cannot verify semantic entailment"))
                    continue
                requirements = [r.model_dump() for r in run.requirements if r.id in story.criterion_requirement_ids[i]]
                import json
                result = self._ask("semantic_review", REVIEW_PROMPT, json.dumps(requirements, ensure_ascii=False),
                                   {"criterion": criterion, "tests": [c.model_dump() for c in cases]}, Judgments)
                allowed = {case.id for case in cases}
                if len({j.test_id for j in result.judgments}) != len(result.judgments) or any(j.test_id not in allowed for j in result.judgments):
                    raise ValueError("Semantic reviewer returned unsupported test ids")
                verified = [j.test_id for j in result.judgments if j.verified]
                rows.append(dict(criterion_id=story.criterion_ids[i], status="model_verified" if verified else "gap",
                                 test_ids=verified, judgments=[j.model_dump() for j in result.judgments]))
        grounded = [r.id for r in run.requirements if all(r.text in " ".join(s.evidence.split()) for s in r.sources)]
        return dict(method="mock_unverified" if self.settings.llm_provider.lower() == "mock" else "model_assisted",
                    criteria=rows, verified_percent=round(100 * sum(r["status"] == "model_verified" for r in rows) / len(rows), 2) if rows else 0,
                    grounded_requirement_ids=grounded, groundedness_percent=round(100 * len(grounded) / len(run.requirements), 2) if run.requirements else 0,
                    limitations="Model-assisted judgments require human review; no software tests are executed")


from .prompts import REVIEW_PROMPT
