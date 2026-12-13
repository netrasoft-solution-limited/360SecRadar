"""The domain pack the models are given, and its version.

A literal for now. `apps.domains` will own the versioned pack (PRD §5
principle 4 keeps domain-specific concepts out of the core schema), and
when it does this module is the single place that changes. The gate, the
extractor and signal detection all read it from here, so the three cannot
disagree about what the domain is.

360SecRadar's domain pack (`domain_pack()` below is the only thing that
changes when this pipeline is pointed at a different product; the pipeline
around it is domain-agnostic by design).
"""
from __future__ import annotations

#: Recorded on every signal and output built from it (PRD §8). Bump it whenever
#: the text below changes, so a signal stays explainable against the pack it
#: was actually detected with.
DOMAIN_PACK_VERSION = "360secradar-civil-society-threats@2026-12-13"


def domain_pack() -> str:
    return (
        "Digital security threats against African civil society: phishing and "
        "credential-theft campaigns, spyware and stalkerware, account takeover, "
        "DDoS and platform/infrastructure attacks, device seizure or forced "
        "unlock, platform takedowns and content removal, and coordinated online "
        "harassment, where the target is a human rights defender, journalist, "
        "activist, or the civil society organisation they work for or with. "
        "Adjacent: internet shutdowns and network-level censorship (as tracked "
        "by OONI), legal or physical actions against someone that followed one "
        "of the above (an arrest after a phishing compromise, for instance), "
        "and the mitigations and protective practices organisations adopt in "
        "response. "
        "Out of scope: ordinary commercial cybercrime with no civil-society "
        "or human-rights-defender angle, and general consumer security advice "
        "with no reported incident behind it."
    )


#: The claim kinds valid for THIS domain pack. `apps.enrichment.extraction`
#: puts this in the prompt next to the domain description, because
#: `enrichment.models.Claim.Kind` carries both these kinds and an earlier
#: set from a different domain, kept side by side so existing tests and
#: fixtures don't need either set removed — the model must be told which
#: subset applies, or it has no way to know the other kinds are not live
#: options here.
CLAIM_KINDS = "indicator | tactic | impact | attribution | mitigation | other"
