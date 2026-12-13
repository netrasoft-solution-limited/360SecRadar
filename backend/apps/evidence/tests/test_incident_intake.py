"""Promoting a CSO's own incident report into shared evidence.

The property worth protecting here is the one this evidence layer's other
routes do NOT need: a self-reported incident carries `reporting_organization`
and skips the relevance gate entirely, because it is a trusted first-party
submission, not something scraped and screened. Idempotency is tested too,
the same way `test_ingest.py` tests it for every other route — promoting the
same submission twice must not create a second item.

Uses a plain stand-in for `apps.portal.models.IncidentSubmission` rather than
importing it: `apps.evidence` may not import `apps.portal`
(`.importlinter`'s `evidence-stays-global` contract), and
`create_content_item_from_submission` only ever reads a handful of attributes
off whatever it is given, so a real portal model is not needed to exercise it.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from datetime import datetime

import pytest
from django.utils import timezone

from apps.evidence.models import ContentItem
from apps.evidence.services.incident_intake import create_content_item_from_submission
from apps.tenancy.models import Organization

pytestmark = pytest.mark.django_db

_ids = itertools.count(1)


@dataclass
class _FakeSubmission:
    """The attributes `create_content_item_from_submission` actually reads —
    the same shape `apps.portal.models.IncidentSubmission` has."""

    organization: Organization
    category: str
    country: str
    title: str
    body_text: str
    reporter_label: str = ""
    occurred_at: datetime | None = None
    pk: int = field(default_factory=lambda: next(_ids))
    submitted_at: datetime = field(default_factory=timezone.now)


@pytest.fixture
def org():
    return Organization.objects.create(slug="example-cso", name="Example CSO")


@pytest.fixture
def submission(org):
    return _FakeSubmission(
        organization=org,
        category="phishing",
        country="NG",
        title="Staff account targeted with a fake login page",
        body_text=(
            "Two staff received an email with a link to "
            "https://accounts-verify-secure.example impersonating our email "
            "provider's login page on 2026-12-01."
        ),
        reporter_label="focal.point@example-cso.test",
    )


def test_promotes_a_submission_into_a_content_item_with_the_reporting_org(submission):
    result = create_content_item_from_submission(submission)

    item = ContentItem.objects.get(pk=result.content_item_id)
    assert result.created is True
    assert item.reporting_organization_id == submission.organization.id
    assert item.gate_decision == ContentItem.GateDecision.RELEVANT
    assert item.content_state == ContentItem.ContentState.TRANSCRIBED
    assert item.transcript.text == submission.body_text


def test_promoting_the_same_submission_twice_does_not_duplicate_it(submission):
    first = create_content_item_from_submission(submission)
    second = create_content_item_from_submission(submission)

    assert first.content_item_id == second.content_item_id
    assert second.created is False
    assert ContentItem.objects.filter(
        raw_metadata__submission_id=submission.pk
    ).count() == 1


def test_two_different_organisations_reporting_do_not_collide():
    org_a = Organization.objects.create(slug="cso-a", name="CSO A")
    org_b = Organization.objects.create(slug="cso-b", name="CSO B")

    submission_a = _FakeSubmission(
        organization=org_a, category="ddos", country="GH",
        title="Website taken offline", body_text="Sustained traffic spike.",
    )
    submission_b = _FakeSubmission(
        organization=org_b, category="ddos", country="KE",
        title="Website taken offline", body_text="Sustained traffic spike.",
    )

    result_a = create_content_item_from_submission(submission_a)
    result_b = create_content_item_from_submission(submission_b)

    assert result_a.content_item_id != result_b.content_item_id
    item_a = ContentItem.objects.get(pk=result_a.content_item_id)
    item_b = ContentItem.objects.get(pk=result_b.content_item_id)
    assert item_a.reporting_organization_id == org_a.id
    assert item_b.reporting_organization_id == org_b.id
