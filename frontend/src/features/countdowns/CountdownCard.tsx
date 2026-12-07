// MyTasker — countdowns on the Dashboard: days left to the end date, and one button for "I broke it today".

import { A } from '@solidjs/router';
import { Hourglass, Pencil, X } from 'lucide-solid';
import type { JSX } from 'solid-js';
import { For, Show, createSignal } from 'solid-js';
import { countdownsApi } from '~/features/countdowns/api';
import { localDate } from '~/features/countdowns/dates';
import { createQuery } from '~/hooks/createQuery';
import { intlLocale, t } from '~/i18n';
import { tx } from '~/stores/translations';
import { toast } from '~/stores/ui';
import type { Countdown, ISODate } from '~/types';
import { cx } from '~/utils/cx';
import styles from './CountdownCard.module.css';

export function formatLongDate(iso: ISODate): string {
  return localDate(iso).toLocaleDateString(intlLocale(), { day: 'numeric', month: 'long', year: 'numeric' });
}

/** Big number + its caption: days left while running, days to go before the start, "done" after the end. */
export function headline(countdown: Countdown): { value: string; caption: string } {
  const s = countdown.summary;
  if (s.status === 'upcoming') return { value: String(s.days_until_start), caption: t('days until it starts') };
  if (s.status === 'finished') return { value: '✓', caption: t('Finished') };
  if (s.days_left === 0) return { value: '0', caption: t('Last day!') };
  return { value: String(s.days_left), caption: t('days left') };
}

/** Every countdown marked "show on Dashboard". Renders nothing when there are none. */
export function CountdownCards(): JSX.Element {
  const query = createQuery<Countdown[]>(() => 'countdowns:dashboard', () => countdownsApi.list(true));
  return (
    <Show when={(query.data() ?? []).length > 0}>
      <div class={styles.stack}>
        <For each={query.data()}>{(countdown) => <CountdownCard countdown={countdown} />}</For>
      </div>
    </Show>
  );
}

export function CountdownCard(props: { countdown: Countdown }): JSX.Element {
  const [busy, setBusy] = createSignal(false);
  const s = () => props.countdown.summary;
  const head = () => headline(props.countdown);
  const title = () => tx('countdown', props.countdown.id, 'title', props.countdown.title);

  const toggleToday = async () => {
    setBusy(true);
    try {
      await countdownsApi.setBroken(props.countdown.id, !s().today_broken);
    } catch {
      toast(t('Could not update the countdown.'));
    } finally {
      setBusy(false);
    }
  };

  /** Where each broken day sits along the bar, as a percentage of the whole countdown. */
  const marks = () => {
    const start = localDate(props.countdown.start_date).getTime();
    return s().broken_dates.map((iso) => ((localDate(iso).getTime() - start) / 86_400_000 + 0.5) / s().total_days * 100);
  };

  return (
    <section class={cx(styles.card, s().today_broken && styles.brokenToday)} aria-label={title()}>
      <header class={styles.head}>
        <Hourglass size={13} class={styles.icon} />
        <span class={styles.title}>{title()}</span>
        <A
          href={`/countdowns?edit=${props.countdown.id}`}
          class={styles.editLink}
          aria-label={t('Edit dates')}
          title={t('Change the start and end dates or the name')}
        >
          <Pencil size={12} />
        </A>
        <A href="/countdowns" class={styles.link}>
          {t('Calendar')} →
        </A>
      </header>

      <div class={styles.main}>
        <span class={styles.big}>{head().value}</span>
        <div class={styles.mainText}>
          <span class={styles.caption}>{head().caption}</span>
          <Show when={s().status === 'upcoming'}>
            <span class={styles.end}>
              {t('Starts')}: {formatLongDate(props.countdown.start_date)}
            </span>
          </Show>
          <span class={styles.end}>
            {t('Ends')}: {formatLongDate(props.countdown.end_date)}
          </span>
        </div>
      </div>

      <div class={styles.bar} role="img" aria-label={t('{progress}% done', { progress: s().progress })}>
        <span class={styles.fill} style={{ width: `${s().progress}%` }} />
        <For each={marks()}>{(left) => <span class={styles.mark} style={{ left: `${left}%` }} />}</For>
      </div>

      <div class={styles.facts}>
        <Show when={s().status === 'active'}>
          <span>{t('Day {n} of {total}', { n: s().day_number, total: s().total_days })}</span>
        </Show>
        <span>{t('{count} clean in a row', { count: s().clean_streak })}</span>
        <span class={cx(s().broken_days > 0 && styles.brokenText)}>{t('{count} broken', { count: s().broken_days })}</span>
      </div>

      <Show when={s().status === 'active'}>
        <button
          type="button"
          class={cx(styles.breakBtn, s().today_broken && styles.breakBtnOn)}
          disabled={busy()}
          aria-pressed={s().today_broken}
          onClick={() => void toggleToday()}
        >
          <X size={14} />
          {s().today_broken ? t('Broken today - tap to undo') : t('I broke it today')}
        </button>
      </Show>
    </section>
  );
}
