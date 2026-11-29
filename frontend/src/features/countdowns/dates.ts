import type { ISODate } from '~/types';

/** ISO dates are calendar days: parse them as local dates so a day never slips across midnight UTC. */
export function localDate(iso: ISODate): Date {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y!, (m ?? 1) - 1, d ?? 1);
}

export function toISO(date: Date): ISODate {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export interface CountdownMonth {
  /** First day of the month. */
  month: Date;
  /** Empty cells before the 1st so weeks start on Monday. */
  lead: number;
  /** Every day of the month that falls inside the countdown, plus `inRange: false` for the days outside it. */
  days: Array<{ iso: ISODate; day: number; inRange: boolean }>;
}

/** Calendar months covering start..end, Monday-first, one entry per calendar day. */
export function countdownMonths(start: ISODate, end: ISODate): CountdownMonth[] {
  const first = localDate(start);
  const last = localDate(end);
  const months: CountdownMonth[] = [];
  const cursor = new Date(first.getFullYear(), first.getMonth(), 1);
  while (cursor <= last) {
    const year = cursor.getFullYear();
    const month = cursor.getMonth();
    const length = new Date(year, month + 1, 0).getDate();
    const days = [];
    for (let day = 1; day <= length; day += 1) {
      const date = new Date(year, month, day);
      days.push({ iso: toISO(date), day, inRange: date >= first && date <= last });
    }
    months.push({ month: new Date(year, month, 1), lead: (new Date(year, month, 1).getDay() + 6) % 7, days });
    cursor.setMonth(month + 1);
  }
  return months;
}
