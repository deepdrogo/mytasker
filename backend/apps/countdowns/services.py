from __future__ import annotations

from datetime import date, timedelta

from django.db import transaction

from apps.countdowns.models import Countdown, CountdownLapse
from apps.translations.services import request_translation
from common.exceptions import NotFound, ValidationFailed
from common.tz import today_for

FIELDS = ("title", "start_date", "end_date", "show_on_dashboard", "order")

UPCOMING, ACTIVE, FINISHED = "upcoming", "active", "finished"


def get_countdown(user, countdown_id: int) -> Countdown:
    countdown = Countdown.objects.filter(pk=countdown_id, owner=user).first()
    if countdown is None:
        raise NotFound("Countdown not found.")
    return countdown


def _check_range(start: date, end: date) -> None:
    if end < start:
        raise ValidationFailed("The end date cannot be before the start.", fields={"end_date": ["Before the start."]})


def summarize(countdown: Countdown, today: date, lapses: list[date]) -> dict:
    """
    Day 1 is the start date and the end date is the last day, so a countdown always has at least one day.
    `days_left` counts the days after today up to the end: 0 on the last day. Lapses outside the countdown's
    days so far (left behind by a date change) are kept in the database but never counted.
    """
    start, end = countdown.start_date, countdown.end_date
    total = (end - start).days + 1
    if today < start:
        status, elapsed, days_left = UPCOMING, 0, total
    elif today > end:
        status, elapsed, days_left = FINISHED, total, 0
    else:
        status, elapsed, days_left = ACTIVE, (today - start).days + 1, (end - today).days

    last_counted = min(today, end)
    broken = sorted(d for d in set(lapses) if start <= d <= last_counted)
    broken_set = set(broken)

    streak = 0
    day = last_counted
    while day >= start and day not in broken_set:
        streak += 1
        day -= timedelta(days=1)

    return {
        "status": status,
        "today": today,
        "total_days": total,
        "day_number": elapsed if status == ACTIVE else 0,
        "elapsed_days": elapsed,
        "days_left": days_left,
        "days_until_start": (start - today).days if status == UPCOMING else 0,
        "progress": round(elapsed / total * 100, 1),
        "broken_days": len(broken),
        "kept_days": elapsed - len(broken),
        "broken_dates": broken,
        "today_broken": today in broken_set,
        "clean_streak": streak,
    }


def with_summaries(user, countdowns) -> list[tuple[Countdown, dict]]:
    countdowns = list(countdowns)
    today = today_for(user)
    lapses: dict[int, list[date]] = {c.pk: [] for c in countdowns}
    for countdown_id, day in CountdownLapse.objects.filter(countdown__in=countdowns).values_list(
        "countdown_id", "date"
    ):
        lapses[countdown_id].append(day)
    return [(c, summarize(c, today, lapses[c.pk])) for c in countdowns]


def list_countdowns(user, *, dashboard_only: bool = False):
    qs = Countdown.objects.filter(owner=user)
    if dashboard_only:
        qs = qs.filter(show_on_dashboard=True)
    return qs


def create_countdown(user, **fields) -> Countdown:
    title = (fields.get("title") or "").strip()
    if not title:
        raise ValidationFailed("Title is required.", fields={"title": ["This field is required."]})
    data = {k: v for k, v in fields.items() if k in FIELDS}
    data["title"] = title
    _check_range(data["start_date"], data["end_date"])
    if "order" not in data:
        last = Countdown.objects.filter(owner=user).order_by("-order").values_list("order", flat=True).first()
        data["order"] = (last or 0) + 1
    countdown = Countdown.objects.create(owner=user, **data)
    request_translation("countdown", countdown.pk)
    return countdown


@transaction.atomic
def update_countdown(user, countdown_id: int, **fields) -> Countdown:
    countdown = get_countdown(user, countdown_id)
    changed = []
    for key, value in fields.items():
        if key not in FIELDS:
            continue
        if key == "title":
            value = (value or "").strip()
            if not value:
                raise ValidationFailed("Title is required.", fields={"title": ["This field is required."]})
        setattr(countdown, key, value)
        changed.append(key)
    _check_range(countdown.start_date, countdown.end_date)
    if changed:
        countdown.save(update_fields=[*changed, "updated_at"])
        if "title" in changed:
            request_translation("countdown", countdown.pk)
    return countdown


def delete_countdown(user, countdown_id: int) -> None:
    get_countdown(user, countdown_id).soft_delete()


@transaction.atomic
def set_broken(user, countdown_id: int, *, broken: bool, day: date | None = None) -> Countdown:
    """Mark (or clear) a broken day. Only days of the countdown up to today can be marked - not the future."""
    countdown = get_countdown(user, countdown_id)
    today = today_for(user)
    day = day or today
    if day > today:
        raise ValidationFailed(
            "A day that has not happened yet cannot be marked.", fields={"date": ["In the future."]}
        )
    if not countdown.start_date <= day <= countdown.end_date:
        raise ValidationFailed("That day is outside the countdown.", fields={"date": ["Outside the countdown."]})
    if broken:
        CountdownLapse.objects.get_or_create(countdown=countdown, date=day)
    else:
        CountdownLapse.objects.filter(countdown=countdown, date=day).delete()
    return countdown
