"""Turn one CSO incident submission into shared evidence.

Lives in `apps.evidence`, not `apps.connectors`, for the same reason
`ingest.py` does (see that module's docstring): evidence sits above ingestion
above connectors in `.importlinter`'s layer stack, so this is the lowest
place that can see a normalised row, the `Source`/`ProviderPolicyVersion`
models it needs, and `ContentItem` all at once. A module under
`apps.connectors` could not import any of those without violating the
downward-only layers contract.

This is the 360SecRadar connector in every other sense: unlike every
route in `apps.connectors.providers`, nothing here is discovered or fetched —
a CSO already typed the whole report in through the portal
(`apps.portal.models.IncidentSubmission`). What is missing upstream
(Taddy/Apify/AssemblyAI are "still one-line stubs" per the backend README)
does not apply here; this path has no vendor to stub.

Reuses `ingest_rows` — the same idempotent, tested "connector rows in,
evidence out" function every other route uses — rather than hand-building
`ContentItem`/`TranscriptArtifact`. One incident report is modelled as a
one-row collection, with `reporting_organization` and `gate_decision` set so
it skips the relevance gate entirely: it is a trusted, deliberate first-party
submission, not something scraped and screened for relevance.
"""
from __future__ import annotations

from dataclasses import dataclass

from django.utils import timezone

from apps.ingestion.models import IngestionRun
from apps.sources.models import AcquisitionProvider, ProviderPolicyVersion, Source

from ..models import ContentItem
from .ingest import ingest_rows

#: The one Source every incident submission collects into, created on first
#: use. One row, not one per organisation: `reporting_organization` on the
#: created `ContentItem` is what tells submissions apart, the same way one
#: podcast Source serves every client without needing a Source per client.
INCIDENT_SOURCE_NAME = "360SecRadar — incident self-report"

#: PRD §7.2: no connector runs without a recorded policy and access basis.
#: This one is a sentence an operator could defend precisely because it is
#: short and specific: consent is given by the org at onboarding, not implied.
ACCESS_BASIS = (
    "Reported directly by an authorised focal point of a partner "
    "organisation, who consented at onboarding to 360SecRadar "
    "processing incident reports for regional threat-intelligence sharing."
)


@dataclass(frozen=True)
class IntakeResult:
    content_item_id: int
    created: bool


def _get_or_create_source() -> Source:
    provider, _ = AcquisitionProvider.objects.get_or_create(
        kind=AcquisitionProvider.Kind.MANUAL,
        defaults={"name": "Manual / self-reported"},
    )
    policy, _ = ProviderPolicyVersion.objects.get_or_create(
        provider=provider,
        version="360secradar-incident-report@1",
        defaults={
            "access_basis": ACCESS_BASIS,
            "attribution_required": False,
            "max_excerpt_chars": 0,
            "honours_deletion": True,
            "approved_at": timezone.now(),
            "approved_by_label": "360SecRadar onboarding",
        },
    )
    source, _ = Source.objects.get_or_create(
        name=INCIDENT_SOURCE_NAME,
        defaults={
            "route": Source.Route.INCIDENT_REPORT,
            # Never polled — a submission is a push, not something to poll for.
            "poll_interval_minutes": 0,
            "policy": policy,
        },
    )
    if source.policy_id is None:
        # The Source already existed (e.g. created before the policy did).
        # Attach it now rather than leaving a manual source that `can_collect`
        # would refuse — not that anything polls it, but `ingest_rows` still
        # expects a real policy to stamp onto the item.
        source.policy = policy
        source.save(update_fields=["policy"])
    return source


def create_content_item_from_submission(submission) -> IntakeResult:
    """Promote one `IncidentSubmission` into a shared `ContentItem`.

    Idempotent the same way every other connector is (Arch §6.3): calling this
    twice for the same submission's `pk` returns the existing item rather than
    a duplicate, because `external_id` is the submission's own id.
    """
    source = _get_or_create_source()
    external_id = f"incident-submission-{submission.pk}"

    result = ingest_rows(
        source=source,
        policy=source.policy,
        rows=[
            {
                "external_id": external_id,
                "title": f"[{submission.category}] {submission.title}",
                "creator": submission.organization.name,
                "transcript": submission.body_text,
                "published_at": submission.occurred_at or submission.submitted_at,
                "description": submission.body_text[:500],
                "raw_metadata": {
                    "country": submission.country,
                    "category": submission.category,
                    "submission_id": submission.pk,
                    "reporter_label": submission.reporter_label,
                },
                "route": "manual",
                "reporting_organization": submission.organization,
                "gate_decision": ContentItem.GateDecision.RELEVANT,
            }
        ],
    )
    item = result.items[0]

    IngestionRun.objects.create(
        source=source,
        finished_at=timezone.now(),
        status=IngestionRun.Status.SUCCEEDED,
        items_collected=1,
        items_created=result.created,
        items_seen_before=result.seen_before,
    )

    return IntakeResult(content_item_id=item.pk, created=bool(result.created))
