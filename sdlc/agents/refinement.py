from ..models import TestCase, UserStory
from .base import BaseAgent
from .test_case import TestCaseAgent

INSTR = (
    "Review the stories and tests in INPUT_JSON against the CONTEXT. Fix vague wording, remove duplicates and "
    "close every gap listed in 'uncovered' (acceptance criteria without a test). Output JSON: "
    '{"stories":[full revised list, SAME ids],"added_test_cases":[same shape as test cases],"notes":["what you changed"]}.'
)


class RefinementAgent(BaseAgent):
    name = "RefinementAgent"

    def run(self, stories: list[UserStory], cases: list[TestCase], uncovered: list[dict], context: str):
        payload = {"stories": [s.model_dump() for s in stories], "test_cases": [c.model_dump() for c in cases],
                   "uncovered": uncovered}
        data = self._ask("refine", INSTR, context, payload, recall_query="review refine quality")
        by_id = {s.id: s for s in stories}
        revised = []
        for s in data.get("stories", []):
            old = by_id.get(s.get("id"))
            if old and s.get("acceptance_criteria"):  # keep ids & citations stable; accept wording changes only
                revised.append(old.model_copy(update={k: s[k] for k in (
                    "title", "as_a", "i_want", "so_that", "acceptance_criteria") if k in s}))
        revised = revised or stories
        new_cases = []
        rmap = {s.id: s for s in revised}
        for c in data.get("added_test_cases", []):
            st = rmap.get(c.get("story_id"))
            if st:
                new_cases.append(TestCaseAgent.build(c, st, len(cases) + len(new_cases) + 1))
        return revised, new_cases, [str(n) for n in data.get("notes", [])]
