from ..models import StoriesResponse, UserStory
from .base import BaseAgent

INSTR = (
    "Turn the requirements in CONTEXT relevant to INPUT_JSON.query into INVEST-style user stories. Output JSON: "
    '{"stories":[{"title":"...","as_a":"...","i_want":"...","so_that":"...",'
    '"acceptance_criteria":["Given..., when..., then..."],"priority":"Must|Should|Could","sources":["S1"]}]}. '
    "Max items = INPUT_JSON.max_items. Each story needs 2-4 testable criteria and at least one source label."
)


class UserStoryAgent(BaseAgent):
    name = "UserStoryAgent"

    def run(self, context: str, valid_labels: dict[str, str], max_items: int, query: str) -> list[UserStory]:
        data = self._ask("user_stories", INSTR, context, {"max_items": max_items, "query": query},
                         StoriesResponse, recall_query=query)
        stories = []
        for i, proposal in enumerate(data.stories[:max_items], start=1):
            sources = list(dict.fromkeys(valid_labels[x] for x in proposal.sources if x in valid_labels))
            if sources:
                stories.append(UserStory(**(proposal.model_dump() | {"id": f"US-{i:03d}", "sources": sources})))
        return stories
