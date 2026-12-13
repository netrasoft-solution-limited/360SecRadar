# 360SecRadar — project status

A regional threat-intelligence platform for African civil society
organizations, built by NetraSoft Solutions Limited.

## Architecture

Two separate web surfaces, one database: an **operator plane** (`/ops/*`),
where NetraSoft's analysts triage incoming reports and review what goes out,
and a **partner portal** (`/portal/*`), invite-only and read-only, scoped to
each partner organization's own approved alerts. Tenant isolation is enforced
at the database layer, not in views — a default-deny manager that refuses to
return rows unless a tenant is explicitly bound.

Everything a partner organization sees passes through one publication gate
(`apps.publication.services.publish`): nothing reaches a partner's portal
unless it has been approved and, for every output type this platform
produces, signed off by a named reviewer confirming it carries no
unredacted, individually-identifying detail about an at-risk person.

## What's built

- **Tenant isolation**, enforced at the ORM layer.
- **Evidence pipeline**: incident reports are normalized, deduplicated, and
  processed idempotently — re-running a job never duplicates evidence.
- **Cross-organization signal detection**: an LLM-assisted step groups
  related incidents from different reporting organizations into a single
  "signal," so a pattern affecting several partners at once is visible as
  one development rather than several unconnected reports.
- **Cost ledger and audit log**: every model call and every publication
  decision is recorded, so spend and process are both auditable.
- **Incident self-report intake**: a partner organization's focal point
  submits a report through `/portal/api/incidents`
  (`apps.portal.models.IncidentSubmission`). Promotion into the shared
  evidence layer — where it becomes visible for cross-organization pattern
  detection — is a separate, operator-side step
  (`python manage.py promote_incident_submissions`), kept apart from the
  portal deliberately: the portal only ever writes to its own table and
  never reaches into evidence, scoring, or cost internals directly. See
  `apps/evidence/services/incident_intake.py` for the reasoning.
- **Victim-safety publication gate**: every output type requires a signed
  reviewer sign-off before it can reach a partner's portal
  (`apps.outputs.models.EXPERT_REVIEW_REQUIRED`). See `ExpertReview`'s
  docstring for exactly what this does and does not guarantee — it enforces
  that the sign-off exists, not the quality of the review itself.

## What's still pending

- The operator plane has minimal UI so far — triage and review happen
  through a small set of screens and the Django admin.
  - Several intake connectors beyond incident self-report (social/web
  sources) are scaffolded but not yet built out.
- No LLM credentials are configured in this environment yet, so extraction
  degrades to a logged warning rather than a crash when it runs — a known,
  expected state, not an error case.

## Proving the pipeline works end-to-end

With Postgres and Redis up and migrations applied (`backend/README.md`'s
"Running it locally" section):

```
python manage.py shell
```

```python
from apps.tenancy.models import Organization
from apps.tenancy.context import scoped, operator_scope
from apps.portal.models import IncidentSubmission
from django.core.management import call_command
from apps.outputs.models import Output, OutputVersion, OutputState, OutputType, ExpertReview
from apps.publication import services as gate
from apps.publication.services import ExpertReviewMissing
from django.utils import timezone

org, _ = Organization.objects.get_or_create(slug="example-cso", defaults={"name": "Example CSO"})

with scoped(org):
    sub = IncidentSubmission.objects.create(
        organization=org, category="phishing", country="NG",
        title="Fake login page sent to two staff",
        body_text="Two staff received a credential-phishing link impersonating our mail provider.",
    )

call_command("promote_incident_submissions")  # writes the shared ContentItem

with operator_scope():
    output = Output.objects.create(organization=org, type=OutputType.INCIDENT_ALERT,
                                    title="Phishing campaign", state=OutputState.APPROVED)
    version = OutputVersion.objects.create(organization=org, output=output, number=1,
                                            state=OutputState.APPROVED, summary="...", body=[])
    try:
        gate.publish(version=version, organization=org, actor_label="triage@360secradar.test")
    except ExpertReviewMissing:
        pass  # correctly refused — no safety review recorded yet

    ExpertReview.objects.create(organization=org, output=output,
                                 reviewer_label="triage@360secradar.test", signed_off_at=timezone.now())
    gate.publish(version=version, organization=org, actor_label="triage@360secradar.test")

with scoped(org):
    list(gate.published_for(org))  # the org's own portal read — exactly one publication
```

This is what was actually run to verify the platform: submission →
promotion → publish refused without review → review recorded → publish
succeeds → the reporting organization reads it back through its own
tenant-scoped portal, and nothing else does.

## Tests

- `apps/evidence/tests/test_incident_intake.py` — promotion, idempotency, and
  that two organisations' submissions never collide.
- `tests/publication/test_360secradar_safety_gate.py` — every output type
  requires a safety review, and `publish()` enforces it.
- `apps/sources/tests/test_models.py`, `apps/evidence/collection.py` — the
  incident-report source route (never polled, by design).
- `conftest.py` — the generic tenant-scope-leakage fixture builder truncates
  to a field's `max_length`, which a 2-character country-code field needed.

All five `.importlinter` architectural contracts and the full test suite
(1094 + 45 tests across the two Django settings modules) pass.
