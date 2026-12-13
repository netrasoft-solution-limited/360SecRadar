"""360SecRadar's safety-review requirement, reusing the Arch §9.2 expert-review
gate `ExpertReviewMissing` already enforces.

This mechanism originally required expert sign-off before publication for
four health/scientific output types only. 360SecRadar requires it for EVERY
output type
it adds (`INCIDENT_ALERT`, `THREAT_ADVISORY`, `QUARTERLY_THREAT_REPORT`),
because every one of them can carry a detail that identifies a specific
at-risk person — see `apps.outputs.models.EXPERT_REVIEW_REQUIRED` and
`ExpertReview`'s docstring. This is the one new behaviour worth a dedicated
test: that `publish()` refuses an approved 360SecRadar output with no recorded
review, and succeeds once one is signed off, exactly as it already does for
`RESEARCH_ALERT`.
"""
from __future__ import annotations

import pytest
from django.utils import timezone

from apps.outputs.models import ExpertReview, OutputState, OutputType
from apps.publication import services
from apps.publication.services import ExpertReviewMissing
from apps.tenancy.context import operator_scope

from .conftest import _output, _version

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "output_type",
    [OutputType.INCIDENT_ALERT, OutputType.THREAT_ADVISORY, OutputType.QUARTERLY_THREAT_REPORT],
)
def test_every_360secradar_output_type_requires_a_safety_review(output_type, organization):
    output = _output(organization, type_=output_type, state=OutputState.APPROVED)
    assert output.requires_expert_review, (
        f"{output_type} can carry victim detail and must require a review, "
        f"the same as a health or scientific output does"
    )


def test_publish_refuses_a_360secradar_output_with_no_recorded_safety_review(
    organization, operator
):
    output = _output(organization, type_=OutputType.INCIDENT_ALERT, state=OutputState.APPROVED)
    version = _version(output, state=OutputState.APPROVED)

    with operator_scope(), pytest.raises(ExpertReviewMissing):
        services.publish(version=version, organization=organization, actor_label=operator.email)


def test_publish_succeeds_once_the_safety_review_is_signed_off(organization, operator):
    output = _output(organization, type_=OutputType.THREAT_ADVISORY, state=OutputState.APPROVED)
    version = _version(output, state=OutputState.APPROVED)

    with operator_scope():
        ExpertReview.objects.create(
            organization=organization,
            output=output,
            reviewer_label="Triage analyst",
            # Default `discipline` is the 360SecRadar one, not "Scientific /
            # legal claims" — asserted here so a future edit that reverts the
            # default back fails loudly rather than silently.
            signed_off_at=timezone.now(),
        )
        review = output.expert_reviews.get()
        assert review.discipline == "Victim anonymization & safety review"

        publication = services.publish(
            version=version, organization=organization, actor_label=operator.email
        )

    assert publication.is_live
