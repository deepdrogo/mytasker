import { describe, expect, it } from 'vitest';
import { countdownMonths, localDate, toISO } from './dates';

describe('countdown dates', () => {
  it('round-trips an ISO day without a timezone shift', () => {
    expect(toISO(localDate('2027-07-30'))).toBe('2027-07-30');
  });

  it('covers every month from the start to the end, Monday first', () => {
    const months = countdownMonths('2026-11-30', '2027-07-30');

    expect(months).toHaveLength(9);
    // 1 November 2026 is a Sunday: six empty cells before it.
    expect(months[0]!.lead).toBe(6);
    expect(months[0]!.days.filter((d) => d.inRange).map((d) => d.iso)).toEqual(['2026-11-30']);
    // 1 February 2027 is a Monday.
    expect(months[3]!.lead).toBe(0);
    expect(months[3]!.days).toHaveLength(28);

    const july = months[8]!;
    expect(july.days.filter((d) => d.inRange)).toHaveLength(30);
    expect(july.days.at(-1)).toEqual({ iso: '2027-07-31', day: 31, inRange: false });

    const inRange = months.flatMap((m) => m.days).filter((d) => d.inRange);
    expect(inRange).toHaveLength(243);
  });
});
