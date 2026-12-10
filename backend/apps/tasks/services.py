# MyTasker — task service layer.
# Written and maintained by drogoz · https://github.com/deepdrogo/mytasker

"""Task domain service. All task mutations funnel through here."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from dateutil.rrule import DAILY, FR, MO, MONTHLY, SA, SU, TH, TU, WE, WEEKLY, rrule
from django.contrib.postgres.search import SearchVector
from django.db import transaction
from django.db.models import F, Max
from django.utils import timezone

from apps.projects.models import Project
from apps.tasks.models import RecurrenceRule, Reminder, Task
from apps.tasks.project_dates import apply_project_dates
from common.actors import Actor, ActorKind
from common.events import DomainEvent, EventName, emit
from common.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from common.models import Visibility
from common.permissions import Capability, can_edit_object, can_view_object, project_access

WEEKDAY_MAP = {0: MO, 1: TU, 2: WE, 3: TH, 4: FR, 5: SA, 6: SU}

EDITABLE_FIELDS = {
    "title",
    "description",
    "notes",
    "priority",
    "status",
    "start_at",
    "due_at",
    "due_has_time",
    "reminder_at",
    "estimated_minutes",
    "is_ongoing",
    "is_client",
    "is_ad",
    "tags",
    "sort_order",
    "visibility",
    "kind",
}


# --------------------------------------------------------------------------- helpers


def get_task_for_user(task_id: int, user, *, for_update: bool = False) -> Task:
    qs = Task.objects.select_related("project", "owner", "assignee", "parent")
    if for_update:
        qs = qs.select_for_update(of=("self",))
    task = qs.filter(pk=task_id).first()
    if task is None:
        raise NotFound("Task not found.")
    if not can_view_object(
        user,
        owner_id=task.owner_id,
        project=task.project,
        visibility=task.visibility,
        created_by_id=task.created_by_id,
        assignee_ids=task.assignee_ids(),
    ):
        raise NotFound("Task not found.")
    return task


def assert_can_edit(task: Task, user, capability: str = Capability.EDIT_TASK) -> None:
    if not can_edit_object(
        user,
        owner_id=task.owner_id,
        project=task.project,
        visibility=task.visibility,
        capability=capability,
        created_by_id=task.created_by_id,
        assignee_ids=task.assignee_ids(),
    ):
        raise Forbidden("You cannot modify this task.")


def is_owner_side(task: Task, user) -> bool:
    """The owner, or an assistant acting for the owner - the people allowed to decide where a task lives."""
    return task.owner_id == user.pk or getattr(user, "assistant_for_id", None) == task.owner_id


def _resolve_assignees(task_owner, project: Project | None, ids, user) -> list[int]:
    """Validate a whole hand-over set (order kept, duplicates and the owner dropped)."""
    out: list[int] = []
    for raw in ids or []:
        resolved = _resolve_assignee(task_owner, project, int(raw), user)
        if resolved is not None and resolved not in out:
            out.append(resolved)
    return out


def _apply_assignees(task: Task, ids: list[int]) -> None:
    """Write the set and mirror its first member into the legacy single `assignee` column."""
    task.assignees.set(ids)
    task.assignee_id = ids[0] if ids else None


def _resolve_assignee(task_owner, project: Project | None, assignee_id: int | None, user) -> int | None:
    """
    Inside a project any member id passes through as before. Outside a project a task can only be handed to
    someone on the owner's People list - which only administrators can build - and never to the owner.
    """
    if assignee_id is None:
        return None
    if project is not None:
        return assignee_id
    from apps.people.services import can_delegate_to

    if task_owner.pk != user.pk and getattr(user, "assistant_for_id", None) != task_owner.pk:
        raise Forbidden("Only the owner can hand a task to someone.")
    if assignee_id == task_owner.pk:
        return None
    if not can_delegate_to(task_owner, assignee_id):
        raise ValidationFailed(
            "Add this person on the People page first.", fields={"assignee": ["Not on your People list."]}
        )
    return assignee_id


def _resolve_project(project_id: int | None, user, *, capability: str = Capability.CREATE_TASK) -> Project | None:
    if project_id is None:
        return None
    project = Project.objects.filter(pk=project_id).first()
    if project is None:
        raise ValidationFailed("Project not found.", fields={"project": ["Unknown project."]})
    access = project_access(user, project)
    if not access.can(capability):
        raise Forbidden("You cannot add tasks to this project.")
    return project


def _resolve_origin(requested: str | None, project: Project | None) -> str:
    """
    Explicit origin wins; otherwise a task created with a project comes from that project's page
    and stays out of the Business list, while a project-less task belongs to a list.
    """
    if requested in dict(Task.Origin.choices):
        return requested
    return Task.Origin.PROJECT if project is not None else Task.Origin.LIST


def _normalise_visibility(project: Project | None, requested: str | None, owner_is_actor: bool) -> str:
    """Private visibility only makes sense for the owner inside private / group_plus projects."""
    if project is None:
        return Visibility.PRIVATE
    if requested == Visibility.PRIVATE and owner_is_actor and project.supports_private_items:
        return Visibility.PRIVATE
    if project.mode == Project.Mode.PRIVATE:
        return Visibility.PRIVATE
    return Visibility.GROUP


def _update_search_vector(task: Task) -> None:
    Task.all_objects.filter(pk=task.pk).update(
        search_vector=SearchVector("title", weight="A") + SearchVector("description", weight="B")
    )


def _sync_reminder(task: Task) -> None:
    Reminder.objects.filter(task=task, status=Reminder.Status.PENDING).update(status=Reminder.Status.CANCELLED)
    if task.reminder_at and task.status not in (Task.Status.DONE, Task.Status.CANCELLED):
        Reminder.objects.create(
            user=task.owner,
            task=task,
            remind_at=task.reminder_at,
            message=task.title[:300],
        )
        Task.all_objects.filter(pk=task.pk).update(reminder_sent_at=None)


def _event_project_fields(task: Task) -> dict[str, Any]:
    return {
        "project_id": task.project_id,
        "visibility": task.visibility if task.project_id else Visibility.PRIVATE,
        "owner_user_id": task.owner_id,
    }


def _payload(task: Task, **extra) -> dict[str, Any]:
    data = {
        "task_id": task.pk,
        "title": task.title,
        "kind": task.kind,
        "priority": task.priority,
        "status": task.status,
        "project_name": task.project.name if task.project_id else "",
        "is_client": task.is_client,
        "is_ad": task.is_ad,
        "assignee_id": task.assignee_id,
        "assignee_ids": sorted(task.assignee_ids()),
        "is_subtask": task.is_subtask,
        "parent_id": task.parent_id,
        "parent_title": task.parent.title if task.parent_id and task.parent else "",
    }
    data.update(extra)
    return data


def _principal_for_linked_assistant(user, principal_id: int, *, project_id, parent_id, kind: str):
    """A linked assistant writes into the principal's personal / business lists - never a project, never handed on."""
    from apps.accounts.models import User, helped_principal_ids

    if principal_id not in helped_principal_ids(user):
        raise Forbidden("You do not write tasks for this account.")
    if project_id is not None or parent_id is not None:
        raise ValidationFailed(
            "Tasks you write for someone go to their lists, not into a project.",
            fields={"project": ["Not available here."]},
        )
    if kind not in (Task.Kind.PERSONAL, Task.Kind.BUSINESS):
        raise ValidationFailed("Pick personal or business.", fields={"kind": ["Personal or business only."]})
    return User.objects.get(pk=principal_id)


def _tell_principal(task: Task, user) -> None:
    """The owner hears about what their assistant wrote for them, the moment it lands."""
    from apps.notifications.services import create_notification

    title = f"{user.display_name} added a task for you"
    transaction.on_commit(
        lambda: create_notification(
            task.owner,
            title=title,
            body=task.title,
            url=f"/tasks/{'business' if task.kind == Task.Kind.BUSINESS else 'personal'}",
            category="assignment",
            event_name="assistant.task_added",
            dedupe_key=f"assistant-task:{task.pk}",
            payload={"target_type": "task", "target_id": task.pk},
        )
    )


def _assert_span(start_at, due_at) -> None:
    """A start date may sit on or before the due date. It never replaces the due date."""
    if start_at and due_at and start_at > due_at:
        raise ValidationFailed(
            "The start date cannot be after the due date.",
            fields={"start_at": ["Start is after the due date."]},
        )


# --------------------------------------------------------------------------- create


@transaction.atomic
def create_task(
    actor: Actor,
    *,
    title: str,
    kind: str = Task.Kind.PERSONAL,
    project_id: int | None = None,
    parent_id: int | None = None,
    assignee_id: int | None = None,
    assignee_ids: list[int] | None = None,
    visibility: str | None = None,
    recurrence: dict | None = None,
    owner=None,
    origin: str | None = None,
    for_user: int | None = None,
    **fields,
) -> Task:
    user = actor.user
    if user is None:
        raise Forbidden("Authentication required.")
    if for_user is not None and for_user != user.pk:
        owner = _principal_for_linked_assistant(user, for_user, project_id=project_id, parent_id=parent_id, kind=kind)
        assignee_id, assignee_ids = None, None

    title = (title or "").strip()
    if not title:
        raise ValidationFailed("Title is required.", fields={"title": ["This field is required."]})

    parent: Task | None = None
    resolved_assignees: list[int] = []
    if parent_id is not None:
        parent = get_task_for_user(parent_id, user)
        if parent.is_subtask:
            raise ValidationFailed("Subtasks cannot have their own subtasks.", fields={"parent": ["Too deep."]})
        assert_can_edit(parent, user, Capability.CREATE_TASK)
        project = parent.project
        kind = parent.kind
        task_owner = parent.owner
        resolved_visibility = parent.visibility
        resolved_origin = parent.origin
        # A subtask is part of the same promise as its parent.
        fields["is_client"] = parent.is_client
        fields["is_ad"] = parent.is_ad
    else:
        project = _resolve_project(project_id, user)
        if owner is not None:
            task_owner = owner
        elif project is not None:
            task_owner = project.owner
        elif user.assistant_for_id is not None:
            # Assistants file personal / business tasks into their principal's lists.
            task_owner = user.assistant_for
        else:
            task_owner = user
        wanted = list(assignee_ids or [])
        if assignee_id is not None and assignee_id not in wanted:
            wanted.insert(0, assignee_id)
        if user.assistant_for_id is not None:
            wanted = []
        resolved_assignees = _resolve_assignees(task_owner, project, wanted, user)
        assignee_id = resolved_assignees[0] if resolved_assignees else None
        if project is not None and kind == Task.Kind.PERSONAL:
            kind = Task.Kind.BUSINESS
        resolved_visibility = _normalise_visibility(project, visibility, task_owner == user)
        resolved_origin = _resolve_origin(origin, project)

    payload = {key: value for key, value in fields.items() if key in EDITABLE_FIELDS}
    payload.pop("kind", None)
    payload.pop("visibility", None)

    rule = _build_recurrence(recurrence) if recurrence else None

    if parent is not None and "sort_order" not in payload:
        last = Task.objects.filter(parent=parent, deleted_at__isnull=True).aggregate(m=Max("sort_order")).get("m")
        payload["sort_order"] = (last or 0) + 1

    _assert_span(payload.get("start_at"), payload.get("due_at"))

    task = Task.objects.create(
        owner=task_owner,
        created_by=user,
        assignee_id=assignee_id,
        project=project,
        parent=parent,
        depth=1 if parent is not None else 0,
        kind=kind,
        origin=resolved_origin,
        title=title,
        visibility=resolved_visibility,
        recurrence=rule,
        **payload,
    )
    if resolved_assignees:
        task.assignees.set(resolved_assignees)
    borrowed = apply_project_dates(task)
    if borrowed:
        task.save(update_fields=borrowed)
    _update_search_vector(task)
    _sync_reminder(task)

    emit(
        DomainEvent(
            name=EventName.SUBTASK_CREATED if parent is not None else EventName.TASK_CREATED,
            actor=actor,
            target_type="task",
            target_id=task.pk,
            payload=_payload(task),
            **_event_project_fields(task),
        )
    )
    if parent is None and task.owner_id != user.pk and (user.assistant_for_id == task.owner_id or for_user):
        _tell_principal(task, user)
    return task


def _build_recurrence(data: dict) -> RecurrenceRule:
    freq = data.get("freq")
    if freq not in dict(RecurrenceRule.Freq.choices):
        raise ValidationFailed("Unsupported recurrence.", fields={"recurrence": ["Unknown frequency."]})
    return RecurrenceRule.objects.create(
        freq=freq,
        interval=max(1, int(data.get("interval") or 1)),
        byweekday=[int(d) for d in (data.get("byweekday") or []) if 0 <= int(d) <= 6],
        bymonthday=data.get("bymonthday"),
        until=data.get("until"),
        count=data.get("count"),
    )


# --------------------------------------------------------------------------- update


@transaction.atomic
def update_task(actor: Actor, task_id: int, *, expected_version: int | None = None, **fields) -> Task:
    user = actor.user
    task = get_task_for_user(task_id, user, for_update=True)
    assert_can_edit(task, user)

    if expected_version is not None and expected_version != task.version:
        raise Conflict("This task was changed elsewhere. Reload to see the latest version.", code="version_conflict")

    previous_due = task.due_at
    previous_assignee = task.assignee_id
    previous_assignees = task.assignee_ids()
    changed: list[str] = []

    # Someone a task was handed to may change its content, not where it lives or whose it is.
    # (Unchanged values are tolerated: the editor sends the whole form.)
    if not is_owner_side(task, user) and task.project_id is None:
        current = {
            "assignee_id": task.assignee_id,
            "assignee_ids": sorted(task.assignee_ids()),
            "project_id": task.project_id,
            "kind": task.kind,
            "is_client": task.is_client,
        }
        for locked, value in current.items():
            if locked in fields:
                sent = sorted(fields[locked] or []) if locked == "assignee_ids" else fields[locked]
                if sent != value:
                    raise Forbidden("Only the owner can change that.")
            fields.pop(locked, None)

    if "project_id" in fields:
        project = _resolve_project(fields.pop("project_id"), user)
        if task.is_subtask:
            raise ValidationFailed("Move the parent task instead.", fields={"project": ["Subtask follows parent."]})
        task.project = project
        if project is not None and task.kind == Task.Kind.PERSONAL:
            task.kind = Task.Kind.BUSINESS
        task.visibility = _normalise_visibility(project, task.visibility, task.owner_id == user.pk)
        changed += ["project", "kind", "visibility"]
        # A project-only task detached from its project must land back in a list, or it would vanish.
        if project is None and task.origin == Task.Origin.PROJECT:
            task.origin = Task.Origin.LIST
            changed.append("origin")

    if "assignee_ids" in fields or "assignee_id" in fields:
        if "assignee_ids" in fields:
            wanted = list(fields.pop("assignee_ids") or [])
            fields.pop("assignee_id", None)
        else:
            single = fields.pop("assignee_id")
            wanted = [single] if single is not None else []
        _apply_assignees(task, _resolve_assignees(task.owner, task.project, wanted, user))
        changed.append("assignee")

    if "recurrence" in fields:
        recurrence = fields.pop("recurrence")
        task.recurrence = _build_recurrence(recurrence) if recurrence else None
        changed.append("recurrence")

    if "visibility" in fields:
        requested = fields.pop("visibility")
        if task.owner_id != user.pk:
            # The editor re-sends the whole form; only an actual change is the owner's call.
            if requested != task.visibility:
                raise Forbidden("Only the owner can change visibility.")
        else:
            task.visibility = _normalise_visibility(task.project, requested, True)
            if "visibility" not in changed:
                changed.append("visibility")

    dates_before = (task.start_at, task.due_at, task.due_has_time)
    for key, value in fields.items():
        if key not in EDITABLE_FIELDS or key in {"status"}:
            continue
        if key == "title":
            value = (value or "").strip()
            if not value:
                raise ValidationFailed("Title is required.", fields={"title": ["This field is required."]})
        setattr(task, key, value)
        changed.append(key)

    # A date picked on the task itself is the task's own from now on. (The editor re-sends unchanged
    # dates with every save, so only a real difference ends the link to the project calendar.)
    if task.dates_from_project and (task.start_at, task.due_at, task.due_has_time) != dates_before:
        task.dates_from_project = False
        changed.append("dates_from_project")
    # New project, cleared dates, long-term flag: borrow the project's span again, or drop a stale one.
    changed += apply_project_dates(task)

    _assert_span(task.start_at, task.due_at)

    if not changed:
        return task

    task.version = F("version") + 1
    task.save(update_fields=[*set(changed), "version", "updated_at"])
    task.refresh_from_db()
    _sync_subtasks_with_parent(task, changed)

    if "title" in changed or "description" in changed:
        _update_search_vector(task)
    if "reminder_at" in changed:
        _sync_reminder(task)

    deadline_changed = "due_at" in changed and previous_due != task.due_at
    assignment_changed = "assignee" in changed and (
        previous_assignee != task.assignee_id or previous_assignees != task.assignee_ids()
    )

    if deadline_changed:
        emit(
            DomainEvent(
                name=EventName.TASK_DEADLINE_CHANGED,
                actor=actor,
                target_type="task",
                target_id=task.pk,
                payload=_payload(
                    task,
                    previous_due=previous_due.isoformat() if previous_due else "",
                    new_due=task.due_at.isoformat() if task.due_at else "",
                ),
                **_event_project_fields(task),
            )
        )
    if assignment_changed:
        emit(
            DomainEvent(
                name=EventName.TASK_ASSIGNED,
                actor=actor,
                target_type="task",
                target_id=task.pk,
                payload=_payload(
                    task,
                    assignee=", ".join(sorted(u.display_name for u in task.assignees.all()))
                    or (task.assignee.display_name if task.assignee_id and task.assignee else ""),
                ),
                **_event_project_fields(task),
            )
        )
    if not deadline_changed and not assignment_changed:
        emit(
            DomainEvent(
                name=EventName.TASK_UPDATED,
                actor=actor,
                target_type="task",
                target_id=task.pk,
                payload=_payload(task, fields=sorted(set(changed))),
                **_event_project_fields(task),
            )
        )
    return task


# Subtasks carry a copy of these so list / project filters work without joins; they must follow the parent.
INHERITED_FROM_PARENT = ("project", "kind", "origin", "visibility", "is_client", "is_ad")


def _sync_subtasks_with_parent(task: Task, changed: list[str]) -> None:
    """After a parent changed list / project / client flag, bring its subtasks along."""
    if task.is_subtask:
        return
    fields = [name for name in INHERITED_FROM_PARENT if name in changed]
    if not fields:
        return
    values = {name: getattr(task, name if name != "project" else "project_id") for name in fields}
    if "project" in values:
        values["project_id"] = values.pop("project")
    Task.objects.filter(parent=task).update(**values)


# --------------------------------------------------------------------------- move


@transaction.atomic
def move_task(actor: Actor, task_id: int, *, kind: str | None = None, project_id: int | None = None) -> Task:
    """
    Move a top-level task to another home: one of the Personal / Business / Crypto lists (``kind``)
    or a project (``project_id``). Moving into a project files the task there (``origin=project``);
    moving to a list detaches it from any project. Subtasks always travel with the parent and the
    client flag is kept, so a client's job stays a client's job wherever it lives.
    """
    user = actor.user
    task = get_task_for_user(task_id, user, for_update=True)
    assert_can_edit(task, user)
    if not is_owner_side(task, user):
        raise Forbidden("Only the owner can move a task.")
    if task.is_subtask:
        raise ValidationFailed("Move the parent task instead.", fields={"task": ["Subtask follows parent."]})
    if (kind is None) == (project_id is None):
        raise ValidationFailed("Pick either a list or a project.")

    previous = {"project_id": task.project_id, "kind": task.kind, "origin": task.origin}

    if project_id is not None:
        project = _resolve_project(project_id, user)
        task.project = project
        task.origin = Task.Origin.PROJECT
        if task.kind == Task.Kind.PERSONAL:
            task.kind = Task.Kind.BUSINESS
        task.visibility = _normalise_visibility(project, task.visibility, task.owner_id == user.pk)
    else:
        if kind not in dict(Task.Kind.choices):
            raise ValidationFailed("Unknown list.", fields={"kind": ["Unknown list."]})
        task.project = None
        task.origin = Task.Origin.LIST
        task.kind = kind
        # A project member assignment does not survive leaving the project; a People delegation does.
        kept = [uid for uid in task.assignee_ids() if _is_delegate(task.owner, uid)]
        _apply_assignees(task, kept)
        task.visibility = Visibility.PRIVATE

    current = {"project_id": task.project_id, "kind": task.kind, "origin": task.origin}
    if current == previous:
        return task

    # Land at the end of the destination list so the move never shuffles what is already there.
    siblings = Task.objects.filter(parent__isnull=True, deleted_at__isnull=True)
    if task.project_id:
        siblings = siblings.filter(project_id=task.project_id)
    else:
        siblings = siblings.filter(project__isnull=True, kind=task.kind, owner=task.owner)
    last = siblings.exclude(pk=task.pk).aggregate(m=Max("sort_order")).get("m")
    task.sort_order = (last or 0) + 1
    borrowed = apply_project_dates(task)

    task.version = F("version") + 1
    task.save(
        update_fields=[
            "project",
            "origin",
            "kind",
            "assignee",
            "visibility",
            "sort_order",
            *borrowed,
            "version",
            "updated_at",
        ]
    )
    task.refresh_from_db()
    _sync_subtasks_with_parent(task, ["project", "kind", "origin", "visibility"])

    emit(
        DomainEvent(
            name=EventName.TASK_UPDATED,
            actor=actor,
            target_type="task",
            target_id=task.pk,
            payload=_payload(
                task,
                fields=["project", "kind", "origin"],
                moved_from_project_id=previous["project_id"],
                moved_from_kind=previous["kind"],
            ),
            **_event_project_fields(task),
        )
    )
    return task


def bulk_assign(actor: Actor, task_ids: list[int], *, assignee_ids: list[int]) -> dict[str, list[int]]:
    """Hand many tasks to the same people at once (an empty set takes them all back)."""
    updated: list[int] = []
    skipped: list[int] = []
    for task_id in _dedupe_ids(task_ids, verb="Hand over"):
        try:
            with transaction.atomic():
                update_task(actor, task_id, assignee_ids=list(assignee_ids))
        except (NotFound, Forbidden, Conflict, ValidationFailed):
            skipped.append(task_id)
        else:
            updated.append(task_id)
    return {"updated": updated, "skipped": skipped}


def _is_delegate(owner, assignee_id: int | None) -> bool:
    from apps.people.services import can_delegate_to

    return can_delegate_to(owner, assignee_id)


def bulk_move(
    actor: Actor, task_ids: list[int], *, kind: str | None = None, project_id: int | None = None
) -> dict[str, list[int]]:
    """Move many tasks to the same list / project; the ones that cannot move are reported, not fatal."""
    moved: list[int] = []
    skipped: list[int] = []
    for task_id in _dedupe_ids(task_ids, verb="Move"):
        try:
            with transaction.atomic():
                move_task(actor, task_id, kind=kind, project_id=project_id)
        except (NotFound, Forbidden, Conflict, ValidationFailed):
            skipped.append(task_id)
        else:
            moved.append(task_id)
    return {"moved": moved, "skipped": skipped}


# --------------------------------------------------------------------------- complete


@transaction.atomic
def complete_task(actor: Actor, task_id: int, *, cascade_subtasks: bool = True) -> Task:
    user = actor.user
    task = get_task_for_user(task_id, user, for_update=True)
    assert_can_edit(task, user, Capability.COMPLETE_TASK)
    return mark_complete(task, actor, cascade_subtasks=cascade_subtasks)


def mark_complete(task: Task, actor: Actor, *, cascade_subtasks: bool = True) -> Task:
    """Complete an already-authorised, locked task. Shared by the user API and the guest share flow."""
    if task.status == Task.Status.DONE:
        return task

    now = timezone.now()
    task.status = Task.Status.DONE
    task.completed_at = now
    task.completed_by = actor.user if actor.kind != ActorKind.GUEST else None
    task.completed_by_guest = actor.guest_session
    task.completion_source = actor.source
    task.version = F("version") + 1
    task.save(
        update_fields=[
            "status",
            "completed_at",
            "completed_by",
            "completed_by_guest",
            "completion_source",
            "version",
            "updated_at",
        ]
    )
    task.refresh_from_db()

    if cascade_subtasks and not task.is_subtask:
        Task.objects.filter(parent=task).exclude(status=Task.Status.DONE).update(
            status=Task.Status.DONE,
            completed_at=now,
            completed_by=task.completed_by,
            completion_source=actor.source,
        )

    Reminder.objects.filter(task=task, status=Reminder.Status.PENDING).update(status=Reminder.Status.CANCELLED)
    _spawn_next_recurrence(task, actor)

    emit(
        DomainEvent(
            name=EventName.SUBTASK_COMPLETED if task.is_subtask else EventName.TASK_COMPLETED,
            actor=actor,
            target_type="task",
            target_id=task.pk,
            payload=_payload(task, completed_at=now.isoformat()),
            **_event_project_fields(task),
        )
    )
    return task


@transaction.atomic
def reopen_task(actor: Actor, task_id: int) -> Task:
    user = actor.user
    task = get_task_for_user(task_id, user, for_update=True)
    assert_can_edit(task, user, Capability.COMPLETE_TASK)
    return mark_reopened(task, actor)


def mark_reopened(task: Task, actor: Actor) -> Task:
    if task.status != Task.Status.DONE:
        return task

    task.status = Task.Status.TODO
    task.completed_at = None
    task.completed_by = None
    task.completed_by_guest = None
    task.completion_source = ""
    # The project may have moved on the calendar while this task was done.
    borrowed = apply_project_dates(task)
    task.version = F("version") + 1
    task.save(
        update_fields=[
            "status",
            "completed_at",
            "completed_by",
            "completed_by_guest",
            "completion_source",
            *borrowed,
            "version",
            "updated_at",
        ]
    )
    task.refresh_from_db()
    _sync_reminder(task)

    emit(
        DomainEvent(
            name=EventName.SUBTASK_REOPENED if task.is_subtask else EventName.TASK_REOPENED,
            actor=actor,
            target_type="task",
            target_id=task.pk,
            payload=_payload(task),
            **_event_project_fields(task),
        )
    )
    return task


@transaction.atomic
def delete_task(actor: Actor, task_id: int) -> None:
    user = actor.user
    task = get_task_for_user(task_id, user, for_update=True)
    assert_can_edit(task, user, Capability.DELETE_TASK if task.owner_id != user.pk else Capability.EDIT_TASK)

    payload = _payload(task)
    project_fields = _event_project_fields(task)
    now = timezone.now()
    Task.objects.filter(parent=task).update(deleted_at=now)
    task.deleted_at = now
    task.save(update_fields=["deleted_at"])
    Reminder.objects.filter(task=task, status=Reminder.Status.PENDING).update(status=Reminder.Status.CANCELLED)

    emit(
        DomainEvent(
            name=EventName.TASK_DELETED,
            actor=actor,
            target_type="task",
            target_id=task.pk,
            payload=payload,
            **project_fields,
        )
    )


# --------------------------------------------------------------------------- archive / restore


def _get_archived_task_for_owner(task_id: int, user) -> Task:
    """Find an archived task the user owns (or acts for). Restore is an owner-side action."""
    task = (
        Task.all_objects.select_related("project", "owner", "parent")
        .filter(pk=task_id, deleted_at__isnull=True, archived_at__isnull=False)
        .first()
    )
    if task is None or not is_owner_side(task, user):
        raise NotFound("Task not found.")
    return task


@transaction.atomic
def archive_task(actor: Actor, task_id: int) -> Task:
    """
    Reversibly archive a task so it drops out of every default list, the dashboard, counts and search
    while the row and its relations stay intact. Subtasks follow their parent, like complete / delete.
    """
    user = actor.user
    task = get_task_for_user(task_id, user, for_update=True)
    if not is_owner_side(task, user):
        raise Forbidden("Only the owner can archive a task.")
    if task.archived_at is not None:
        return task
    now = timezone.now()
    if not task.is_subtask:
        Task.objects.filter(parent=task).update(archived_at=now)
    task.archived_at = now
    task.save(update_fields=["archived_at"])
    Reminder.objects.filter(task=task, status=Reminder.Status.PENDING).update(status=Reminder.Status.CANCELLED)
    return task


@transaction.atomic
def unarchive_task(actor: Actor, task_id: int) -> Task:
    """Bring an archived task (and the subtasks archived with it) back into the normal lists."""
    user = actor.user
    task = _get_archived_task_for_owner(task_id, user)
    if not task.is_subtask:
        Task.all_objects.filter(parent=task, deleted_at__isnull=True, archived_at__isnull=False).update(
            archived_at=None
        )
    task.archived_at = None
    task.save(update_fields=["archived_at"])
    return task


def archive_all_for_owner(user, *, include_completed: bool = True) -> int:
    """
    Archive the user's own, not-yet-archived tasks in one pass — the "clean my lists" action. By default
    this takes everything; pass ``include_completed=False`` to keep done/cancelled tasks on the lists.
    Returns the number archived.
    """
    qs = Task.objects.filter(owner=user)
    if not include_completed:
        qs = qs.exclude(status__in=[Task.Status.DONE, Task.Status.CANCELLED])
    return qs.archive()


def unarchive_all_for_owner(user) -> int:
    """Restore every archived task the user owns. Returns the count."""
    return Task.objects.with_archived().filter(owner=user).archived().unarchive()


@transaction.atomic
def duplicate_task(actor: Actor, task_id: int) -> Task:
    user = actor.user
    original = get_task_for_user(task_id, user)
    copy = Task.objects.create(
        owner=original.owner,
        created_by=user,
        assignee=original.assignee,
        project=original.project,
        parent=original.parent,
        depth=original.depth,
        kind=original.kind,
        origin=original.origin,
        title=f"{original.title} (copy)"[:300],
        description=original.description,
        notes=original.notes,
        priority=original.priority,
        visibility=original.visibility,
        start_at=original.start_at,
        due_at=original.due_at,
        due_has_time=original.due_has_time,
        dates_from_project=original.dates_from_project,
        estimated_minutes=original.estimated_minutes,
        tags=list(original.tags),
    )
    copy.assignees.set(original.assignees.all())
    _update_search_vector(copy)
    emit(
        DomainEvent(
            name=EventName.TASK_CREATED,
            actor=actor,
            target_type="task",
            target_id=copy.pk,
            payload=_payload(copy, duplicated_from=original.pk),
            **_event_project_fields(copy),
        )
    )
    return copy


# --------------------------------------------------------------------------- recurrence


def _spawn_next_recurrence(task: Task, actor: Actor) -> None:
    """
    Materialise-on-complete: at most one future instance exists at any time, so we never create
    infinite future rows.
    """
    rule = task.recurrence
    if rule is None or task.is_subtask:
        return
    if Task.objects.filter(recurrence_parent=task).exists():
        return

    anchor = task.due_at or timezone.now()
    next_due = _next_occurrence(rule, anchor)
    if next_due is None:
        return

    clone = Task.objects.create(
        owner=task.owner,
        created_by=task.created_by,
        assignee=task.assignee,
        project=task.project,
        kind=task.kind,
        origin=task.origin,
        title=task.title,
        description=task.description,
        notes=task.notes,
        priority=task.priority,
        visibility=task.visibility,
        due_at=next_due,
        due_has_time=task.due_has_time,
        estimated_minutes=task.estimated_minutes,
        tags=list(task.tags),
        recurrence=rule,
        recurrence_parent=task,
        reminder_at=(next_due - (task.due_at - task.reminder_at)) if (task.reminder_at and task.due_at) else None,
    )
    clone.assignees.set(task.assignees.all())
    RecurrenceRule.objects.filter(pk=rule.pk).update(occurrences_created=F("occurrences_created") + 1)
    _update_search_vector(clone)
    _sync_reminder(clone)
    emit(
        DomainEvent(
            name=EventName.TASK_CREATED,
            actor=Actor.system(),
            target_type="task",
            target_id=clone.pk,
            payload=_payload(clone, recurring_from=task.pk),
            **_event_project_fields(clone),
        )
    )


def _next_occurrence(rule: RecurrenceRule, after: datetime) -> datetime | None:
    if rule.until and after.date() >= rule.until:
        return None
    if rule.count and rule.occurrences_created >= rule.count:
        return None

    kwargs: dict[str, Any] = {"dtstart": after, "interval": max(1, rule.interval)}
    if rule.freq == RecurrenceRule.Freq.DAILY:
        generator = rrule(DAILY, **kwargs)
    elif rule.freq == RecurrenceRule.Freq.WEEKDAYS:
        generator = rrule(DAILY, byweekday=(MO, TU, WE, TH, FR), **kwargs)
    elif rule.freq == RecurrenceRule.Freq.WEEKLY:
        byweekday = [WEEKDAY_MAP[d] for d in rule.byweekday] or None
        generator = rrule(WEEKLY, byweekday=byweekday, **kwargs)
    elif rule.freq == RecurrenceRule.Freq.MONTHLY:
        generator = rrule(MONTHLY, bymonthday=rule.bymonthday or after.day, **kwargs)
    else:
        byweekday = [WEEKDAY_MAP[d] for d in rule.byweekday] or None
        generator = rrule(WEEKLY, byweekday=byweekday, **kwargs)

    following = generator.after(after, inc=False)
    if following is None:
        return None
    if rule.until and following.date() > rule.until:
        return None
    return following


# --------------------------------------------------------------------------- reorder


@transaction.atomic
def reorder_tasks(user, ordered_ids: list[int]) -> list[int]:
    """
    Manual order for one top-level list/project bucket.

    Every supplied task must be visible, editable and belong to the same bucket: either the same
    project, or the same unprojected Personal/Business/Crypto list. Tasks omitted by the client keep
    their relative order after the submitted ones. Updating only ``sort_order`` deliberately avoids
    changing task versions/timestamps — order is a view preference, not task content.
    """
    seen: set[int] = set()
    unique_ids = [tid for tid in ordered_ids if isinstance(tid, int) and not (tid in seen or seen.add(tid))]
    selected: list[Task] = []
    for task_id in unique_ids:
        task = get_task_for_user(task_id, user)
        if task.is_subtask:
            raise ValidationFailed("Only top-level tasks can be reordered here.")
        assert_can_edit(task, user)
        selected.append(task)

    if not selected:
        return []

    first = selected[0]
    scope = ("project", first.project_id) if first.project_id else ("list", first.kind)
    if any((("project", task.project_id) if task.project_id else ("list", task.kind)) != scope for task in selected):
        raise ValidationFailed("Tasks from different lists or projects cannot be reordered together.")

    siblings = Task.objects.visible_to(user).filter(parent__isnull=True)
    if first.project_id:
        siblings = siblings.filter(project_id=first.project_id)
    else:
        siblings = siblings.filter(project__isnull=True, kind=first.kind)
    # Same order the "manual" list shows, so tasks the client did not send keep the place the user saw them in.
    siblings = list(siblings.order_by("sort_order", "-created_at"))

    by_id = {task.pk: task for task in siblings}
    ordered = [by_id[task_id] for task_id in unique_ids if task_id in by_id]
    submitted = {task.pk for task in ordered}
    ordered.extend(task for task in siblings if task.pk not in submitted)

    for index, task in enumerate(ordered):
        if task.sort_order != index:
            Task.objects.filter(pk=task.pk).update(sort_order=index)
    return [task.pk for task in ordered]


@transaction.atomic
def reorder_subtasks(user, parent_id: int, ordered_ids: list[int]) -> list[int]:
    """
    Manual order for a parent's subtasks: `ordered_ids` is the list as the user arranged it, first on top.
    Unknown or foreign ids are ignored; any sibling the client omitted stays after the ones it sent.
    `sort_order` is written directly so `updated_at` / `version` stay put — ordering is a preference, not an edit.
    """
    parent = get_task_for_user(parent_id, user)
    if parent.is_subtask:
        raise ValidationFailed("Subtasks cannot have their own subtasks.")
    assert_can_edit(parent, user)

    seen: set[int] = set()
    unique_ids = [tid for tid in ordered_ids if isinstance(tid, int) and not (tid in seen or seen.add(tid))]

    siblings = list(Task.objects.filter(parent_id=parent.pk, deleted_at__isnull=True).order_by("sort_order", "id"))
    by_id = {task.pk: task for task in siblings}
    ordered: list[Task] = []
    kept: set[int] = set()
    for tid in unique_ids:
        task = by_id.get(tid)
        if task is None:
            continue
        ordered.append(task)
        kept.add(tid)
    for task in siblings:
        if task.pk not in kept:
            ordered.append(task)

    for index, task in enumerate(ordered):
        if task.sort_order != index:
            Task.objects.filter(pk=task.pk).update(sort_order=index)
    return [task.pk for task in ordered]


# --------------------------------------------------------------------------- bulk


BULK_MAX_TASKS = 200


def rescheduled_span(task: Task, due_at: datetime | None, user) -> tuple[datetime | None, datetime | None]:
    """
    Where a task's start and due land when it is moved to the day of ``due_at`` (Today / Tomorrow / a date).

    A repeating task with a span is done day by day, so moving it means "skip the days before, carry on from
    there": the span now starts that day and keeps its end (or stretches to that day if it ended earlier).
    Any other task simply takes the new due date; a start that would sit after it moves to that day too.
    """
    from common.tz import day_bounds, user_zone

    if due_at is None:
        return task.start_at, None
    day_start, _ = day_bounds(user, timezone.localtime(due_at, user_zone(user)).date())
    if task.recurrence_id is not None and task.start_at is not None and task.due_at is not None:
        return day_start, max(task.due_at, due_at)
    start_at = task.start_at
    if start_at is not None and start_at > due_at:
        start_at = day_start
    return start_at, due_at


def bulk_reschedule(
    actor: Actor, task_ids: list[int], *, due_at: datetime | None, due_has_time: bool = False
) -> dict[str, list[int]]:
    """
    Give several tasks the same deadline (or clear it with ``due_at=None``). Tasks the user cannot edit
    are reported as skipped instead of failing the whole batch, so a mixed selection still gets through.
    """
    ids: list[int] = []
    for raw in task_ids:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        if value not in ids:
            ids.append(value)
    if not ids:
        raise ValidationFailed("Pick at least one task.")
    if len(ids) > BULK_MAX_TASKS:
        raise ValidationFailed(f"Reschedule at most {BULK_MAX_TASKS} tasks at once.")

    updated: list[int] = []
    skipped: list[int] = []
    for task_id in ids:
        try:
            with transaction.atomic():
                task = get_task_for_user(task_id, actor.user)
                start_at, new_due = rescheduled_span(task, due_at, actor.user)
                update_task(
                    actor,
                    task_id,
                    start_at=start_at,
                    due_at=new_due,
                    due_has_time=bool(new_due) and due_has_time,
                )
        except (NotFound, Forbidden, Conflict, ValidationFailed):
            skipped.append(task_id)
        else:
            updated.append(task_id)
    return {"updated": updated, "skipped": skipped}


def _dedupe_ids(task_ids: list[int], *, verb: str) -> list[int]:
    ids: list[int] = []
    for raw in task_ids:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        if value not in ids:
            ids.append(value)
    if not ids:
        raise ValidationFailed("Pick at least one task.")
    if len(ids) > BULK_MAX_TASKS:
        raise ValidationFailed(f"{verb} at most {BULK_MAX_TASKS} tasks at once.")
    return ids


def bulk_complete(actor: Actor, task_ids: list[int]) -> dict[str, list[int]]:
    """Complete many tasks; unauthorised / missing ones are skipped rather than failing the batch."""
    updated: list[int] = []
    skipped: list[int] = []
    for task_id in _dedupe_ids(task_ids, verb="Complete"):
        try:
            with transaction.atomic():
                complete_task(actor, task_id)
        except (NotFound, Forbidden, Conflict, ValidationFailed):
            skipped.append(task_id)
        else:
            updated.append(task_id)
    return {"updated": updated, "skipped": skipped}


def bulk_delete(actor: Actor, task_ids: list[int]) -> dict[str, list[int]]:
    """Soft-delete many tasks (subtasks go with their parent); unauthorised ones are skipped."""
    deleted: list[int] = []
    skipped: list[int] = []
    for task_id in _dedupe_ids(task_ids, verb="Delete"):
        try:
            with transaction.atomic():
                delete_task(actor, task_id)
        except (NotFound, Forbidden, Conflict, ValidationFailed):
            skipped.append(task_id)
        else:
            deleted.append(task_id)
    return {"deleted": deleted, "skipped": skipped}


def move_to_date(actor: Actor, task_id: int, target: date, *, keep_time: bool = True) -> Task:
    task = get_task_for_user(task_id, actor.user)
    from common.tz import combine_local, user_zone

    if task.due_at and keep_time and task.due_has_time:
        local = task.due_at.astimezone(user_zone(actor.user))
        return update_task(actor, task_id, due_at=combine_local(target, local.time(), actor.user), due_has_time=True)
    return update_task(actor, task_id, due_at=combine_local(target, None, actor.user), due_has_time=False)


def snooze(actor: Actor, task_id: int, *, minutes: int) -> Task:
    """
    Push a deadline back. Whole days on a task without a clock time ("Tomorrow") move the date only and
    never invent an hour; anything else shifts the exact time.
    """
    task = get_task_for_user(task_id, actor.user)
    if minutes % (24 * 60) == 0 and not (task.due_at and task.due_has_time):
        from common.tz import today_for, user_zone

        today = today_for(actor.user)
        current = task.due_at.astimezone(user_zone(actor.user)).date() if task.due_at else today
        return move_to_date(actor, task_id, max(current, today) + timedelta(days=minutes // (24 * 60)))
    base = task.due_at or timezone.now()
    return update_task(actor, task_id, due_at=base + timedelta(minutes=minutes), due_has_time=True)


# --------------------------------------------------------------------------- ongoing check-ins


def checkin_task(actor: Actor, task_id: int, *, checked: bool = True, skipped: bool = False) -> Task:
    """
    Today's mark on an ongoing task. Idempotent; only meaningful for `is_ongoing` tasks.
      checked=True            -> done today
      skipped=True            -> deliberately skipped today (counted, breaks the streak)
      checked=False, no skip  -> clear today's mark
    """
    from apps.tasks.models import TaskCheckin
    from common.tz import today_for

    user = actor.user
    task = get_task_for_user(task_id, user)
    assert_can_edit(task, user, Capability.COMPLETE_TASK)
    day = today_for(user)
    if not (task.is_ongoing or repeats_on_day(task, user, day)):
        raise ValidationFailed("Only long-term tasks, or repeating tasks on a day of their span, have daily check-ins.")
    if skipped:
        TaskCheckin.objects.update_or_create(task=task, date=day, defaults={"checked_by": user, "skipped": True})
    elif checked:
        TaskCheckin.objects.update_or_create(task=task, date=day, defaults={"checked_by": user, "skipped": False})
    else:
        TaskCheckin.objects.filter(task=task, date=day).delete()
    return task


def repeats_on_day(task: Task, user, day) -> bool:
    """A repeating task with a start and an end is done day by day inside its span (ticked, not completed)."""
    from common.tz import day_bounds

    if task.recurrence_id is None or task.start_at is None or task.due_at is None:
        return False
    start, end = day_bounds(user, day)
    return task.start_at < end and task.due_at >= start


def checkin_streaks(task_ids: list[int], day) -> dict[int, int]:
    """Consecutive done days ending today or yesterday, per task (a missed or skipped day resets to 0)."""
    from datetime import timedelta

    from apps.tasks.models import TaskCheckin

    if not task_ids:
        return {}
    since = day - timedelta(days=120)
    days_by_task: dict[int, set] = {}
    skipped_today: set[int] = set()
    marks = TaskCheckin.objects.filter(task_id__in=task_ids, date__gte=since).values_list(
        "task_id", "date", "skipped"
    )
    for task_id, checked_day, skipped in marks:
        if skipped:
            if checked_day == day:
                skipped_today.add(task_id)
            continue
        days_by_task.setdefault(task_id, set()).add(checked_day)
    result: dict[int, int] = {}
    for task_id in task_ids:
        if task_id in skipped_today:
            # A deliberate skip ends the run right away - no "still counting from yesterday" grace.
            result[task_id] = 0
            continue
        days = days_by_task.get(task_id, set())
        cursor = day if day in days else day - timedelta(days=1)
        streak = 0
        while cursor in days:
            streak += 1
            cursor -= timedelta(days=1)
        result[task_id] = streak
    return result
