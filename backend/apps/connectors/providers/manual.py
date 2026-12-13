"""manual connector — see apps/connectors/base.py for the contract.

360SecRadar's incident self-report path is a MANUAL connector in this
system's own terms (`AcquisitionProvider.Kind.MANUAL`): there is no vendor
to poll, and the content arrives already complete, typed in through the
portal rather than discovered.

That makes `discover()`/`fetch_metadata()`/`fetch_content()` the wrong shape
for it — those three exist to support "find it, then fetch it", and a pushed
report skips straight to having both. This class exists mainly so a manual
`Source` satisfies `Connector` structurally and shows up wherever the system
lists what a source can do; the actual entry point for a submission is
`apps.evidence.services.incident_intake.create_content_item_from_submission`,
which does not go through this class at all.
"""
from __future__ import annotations

from collections.abc import Iterable

from ..base import BaseConnector, Capability, ContentResult, CostEstimate, DateWindow, FetchPlan, ItemRef


class ManualConnector(BaseConnector):
    """A source fed by hand or by direct submission, never polled."""

    capabilities = {Capability.METADATA, Capability.TRANSCRIPT}

    def discover(self, window: DateWindow) -> Iterable[ItemRef]:
        # Nothing to discover — items arrive already created. A scheduler that
        # calls this for a manual source should find it simply never due
        # (`Source.poll_interval_minutes = 0`), not land here at all.
        return []

    def fetch_metadata(self, refs: list[ItemRef]) -> Iterable[object]:
        raise NotImplementedError(
            "ManualConnector does not fetch — content for a manual source is "
            "created directly by whatever produced it (see incident_intake.py)."
        )

    def fetch_content(self, ref: ItemRef) -> ContentResult:
        raise NotImplementedError(
            "ManualConnector does not fetch — content for a manual source is "
            "created directly by whatever produced it (see incident_intake.py)."
        )

    def estimate_cost(self, plan: FetchPlan) -> CostEstimate:
        from decimal import Decimal

        return CostEstimate(currency="USD", amount=Decimal("0"), units={})
