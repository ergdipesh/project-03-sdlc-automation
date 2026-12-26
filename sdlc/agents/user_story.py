from ..models import UserStory
from .base import BaseAgent

INSTR = (
    "Turn the requirements in CONTEXT into INVEST-style user stories. Output JSON: "
    '{"stories":[{"title","as_a","i_want","so_that","acceptance_criteria":["Given..., when..., then..."],'
    '"priority":"Must|Should|Could","sources":["S1"]}]}. Max items = INPUT_JSON.max_items. '
    "Each story needs 2-4 testable Given/When/Then criteria and at least one source label."
)


class UserStoryAgent(BaseAgent):
    name = "UserStoryAgent"

    def run(self, context: str, valid_labels: dict[str, str], max_items: int, query: str) -> list[UserStory]:
        data = self._ask("user_stories", INSTR, context, {"max_items": max_items}, recall_query=query)
        stories = []
        for i, s in enumerate(data.get("stories", [])[:max_items], start=1):
            srcs = [valid_labels[x] for x in s.get("sources", []) if x in valid_labels]  # drop hallucinated citations
            if not srcs or not s.get("acceptance_criteria"):
                continue
            stories.append(UserStory(id=f"US-{i:03d}", sources=srcs, **{k: s[k] for k in (
                "title", "as_a", "i_want", "so_that", "acceptance_criteria")}, priority=s.get("priority", "Should")))
        return stories
