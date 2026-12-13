"""Incident self-report intake — `/portal/api/incidents`.

360SecRadar addition. This is the one place in `apps.portal` that WRITES rather
than reads: a CSO's own report of a digital-security incident, submitted
through its focal point's account.

It stays inside the `portal-sees-nothing-internal` contract on purpose: this
module only ever touches `IncidentSubmission`, the portal's own table. It does
not import `apps.evidence`, `apps.connectors` or `apps.enrichment` — the
promotion of a submission into the shared evidence layer is a separate,
operator-side step (see `apps.portal.models.IncidentSubmission`'s docstring).
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import IncidentSubmission
from .serializers import IncidentSubmissionCreateSerializer, IncidentSubmissionSerializer


class IncidentSubmissionListCreateView(APIView):
    """List this organisation's own submissions, or report a new incident.

    Scoping is the same rule as everywhere else in this app: the organisation
    comes from `request.organization`, bound by the tenant middleware after
    verifying membership — never from anything the client sent.
    """

    def get(self, request):
        rows = IncidentSubmission.objects.order_by("-submitted_at")
        return Response(IncidentSubmissionSerializer(rows, many=True).data)

    def post(self, request):
        form = IncidentSubmissionCreateSerializer(data=request.data)
        form.is_valid(raise_exception=True)

        reporter_label = getattr(request.user, "email", "") or ""
        submission = IncidentSubmission.objects.create(
            organization=request.organization,
            reporter_label=reporter_label,
            **form.validated_data,
        )
        return Response(
            IncidentSubmissionSerializer(submission).data, status=status.HTTP_201_CREATED
        )
