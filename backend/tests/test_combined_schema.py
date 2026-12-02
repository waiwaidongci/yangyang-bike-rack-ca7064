"""Pydantic contract for combined publication requests."""
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.schemas.combined import CombinedPublicationInput


def test_minimum_two_distinct_surveys_required():
    with pytest.raises(ValidationError):
        CombinedPublicationInput(surveys=["weekday"])


def test_duplicate_surveys_are_rejected():
    with pytest.raises(ValidationError, match="must not repeat"):
        CombinedPublicationInput(surveys=["weekday", "weekday"])


def test_duplicate_dataset_ids_are_rejected():
    dataset_id = uuid4()
    with pytest.raises(ValidationError, match="Dataset ids must not repeat"):
        CombinedPublicationInput(surveys=["weekday", "weekend"],
                                 dataset_ids=[dataset_id, dataset_id])


def test_default_parameters_and_dataset_list():
    data = CombinedPublicationInput(surveys=["weekday", "weekend"])
    assert data.dataset_ids == []
    assert data.dataset_id_set() == set()
    assert data.parameters.dimensions == 2


def test_extra_fields_are_forbidden():
    with pytest.raises(ValidationError):
        CombinedPublicationInput(surveys=["weekday", "weekend"], unexpected=True)


def test_valid_request_accepts_dataset_ids():
    ids = [uuid4(), uuid4()]
    data = CombinedPublicationInput(surveys=["weekday", "weekend"], dataset_ids=ids)
    assert data.dataset_id_set() == set(ids)
