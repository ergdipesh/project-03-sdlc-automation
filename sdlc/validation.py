"""Request limits shared by API, CLI and retrieval entry points."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .models import Text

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


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: Query
    max_stories: StoryLimit = 8
    k: Limit = 8
    doc_type: DocType | None = None
    max_refine_rounds: Rounds = 2
