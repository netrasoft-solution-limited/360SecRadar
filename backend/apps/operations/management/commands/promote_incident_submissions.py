"""Promote pending incident self-reports into the shared evidence layer.

360SecRadar's triage step. `apps.portal` writes `IncidentSubmission`
rows and can see nothing below itself (`portal-sees-nothing-internal`); this
command is the operator-side process that reads them and calls into
`apps.evidence`/`apps.enrichment` to do so, which only a cross-cutting app
like `apps.operations` may do (see `IncidentSubmission`'s docstring for why
this cannot live in `apps.portal` or `apps.connectors` instead).

Runs under operator scope: it reads `IncidentSubmission` rows across every
organisation, by design — that is the whole point of triage happening in one
place rather than per-tenant.

Idempotent: a submission already PROMOTED or REJECTED is left alone, and
`create_content_item_from_submission` is itself idempotent per submission.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.enrichment.domain import domain_pack
from apps.enrichment.extraction import extract
from apps.evidence.services.incident_intake import create_content_item_from_submission
from apps.evidence.models import ContentItem
from apps.operations.models import AuditEvent
from apps.portal.models import IncidentSubmission
from apps.tenancy.context import operator_scope


class Command(BaseCommand):
    help = "Promote pending IncidentSubmission rows into shared evidence and extract them."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit", type=int, default=None,
            help="Promote at most this many pending submissions (default: all).",
        )

    def handle(self, *args, **options):
        limit = options["limit"]
        promoted = 0

        with operator_scope():
            pending = IncidentSubmission.objects.filter(
                status=IncidentSubmission.Status.PENDING
            ).order_by("submitted_at")
            if limit:
                pending = pending[:limit]

            for submission in pending:
                with transaction.atomic():
                    result = create_content_item_from_submission(submission)
                    submission.status = IncidentSubmission.Status.PROMOTED
                    submission.promoted_content_item_id = result.content_item_id
                    submission.promoted_at = timezone.now()
                    submission.save(
                        update_fields=["status", "promoted_content_item_id", "promoted_at"]
                    )

                    AuditEvent.objects.create(
                        # No INGESTION kind exists yet — SYSTEM is the closest
                        # fit for an automated promotion, as opposed to a
                        # human config/review/approval/publication/export
                        # action.
                        kind=AuditEvent.Kind.SYSTEM,
                        actor_realm=AuditEvent.Realm.OPERATOR,
                        actor_label="promote_incident_submissions",
                        organization=submission.organization,
                        message=(
                            f"Promoted incident submission {submission.pk} "
                            f"({submission.category}, {submission.country}) to "
                            f"content item {result.content_item_id}"
                        ),
                        context={
                            "submission_id": submission.pk,
                            "content_item_id": result.content_item_id,
                            "content_item_created": result.created,
                        },
                    )

                item = ContentItem.objects.get(pk=result.content_item_id)
                promoted += 1
                try:
                    extraction = extract(item, domain_pack=domain_pack())
                except Exception as exc:
                    # Per the backend README: "No API keys anywhere... not one
                    # line of it has made a real call." Promotion is the part
                    # that matters when there is no model configured —
                    # extraction is a follow-on step, not a precondition for a
                    # report entering the shared evidence layer, so a missing
                    # or misconfigured LLM must not take the promotion down
                    # with it.
                    self.stdout.write(
                        f"Promoted submission {submission.pk} -> content item "
                        f"{result.content_item_id}; extraction unavailable "
                        f"({exc})"
                    )
                    continue
                self.stdout.write(
                    f"Promoted submission {submission.pk} -> content item "
                    f"{result.content_item_id}: {extraction.claims} claim(s), "
                    f"{extraction.dropped_unanchored} dropped unanchored"
                    + (f" ({extraction.skipped})" if extraction.skipped else "")
                )

        self.stdout.write(self.style.SUCCESS(f"Promoted {promoted} submission(s)."))
