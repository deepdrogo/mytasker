"""A repeating task with a start and an end shows on every day of its span and is ticked day by day."""

from datetime import timedelta

import pytest

from apps.tasks.models import Task
from common.tz import day_bounds, today_for

pytestmark = pytest.mark.django_db


def _span_task(client, start_offset: int, end_offset: int, user, recurrence=True, title="Bank Circle"):
    today = today_for(user)
    start, _ = day_bounds(user, today + timedelta(days=start_offset))
    _, end = day_bounds(user, today + timedelta(days=end_offset))
    body = {"title": title, "start_at": start.isoformat(), "due_at": (end - timedelta(minutes=1)).isoformat()}
    if recurrence:
        body["recurrence"] = {"freq": "daily"}
    return client.post("/api/v1/tasks/", body, format="json").data


def _titles(client, view):
    return [row["title"] for row in client.get("/api/v1/tasks/", {"view": view}).data["results"]]


def test_repeating_span_starting_tomorrow_shows_on_tomorrow_not_today(client_for, user):
    client = client_for(user)
    _span_task(client, 1, 4, user)

    assert "Bank Circle" in _titles(client, "tomorrow")
    assert "Bank Circle" not in _titles(client, "today")


def test_repeating_span_shows_on_every_day_inside_it(client_for, user):
    client = client_for(user)
    _span_task(client, -1, 3, user)

    assert "Bank Circle" in _titles(client, "today")
    assert "Bank Circle" in _titles(client, "tomorrow")


def test_a_span_without_repeat_keeps_the_old_rule(client_for, user):
    client = client_for(user)
    _span_task(client, -1, 3, user, recurrence=False, title="Plain span")

    assert "Plain span" not in _titles(client, "today")
    assert "Plain span" not in _titles(client, "tomorrow")


def test_ticking_a_repeating_span_marks_the_day_and_keeps_the_task_open(client_for, user):
    client = client_for(user)
    task = _span_task(client, -1, 3, user)

    response = client.post(f"/api/v1/tasks/{task['id']}/checkin/", {"checked": True}, format="json")

    assert response.status_code == 200
    assert Task.objects.get(pk=task["id"]).status == Task.Status.TODO
    row = next(row for row in client.get("/api/v1/tasks/", {"view": "today"}).data["results"] if row["id"] == task["id"])
    assert row["today_checked"] is True
    assert Task.objects.filter(recurrence_parent_id=task["id"]).count() == 0


def test_no_checkin_before_the_span_starts(client_for, user):
    client = client_for(user)
    task = _span_task(client, 1, 4, user)

    response = client.post(f"/api/v1/tasks/{task['id']}/checkin/", {"checked": True}, format="json")

    assert response.status_code == 400


def _end_of(user, offset: int):
    _, end = day_bounds(user, today_for(user) + timedelta(days=offset))
    return end - timedelta(minutes=1)


def test_moving_a_repeating_span_to_tomorrow_skips_today_and_keeps_the_end(client_for, user):
    client = client_for(user)
    task = _span_task(client, -1, 3, user)
    end_before = Task.objects.get(pk=task["id"]).due_at

    response = client.post(
        "/api/v1/tasks/bulk-reschedule/", {"task_ids": [task["id"]], "due_at": _end_of(user, 1).isoformat()}, format="json"
    )

    assert response.data["updated"] == [task["id"]]
    moved = Task.objects.get(pk=task["id"])
    assert moved.start_at == day_bounds(user, today_for(user) + timedelta(days=1))[0]
    assert moved.due_at == end_before
    assert "Bank Circle" not in _titles(client, "today")
    assert "Bank Circle" in _titles(client, "tomorrow")


def test_moving_a_repeating_span_past_its_end_stretches_it(client_for, user):
    client = client_for(user)
    task = _span_task(client, -2, 0, user)

    client.post("/api/v1/tasks/bulk-reschedule/", {"task_ids": [task["id"]], "due_at": _end_of(user, 1).isoformat()}, format="json")

    moved = Task.objects.get(pk=task["id"])
    assert moved.due_at == _end_of(user, 1)
    assert "Bank Circle" in _titles(client, "tomorrow")
    assert "Bank Circle" not in _titles(client, "today")


def test_moving_a_plain_task_to_tomorrow_works_as_before(client_for, user):
    client = client_for(user)
    task = client.post("/api/v1/tasks/", {"title": "Plain", "due_at": _end_of(user, 0).isoformat()}, format="json").data

    client.post("/api/v1/tasks/bulk-reschedule/", {"task_ids": [task["id"]], "due_at": _end_of(user, 1).isoformat()}, format="json")

    assert "Plain" in _titles(client, "tomorrow")
    assert "Plain" not in _titles(client, "today")


def test_a_start_after_the_new_due_moves_with_it_instead_of_failing(client_for, user):
    client = client_for(user)
    task = _span_task(client, 3, 5, user, recurrence=False, title="Later span")

    response = client.post(
        "/api/v1/tasks/bulk-reschedule/", {"task_ids": [task["id"]], "due_at": _end_of(user, 1).isoformat()}, format="json"
    )

    assert response.data["updated"] == [task["id"]]
    moved = Task.objects.get(pk=task["id"])
    assert moved.start_at == day_bounds(user, today_for(user) + timedelta(days=1))[0]
    assert moved.due_at == _end_of(user, 1)


def _on_day(client, user, offset):
    day = (today_for(user) + timedelta(days=offset)).isoformat()
    return [row["title"] for row in client.get("/api/v1/tasks/", {"due_on": day}).data["results"]]


def test_day_page_shows_a_repeating_span_on_every_day_inside_it(client_for, user):
    """The Day page (any picked date) follows Today / Tomorrow: Monday through Friday shows on Monday too."""
    client = client_for(user)
    _span_task(client, 2, 6, user)

    assert "Bank Circle" not in _on_day(client, user, 1)
    for offset in range(2, 7):
        assert "Bank Circle" in _on_day(client, user, offset)
    assert "Bank Circle" not in _on_day(client, user, 7)


def test_day_page_keeps_a_plain_span_on_its_due_day_only(client_for, user):
    client = client_for(user)
    _span_task(client, 2, 6, user, recurrence=False, title="Plain span")

    assert "Plain span" not in _on_day(client, user, 2)
    assert "Plain span" in _on_day(client, user, 6)
