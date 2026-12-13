from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.services.attendance_analytics import (
    AnalyticsError,
    classify_visit_group,
    completed_seconds,
    duration_band,
    hour_label,
    resolve_range,
    share_percents,
    summarize_visits,
    visitor_chart_payload,
)

MANILA = ZoneInfo("Asia/Manila")
AS_OF = datetime(2026, 12, 12, 15, 0, tzinfo=MANILA)


def _visit(**overrides):
    values = {
        "koha_patron_id": "9",
        "check_in_at": datetime(2026, 12, 11, 23, 30, tzinfo=MANILA),
        "check_out_at": datetime(2026, 12, 12, 1, 0, tzinfo=MANILA),
        "visit_status": "completed",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_today_range_is_the_manila_calendar_day():
    start, end = resolve_range("today", None, None, AS_OF)
    assert start == datetime(2026, 12, 12, 0, 0, tzinfo=MANILA)
    assert end == datetime(2026, 12, 13, 0, 0, tzinfo=MANILA)


def test_this_week_starts_monday():
    start, end = resolve_range("this_week", None, None, AS_OF)
    assert start == datetime(2026, 12, 7, 0, 0, tzinfo=MANILA)
    assert end == datetime(2026, 12, 13, 0, 0, tzinfo=MANILA)


def test_custom_range_longer_than_366_days_is_rejected():
    with pytest.raises(AnalyticsError) as caught:
        resolve_range("custom", "2025-01-01", "2026-12-12", AS_OF)
    assert caught.value.status_code == 422
    assert caught.value.code == "invalid_range"
    assert caught.value.message == "Choose a start date and an end date within 366 days."


@pytest.mark.parametrize(
    "start,end",
    [
        ("not-a-date", "2026-12-12"),
        ("2026-13-01", "2026-12-12"),
        ("2026-12-01", "2026-12-12T00:00:00"),
    ],
)
def test_unparseable_custom_date_raises_invalid_range(start, end):
    with pytest.raises(AnalyticsError) as caught:
        resolve_range("custom", start, end, AS_OF)
    assert caught.value.status_code == 422
    assert caught.value.code == "invalid_range"
    assert caught.value.message == "Choose a start date and an end date within 366 days."


def test_overnight_visit_counts_once_and_keeps_duration_after_midnight():
    visit = _visit()
    summary = summarize_visits([visit], as_of=AS_OF, stale_after_hours=12)
    assert summary["total_visits"] == 1
    assert summary["unique_visitors"] == 1
    assert summary["completed_seconds"] == 90 * 60


def test_open_and_corrected_without_checkout_stay_out_of_hours():
    open_visit = _visit(check_out_at=None, visit_status="active")
    corrected = _visit(
        koha_patron_id="10",
        check_out_at=None,
        visit_status="corrected",
    )
    summary = summarize_visits(
        [open_visit, corrected],
        as_of=AS_OF,
        stale_after_hours=12,
    )
    assert summary["total_visits"] == 2
    assert summary["completed_seconds"] == 0
    assert summary["average_seconds"] is None
    assert summary["median_seconds"] is None
    assert completed_seconds(open_visit) is None


def test_kiosk_checkout_counts_as_completed_hours():
    visit = _visit(
        check_in_at=datetime(2026, 12, 12, 13, 0, tzinfo=MANILA),
        check_out_at=datetime(2026, 12, 12, 17, 0, tzinfo=MANILA),
        visit_status="completed",
    )
    assert completed_seconds(visit) == 4 * 60 * 60


class FakeKoha:
    def __init__(self, patrons, categories, error=None):
        self.patrons = patrons
        self.categories = categories
        self.error = error
        self.patron_calls = 0
        self.category_calls = 0

    def get_patron(self, patron_id, *, embed=None):
        self.patron_calls += 1
        if self.error:
            raise self.error
        return self.patrons[patron_id]

    def list_patron_categories(self):
        self.category_calls += 1
        if self.error:
            raise self.error
        return self.categories


def test_ranking_classify_uses_stored_student_group():
    visit = _visit(patron_group="student")
    client = FakeKoha({}, [], error=RuntimeError("koha down"))
    assert classify_visit_group(visit, client, []) == "student"
    assert client.patron_calls == 0


def test_ranking_classify_null_group_reads_koha_category():
    visit = _visit(patron_group=None)
    client = FakeKoha(
        {9: {"patron_id": 9, "category_id": "ST"}},
        [{"patron_category_id": "ST", "name": "College Student"}],
    )
    assert classify_visit_group(visit, client, client.categories) == "student"
    assert client.category_calls == 0


def test_ranking_classify_does_not_relist_patron_categories():
    visit = _visit(patron_group=None)
    categories = [{"patron_category_id": "ST", "name": "College Student"}]

    class KohaReader:
        def get_patron(self, patron_id, *, embed=None):
            return {9: {"patron_id": 9, "category_id": "ST"}}[patron_id]

        def list_patron_categories(self):
            raise AssertionError("list_patron_categories should not run again")

    assert classify_visit_group(visit, KohaReader(), categories) == "student"


def test_exact_duration_boundaries_use_the_higher_band():
    assert duration_band(30 * 60) == "30_to_60"
    assert duration_band(60 * 60) == "1_to_2"
    assert duration_band(2 * 60 * 60) == "2_to_4"
    assert duration_band(4 * 60 * 60) == "over_4"
    assert duration_band(30 * 60 - 1) == "under_30"


def test_chart_hour_labels_match_the_peak_hours_axis():
    assert hour_label(7) == "7AM"
    assert hour_label(12) == "12PM"
    assert hour_label(18) == "6PM"


def test_department_shares_sum_to_one_hundred():
    assert share_percents([1, 1, 1]) == [34, 33, 33]
    assert share_percents([0, 0]) == [0, 0]


def test_visitor_charts_use_fixed_windows_and_include_weekend_peak_hours():
    college = SimpleNamespace(
        id="college",
        code="COLLEGE",
        name="College Library",
    )
    visits = [
        SimpleNamespace(
            department_id="college",
            check_in_at=datetime(2026, 12, 11, 9, 0, tzinfo=MANILA),
        ),
        SimpleNamespace(
            department_id="college",
            check_in_at=datetime(2026, 12, 12, 15, 0, tzinfo=MANILA),
        ),
    ]
    payload = visitor_chart_payload(visits, [college], AS_OF.date())
    assert len(payload["daily"]) == 30
    assert payload["daily"][0]["label"] == "11-13"
    assert payload["daily"][-1]["date"] == "2026-12-12"
    assert payload["daily"][-1]["visits"] == 1
    assert payload["daily"][-2]["visits"] == 1
    assert len(payload["monthly"]) == 12
    assert payload["monthly"][0]["label"] == "Jan"
    assert payload["monthly"][-1]["label"] == "Dec"
    assert payload["monthly"][-1]["visits"] == 2
    assert [row["label"] for row in payload["peak_hours"]] == [
        "7AM",
        "8AM",
        "9AM",
        "10AM",
        "11AM",
        "12PM",
        "1PM",
        "2PM",
        "3PM",
        "4PM",
        "5PM",
        "6PM",
    ]
    peak = {row["hour"]: row["visits"] for row in payload["peak_hours"]}
    assert peak[9] == 1
    assert peak[15] == 1
    assert payload["departments"] == [
        {
            "code": "COLLEGE",
            "short_label": "College",
            "label": "College Library",
            "visits": 2,
            "share": 100,
        }
    ]


def test_department_pie_counts_the_patrons_library():
    college = SimpleNamespace(id="college", code="COLLEGE", name="College Library")
    shs = SimpleNamespace(id="shs", code="SHS", name="Senior High School Library")
    visits = [
        SimpleNamespace(
            department_id="college",
            koha_patron_id="1",
            check_in_at=datetime(2026, 12, 11, 9, 0, tzinfo=MANILA),
        ),
        SimpleNamespace(
            department_id="college",
            koha_patron_id="346",
            check_in_at=datetime(2026, 12, 11, 10, 0, tzinfo=MANILA),
        ),
    ]
    payload = visitor_chart_payload(
        visits,
        [college, shs],
        AS_OF.date(),
        patron_departments={"1": "college", "346": "shs"},
    )
    by_code = {row["code"]: row["visits"] for row in payload["departments"]}
    assert by_code == {"COLLEGE": 1, "SHS": 1}