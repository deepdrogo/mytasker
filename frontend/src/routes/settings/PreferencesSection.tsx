import type { JSX } from 'solid-js';
import { createSignal, For } from 'solid-js';
import { ApiError } from '~/api/client';
import { fxLevel, setFxLevel } from '~/app/fx';
import { Button } from '~/components/ui/Button';
import { Checkbox, Field, Input, Select } from '~/components/ui/Input';
import { settingsApi } from '~/features/settings/api';
import { t } from '~/i18n';
import { authStore } from '~/stores/auth';
import { toast } from '~/stores/ui';
import type { UserPreferences } from '~/types';
import styles from './Settings.module.css';

/** The timeline owns the Crypto world dates; this form never sends them, so it cannot overwrite them. */
type PreferencesForm = Omit<UserPreferences, 'crypto_world_start' | 'crypto_world_end'>;
type WeekendTargetKey = 'weekend_business_target_minutes' | 'weekend_sleep_target_minutes' | 'weekend_fun_target_minutes' | 'weekend_exercise_target_minutes';
type WeekdayTargetKey = 'business_hours_target_minutes' | 'sleep_target_minutes' | 'fun_target_minutes' | 'exercise_target_minutes';

export default function PreferencesSection(): JSX.Element {
  const initial = authStore.user()?.preferences;
  const [form, setForm] = createSignal<PreferencesForm>({
    first_day_of_week: initial?.first_day_of_week ?? 0,
    time_format: initial?.time_format ?? '24h',
    default_task_type: initial?.default_task_type ?? 'personal',
    default_reminder_minutes: initial?.default_reminder_minutes ?? 30,
    business_hours_target_minutes: initial?.business_hours_target_minutes ?? 600,
    sleep_target_minutes: initial?.sleep_target_minutes ?? 480,
    fun_target_minutes: initial?.fun_target_minutes ?? 240,
    exercise_target_minutes: initial?.exercise_target_minutes ?? 120,
    weekend_business_target_minutes: initial?.weekend_business_target_minutes ?? null,
    weekend_sleep_target_minutes: initial?.weekend_sleep_target_minutes ?? null,
    weekend_fun_target_minutes: initial?.weekend_fun_target_minutes ?? null,
    weekend_exercise_target_minutes: initial?.weekend_exercise_target_minutes ?? null,
    planned_bedtime: initial?.planned_bedtime ?? null,
    planned_wake_time: initial?.planned_wake_time ?? null,
    morning_summary_enabled: initial?.morning_summary_enabled ?? true,
    morning_summary_time: initial?.morning_summary_time ?? '08:00',
    evening_summary_enabled: initial?.evening_summary_enabled ?? true,
    evening_summary_time: initial?.evening_summary_time ?? '21:00',
    weekly_review_enabled: initial?.weekly_review_enabled ?? true,
    monthly_review_enabled: initial?.monthly_review_enabled ?? true,
    routine_on_weekends: initial?.routine_on_weekends ?? false,
    home_view: initial?.home_view ?? 'dashboard',
  });
  const [busy, setBusy] = createSignal(false);
  const [lowFx, setLowFx] = createSignal(fxLevel() === 'low');
  const set = <K extends keyof PreferencesForm>(key: K, value: PreferencesForm[K]) => setForm((f) => ({ ...f, [key]: value }));
  const hours = (minutes: number) => String(Math.round((minutes / 60) * 10) / 10);
  const hhmm = (v: string) => v.slice(0, 5);
  const weekendTargets: Array<{ key: WeekendTargetKey; weekday: WeekdayTargetKey; label: string; max: number }> = [
    { key: 'weekend_business_target_minutes', weekday: 'business_hours_target_minutes', label: 'Business hours target / day', max: 24 },
    { key: 'weekend_sleep_target_minutes', weekday: 'sleep_target_minutes', label: 'Sleep target / night (hours)', max: 16 },
    { key: 'weekend_fun_target_minutes', weekday: 'fun_target_minutes', label: 'Fun target / 24h (hours)', max: 24 },
    { key: 'weekend_exercise_target_minutes', weekday: 'exercise_target_minutes', label: 'Exercise target / 24h (hours)', max: 24 },
  ];

  const save = async () => {
    setBusy(true);
    try {
      await settingsApi.updatePreferences(form());
      toast(t('Preferences saved'));
    } catch (err) {
      toast(err instanceof ApiError ? err.message : t('Could not save.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section class={styles.section}>
      <header class={styles.sectionHead}>
        <h2>{t('Preferences')}</h2>
        <p>{t('Targets feed the Today meters and Insights. Summary times are in your timezone.')}</p>
      </header>
      <form
        class={styles.form}
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <div class={styles.grid}>
          <Field label={t('Business hours target / day')}>
            <Input
              type="number"
              min={0}
              max={24}
              step={0.5}
              value={hours(form().business_hours_target_minutes)}
              onInput={(e) => set('business_hours_target_minutes', Math.round(Number(e.currentTarget.value) * 60))}
            />
          </Field>
          <Field label={t('Sleep target / night (hours)')}>
            <Input
              type="number"
              min={0}
              max={16}
              step={0.5}
              value={hours(form().sleep_target_minutes)}
              onInput={(e) => set('sleep_target_minutes', Math.round(Number(e.currentTarget.value) * 60))}
            />
          </Field>
          <Field label={t('Fun target / 24h (hours)')}>
            <Input
              type="number"
              min={0}
              max={24}
              step={0.5}
              value={hours(form().fun_target_minutes)}
              onInput={(e) => set('fun_target_minutes', Math.round(Number(e.currentTarget.value) * 60))}
            />
          </Field>
          <Field label={t('Exercise target / 24h (hours)')}>
            <Input
              type="number"
              min={0}
              max={24}
              step={0.5}
              value={hours(form().exercise_target_minutes)}
              onInput={(e) => set('exercise_target_minutes', Math.round(Number(e.currentTarget.value) * 60))}
            />
          </Field>
          <Field label={t('Planned bedtime')}>
            <Input type="time" value={form().planned_bedtime ?? ''} onInput={(e) => set('planned_bedtime', e.currentTarget.value || null)} />
          </Field>
          <Field label={t('Planned wake time')}>
            <Input type="time" value={form().planned_wake_time ?? ''} onInput={(e) => set('planned_wake_time', e.currentTarget.value || null)} />
          </Field>
          <Field label={t('Default task type')}>
            <Select value={form().default_task_type} onChange={(e) => set('default_task_type', e.currentTarget.value as UserPreferences['default_task_type'])}>
              <option value="personal">{t('Personal')}</option>
              <option value="business">{t('Business')}</option>
            </Select>
          </Field>
          <Field label={t('Default reminder (minutes before)')}>
            <Input type="number" min={0} max={1440} value={form().default_reminder_minutes} onInput={(e) => set('default_reminder_minutes', Number(e.currentTarget.value))} />
          </Field>
          <Field label={t('Navigation')} hint={t('Sidebar layout. You always land on the Dashboard after signing in.')}>
            <Select value={form().home_view} onChange={(e) => set('home_view', e.currentTarget.value as UserPreferences['home_view'])}>
              <option value="dashboard">{t('Full')}</option>
              <option value="projects">{t('Projects first')}</option>
            </Select>
          </Field>
          <Field label={t('First day of week')}>
            <Select value={String(form().first_day_of_week)} onChange={(e) => set('first_day_of_week', Number(e.currentTarget.value))}>
              <option value="0">{t('Monday')}</option>
              <option value="6">{t('Sunday')}</option>
            </Select>
          </Field>
          <Field label={t('Time format')}>
            <Select value={form().time_format} onChange={(e) => set('time_format', e.currentTarget.value as '24h' | '12h')}>
              <option value="24h">{t('24-hour')}</option>
              <option value="12h">{t('12-hour')}</option>
            </Select>
          </Field>
        </div>

        <hr class={styles.divider} />

        <div class={styles.row}>
          <Checkbox label={t('Routine on weekends')} checked={form().routine_on_weekends} onChange={(e) => set('routine_on_weekends', e.currentTarget.checked)} />
        </div>
        <p class={styles.dim}>
          {t('Off: the everyday routine pauses on Saturday and Sunday and does not count against you. Rules still apply every day. Blocks scheduled only for weekend days always show.')}
        </p>

        <div class={styles.rowText}>
          <strong>{t('Weekend targets')}</strong>
          <span class={styles.rowHint}>{t('Saturday and Sunday only. Leave a field empty to keep the weekday target.')}</span>
        </div>
        <div class={styles.grid}>
          <For each={weekendTargets}>
            {(target) => (
              <Field label={t(target.label)}>
                <Input
                  type="number"
                  min={0}
                  max={target.max}
                  step={0.5}
                  placeholder={hours(form()[target.weekday])}
                  value={form()[target.key] === null ? '' : hours(form()[target.key] as number)}
                  onInput={(e) => {
                    const raw = e.currentTarget.value.trim();
                    set(target.key, raw === '' ? null : Math.round(Number(raw) * 60));
                  }}
                />
              </Field>
            )}
          </For>
        </div>

        <hr class={styles.divider} />

        <div class={styles.row}>
          <Checkbox
            label={t('Light effects')}
            checked={lowFx()}
            onChange={(e) => {
              setLowFx(e.currentTarget.checked);
              setFxLevel(e.currentTarget.checked ? 'low' : 'high');
            }}
          />
        </div>
        <p class={styles.dim}>
          {t('No blur and a still background - smoother on older phones and computers. Applies at once, on this device only.')}
        </p>

        <hr class={styles.divider} />

        <div class={styles.row}>
          <Checkbox label={t('Morning summary')} checked={form().morning_summary_enabled} onChange={(e) => set('morning_summary_enabled', e.currentTarget.checked)} />
          <Input type="time" sizeVariant="sm" value={hhmm(form().morning_summary_time)} onInput={(e) => set('morning_summary_time', e.currentTarget.value)} style={{ width: '110px' }} />
        </div>
        <div class={styles.row}>
          <Checkbox label={t('Evening summary')} checked={form().evening_summary_enabled} onChange={(e) => set('evening_summary_enabled', e.currentTarget.checked)} />
          <Input type="time" sizeVariant="sm" value={hhmm(form().evening_summary_time)} onInput={(e) => set('evening_summary_time', e.currentTarget.value)} style={{ width: '110px' }} />
        </div>
        <div class={styles.row}>
          <Checkbox label={t('Weekly review (Sunday evening)')} checked={form().weekly_review_enabled} onChange={(e) => set('weekly_review_enabled', e.currentTarget.checked)} />
        </div>
        <div class={styles.row}>
          <Checkbox label={t('Monthly review (last day of month)')} checked={form().monthly_review_enabled} onChange={(e) => set('monthly_review_enabled', e.currentTarget.checked)} />
        </div>

        <div class={styles.actions}>
          <Button variant="primary" type="submit" loading={busy()}>
            {t('Save')}
          </Button>
        </div>
      </form>
    </section>
  );
}
