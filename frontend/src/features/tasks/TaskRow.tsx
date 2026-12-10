// MyTasker — a single task row.
// Built by drogoz · https://github.com/deepdrogo/mytasker

import { A } from '@solidjs/router';
import {
  Bitcoin,
  Briefcase,
  CalendarRange,
  Check,
  ChevronRight,
  Clock,
  Copy,
  Flame,
  FolderInput,
  Handshake,
  Infinity as InfinityIcon,
  Megaphone,
  MessageSquare,
  MoreHorizontal,
  Play,
  Repeat,
  Share2,
  SkipForward,
  Sparkles,
  Square,
  Trash2,
  User,
  UserCheck,
  UserPlus,
} from 'lucide-solid';
import type { JSX } from 'solid-js';
import { createEffect, createSignal, on, onCleanup, Show } from 'solid-js';
import { Dropdown, type MenuItem } from '~/components/ui/Dropdown';
import { Dot, Meta, OverdueMark, PriorityMark, VisibilityMark } from '~/components/shared/Indicators';
import { polishTasks } from '~/features/ai/polish';
import { tasksApi } from '~/features/tasks/api';
import { HandOverDialog } from '~/features/tasks/HandOverDialog';
import { MoveTaskDialog } from '~/features/tasks/MoveTaskDialog';
import { priorityTone } from '~/features/tasks/priority';
import { PriorityDots } from '~/features/tasks/PriorityDots';
import { QuickProjectPicker } from '~/features/tasks/QuickProjectPicker';
import { t, tn } from '~/i18n';
import { authStore } from '~/stores/auth';
import { tx } from '~/stores/translations';
import { startTimer, stopTimer, timerStore } from '~/stores/timer';
import { toast } from '~/stores/ui';
import type { Task, TaskKind } from '~/types';
import { cx } from '~/utils/cx';
import { inclusiveDays, isoDay, repeatsLater, repeatsOn, taskSpan } from '~/features/tasks/span';
import { endOfDay, formatDate, formatDueDate, formatDuration } from '~/utils/format';
import styles from './TaskRow.module.css';

const KIND_LABEL: Record<TaskKind, string> = { personal: 'Personal', business: 'Business', crypto: 'Crypto world' };

interface TaskRowProps {
  task: Task;
  onOpen?: (task: Task) => void;
  onShare?: (task: Task) => void;
  onChanged?: () => void;
  showProject?: boolean;
  /** Label the list the task belongs to (Personal / Business / Crypto) - for mixed views like Today. */
  showKind?: boolean;
  compact?: boolean;
  selectable?: boolean;
  selected?: boolean;
  onToggleSelect?: (task: Task) => void;
  /** Narrow columns (canvas): full title on up to two lines, no badges, only the menu button. */
  dense?: boolean;
  /** Show when the task was added (People / "From" pages, where the hand-over date matters). */
  showCreated?: boolean;
}

export function TaskRow(props: TaskRowProps): JSX.Element {
  const [busy, setBusy] = createSignal(false);
  const [polishing, setPolishing] = createSignal(false);
  const [moveOpen, setMoveOpen] = createSignal(false);
  const [handOverOpen, setHandOverOpen] = createSignal(false);
  /**
   * Optimistic state for the round box: flips the instant it is pressed and stays until the server copy
   * catches up (the row's status / check-in changes, or the row leaves the list). A failed request clears it.
   */
  const [optimisticDone, setOptimisticDone] = createSignal<boolean | null>(null);
  const [optimisticChecked, setOptimisticChecked] = createSignal<boolean | null>(null);
  let optimisticTimer: number | undefined;
  const armOptimisticReset = () => {
    window.clearTimeout(optimisticTimer);
    optimisticTimer = window.setTimeout(() => {
      setOptimisticDone(null);
      setOptimisticChecked(null);
    }, 6000);
  };
  createEffect(on(() => props.task.status, () => setOptimisticDone(null), { defer: true }));
  createEffect(on(() => props.task.today_checked, () => setOptimisticChecked(null), { defer: true }));
  onCleanup(() => window.clearTimeout(optimisticTimer));
  const use12h = () => authStore.user()?.preferences.time_format === '12h';
  const isRunning = () => timerStore.running()?.task?.id === props.task.id;
  const title = () => tx('task', props.task.id, 'title', props.task.title);
  const canPolish = () => authStore.aiEnabled() && props.task.can_edit && props.task.status !== 'done';
  /** Owner (or their assistant): may move, duplicate and flag the task. Delegates and members edit content only. */
  const isOwner = () => {
    const me = authStore.user();
    if (!me) return false;
    return props.task.owner.id === me.id || (me.is_assistant && me.principal?.id === props.task.owner.id);
  };
  /** Everyone the task is handed to, as one label ("Nino, Gio"). */
  const assigneeNames = () => {
    const list = props.task.assignees?.length ? props.task.assignees : props.task.assignee ? [props.task.assignee] : [];
    return list.map((user) => user.display_name).join(', ');
  };
  const spanDays = () => {
    const span = taskSpan(props.task);
    return span ? inclusiveDays(span.start, span.end) : 0;
  };

  const polish = async (event?: MouseEvent) => {
    event?.stopPropagation();
    if (polishing() || !canPolish()) return;
    setPolishing(true);
    try {
      await polishTasks([props.task.id], props.onChanged);
    } finally {
      setPolishing(false);
    }
  };

  /** Long-term work, or a repeating task on a day of its span: ticked day by day, not completed. */
  const ongoing = () => props.task.status !== 'done' && (props.task.is_ongoing || repeatsOn(props.task, isoDay(new Date())));
  /** A repeating span that has not started yet: nothing to tick today, and completing would end every day of it. */
  const notStarted = () => props.task.status !== 'done' && !props.task.is_ongoing && repeatsLater(props.task, isoDay(new Date()));
  const checkedToday = () => optimisticChecked() ?? props.task.today_checked;

  /** Long-term tasks: the round box is today's check-in, not completion. */
  const toggleCheckin = async (event: MouseEvent) => {
    event.stopPropagation();
    if (busy() || !props.task.can_edit) return;
    setBusy(true);
    const next = !props.task.today_checked;
    setOptimisticChecked(next);
    armOptimisticReset();
    try {
      await tasksApi.checkin(props.task.id, next);
      if (next) toast(t('Checked in for today'));
      props.onChanged?.();
    } catch {
      setOptimisticChecked(null);
      toast(t('Could not update the task.'));
    } finally {
      setBusy(false);
    }
  };

  /** "Skip today": recorded as a deliberate miss so the tally stays honest; pressing again clears the mark. */
  const toggleSkip = async (event?: MouseEvent) => {
    event?.stopPropagation();
    if (busy() || !props.task.can_edit) return;
    setBusy(true);
    try {
      if (props.task.today_skipped) {
        await tasksApi.checkin(props.task.id, false);
      } else {
        await tasksApi.skipCheckin(props.task.id);
        toast(t('Skipped for today'), {
          action: { label: t('Undo'), run: () => void tasksApi.checkin(props.task.id, false).then(() => props.onChanged?.()) },
        });
      }
      props.onChanged?.();
    } catch {
      toast(t('Could not update the task.'));
    } finally {
      setBusy(false);
    }
  };

  const tallyTitle = () =>
    t('{done} days done · {skipped} skipped', { done: props.task.checkin_done_count, skipped: props.task.checkin_skipped_count });

  const finishForGood = async () => {
    if (busy() || !props.task.can_edit) return;
    setBusy(true);
    try {
      await tasksApi.complete(props.task.id);
      toast(t('Completed “{title}”', { title: title() }), {
        action: { label: t('Undo'), run: () => void tasksApi.reopen(props.task.id).then(() => props.onChanged?.()) },
      });
      props.onChanged?.();
    } catch {
      toast(t('Could not update the task.'));
    } finally {
      setBusy(false);
    }
  };

  const toggleComplete = async (event: MouseEvent) => {
    if (ongoing()) return toggleCheckin(event);
    event.stopPropagation();
    if (busy() || !props.task.can_edit) return;
    setBusy(true);
    const wasDone = props.task.status === 'done';
    setOptimisticDone(!wasDone);
    armOptimisticReset();
    try {
      if (wasDone) {
        await tasksApi.reopen(props.task.id);
      } else {
        await tasksApi.complete(props.task.id);
        toast(t('Completed “{title}”', { title: title() }), {
          action: {
            label: t('Undo'),
            run: () => {
              void tasksApi.reopen(props.task.id).then(() => props.onChanged?.());
            },
          },
        });
      }
      props.onChanged?.();
    } catch {
      setOptimisticDone(null);
      toast(t('Could not update the task.'));
    } finally {
      setBusy(false);
    }
  };

  const toggleClient = async () => {
    if (busy() || !props.task.can_edit) return;
    setBusy(true);
    try {
      await tasksApi.update(props.task.id, { is_client: !props.task.is_client });
      toast(props.task.is_client ? t('No longer a client task') : t('Marked as client task'));
      props.onChanged?.();
    } catch {
      toast(t('Could not update the task.'));
    } finally {
      setBusy(false);
    }
  };

  const toggleAd = async () => {
    if (busy() || !props.task.can_edit) return;
    setBusy(true);
    try {
      await tasksApi.update(props.task.id, { is_ad: !props.task.is_ad });
      toast(props.task.is_ad ? t('No longer an advertising task') : t('Marked as advertising task'));
      props.onChanged?.();
    } catch {
      toast(t('Could not update the task.'));
    } finally {
      setBusy(false);
    }
  };

  const toggleTimer = async (event: MouseEvent) => {
    event.stopPropagation();
    try {
      if (isRunning()) {
        await stopTimer();
      } else {
        // Any project task is business work; the server applies the same rule when category is omitted.
        await startTimer({
          task_id: props.task.id,
          category: props.task.kind === 'business' || props.task.project ? 'business' : 'personal',
        });
      }
    } catch {
      toast(t('Could not change the timer.'));
    }
  };

  /**
   * Quick reschedule from the menu: date only (a clock time is only ever set by hand in the editor). The server
   * decides the span: a repeating task with a start and an end carries on from that day and skips the days before.
   */
  const dueOn = async (offset: number, message: string) => {
    if (!props.task.can_edit) return;
    try {
      const result = await tasksApi.bulkReschedule([props.task.id], endOfDay(offset));
      if (result.skipped.includes(props.task.id)) throw new Error('skipped');
      props.onChanged?.();
      toast(message);
    } catch {
      toast(t('Could not update the task.'));
    }
  };

  const menuItems = (): MenuItem[] => [
    { label: t('Open'), icon: <ChevronRight size={14} />, onSelect: () => props.onOpen?.(props.task) },
    ...(ongoing()
      ? [
          {
            label: props.task.today_skipped ? t('Undo skip') : t('Skip today'),
            icon: <SkipForward size={14} />,
            disabled: !props.task.can_edit,
            onSelect: () => void toggleSkip(),
          } satisfies MenuItem,
          {
            label: t('Finish for good'),
            icon: <Check size={14} />,
            disabled: !props.task.can_edit,
            onSelect: () => void finishForGood(),
          } satisfies MenuItem,
        ]
      : []),
    {
      label: isRunning() ? t('Stop timer') : t('Start timer'),
      icon: <Play size={14} />,
      onSelect: () => void toggleTimer(new MouseEvent('click')),
    },
    { label: t('Share'), icon: <Share2 size={14} />, onSelect: () => props.onShare?.(props.task) },
    {
      label: t('Move to…'),
      icon: <FolderInput size={14} />,
      separatorBefore: true,
      disabled: !props.task.can_edit || props.task.parent !== null || !isOwner(),
      onSelect: () => setMoveOpen(true),
    },
    ...(authStore.isAdmin()
      ? [
          {
            label: assigneeNames() ? t('Handed to {name}…', { name: assigneeNames() }) : t('Hand to…'),
            icon: <UserCheck size={14} />,
            disabled: !props.task.can_edit || props.task.parent !== null || !isOwner(),
            onSelect: () => setHandOverOpen(true),
          } satisfies MenuItem,
        ]
      : []),
    {
      label: props.task.is_client ? t('Not a client task') : t('Client task'),
      icon: <Handshake size={14} />,
      checked: props.task.is_client,
      disabled: !props.task.can_edit || !isOwner(),
      onSelect: () => void toggleClient(),
    },
    {
      label: props.task.is_ad ? t('Not an advertising task') : t('Advertising task'),
      icon: <Megaphone size={14} />,
      checked: props.task.is_ad,
      disabled: !props.task.can_edit || !isOwner(),
      onSelect: () => void toggleAd(),
    },
    {
      label: t('Polish with AI'),
      icon: <Sparkles size={14} />,
      disabled: !canPolish(),
      onSelect: () => void polish(),
    },
    {
      label: t('Duplicate'),
      icon: <Copy size={14} />,
      disabled: !isOwner(),
      onSelect: async () => {
        await tasksApi.duplicate(props.task.id);
        props.onChanged?.();
        toast(t('Task duplicated'));
      },
    },
    {
      label: t('Today'),
      icon: <Clock size={14} />,
      separatorBefore: true,
      disabled: !props.task.can_edit,
      onSelect: () => void dueOn(0, t('Due today')),
    },
    {
      label: t('Tomorrow'),
      icon: <Clock size={14} />,
      disabled: !props.task.can_edit,
      onSelect: () => void dueOn(1, t('Due tomorrow')),
    },
    {
      label: t('Delete'),
      icon: <Trash2 size={14} />,
      danger: true,
      separatorBefore: true,
      disabled: !props.task.can_delete,
      onSelect: async () => {
        await tasksApi.remove(props.task.id);
        props.onChanged?.();
        toast(t('Task deleted'));
      },
    },
  ];

  const done = () => optimisticDone() ?? props.task.status === 'done';

  return (
    <>
    <div
      class={[
        styles.row,
        done() ? styles.done : '',
        props.task.is_client ? styles.client : '',
        props.task.is_ad ? styles.ad : '',
        !done() && priorityTone(props.task.priority) === 'red' ? styles.urgent : '',
        !done() && priorityTone(props.task.priority) === 'yellow' ? styles.warn : '',
        ongoing() && props.task.today_skipped ? styles.skippedToday : '',
        props.compact ? styles.compact : '',
        props.dense ? styles.dense : '',
        props.selected ? styles.selected : '',
      ]
        .filter(Boolean)
        .join(' ')}
      onClick={() => props.onOpen?.(props.task)}
      role="listitem"
    >
      <Show when={props.selectable}>
        <button
          class={styles.selectBox}
          onClick={(e) => {
            e.stopPropagation();
            props.onToggleSelect?.(props.task);
          }}
          aria-label={props.selected ? t('Deselect task') : t('Select task')}
          aria-pressed={props.selected}
        >
          <Show when={props.selected} fallback={<Square size={13} />}>
            <Check size={13} />
          </Show>
        </button>
      </Show>

      <button
        class={cx(styles.checkbox, ongoing() && styles.checkinBox, ongoing() && checkedToday() && styles.checkedToday)}
        onClick={toggleComplete}
        disabled={busy() || !props.task.can_edit || notStarted()}
        aria-label={
          ongoing()
            ? checkedToday()
              ? t('Undo today’s check-in')
              : t('Check in for today')
            : done()
              ? t('Reopen {title}', { title: title() })
              : t('Complete {title}', { title: title() })
        }
        aria-pressed={ongoing() ? checkedToday() : done()}
        title={
          ongoing()
            ? checkedToday()
              ? t('Checked in today')
              : t('Check in for today')
            : notStarted()
              ? t('Starts {date} - tick it each day from then', { date: formatDate(props.task.start_at) })
              : undefined
        }
      >
        <Show when={done() || (ongoing() && checkedToday())}>
          <Check size={12} />
        </Show>
      </button>

      <div class={styles.main}>
        <div class={styles.titleLine}>
          <PriorityMark priority={props.task.priority} />
          <Show when={props.task.is_client}>
            <span class={styles.clientMark} title={t('Client task - pinned to the top')}>
              <Handshake size={10} />
              <span class={styles.clientMarkText}>{t('Client')}</span>
            </span>
          </Show>
          <Show when={props.task.is_ad}>
            <span class={styles.adMark} title={t('Advertising task - also on the Ads page')}>
              <Megaphone size={10} />
              <span class={styles.clientMarkText}>{t('Ad')}</span>
            </span>
          </Show>
          <span class={styles.title}>{title()}</span>
          <Show when={props.task.recurrence}>
            <Repeat size={11} class={styles.inlineIcon} aria-label={t('Recurring')} />
          </Show>
          <Show when={props.task.is_ongoing}>
            <span class={styles.ongoingMark} title={t('Long-term work - ticked daily')}>
              <InfinityIcon size={12} />
              <Show when={props.task.checkin_streak > 1}>
                <Flame size={10} /> {props.task.checkin_streak}
              </Show>
            </span>
          </Show>
          <Show when={!props.dense}>
            <span class={styles.visibilityMark}>
              <VisibilityMark visibility={props.task.visibility} />
            </span>
          </Show>
        </div>

        <Show when={hasMeta(props.task, props.showProject, props.showKind, props.showCreated)}>
          <Meta>
            <Show when={props.showCreated}>
              <span class={styles.addedOn} title={t('Added on {date}', { date: formatDate(props.task.created_at) })}>
                {t('added {date}', { date: formatDate(props.task.created_at) })}
              </span>
              <Show when={props.task.due_at || (props.showProject !== false && props.task.project) || props.showKind}>
                <Dot />
              </Show>
            </Show>
            {/* Long-term tasks: the all-time tally (days done vs skipped on purpose) and today's skip, if any. */}
            <Show when={props.task.is_ongoing && props.task.checkin_done_count + props.task.checkin_skipped_count > 0}>
              <span class={styles.tally} title={tallyTitle()} aria-label={tallyTitle()}>
                <span class={styles.tallyDone}>
                  <Check size={9} /> {props.task.checkin_done_count}
                </span>
                <Show when={props.task.checkin_skipped_count > 0}>
                  <span class={styles.tallySkipped}>
                    <SkipForward size={9} /> {props.task.checkin_skipped_count}
                  </span>
                </Show>
              </span>
            </Show>
            <Show when={ongoing() && props.task.today_skipped}>
              <span class={styles.skippedPill}>{t('skipped today')}</span>
            </Show>
            <Show when={props.showKind}>
              <span class={cx(styles.kind, styles[`kind-${props.task.kind}`])} title={t('List')}>
                {props.task.kind === 'business' ? <Briefcase size={10} /> : props.task.kind === 'crypto' ? <Bitcoin size={10} /> : <User size={10} />}
                {t(KIND_LABEL[props.task.kind])}
              </span>
              <Show when={props.task.due_at || (props.showProject !== false && props.task.project)}>
                <Dot />
              </Show>
            </Show>
            <Show when={props.task.dates_from_project}>
              <span class={styles.fromProject} title={t('Dates from the project calendar')} aria-label={t('Dates from the project calendar')}>
                <CalendarRange size={11} />
                <Show when={!props.task.due_at && props.task.start_at}>
                  {t('from {date}', { date: formatDate(props.task.start_at) })}
                </Show>
              </span>
            </Show>
            <Show when={props.task.due_at}>
              <span class={props.task.is_overdue ? styles.overdueText : undefined}>
                <Show when={props.task.is_overdue} fallback={formatDueDate(props.task.due_at, props.task.due_has_time, use12h())}>
                  <OverdueMark />
                  <span class={styles.overdueLabel}>
                    {formatDueDate(props.task.due_at, props.task.due_has_time, use12h())}
                  </span>
                </Show>
              </span>
            </Show>
            <Show when={spanDays() > 1}>
              <span class={styles.spanDays} title={t('{n} days on the calendar', { n: spanDays() })}>
                {tn(spanDays(), 'day')}
              </span>
            </Show>

            <Show when={props.showProject !== false && props.task.project}>
              {(project) => (
                <>
                  <Show when={props.task.due_at}>
                    <Dot />
                  </Show>
                  <A href={`/projects/${project().id}/tasks`} class={styles.projectLink} onClick={(e) => e.stopPropagation()}>
                    <Briefcase size={11} />
                    {tx('project', project().id, 'name', project().name)}
                  </A>
                </>
              )}
            </Show>

            <Show when={props.task.subtask_total > 0}>
              <Dot />
              <span class="mt-mono">
                {props.task.subtask_done}/{props.task.subtask_total}
              </span>
            </Show>

            <Show when={props.task.tracked_seconds > 0}>
              <Dot />
              <span class="mt-mono">{formatDuration(props.task.tracked_seconds)}</span>
            </Show>

            <Show when={props.task.estimated_minutes && props.task.tracked_seconds === 0}>
              <Dot />
              <span class="mt-mono">~{formatDuration((props.task.estimated_minutes ?? 0) * 60)}</span>
            </Show>

            <Show when={props.task.comment_count > 0}>
              <Dot />
              <span class={styles.commentCount}>
                <MessageSquare size={11} /> {props.task.comment_count}
              </span>
            </Show>

            <Show when={assigneeNames()}>
              {(names) => (
                <>
                  <Dot />
                  <span class={styles.assignees} title={t('Handed to {name}', { name: names() })}>
                    <UserCheck size={11} /> {names()}
                  </span>
                </>
              )}
            </Show>

            <Show when={addedBy(props.task)}>
              {(who) => (
                <>
                  <Dot />
                  <Show
                    when={props.task.added_by_assistant}
                    fallback={
                      <span class={styles.addedBy} title={t('Added by {name}', { name: who().display_name })}>
                        <UserPlus size={11} /> {who().display_name}
                      </span>
                    }
                  >
                    <span
                      class={cx(styles.addedBy, styles.addedByAssistant)}
                      title={t('Your assistant {name} added this task for you', { name: who().display_name })}
                    >
                      <UserPlus size={11} /> {t('{name} · assistant', { name: who().display_name })}
                    </span>
                  </Show>
                </>
              )}
            </Show>
          </Meta>
        </Show>
      </div>

      {/* Always on screen, not behind hover: yellow / red priority everywhere, file into a project where there is room. */}
      <Show when={props.task.status !== 'done'}>
        <div class={styles.quick}>
          <PriorityDots task={props.task} onChanged={props.onChanged} size={props.dense ? 'sm' : undefined} />
          <Show when={!props.dense && props.task.can_edit && props.task.parent === null && isOwner()}>
            <QuickProjectPicker task={props.task} onChanged={props.onChanged} />
          </Show>
        </div>
      </Show>

      <div class={styles.actions}>
        <Show when={isRunning()}>
          <span class={[styles.runningPill, 'mt-mono'].join(' ')} aria-label={t('Timer running')}>
            ● rec
          </span>
        </Show>
        <Show when={ongoing() && !checkedToday() && props.task.can_edit}>
          <button
            class={cx(styles.iconAction, styles.skipAction, props.task.today_skipped && styles.skipActionOn)}
            onClick={(e) => void toggleSkip(e)}
            disabled={busy()}
            aria-pressed={props.task.today_skipped}
            aria-label={props.task.today_skipped ? t('Undo skip') : t('Skip today')}
            title={props.task.today_skipped ? t('Undo skip') : t('Skip today - counted as a skipped day')}
          >
            <SkipForward size={13} />
          </button>
        </Show>
        <Show when={canPolish() && !props.dense}>
          <button
            class={cx(styles.iconAction, styles.menuDuplicate, polishing() && styles.iconActionBusy)}
            onClick={(e) => void polish(e)}
            disabled={polishing()}
            aria-label={t('Polish {title} with AI', { title: title() })}
            title={t('Polish with AI')}
          >
            <Sparkles size={13} />
          </button>
        </Show>
        <Show when={!props.dense}>
          <button
            class={cx(styles.iconAction, styles.menuDuplicate)}
            onClick={toggleTimer}
            aria-label={isRunning() ? t('Stop timer') : t('Start timer for this task')}
            title={isRunning() ? t('Stop timer') : t('Start timer')}
          >
            <Play size={13} />
          </button>
        </Show>
        <Dropdown
          items={menuItems()}
          label={t('Actions for {title}', { title: title() })}
          trigger={({ toggle }) => (
            <button class={styles.iconAction} onClick={toggle} aria-label={t('Task actions')}>
              <MoreHorizontal size={14} />
            </button>
          )}
        />
      </div>
    </div>
    <Show when={handOverOpen()}>
      <HandOverDialog tasks={[props.task]} open={handOverOpen()} onClose={() => setHandOverOpen(false)} onChanged={() => props.onChanged?.()} />
    </Show>
    <Show when={moveOpen()}>
      <MoveTaskDialog
        tasks={[props.task]}
        open={moveOpen()}
        onClose={() => setMoveOpen(false)}
        onMoved={() => props.onChanged?.()}
      />
    </Show>
    </>
  );
}

/** Show who added the task when it was not the owner (assistant or team member), never for the viewer's own additions. */
function addedBy(task: Task): Task['created_by'] {
  const me = authStore.user()?.id;
  if (!task.created_by || task.created_by.id === task.owner.id || task.created_by.id === me) return null;
  return task.created_by;
}

function hasMeta(task: Task, showProject?: boolean, showKind?: boolean, showCreated?: boolean): boolean {
  return Boolean(
    showKind ||
      showCreated ||
      (task.is_ongoing && (task.today_skipped || task.checkin_done_count + task.checkin_skipped_count > 0)) ||
      task.due_at ||
      task.dates_from_project ||
      (showProject !== false && task.project) ||
      task.subtask_total > 0 ||
      task.tracked_seconds > 0 ||
      task.estimated_minutes ||
      task.comment_count > 0 ||
      task.assignee ||
      (task.assignees?.length ?? 0) > 0 ||
      addedBy(task),
  );
}
