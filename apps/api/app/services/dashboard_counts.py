import json
from dataclasses import dataclass
from datetime import date

from app.integrations.koha.exceptions import KohaError, KohaRequestError
from app.integrations.koha.patron_query import build_patron_query
from app.services.dashboard_range import day_bounds_iso, window_dates


@dataclass(frozen=True)
class CountOutcome:
    value: int | None
    kind: str


def count_collection(client, path: str, params: dict) -> CountOutcome:
    query = {**params, "_per_page": 1}
    query.pop("_page", None)
    try:
        _body, headers = client.get_json(path, query)
    except KohaRequestError as exc:
        if exc.status_code >= 500:
            return CountOutcome(None, "failed")
        return CountOutcome(None, "rejected")
    except KohaError:
        return CountOutcome(None, "failed")
    total = headers.get("X-Total-Count")
    if total is None or not str(total).isdigit():
        return CountOutcome(None, "rejected")
    return CountOutcome(int(str(total)), "ok")


def _clause(branch: str | None, extra: dict | None) -> dict | None:
    parts: list[dict] = []
    if branch:
        parts.append({"library_id": branch})
    if extra:
        parts.append(extra)
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    return {"-and": parts}


def _with_query(params: dict, clause: dict | None) -> dict:
    if clause is None:
        return params
    return {**params, "q": json.dumps(clause)}


def _item_params(branch: str | None) -> dict:
    params: dict = {}
    if branch:
        params["q"] = json.dumps({"home_library_id": branch})
    return params


def _patron_params(branch: str | None) -> dict:
    params: dict = {}
    clause = build_patron_query("", library_id=branch) if branch else None
    if clause:
        params["q"] = json.dumps(clause)
    return params


def _checkout_params(branch: str | None, extra: dict | None = None) -> dict:
    return _with_query({}, _clause(branch, extra))


def _status(outcomes: list[CountOutcome]) -> str:
    if not outcomes:
        return "not_checked"
    if all(item.kind == "failed" for item in outcomes):
        return "unavailable"
    if any(item.kind != "ok" for item in outcomes):
        return "degraded"
    return "connected"


def _empty_snapshots() -> dict:
    return {
        "items": None,
        "active_loans": None,
        "overdue_loans": None,
        "open_holds": None,
        "patrons": None,
    }


def _series(client, outcomes: list[CountOutcome], branch: str | None, range_key: str, today: date):
    days = []
    for day in window_dates(range_key, today):
        start, end = day_bounds_iso(day)
        outcome = count_collection(
            client,
            "/checkouts",
            _checkout_params(branch, {"checkout_date": {"-between": [start, end]}}),
        )
        outcomes.append(outcome)
        if outcome.kind != "ok":
            return None
        days.append({"date": day.isoformat(), "checkouts": outcome.value})
    return {"total": sum(day["checkouts"] for day in days), "days": days}


def _comparison_rows(departments: list[dict], loans: dict, overdue: dict | None) -> list[dict]:
    ordered = sorted(departments, key=lambda row: row["name"])
    rows = []
    for row in ordered:
        mapped = bool(row["branch"])
        rows.append(
            {
                "department_id": str(row["id"]),
                "name": row["name"],
                "code": row["code"],
                "branch_mapped": mapped,
                "active_loans": loans.get(row["id"]) if mapped else None,
                "overdue_loans": None if overdue is None or not mapped else overdue.get(row["id"]),
            }
        )
    return rows


def _comparison(client, outcomes: list[CountOutcome], departments: list[dict], today: date, system_overdue_rejected: bool):
    mapped = [row for row in departments if row["branch"]]
    if not mapped:
        return _comparison_rows(departments, {}, None if system_overdue_rejected else {})
    loans: dict = {}
    for row in mapped:
        outcome = count_collection(client, "/checkouts", _checkout_params(row["branch"]))
        outcomes.append(outcome)
        if outcome.kind != "ok":
            return None
        loans[row["id"]] = outcome.value
    overdue: dict | None
    if system_overdue_rejected:
        overdue = None
    else:
        overdue = {}
        due = {"due_date": {"<": today.isoformat()}}
        for row in mapped:
            outcome = count_collection(client, "/checkouts", _checkout_params(row["branch"], due))
            outcomes.append(outcome)
            if outcome.kind != "ok":
                overdue = None
                break
            overdue[row["id"]] = outcome.value
    return _comparison_rows(departments, loans, overdue)


def build_koha_metrics(
    client,
    *,
    scope: str,
    branch: str | None,
    departments: list[dict],
    range_key: str,
    today: date,
) -> dict:
    snapshots = _empty_snapshots()
    if scope == "department" and not branch:
        return {
            "snapshots": snapshots,
            "circulation": None,
            "comparison": None,
            "status": "not_checked",
        }
    outcomes: list[CountOutcome] = []
    library = branch if scope == "department" else None
    items = count_collection(client, "/items", _item_params(library))
    patrons = count_collection(client, "/patrons", _patron_params(library))
    loans = count_collection(client, "/checkouts", _checkout_params(library))
    outcomes.extend([items, patrons, loans])
    if items.kind == "ok":
        snapshots["items"] = items.value
    if patrons.kind == "ok":
        snapshots["patrons"] = patrons.value
    overdue_rejected = False
    circulation = None
    if loans.kind == "ok":
        snapshots["active_loans"] = loans.value
        due = {"due_date": {"<": today.isoformat()}}
        overdue = count_collection(client, "/checkouts", _checkout_params(library, due))
        outcomes.append(overdue)
        overdue_rejected = overdue.kind != "ok"
        if overdue.kind == "ok":
            snapshots["overdue_loans"] = overdue.value
        circulation = _series(client, outcomes, library, range_key, today)
    holds = count_collection(
        client,
        "/holds",
        {"q": json.dumps({"status": {"-not_in": ["filled", "cancelled"]}})},
    )
    outcomes.append(holds)
    if holds.kind == "ok":
        snapshots["open_holds"] = holds.value
    comparison = None
    if scope == "all" and loans.kind == "ok":
        comparison = _comparison(client, outcomes, departments, today, overdue_rejected)
    return {
        "snapshots": snapshots,
        "circulation": circulation,
        "comparison": comparison,
        "status": _status(outcomes),
    }