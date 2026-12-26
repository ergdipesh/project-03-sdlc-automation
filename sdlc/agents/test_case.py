from ..models import TestCase, UserStory
from .base import BaseAgent

INSTR = (
    "For the stories in INPUT_JSON write manual/functional test cases. Output JSON: "
    '{"test_cases":[{"story_id","title","type":"Positive|Negative|Boundary|Security","preconditions",'
    '"steps":["..."],"expected","covers":[criterion indexes (0-based)],"sources":["S1"]}]}. '
    "Every acceptance criterion must be covered by >=1 test; add at least one negative/boundary test per story."
)


class TestCaseAgent(BaseAgent):
    __test__ = False
    name = "TestCaseAgent"

    def run(self, stories: list[UserStory], context: str, start_index: int = 1) -> list[TestCase]:
        cases: list[TestCase] = []
        for story in stories:  # one story per call keeps context small and outputs reliable
            data = self._ask("test_cases", INSTR, context, {"stories": [story.model_dump() | {"sources": story.sources}]},
                             recall_query="test case " + story.title)
            for c in data.get("test_cases", []):
                cases.append(self.build(c, story, start_index + len(cases)))
        return cases

    @staticmethod
    def build(c: dict, story: UserStory, n: int) -> TestCase:
        n_crit = len(story.acceptance_criteria)
        return TestCase(
            id=f"TC-{n:03d}", story_id=story.id, title=c.get("title", story.title), type=c.get("type", "Positive"),
            preconditions=c.get("preconditions", ""), steps=[str(x) for x in c.get("steps", [])],
            expected=c.get("expected", ""), covers=[i for i in c.get("covers", []) if isinstance(i, int) and 0 <= i < n_crit],
            sources=story.sources)  # inherit traceability from the story
