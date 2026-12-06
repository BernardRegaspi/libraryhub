import json
from datetime import date

import httpx

from app.integrations.koha.exceptions import KohaConnectionError, KohaRequestError
from app.services.dashboard_counts import build_koha_metrics, count_collection

TODAY = date(2026, 12, 6)


class FakeKoha:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def get_json(self, path, params=None, **kwargs):
        params = params or {}
        self.calls.append((path, params))
        return self.handler(path, params)


def _count(total):
    return [], httpx.Headers({"X-Total-Count": str(total)})


def _paths(client):
    return [path for path, _params in client.calls]


def test_count_reads_the_total_header_and_forces_one_row():
    client = FakeKoha(lambda path, params: _count(12))
    outcome = count_collection(client, "/items", {"q": "{}"})
    assert outcome.kind == "ok"
    assert outcome.value == 12
    assert client.calls[0][1]["_per_page"] == 1
    assert "_page" not in client.calls[0][1]


def test_missing_total_is_rejected():
    client = FakeKoha(lambda path, params: ([], httpx.Headers()))
    outcome = count_collection(client, "/items", {})
    assert outcome.kind == "rejected"
    assert outcome.value is None


def _raise_request(path, params):
    raise KohaRequestError(400, [], None)


def _raise_connection(path, params):
    raise KohaConnectionError()


def test_request_error_is_rejected_and_connection_error_fails():
    rejected = FakeKoha(_raise_request)
    failed = FakeKoha(_raise_connection)
    assert count_collection(rejected, "/holds", {}).kind == "rejected"
    assert count_collection(failed, "/holds", {}).kind == "failed"


def test_unmapped_department_does_not_call_koha():
    client = FakeKoha(lambda path, params: _count(1))
    metrics = build_koha_metrics(
        client,
        scope="department",
        branch=None,
        departments=[],
        range_key="14d",
        today=TODAY,
    )
    assert client.calls == []
    assert metrics["status"] == "not_checked"
    assert metrics["snapshots"] == {
        "items": None,
        "active_loans": None,
        "overdue_loans": None,
        "open_holds": None,
        "patrons": None,
    }
    assert metrics["circulation"] is None
    assert metrics["comparison"] is None


def test_department_counts_use_branch_filters():
    def handler(path, params):
        if path == "/items":
            return _count(10)
        if path == "/patrons":
            return _count(4)
        if path == "/holds":
            return _count(2)
        if path == "/checkouts" and "checkout_date" not in params.get("q", "") and "due_date" not in params.get("q", ""):
            return _count(3)
        return _count(1)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="department",
        branch="UCL",
        departments=[],
        range_key="today",
        today=TODAY,
    )
    assert metrics["status"] == "connected"
    assert metrics["snapshots"]["items"] == 10
    assert metrics["snapshots"]["patrons"] == 4
    assert metrics["snapshots"]["active_loans"] == 3
    assert metrics["snapshots"]["open_holds"] == 2
    assert metrics["circulation"]["total"] == 1
    assert metrics["circulation"]["days"] == [{"date": "2026-12-06", "checkouts": 1}]
    assert metrics["comparison"] is None
    item_query = json.loads(client.calls[0][1]["q"])
    assert item_query == {"home_library_id": "UCL"}
    assert client.calls[0][0] == "/items"
    patron_query = json.loads(next(params["q"] for path, params in client.calls if path == "/patrons"))
    assert patron_query == {"library_id": "UCL"}
    loan_calls = [params for path, params in client.calls if path == "/checkouts"]
    assert "checked_in" not in loan_calls[0]
    assert json.loads(loan_calls[0]["q"]) == {"library_id": "UCL"}
    assert json.loads(loan_calls[1]["q"]) == {
        "-and": [{"library_id": "UCL"}, {"due_date": {"<": "2026-12-06"}}]
    }
    series_query = json.loads(loan_calls[2]["q"])
    assert series_query["-and"][0] == {"library_id": "UCL"}
    assert series_query["-and"][1]["checkout_date"]["-between"][0] == "2026-12-06T00:00:00+08:00"


def test_rejected_library_filter_skips_overdue_and_the_series():
    def handler(path, params):
        if path == "/checkouts":
            raise KohaRequestError(400, ["library_id"], None)
        return _count(5)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="department",
        branch="UCL",
        departments=[],
        range_key="14d",
        today=TODAY,
    )
    assert metrics["status"] == "degraded"
    assert metrics["snapshots"]["active_loans"] is None
    assert metrics["snapshots"]["overdue_loans"] is None
    assert metrics["circulation"] is None
    assert _paths(client).count("/checkouts") == 1


def test_rejected_first_series_day_stops():
    def handler(path, params):
        if path == "/checkouts" and "checkout_date" in params.get("q", ""):
            raise KohaRequestError(400, ["checkout_date"], None)
        return _count(2)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="all",
        branch=None,
        departments=[],
        range_key="7d",
        today=TODAY,
    )
    assert metrics["circulation"] is None
    assert metrics["status"] == "degraded"
    series_calls = [
        params for path, params in client.calls if path == "/checkouts" and "checkout_date" in params.get("q", "")
    ]
    assert len(series_calls) == 1


def test_rejected_holds_leave_the_other_counts():
    def handler(path, params):
        if path == "/holds":
            raise KohaRequestError(400, ["status"], None)
        return _count(6)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="all",
        branch=None,
        departments=[],
        range_key="today",
        today=TODAY,
    )
    assert metrics["snapshots"]["open_holds"] is None
    assert metrics["snapshots"]["items"] == 6
    assert metrics["status"] == "degraded"
    assert len([path for path, _params in client.calls if path == "/holds"]) == 1


def test_server_request_errors_make_metrics_unavailable():
    def handler(path, params):
        raise KohaRequestError(500, ["errors"], None)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="all",
        branch=None,
        departments=[],
        range_key="today",
        today=TODAY,
    )
    assert metrics["status"] == "unavailable"
    assert all(value is None for value in metrics["snapshots"].values())
    assert metrics["circulation"] is None
    assert metrics["comparison"] is None


def test_all_connection_failures_are_unavailable():
    client = FakeKoha(lambda path, params: (_ for _ in ()).throw(KohaConnectionError()))
    metrics = build_koha_metrics(
        client,
        scope="all",
        branch=None,
        departments=[],
        range_key="today",
        today=TODAY,
    )
    assert metrics["status"] == "unavailable"
    assert all(value is None for value in metrics["snapshots"].values())
    assert metrics["circulation"] is None
    assert metrics["comparison"] is None


def test_comparison_keeps_loan_bars_when_overdue_is_rejected():
    departments = [
        {"id": "a", "name": "Alpha", "code": "A", "branch": "AAA"},
        {"id": "b", "name": "Beta", "code": "B", "branch": None},
    ]

    def handler(path, params):
        query = params.get("q", "")
        if path == "/checkouts" and "due_date" in query and "library_id" in query:
            raise KohaRequestError(400, ["due_date"], None)
        if path == "/checkouts" and "AAA" in query and "checkout_date" not in query and "due_date" not in query:
            return _count(8)
        return _count(1)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="all",
        branch=None,
        departments=departments,
        range_key="today",
        today=TODAY,
    )
    assert metrics["comparison"] == [
        {
            "department_id": "a",
            "name": "Alpha",
            "code": "A",
            "branch_mapped": True,
            "active_loans": 8,
            "overdue_loans": None,
        },
        {
            "department_id": "b",
            "name": "Beta",
            "code": "B",
            "branch_mapped": False,
            "active_loans": None,
            "overdue_loans": None,
        },
    ]
    overdue_probes = [
        params
        for path, params in client.calls
        if path == "/checkouts" and "due_date" in params.get("q", "") and "AAA" in params.get("q", "")
    ]
    assert len(overdue_probes) == 1


def test_rejected_department_loan_filter_omits_comparison():
    departments = [
        {"id": "a", "name": "Alpha", "code": "A", "branch": "AAA"},
        {"id": "c", "name": "Gamma", "code": "C", "branch": "CCC"},
    ]

    def handler(path, params):
        query = params.get("q", "")
        if path == "/checkouts" and "library_id" in query and "checkout_date" not in query and "due_date" not in query:
            raise KohaRequestError(400, ["library_id"], None)
        return _count(1)

    client = FakeKoha(handler)
    metrics = build_koha_metrics(
        client,
        scope="all",
        branch=None,
        departments=departments,
        range_key="today",
        today=TODAY,
    )
    assert metrics["comparison"] is None
    scoped = [
        params
        for path, params in client.calls
        if path == "/checkouts" and "library_id" in params.get("q", "")
    ]
    assert len(scoped) == 1