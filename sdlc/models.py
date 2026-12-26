from pydantic import BaseModel, Field


class UserStory(BaseModel):
    id: str
    title: str
    as_a: str
    i_want: str
    so_that: str
    acceptance_criteria: list[str]
    priority: str = "Should"
    sources: list[str] = Field(default_factory=list, description="chunk ids this story is grounded in")


class TestCase(BaseModel):
    __test__ = False  # not a pytest class
    id: str
    story_id: str
    title: str
    type: str = "Positive"
    preconditions: str = ""
    steps: list[str]
    expected: str
    covers: list[int] = Field(default_factory=list, description="indexes of acceptance criteria covered")
    sources: list[str] = Field(default_factory=list)


class RunResult(BaseModel):
    run_id: str
    query: str
    stories: list[UserStory]
    test_cases: list[TestCase]
    coverage: dict
    notes: list[str]
    citations: dict[str, dict]
