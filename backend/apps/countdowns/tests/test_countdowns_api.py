"""Countdowns: days left to an end date, with the days the commitment was broken marked one by one."""

from datetime import date

import pytest

from apps.countdowns import services
from apps.countdowns.models import Countdown

pytestmark = pytest.mark.django_db

URL = "/api/v1/countdowns/"


@pytest.fixture
def today(monkeypatch):
    """Pin the user's today; call the fixture with a date to move it."""

    def _set(day: date) -> None:
        monkeypatch.setattr(services, "today_for", lambda user: day)

    _set(date(2026, 11, 30))
    return _set


@pytest.fixture
def diet(auth_client, today):
    response = auth_client.post(
        URL, {"title": "Diet", "start_date": "2026-11-30", "end_date": "2027-07-30"}, format="json"
    )
    assert response.status_code == 201
    return response.data


def _mark(client, countdown_id, broken=True, day=None):
    body = {"broken": broken} | ({"date": day} if day else {})
    return client.post(f"{URL}{countdown_id}/broken/", body, format="json")


def test_first_day_counts_down_to_the_end(diet):
    summary = diet["summary"]

    assert summary["status"] == "active"
    assert summary["total_days"] == 243
    assert summary["day_number"] == 1
    assert summary["days_left"] == 242
    assert summary["broken_days"] == 0
    assert summary["clean_streak"] == 1
    assert summary["today_broken"] is False


def test_marking_today_and_a_past_day(auth_client, diet, today):
    today(date(2026, 12, 10))

    assert _mark(auth_client, diet["id"], day="2026-12-03").status_code == 200
    summary = _mark(auth_client, diet["id"]).data["summary"]

    assert summary["day_number"] == 11
    assert summary["broken_dates"] == ["2026-12-03", "2026-12-10"]
    assert summary["broken_days"] == 2
    assert summary["kept_days"] == 9
    assert summary["today_broken"] is True
    assert summary["clean_streak"] == 0

    cleared = _mark(auth_client, diet["id"], broken=False).data["summary"]
    assert cleared["today_broken"] is False
    assert cleared["clean_streak"] == 7  # Dec 4 .. Dec 10


def test_marking_twice_is_one_lapse(auth_client, diet):
    _mark(auth_client, diet["id"])
    assert _mark(auth_client, diet["id"]).data["summary"]["broken_days"] == 1


def test_future_and_out_of_range_days_are_refused(auth_client, diet):
    assert _mark(auth_client, diet["id"], day="2026-12-01").status_code == 400
    assert _mark(auth_client, diet["id"], day="2026-11-29").status_code == 400


def test_before_the_start_and_after_the_end(auth_client, diet, today):
    today(date(2026, 11, 25))
    upcoming = auth_client.get(f"{URL}{diet['id']}/").data["summary"]
    assert upcoming["status"] == "upcoming"
    assert upcoming["days_until_start"] == 5
    assert upcoming["days_left"] == 243
    assert upcoming["progress"] == 0

    today(date(2027, 8, 15))
    finished = auth_client.get(f"{URL}{diet['id']}/").data["summary"]
    assert finished["status"] == "finished"
    assert finished["days_left"] == 0
    assert finished["kept_days"] == 243
    assert finished["progress"] == 100


def test_last_day_has_zero_days_left(auth_client, diet, today):
    today(date(2027, 7, 30))

    summary = auth_client.get(f"{URL}{diet['id']}/").data["summary"]

    assert summary["status"] == "active"
    assert summary["day_number"] == 243
    assert summary["days_left"] == 0


def test_end_before_start_is_refused(auth_client, diet):
    bad = auth_client.post(URL, {"title": "X", "start_date": "2026-12-10", "end_date": "2026-12-01"}, format="json")
    assert bad.status_code == 400
    assert auth_client.patch(f"{URL}{diet['id']}/", {"end_date": "2026-11-01"}, format="json").status_code == 400


def test_dashboard_filter_edit_and_delete(auth_client, diet):
    auth_client.post(
        URL,
        {"title": "Hidden", "start_date": "2026-11-30", "end_date": "2026-12-30", "show_on_dashboard": False},
        format="json",
    )

    assert [c["title"] for c in auth_client.get(URL).data] == ["Diet", "Hidden"]
    assert [c["title"] for c in auth_client.get(URL, {"dashboard": "1"}).data] == ["Diet"]

    renamed = auth_client.patch(f"{URL}{diet['id']}/", {"title": "  Diet 2  "}, format="json")
    assert renamed.data["title"] == "Diet 2"

    assert auth_client.delete(f"{URL}{diet['id']}/").status_code == 204
    assert not Countdown.objects.filter(pk=diet["id"]).exists()
    assert Countdown.all_objects.filter(pk=diet["id"]).exists()


def test_countdowns_are_private(client_for, stranger, diet):
    other = client_for(stranger)

    assert other.get(URL).data == []
    assert other.get(f"{URL}{diet['id']}/").status_code == 404
    assert _mark(other, diet["id"]).status_code == 404
