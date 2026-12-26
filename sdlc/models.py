"""Shared domain models and strict schemas for model-generated JSON."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Text = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
Index = Annotated[int, Field(strict=True, ge=0)]


class ValidatedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")


class StoryFields(ValidatedModel):
    title: Text
    as_a: Text
    i_want: Text
    so_that: Text
    acceptance_criteria: list[Text] = Field(min_length=1)
    priority: Literal["Must", "Should", "Could"] = "Should"
    sources: list[Text] = Field(min_length=1)

    @field_validator("acceptance_criteria")
    @classmethod
    def unique_criteria(cls, values):
        if len({v.casefold() for v in values}) != len(values):
            raise ValueError("Acceptance criteria must be unique")
        return values


class UserStory(StoryFields):
    id: Text


class CaseFields(ValidatedModel):
    story_id: Text
    title: Text
    type: Literal["Positive", "Negative", "Boundary", "Security"] = "Positive"
    preconditions: str = ""
    steps: list[Text] = Field(min_length=1)
    expected: Text
    covers: list[Index] = Field(min_length=1)
    sources: list[Text] = Field(default_factory=list)


class TestCase(CaseFields):
    __test__ = False
    id: Text


class StoriesResponse(ValidatedModel):
    stories: list[StoryFields]


class CasesResponse(ValidatedModel):
    test_cases: list[CaseFields]


class RefinementResponse(ValidatedModel):
    # Omitted stories are preserved by the agent; criteria are immutable during refinement.
    stories: list[UserStory] = Field(default_factory=list)
    added_test_cases: list[CaseFields]
    notes: list[Text] = Field(default_factory=list)


class RunResult(BaseModel):
    run_id: str
    query: str
    stories: list[UserStory]
    test_cases: list[TestCase]
    coverage: dict
    notes: list[str]
    citations: dict[str, dict]
