from __future__ import annotations

from django.db.models import Prefetch
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.tasks import selectors, services
from apps.tasks.filters import TaskFilter
from apps.tasks.models import Task
from apps.tasks.serializers import (
    BulkAssignSerializer,
    BulkIdsSerializer,
    BulkMoveSerializer,
    BulkRescheduleSerializer,
    CheckinSerializer,
    MoveDestinationSerializer,
    ReorderIdsSerializer,
    TaskCreateSerializer,
    TaskSerializer,
    TaskUpdateSerializer,
    TaskWithSubtasksSerializer,
)
from common.actors import Actor
from common.tz import today_for


def _asks_for_handed(request) -> bool:
    """
    People (`assignee`), From (`delegated` / `delegated_by`) and a linked assistant's For page (`added_for`)
    are the only lists that show work living on someone else's plate.
    """
    params = request.query_params
    if params.get("assignee") or params.get("delegated_by") or params.get("added_for"):
        return True
    return (params.get("delegated") or "").lower() in {"1", "true", "yes"}


def _adds_handed_out(request) -> bool:
    """The Clients page (`handed_out=1`) also lists what the user handed to People, grouped by person."""
    return (request.query_params.get("handed_out") or "").lower() in {"1", "true", "yes"}


class TaskViewSet(viewsets.ModelViewSet):
    serializer_class = TaskSerializer
    filterset_class = TaskFilter
    ordering_map = {
        "due": ["due_at", "id"],
        "created": ["created_at"],
        "updated": ["updated_at"],
        "priority": ["priority_rank", "due_at"],
        "title": ["title"],
        "completed": ["completed_at"],
        "manual": ["sort_order", "-created_at"],
    }
    ordering = ["manual"]

    def _wants_archived(self) -> bool:
        return (self.request.query_params.get("archived") or "").lower() in {"1", "true", "yes"}

    def get_queryset(self):
        # The Archive section asks for archived tasks explicitly; every other view stays clean.
        if self.action == "list" and self._wants_archived():
            qs = selectors.base_queryset(self.request.user, archived=True).annotate(
                priority_rank=selectors.priority_rank_expression()
            )
            return qs
        qs = selectors.base_queryset(self.request.user).annotate(priority_rank=selectors.priority_rank_expression())
        if self.action == "list" and self.request.query_params.get("include_subtasks") == "1":
            qs = qs.prefetch_related(
                Prefetch(
                    "subtasks",
                    queryset=Task.objects.filter(deleted_at__isnull=True)
                    .select_related("assignee", "owner", "project", "created_by")
                    .order_by("sort_order", "id"),
                    to_attr="prefetched_subtasks",
                )
            )
        return qs

    def filter_queryset(self, queryset):
        """Client work floats to the top of every list, whatever the chosen sort. `pin_clients=0` opts out."""
        qs = super().filter_queryset(queryset)
        # People and From ask for handed work on purpose. Every other list is the user's own plate.
        if self.action == "list" and not _asks_for_handed(self.request):
            if _adds_handed_out(self.request):
                qs = selectors.own_plate_and_handed_out(qs, self.request.user)
            else:
                qs = selectors.own_plate(qs, self.request.user)
        if self.action != "list" or self.request.query_params.get("pin_clients") == "0":
            return qs
        current = [
            term for term in qs.query.order_by if not (isinstance(term, str) and term.lstrip("-") == "is_client")
        ]
        return qs.order_by("-is_client", *current)

    def get_serializer_class(self):
        if self.action == "retrieve" or self.request.query_params.get("include_subtasks") == "1":
            return TaskWithSubtasksSerializer
        return TaskSerializer

    def _actor(self) -> Actor:
        return Actor.from_request(self.request)

    def _context_for(self, tasks) -> dict:
        """Serializer context plus check-in streaks for whichever long-term tasks are in this response."""
        context = self.get_serializer_context()
        ongoing_ids = [
            task.pk
            for task in tasks
            if getattr(task, "is_ongoing", False) or (task.recurrence_id and task.start_at and task.due_at)
        ]
        if ongoing_ids:
            context["checkin_streaks"] = services.checkin_streaks(ongoing_ids, today_for(self.request.user))
        return context

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        items = page if page is not None else list(queryset)
        serializer = self.get_serializer_class()(items, many=True, context=self._context_for(items))
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def retrieve(self, request, *args, **kwargs):
        task = self.get_object()
        return Response(TaskWithSubtasksSerializer(task, context=self._context_for([task])).data)

    def _respond(self, task: Task, code: int = status.HTTP_200_OK) -> Response:
        fresh = self.get_queryset().filter(pk=task.pk).first() or task
        return Response(TaskWithSubtasksSerializer(fresh, context=self._context_for([fresh])).data, status=code)

    def create(self, request, *args, **kwargs):
        serializer = TaskCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task = services.create_task(self._actor(), **serializer.validated_data)
        return self._respond(task, status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        serializer = TaskUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        expected_version = data.pop("version", None)
        task = services.update_task(self._actor(), int(kwargs["pk"]), expected_version=expected_version, **data)
        return self._respond(task)

    def destroy(self, request, *args, **kwargs):
        services.delete_task(self._actor(), int(kwargs["pk"]))
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        task = services.complete_task(self._actor(), int(pk))
        return self._respond(task)

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        task = services.reopen_task(self._actor(), int(pk))
        return self._respond(task)

    @action(detail=True, methods=["post"])
    def checkin(self, request, pk=None):
        """
        Daily mark for a long-term (ongoing) task: `{"checked": true}` done, `{"skipped": true}` skipped on purpose,
        `{"checked": false}` clears today's mark.
        """
        serializer = CheckinSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        task = services.checkin_task(self._actor(), int(pk), checked=data["checked"], skipped=data["skipped"])
        return self._respond(task)

    @action(detail=True, methods=["post"])
    def duplicate(self, request, pk=None):
        task = services.duplicate_task(self._actor(), int(pk))
        return self._respond(task, status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        """Reversibly archive a task (and its subtasks); it leaves every default list until restored."""
        task = services.archive_task(self._actor(), int(pk))
        return Response(TaskWithSubtasksSerializer(task, context=self._context_for([task])).data)

    @action(detail=True, methods=["post"])
    def unarchive(self, request, pk=None):
        """Restore a previously archived task back into the normal lists."""
        task = services.unarchive_task(self._actor(), int(pk))
        return self._respond(task)

    @action(detail=False, methods=["post"], url_path="archive-all")
    def archive_all(self, request):
        """Archive all of the caller's own tasks at once (the 'clean my lists' action)."""
        include_completed = (str(request.data.get("include_completed", "true")).lower()) not in {"0", "false", "no"}
        count = services.archive_all_for_owner(request.user, include_completed=include_completed)
        return Response({"archived": count})

    @action(detail=False, methods=["post"], url_path="unarchive-all")
    def unarchive_all(self, request):
        """Restore every archived task the caller owns."""
        count = services.unarchive_all_for_owner(request.user)
        return Response({"restored": count})

    @action(detail=True, methods=["post"])
    def move(self, request, pk=None):
        """Move a task to a list (`{"kind": "personal"}`) or into a project (`{"project_id": 7}`)."""
        serializer = MoveDestinationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        task = services.move_task(self._actor(), int(pk), kind=data.get("kind"), project_id=data.get("project_id"))
        return self._respond(task)

    @action(detail=False, methods=["post"], url_path="bulk-assign")
    def bulk_assign(self, request):
        """Hand the selected tasks to one or more People (`assignee_ids: []` takes them back)."""
        serializer = BulkAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        return Response(services.bulk_assign(self._actor(), data["task_ids"], assignee_ids=data["assignee_ids"]))

    @action(detail=False, methods=["post"], url_path="bulk-move")
    def bulk_move(self, request):
        serializer = BulkMoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        return Response(
            services.bulk_move(
                self._actor(), data["task_ids"], kind=data.get("kind"), project_id=data.get("project_id")
            )
        )

    @action(detail=True, methods=["post"])
    def snooze(self, request, pk=None):
        minutes = int(request.data.get("minutes", 60))
        task = services.snooze(self._actor(), int(pk), minutes=max(1, min(minutes, 60 * 24 * 30)))
        return self._respond(task)

    @action(detail=False, methods=["post"], url_path="reorder")
    def reorder(self, request):
        """Manual order for one top-level Personal/Business/Crypto list or project."""
        serializer = ReorderIdsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        applied = services.reorder_tasks(request.user, serializer.validated_data["ids"])
        return Response({"ids": applied})

    @action(detail=True, methods=["get", "post"], url_path="subtasks")
    def subtasks(self, request, pk=None):
        if request.method == "POST":
            serializer = TaskCreateSerializer(data={**request.data, "parent_id": int(pk)})
            serializer.is_valid(raise_exception=True)
            task = services.create_task(self._actor(), **serializer.validated_data)
            return Response(
                TaskSerializer(task, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED
            )
        items = self.get_queryset().filter(parent_id=int(pk)).order_by("sort_order", "id")
        return Response(TaskSerializer(items, many=True, context=self.get_serializer_context()).data)

    @action(detail=True, methods=["post"], url_path="subtasks/reorder")
    def reorder_subtasks(self, request, pk=None):
        """Manual order for this task's subtasks (drag & drop): ids in the new order, first on top."""
        serializer = ReorderIdsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        applied = services.reorder_subtasks(request.user, int(pk), serializer.validated_data["ids"])
        return Response({"ids": applied})

    @action(detail=False, methods=["post"], url_path="bulk-reschedule")
    def bulk_reschedule(self, request):
        """Same deadline for many tasks at once (``due_at: null`` clears it)."""
        serializer = BulkRescheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = services.bulk_reschedule(
            self._actor(), data["task_ids"], due_at=data["due_at"], due_has_time=data["due_has_time"]
        )
        return Response(result)

    @action(detail=False, methods=["post"], url_path="bulk-complete")
    def bulk_complete(self, request):
        serializer = BulkIdsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(services.bulk_complete(self._actor(), serializer.validated_data["task_ids"]))

    @action(detail=False, methods=["post"], url_path="bulk-delete")
    def bulk_delete(self, request):
        serializer = BulkIdsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(services.bulk_delete(self._actor(), serializer.validated_data["task_ids"]))

    @action(detail=False, methods=["get"])
    def counts(self, request):
        """Sidebar/tab counters in a single query per bucket."""
        from django.db.models import Count, Q
        from django.utils import timezone

        from common.tz import day_bounds

        _, end_of_today = day_bounds(request.user)
        now = timezone.now()
        visible = selectors.base_queryset(request.user).top_level()
        base = selectors.own_plate(visible, request.user)
        open_not_crypto = ~Q(status__in=["done", "cancelled"]) & ~Q(kind=Task.Kind.CRYPTO)
        clients = (
            selectors.own_plate_and_handed_out(visible, request.user)
            .filter(is_client=True)
            .exclude(status__in=["done", "cancelled"])
            .count()
        )
        data = base.aggregate(
            personal=Count("id", filter=Q(kind=Task.Kind.PERSONAL) & ~Q(status__in=["done", "cancelled"])),
            business=Count(
                "id",
                filter=Q(kind=Task.Kind.BUSINESS, origin=Task.Origin.LIST) & ~Q(status__in=["done", "cancelled"]),
            ),
            crypto=Count("id", filter=Q(kind=Task.Kind.CRYPTO) & ~Q(status__in=["done", "cancelled"])),
            today=Count("id", filter=Q(due_at__lt=end_of_today) & open_not_crypto),
            overdue=Count("id", filter=selectors.overdue_q(request.user, now) & open_not_crypto),
            upcoming=Count("id", filter=Q(due_at__gte=end_of_today) & open_not_crypto),
        )
        return Response({**data, "clients": clients})
