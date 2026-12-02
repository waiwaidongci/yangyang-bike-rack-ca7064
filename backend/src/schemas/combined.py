from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.domain.contract import Parameters
from src.enums import PublicationState


class CombinedPublicationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    # Optional source batches. When omitted every available batch is pooled.
    dataset_ids: list[UUID] = Field(default_factory=list)
    # Required combined scope: at least two distinct survey sessions.
    surveys: list[str] = Field(min_length=2)
    parameters: Parameters = Field(default_factory=Parameters)

    @field_validator("surveys")
    @classmethod
    def _distinct_surveys(cls, value):
        cleaned = [survey for survey in value]
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("Survey sessions must not repeat within the combined scope.")
        if len(cleaned) < 2:
            raise ValueError("A combined report must pool at least two survey sessions.")
        return cleaned

    @field_validator("dataset_ids")
    @classmethod
    def _distinct_datasets(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Dataset ids must not repeat.")
        return value

    def dataset_id_set(self):
        return set(self.dataset_ids)


class CombinedPublicationItem(BaseModel):
    id: UUID
    publication_no: int
    state: PublicationState
    scope_surveys: list[str]
    scope_dataset_ids: list[str]
    input_sha256: str
    survey_counts: int
    dataset_count: int
    pooled_visits: int
    review_note: str | None
    published_at: datetime | None
    created_at: datetime


class CombinedPublicationDetail(CombinedPublicationItem):
    report: dict[str, Any] | None


class CombinedReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    verdict: str = Field(pattern="^(approve|reject)$")
    note: str = Field(min_length=8, max_length=600)
