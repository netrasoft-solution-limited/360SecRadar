"""Search data inside the cycle (Mark, 20 Nov)."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from apps.connectors.providers.dataforseo import DataForSeo, DataForSeoError
from apps.evidence.models import Observation
from apps.operations.models import CostEvent
from apps.scoring import opportunities, search_data
from apps.scoring.models import Candidate
from apps.scoring.tests import test_signal_rank as shared
from apps.tenancy.context import scoped

pytestmark = pytest.mark.django_db

evidence = shared.evidence
acme = shared.acme


def ok(result):
    return {"status_code": 20000, "status_message": "Ok.",
            "tasks": [{"status_code": 20000, "cost": 0.05, "result": result}]}


def transport(calls):
    def respond(url, payload):
        calls.append((url, payload))
        if "search_volume" in url:
            return ok([{"keyword": k, "search_volume": 14800, "competition": "LOW",
                        "monthly_searches": [{"year": 2026, "month": 10, "search_volume": 12100},
                                             {"year": 2026, "month": 9, "search_volume": 14800}]}
                       for k in payload[0]["keywords"]])
        start = date.fromisoformat(payload[0]["date_from"])
        data = []
        for n in range(56):
            day = start + timedelta(days=n)
            value = 60 if n >= 28 else 40
            data.append({"date_from": day.isoformat(), "date_to": day.isoformat(),
                         "values": [value] * len(payload[0]["keywords"]),
                         "missing_data": False})
        return ok([{"items": [{"type": "google_trends_graph",
                               "keywords": payload[0]["keywords"], "data": data}]}])
    return respond


def test_a_failed_task_is_an_error_not_zeros():
    api = DataForSeo(login="l", password="p", transport=lambda url, payload: {
        "status_code": 20000, "tasks": [{"status_code": 40501, "status_message": "Invalid Field"}]})

    with pytest.raises(DataForSeoError, match="40501 Invalid Field"):
        api.volumes(["spermidine"])


def test_refresh_stores_dated_readings_and_attaches_them_without_withdrawing_approval(acme):
    with scoped(acme):
        candidate = opportunities.create(acme, name="Spermidine", actor_label="abu")
        Candidate.objects.filter(pk=candidate.pk).update(approved_at="2026-11-20T00:00:00Z")
    calls = []
    api = DataForSeo(login="l", password="p", transport=transport(calls))

    with scoped(acme):
        result = search_data.refresh(acme, actor_label="cycle", client=api)
        candidate.refresh_from_db()

    volume = Observation.objects.get(metric_kind="rolling_monthly_search_estimate")
    trends = Observation.objects.get(metric_kind="trends_relative_interest")
    assert volume.metric_label == "14,800 a month (12-month average); 12,100 in Oct 2026"
    assert volume.period == "12 months to Oct 2026" and "rounded into ranges" in volume.limitations
    assert trends.metric_label.endswith(": +50%")
    assert result["attached"] == 2 and candidate.approved_at is not None
    assert CostEvent.objects.get(provider="dataforseo").estimated_usd == Decimal("0.10")


def test_without_a_provider_the_cycle_says_so():
    assert search_data.available() is False


# ── Through Treg (Mark, 5 Dec) ─────────────────────────────────────────────


class _Response:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body or {}, headers or {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def test_through_treg_the_same_calls_go_to_the_gateway_without_item_types():
    calls = []
    api = DataForSeo(treg_token="t", transport=transport(calls))

    api.trends(["spermidine"], date_from=date(2026, 11, 1), date_to=date(2026, 11, 28))
    api.volumes(["spermidine"])

    assert api.via == "treg"
    assert calls[0][0] == ("https://treg.to/call/dataforseo/"
                           "keywords_data/google_trends/explore/live")
    assert "item_types" not in calls[0][1][0]
    assert calls[1][0].endswith("/keywords_data/google_ads/search_volume/live")


def test_treg_reports_its_own_charge_and_its_refusals():
    api = DataForSeo(treg_token="t")
    body = ok([{"keyword": "spermidine", "search_volume": 10, "monthly_searches": []}])

    api._charged = None
    assert api._treg_body(_Response(body=body, headers={"X-Treg-Cost-Micro": "90000"})) == body
    assert api._charged == Decimal("0.09")

    with pytest.raises(DataForSeoError, match="insufficient_balance"):
        api._treg_body(_Response(402, {"error": "insufficient_balance"},
                                 {"X-Treg-Error": "1"}))


def test_a_treg_token_routes_search_data_through_treg_and_says_so(acme):
    from apps.connectors.factory import dataforseo_for
    from apps.sources.models import AcquisitionProvider

    treg = AcquisitionProvider.objects.get(kind=AcquisitionProvider.Kind.TREG)
    assert search_data.available() is False
    treg.set_credentials({"token": "t"}, actor_label="abu")
    treg.save()

    assert search_data.available() is True
    assert dataforseo_for().via == "treg"

    with scoped(acme):
        opportunities.create(acme, name="Spermidine", actor_label="abu")
    calls = []
    with scoped(acme):
        search_data.refresh(acme, actor_label="cycle",
                            client=DataForSeo(treg_token="t", transport=transport(calls)))
    reading = Observation.objects.filter(query="spermidine").order_by("pk").first()
    assert reading.provider.endswith("(through Treg)")
    assert CostEvent.objects.filter(provider="treg").exists()


def test_a_refresh_stops_before_a_call_that_would_pass_the_limits(acme):
    from apps.sources.models import AcquisitionProvider

    treg = AcquisitionProvider.objects.get(kind=AcquisitionProvider.Kind.TREG)
    treg.set_credentials({"token": "t"}, actor_label="abu")
    treg.per_run_max_usd = Decimal("0.11")
    treg.monthly_cap_usd = Decimal("2")
    treg.save()
    with scoped(acme):
        for name in ["Spermidine", "Ergothioneine", "Urolithin A", "Berberine", "NMN", "NAD"]:
            opportunities.create(acme, name=name, actor_label="abu")
    calls = []
    with scoped(acme):
        result = search_data.refresh(acme, actor_label="cycle",
                                     client=DataForSeo(treg_token="t", transport=transport(calls)))

    assert len(calls) == 2, "the volume call and one Trends group, then it stops"
    assert "Stopped before 1 Trends query" in result["stopped"]
    assert "Stopped before" in search_data.describe(result)


def test_trends_compares_queries_of_similar_volume_together(acme):
    with scoped(acme):
        for name in ["aa", "bb", "cc", "dd", "ee", "ff"]:
            opportunities.create(acme, name=name, actor_label="abu")
    calls = []
    base = transport(calls)

    def respond(url, payload):
        if "search_volume" in url:
            calls.append((url, payload))
            return ok([{"keyword": k, "search_volume": 10 if k == "bb" else 100000,
                        "monthly_searches": []} for k in payload[0]["keywords"]])
        return base(url, payload)

    with scoped(acme):
        search_data.refresh(acme, actor_label="cycle",
                            client=DataForSeo(login="l", password="p", transport=respond))

    trends_groups = [payload[0]["keywords"] for url, payload in calls if "trends" in url]
    assert trends_groups[-1] == ["bb"], "the long-tail query is not scaled against big ones"


def test_a_reading_with_no_trends_baseline_is_not_called_no_demand():
    from apps.evidence.services.trends_import import Reading

    none = Reading(term="creatine for women over 50", geography="US",
                   current_from=date(2026, 11, 9), current_to=date(2026, 12, 6),
                   baseline_from=date(2026, 10, 12), baseline_to=date(2026, 11, 8),
                   current=0, baseline=0)
    small = Reading(term="berberine", geography="US",
                    current_from=date(2026, 11, 9), current_to=date(2026, 12, 6),
                    baseline_from=date(2026, 10, 12), baseline_to=date(2026, 11, 8),
                    current=7.6, baseline=8.3)

    sparse = Reading(term="ergothioneine", geography="US",
                     current_from=date(2026, 11, 9), current_to=date(2026, 12, 6),
                     baseline_from=date(2026, 10, 12), baseline_to=date(2026, 11, 8),
                     current=3.6, baseline=0.9)

    assert "not evidence of no demand" in none.label
    assert "7.6" in small.label and "8.3" in small.label and "-8%" in small.label
    assert "too sparse" in sparse.label and "%" not in sparse.label

