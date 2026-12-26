from ..models import CaseFields, CasesResponse, TestCase, UserStory
from .base import BaseAgent

INSTR = (
    "For the stories in INPUT_JSON write manual/functional test cases. Output JSON: "
    '{"test_cases":[{"story_id":"US-001","title":"...","type":"Positive|Negative|Boundary|Security",'
    '"preconditions":"...","steps":["..."],"expected":"...","covers":[0],"sources":["S1"]}]}. '
    "Every acceptance criterion must be covered by >=1 test; add at least one negative/boundary test per story. "
    "Use 0-based criterion indexes. Steps and expected outcomes must describe the specific criterion."
)


class TestCaseAgent(BaseAgent):
    __test__ = False
    name = "TestCaseAgent"

    def run(self, stories: list[UserStory], context: str, start_index: int = 1) -> list[TestCase]:
        cases = []
        for story in stories:
            data = self._ask("test_cases", INSTR, context, {"stories": [story.model_dump()]},
                             CasesResponse, recall_query="test case " + story.title)
            for proposal in data.test_cases:
                case = self.build(proposal, story, start_index + len(cases))
                if case is not None:
                    cases.append(case)
        return cases

    @staticmethod
    def build(proposal: CaseFields | dict, story: UserStory, n: int) -> TestCase | None:
        proposal = CaseFields.model_validate(proposal)
        # Never silently reassign an unrelated/orphaned case to the current story.
        if proposal.story_id != story.id or any(i >= len(story.acceptance_criteria) for i in proposal.covers):
            return None
        requirement_ids = list(dict.fromkeys(rid for i in proposal.covers
                                              for rid in (story.criterion_requirement_ids[i]
                                                          if story.criterion_requirement_ids else [])))
        criterion_ids = [story.criterion_ids[i] for i in dict.fromkeys(proposal.covers)] if story.criterion_ids else []
        return TestCase(**(proposal.model_dump() | {"id": f"TC-{n:03d}", "sources": story.sources,
                                                  "requirement_ids": requirement_ids, "criterion_ids": criterion_ids}))
