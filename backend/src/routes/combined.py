from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import Response

from src.cache import write_allowed
from src.enums import PublicationState, Role
from src.errors import Problem
from src.security import current_user, require
from src.schemas.combined import (
    CombinedPublicationDetail,
    CombinedPublicationInput,
    CombinedPublicationItem,
    CombinedReviewInput,
)
from src.services import combined_publications


router = APIRouter(prefix="/combined-publications", tags=["Combined publications"])
public_router = APIRouter(prefix="/publications", tags=["Published combined maps"])


@router.post("", response_model=CombinedPublicationItem, status_code=201)
def create_combined(
    data: CombinedPublicationInput,
    key: Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=96)] = None,
    user=Depends(require(Role.ANALYST)),
):
    if not write_allowed(f"combined:{user['id']}", 20):
        raise Problem(429, "combined_limited", "Combined publication quota reached.")
    return combined_publications.create(data, user["id"], key)


@router.get("", response_model=list[CombinedPublicationItem])
def list_combined(
    state: PublicationState | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return combined_publications.list_publications(state, limit, offset)


@router.get("/survey-sessions")
def session_registry(
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return combined_publications.registry(limit, offset)


@router.get("/{publication_id}", response_model=CombinedPublicationDetail)
def combined_detail(publication_id: UUID, _user=Depends(current_user)):
    return combined_publications.detail(publication_id)


@router.put("/{publication_id}/review", response_model=CombinedPublicationDetail)
def review_combined(publication_id: UUID, data: CombinedReviewInput,
                    user=Depends(require(Role.REVIEWER))):
    return combined_publications.review(publication_id, user["id"], data)


@router.post("/{publication_id}/publish", response_model=CombinedPublicationDetail)
def publish_combined(publication_id: UUID, user=Depends(require(Role.ANALYST))):
    return combined_publications.publish(publication_id, user["id"])


# Public surface: only already-published combined maps are readable here.
@public_router.get("", response_model=list[CombinedPublicationItem])
def list_published(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return combined_publications.list_publications(PublicationState.PUBLISHED, limit, offset)


@public_router.get("/{publication_id}")
def read_published(publication_id: UUID, _user=Depends(current_user)):
    return combined_publications.released(publication_id)


@public_router.get("/{publication_id}.csv", response_class=Response)
def download_published(publication_id: UUID, _user=Depends(current_user)):
    payload = combined_publications.released(publication_id)
    return Response(
        combined_publications.render_csv(payload), media_type="text/csv",
        headers={"Content-Disposition":
                 f'attachment; filename="combined-publication-{payload["publication_no"]}.csv"'},
    )
