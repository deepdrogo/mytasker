// MyTasker — countdowns: every day from start to end on a calendar. Broken days are red; tap any day up to today
// to mark or clear it.

import { useSearchParams } from '@solidjs/router';
import { Hourglass, Pencil, Plus, X } from 'lucide-solid';
import type { JSX } from 'solid-js';
import { For, Show, createEffect, createMemo, createSignal } from 'solid-js';
import { ApiError } from '~/api/client';
import { Page } from '~/components/shared/Page';
import { Button } from '~/components/ui/Button';
import { Drawer } from '~/components/ui/Drawer';
import { ConfirmDialog, EmptyState, ErrorNote, Skeleton } from '~/components/ui/Feedback';
import { Checkbox, Field, Input } from '~/components/ui/Input';
import { countdownsApi, type CountdownInput } from '~/features/countdowns/api';
import { formatLongDate, headline } from '~/features/countdowns/CountdownCard';
import { countdownMonths } from '~/features/countdowns/dates';
import { createQuery } from '~/hooks/createQuery';
import { intlLocale, t } from '~/i18n';
import { tx } from '~/stores/translations';
import { toast } from '~/stores/ui';
import type { Countdown, ISODate } from '~/types';
import { cx } from '~/utils/cx';
import styles from './Countdowns.module.css';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export default function Countdowns(): JSX.Element {
  const query = createQuery<Countdown[]>(() => 'countdowns:all', () => countdownsApi.list());
  const [editing, setEditing] = createSignal<Countdown | 'new' | null>(null);
  // "?edit=<id>" (the pencil on the Dashboard card) opens that countdown's editor straight away.
  const [search, setSearch] = useSearchParams<{ edit?: string }>();
  createEffect(() => {
    const id = Number(search.edit);
    const match = id ? query.data()?.find((countdown) => countdown.id === id) : undefined;
    if (match) {
      setEditing(match);
      setSearch({ edit: undefined }, { replace: true });
    }
  });

  return (
    <>
      <Page
        title={t('Countdowns')}
        subtitle={t('Days left to the finish line. Red = a day you broke it.')}
        actions={
          <Button size="sm" onClick={() => setEditing('new')}>
            <Plus size={14} />
            {t('New countdown')}
          </Button>
        }
      >
        <Show when={!query.error()} fallback={<ErrorNote message={t('Could not load countdowns.')} onRetry={query.refetch} />}>
          <Show when={query.data()} fallback={<Skeleton rows={6} height={48} />}>
            {(list) => (
              <Show
                when={list().length > 0}
                fallback={
                  <EmptyState
                    icon={<Hourglass size={22} />}
                    title={t('No countdowns yet')}
                    hint={t('A diet, a no-sugar month, a sober summer: pick an end date and count the days down.')}
                    action={
                      <Button size="sm" onClick={() => setEditing('new')}>
                        {t('New countdown')}
                      </Button>
                    }
                  />
                }
              >
                <div class={styles.list}>
                  <For each={list()}>{(countdown) => <CountdownPanel countdown={countdown} onEdit={() => setEditing(countdown)} />}</For>
                </div>
              </Show>
            )}
          </Show>
        </Show>
      </Page>

      <CountdownEditor
        countdown={editing() === 'new' ? null : (editing() as Countdown | null)}
        open={editing() !== null}
        onClose={() => setEditing(null)}
      />
    </>
  );
}

function CountdownPanel(props: { countdown: Countdown; onEdit: () => void }): JSX.Element {
  const [busyDay, setBusyDay] = createSignal<ISODate | null>(null);
  const s = () => props.countdown.summary;
  const broken = createMemo(() => new Set(s().broken_dates));
  const months = createMemo(() => countdownMonths(props.countdown.start_date, props.countdown.end_date));
  const head = () => headline(props.countdown);

  const toggle = async (iso: ISODate) => {
    if (busyDay()) return;
    setBusyDay(iso);
    try {
      await countdownsApi.setBroken(props.countdown.id, !broken().has(iso), iso);
    } catch (err) {
      toast(err instanceof ApiError ? err.message : t('Could not update the countdown.'));
    } finally {
      setBusyDay(null);
    }
  };

  const dayLabel = (iso: ISODate) => {
    const state = iso > s().today ? t('Ahead') : broken().has(iso) ? t('Broken') : t('Kept');
    return `${formatLongDate(iso)} · ${state}`;
  };

  return (
    <section class={styles.panel}>
      <header class={styles.panelHead}>
        <div class={styles.panelTitle}>
          <h2>{tx('countdown', props.countdown.id, 'title', props.countdown.title)}</h2>
          <span>
            {formatLongDate(props.countdown.start_date)} → {formatLongDate(props.countdown.end_date)}
          </span>
        </div>
        <Button variant="ghost" size="sm" onClick={props.onEdit} title={t('Change the start and end dates or the name')}>
          <Pencil size={13} />
          {t('Edit dates')}
        </Button>
      </header>

      <div class={styles.stats}>
        <div class={cx(styles.stat, styles.statBig)}>
          <strong>{head().value}</strong>
          <span>{head().caption}</span>
        </div>
        <div class={styles.stat}>
          <strong>
            {s().status === 'active' ? s().day_number : s().elapsed_days}/{s().total_days}
          </strong>
          <span>{t('Day')}</span>
        </div>
        <div class={styles.stat}>
          <strong>{s().kept_days}</strong>
          <span>{t('Kept')}</span>
        </div>
        <div class={cx(styles.stat, s().broken_days > 0 && styles.statBroken)}>
          <strong>{s().broken_days}</strong>
          <span>{t('Broken')}</span>
        </div>
        <div class={styles.stat}>
          <strong>{s().clean_streak}</strong>
          <span>{t('Clean in a row')}</span>
        </div>
      </div>

      <div class={styles.bar} aria-hidden="true">
        <span class={styles.fill} style={{ width: `${s().progress}%` }} />
      </div>

      <Show when={s().status === 'active'}>
        <button
          type="button"
          class={cx(styles.todayBtn, s().today_broken && styles.todayBtnOn)}
          disabled={busyDay() !== null}
          aria-pressed={s().today_broken}
          onClick={() => void toggle(s().today)}
        >
          <X size={14} />
          {s().today_broken ? t('Broken today - tap to undo') : t('I broke it today')}
        </button>
      </Show>

      <div class={styles.legend}>
        <span>
          <i class={styles.keyKept} /> {t('Kept')}
        </span>
        <span>
          <i class={styles.keyBroken} /> {t('Broken')}
        </span>
        <span>
          <i class={styles.keyAhead} /> {t('Ahead')}
        </span>
        <span class={styles.legendHint}>{t('Tap a past day to mark or clear it.')}</span>
      </div>

      <div class={styles.months}>
        <For each={months()}>
          {(month) => (
            <div class={styles.month}>
              <div class={styles.monthName}>{month.month.toLocaleDateString(intlLocale(), { month: 'long', year: 'numeric' })}</div>
              <div class={styles.grid}>
                <For each={WEEKDAYS}>{(name) => <span class={styles.weekday}>{t(name)}</span>}</For>
                <For each={Array.from({ length: month.lead })}>{() => <span />}</For>
                <For each={month.days}>
                  {(day) => {
                    const ahead = () => day.iso > s().today;
                    const isBroken = () => broken().has(day.iso);
                    return (
                      <Show when={day.inRange} fallback={<span class={styles.outside}>{day.day}</span>}>
                        <button
                          type="button"
                          class={cx(
                            styles.day,
                            ahead() ? styles.ahead : isBroken() ? styles.broken : styles.kept,
                            day.iso === s().today && styles.today,
                          )}
                          disabled={ahead() || busyDay() !== null}
                          aria-pressed={isBroken()}
                          aria-label={dayLabel(day.iso)}
                          title={dayLabel(day.iso)}
                          onClick={() => void toggle(day.iso)}
                        >
                          {day.day}
                        </button>
                      </Show>
                    );
                  }}
                </For>
              </div>
            </div>
          )}
        </For>
      </div>
    </section>
  );
}

function CountdownEditor(props: { countdown: Countdown | null; open: boolean; onClose: () => void }): JSX.Element {
  const [form, setForm] = createSignal<CountdownInput>({});
  const [error, setError] = createSignal('');
  const [saving, setSaving] = createSignal(false);
  const [confirming, setConfirming] = createSignal(false);

  const reset = () => {
    const c = props.countdown;
    setForm({
      title: c?.title ?? '',
      start_date: c?.start_date ?? '',
      end_date: c?.end_date ?? '',
      show_on_dashboard: c?.show_on_dashboard ?? true,
    });
    setError('');
  };

  const save = async () => {
    if (saving()) return;
    const f = form();
    if (!f.title?.trim()) return setError(t('Name is required.'));
    if (!f.start_date || !f.end_date) return setError(t('Pick a start and an end date.'));
    if (f.end_date < f.start_date) return setError(t('The end date cannot be before the start.'));
    setSaving(true);
    try {
      if (props.countdown) await countdownsApi.update(props.countdown.id, f);
      else await countdownsApi.create(f);
      props.onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('Could not save.'));
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!props.countdown) return;
    try {
      await countdownsApi.remove(props.countdown.id);
      setConfirming(false);
      props.onClose();
    } catch {
      toast(t('Could not delete.'));
    }
  };

  return (
    <>
      <Drawer
        open={props.open}
        onClose={props.onClose}
        title={props.countdown ? t('Edit countdown') : t('New countdown')}
        footer={
          <>
            <Show when={props.countdown}>
              <Button variant="danger" onClick={() => setConfirming(true)}>
                {t('Delete')}
              </Button>
            </Show>
            <Button variant="ghost" onClick={props.onClose}>
              {t('Cancel')}
            </Button>
            <Button onClick={save} loading={saving()}>
              {t('Save')}
            </Button>
          </>
        }
      >
        <Show when={props.open} keyed>
          {(() => {
            reset();
            return (
              <div class={styles.form}>
                <Field label={t('Name')} required error={error()}>
                  <Input
                    value={form().title ?? ''}
                    placeholder={t('Healthy eating')}
                    onInput={(e) => setForm((f) => ({ ...f, title: e.currentTarget.value }))}
                    autofocus
                  />
                </Field>
                <Field label={t('Start')}>
                  <Input type="date" value={form().start_date ?? ''} onInput={(e) => setForm((f) => ({ ...f, start_date: e.currentTarget.value }))} />
                </Field>
                <Field label={t('End')}>
                  <Input type="date" value={form().end_date ?? ''} onInput={(e) => setForm((f) => ({ ...f, end_date: e.currentTarget.value }))} />
                </Field>
                <Checkbox
                  label={t('Show on the Dashboard')}
                  checked={form().show_on_dashboard ?? true}
                  onChange={(e) => setForm((f) => ({ ...f, show_on_dashboard: e.currentTarget.checked }))}
                />
              </div>
            );
          })()}
        </Show>
      </Drawer>

      <ConfirmDialog
        open={confirming()}
        title={t('Delete this countdown?')}
        message={t('The countdown and its marked days disappear from your lists.')}
        destructive
        onConfirm={() => void remove()}
        onCancel={() => setConfirming(false)}
      />
    </>
  );
}
