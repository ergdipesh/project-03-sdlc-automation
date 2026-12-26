"""Request limits shared by API, CLI and retrieval entry points."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .models import Requirement, Text

Query = Annotated[Text, Field(max_length=4000)]
Limit = Annotated[int, Field(strict=True, ge=1, le=50)]
StoryLimit = Annotated[int, Field(strict=True, ge=1, le=20)]
Rounds = Annotated[int, Field(strict=True, ge=0, le=4)]
DocType = Literal["BRD", "PRD", "Test", "Other"]


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: Query
    k: Limit = 5
    doc: Text | None = None
    doc_type: DocType | None = None


class ProcessingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: Query | None = None
    mode: Literal["query", "document"] = "query"
    k: Limit = 8
    doc: Text | None = None
    doc_type: DocType | None = None

    @model_validator(mode="after")
    def validate_scope(self):
        if self.mode == "query" and self.query is None:
            raise ValueError("Query mode requires a nonblank query")
        if self.mode == "document" and self.query is not None:
            raise ValueError("Document mode processes all selected chunks; omit query")
        return self


class GenerateRequest(ProcessingRequest):
    max_stories: StoryLimit = 8
    max_refine_rounds: Rounds = 2


class RequirementRequest(ProcessingRequest):
    mode: Literal["query", "document"] = "document"
    analyze: Annotated[bool, Field(strict=True)] = True


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirements: list[Requirement] = Field(min_length=1)

    @field_validator("requirements")
    @classmethod
    def unique_requirement_ids(cls, values):
        if len({r.id for r in values}) != len(values):
            raise ValueError("Analysis requires unique requirement ids")
        return values
