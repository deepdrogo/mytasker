from __future__ import annotations

import django_filters as filters
from django.contrib.postgres.search import SearchQuery, SearchRank
from django.db.models import F, Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.tasks import selectors
from apps.tasks.models import Task
from common.tz import day_bounds, week_bounds


def _repeats_on(start, end) -> Q:
    """A repeating task with a start and an end belongs to every day of that span, not only its last one."""
    return Q(recurrence__isnull=False, start_at__isnull=False, start_at__lt=end, due_at__gte=start)


class TaskFilter(filters.FilterSet):
    kind = filters.CharFilter(field_name="kind")
    exclude_kind = filters.CharFilter(method="filter_exclude_kind")
    origin = filters.CharFilter(field_name="origin")
    status = filters.BaseInFilter(field_name="status")
    priority = filters.BaseInFilter(field_name="priority")
    project = filters.NumberFilter(field_name="project_id")
    has_project = filters.BooleanFilter(method="filter_has_project")
    assignee = filters.NumberFilter(method="filter_assignee")
    parent = filters.NumberFilter(field_name="parent_id")
    top_level = filters.BooleanFilter(method="filter_top_level")
    visibility = filters.CharFilter(field_name="visibility")
    tag = filters.CharFilter(method="filter_tag")
    due_before = filters.IsoDateTimeFilter(field_name="due_at", lookup_expr="lt")
    due_after = filters.IsoDateTimeFilter(field_name="due_at", lookup_expr="gte")
    has_due = filters.BooleanFilter(method="filter_has_due")
    # Long-term work ticked daily ("daily check-ins"); `is_ongoing=true` lists only those, `false` leaves them out.
    is_ongoing = filters.BooleanFilter(field_name="is_ongoing")
    # Client work; `is_client=true` is the Clients page, `false` hides it from a list.
    is_client = filters.BooleanFilter(field_name="is_client")
    # Advertising work: `is_ad=true` is the Ads page.
    is_ad = filters.BooleanFilter(field_name="is_ad")
    # Only tasks I own (`mine=true`), e.g. the People page listing what I handed to someone.
    mine = filters.BooleanFilter(method="filter_mine")
    # Work handed to me by someone else: `delegated=true` only that, `false` keeps it out of my own lists.
    delegated = filters.BooleanFilter(method="filter_delegated")
    # Work handed to me by one specific person (the "From <name>" page).
    delegated_by = filters.NumberFilter(method="filter_delegated_by")
    # Linked assistant's "For <name>" page: what I wrote into that account's lists.
    added_for = filters.NumberFilter(method="filter_added_for")
    completed = filters.BooleanFilter(method="filter_completed")
    overdue = filters.BooleanFilter(method="filter_overdue")
    view = filters.CharFilter(method="filter_view")
    # One chosen calendar day (the Day page): what is due on it, open only. Bounds in the user's timezone.
    due_on = filters.DateFilter(method="filter_due_on")
    # Inclusive window for the task calendar only. Does not change Today / Tomorrow.
    span_from = filters.DateFilter(method="filter_span_from")
    span_to = filters.DateFilter(method="filter_span_to")
    q = filters.CharFilter(method="filter_search")

    class Meta:
        model = Task
        fields: list[str] = []

    def filter_exclude_kind(self, queryset, name, value):
        kinds = [item.strip() for item in (value or "").split(",") if item.strip()]
        return queryset.exclude(kind__in=kinds) if kinds else queryset

    def filter_assignee(self, queryset, name, value):
        return queryset.filter(Q(assignee_id=value) | Q(assignees=value)).distinct()

    def filter_mine(self, queryset, name, value):
        user = self.request.user
        return queryset.filter(owner=user) if value else queryset.exclude(owner=user)

    def filter_delegated(self, queryset, name, value):
        user = self.request.user
        handed_to_me = (Q(assignee=user) | Q(assignees=user)) & ~Q(owner=user) & Q(project__isnull=True)
        if value:
            return queryset.filter(handed_to_me).distinct()
        return queryset.exclude(pk__in=Task.objects.filter(handed_to_me).values("pk"))

    def filter_delegated_by(self, queryset, name, value):
        user = self.request.user
        return queryset.filter(owner_id=value).filter(Q(assignee=user) | Q(assignees=user)).distinct()

    def filter_added_for(self, queryset, name, value):
        return queryset.filter(owner_id=value, created_by=self.request.user, project__isnull=True)

    def filter_has_project(self, queryset, name, value):
        return queryset.filter(project__isnull=not value)

    def filter_top_level(self, queryset, name, value):
        return queryset.filter(parent__isnull=True) if value else queryset

    def filter_tag(self, queryset, name, value):
        return queryset.filter(tags__contains=[value])

    def filter_has_due(self, queryset, name, value):
        return queryset.filter(due_at__isnull=not value)

    def filter_completed(self, queryset, name, value):
        if value:
            return queryset.filter(status=Task.Status.DONE)
        return queryset.exclude(status__in=[Task.Status.DONE, Task.Status.CANCELLED])

    def filter_overdue(self, queryset, name, value):
        if not value:
            return queryset
        return selectors.overdue(queryset, self.request.user)

    def filter_span_from(self, queryset, name, value):
        self._span_from = value
        return self._apply_span(queryset)

    def filter_span_to(self, queryset, name, value):
        self._span_to = value
        return self._apply_span(queryset)

    def _apply_span(self, queryset):
        """Tasks whose start→due span overlaps the window. A missing start means the due day only."""
        if getattr(self, "_span_applied", False):
            return queryset
        start_day = getattr(self, "_span_from", None)
        end_day = getattr(self, "_span_to", None)
        if start_day is None or end_day is None:
            return queryset
        self._span_applied = True
        if end_day < start_day:
            start_day, end_day = end_day, start_day
        window_start, _ = day_bounds(self.request.user, start_day)
        _, window_end = day_bounds(self.request.user, end_day)
        return queryset.annotate(
            span_start=Coalesce("start_at", "due_at"),
            span_end=Coalesce("due_at", "start_at"),
        ).filter(span_start__lt=window_end, span_end__gte=window_start)

    def filter_due_on(self, queryset, name, value):
        start, end = day_bounds(self.request.user, value)
        return queryset.filter(Q(due_at__gte=start, due_at__lt=end) | _repeats_on(start, end)).exclude(
            status__in=[Task.Status.DONE, Task.Status.CANCELLED]
        )

    def filter_view(self, queryset, name, value):
        """Named date views resolved in the user's timezone."""
        user = self.request.user
        now = timezone.now()
        if value == "today":
            start, end = day_bounds(user)
            return queryset.filter(Q(due_at__lt=end) | _repeats_on(start, end)).exclude(
                status__in=[Task.Status.DONE, Task.Status.CANCELLED]
            )
        if value == "tomorrow":
            from datetime import timedelta

            from common.tz import today_for

            start, end = day_bounds(user, today_for(user) + timedelta(days=1))
            return queryset.filter(Q(due_at__gte=start, due_at__lt=end) | _repeats_on(start, end)).exclude(
                status__in=[Task.Status.DONE, Task.Status.CANCELLED]
            )
        if value == "week":
            start, end, _, _ = week_bounds(user)
            return queryset.filter(due_at__lt=end).exclude(status__in=[Task.Status.DONE, Task.Status.CANCELLED])
        if value == "upcoming":
            _, end = day_bounds(user)
            return queryset.filter(due_at__gte=end).exclude(status__in=[Task.Status.DONE, Task.Status.CANCELLED])
        if value == "overdue":
            return selectors.overdue(queryset, user, now)
        if value == "no_date":
            return queryset.filter(due_at__isnull=True).exclude(status__in=[Task.Status.DONE, Task.Status.CANCELLED])
        if value == "completed":
            return queryset.filter(status=Task.Status.DONE)
        return queryset

    def filter_search(self, queryset, name, value):
        """Every word must appear in the title, description, notes, tags or project name (any order)."""
        from django.db.models import Func, TextField, Value

        from common.search import _all_words, _words

        value = (value or "").strip()
        words = _words(value)
        if not words:
            return queryset
        query = SearchQuery(value, config="english", search_type="websearch")
        return (
            queryset.annotate(
                tags_text=Func(F("tags"), Value(" "), function="array_to_string", output_field=TextField())
            )
            .filter(
                _all_words(words, "title", "description", "notes", "tags_text", "project__name")
                | Q(search_vector=query)
            )
            .annotate(rank=SearchRank(F("search_vector"), query))
            .order_by("-rank", "-updated_at")
        )
