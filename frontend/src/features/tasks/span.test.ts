import { describe, expect, it } from 'vitest';
import { countPerDay, inclusiveDays, projectSpan, repeatsLater, repeatsOn, taskSpan } from './span';

describe('task span', () => {
  it('counts Wednesday through Friday as three days', () => {
    const span = taskSpan({
      start_at: '2026-09-23T00:00:00',
      due_at: '2026-09-25T23:59:00',
    });
    expect(span).toEqual({ start: '2026-09-23', end: '2026-09-25' });
    expect(inclusiveDays(span!.start, span!.end)).toBe(3);
  });

  it('keeps a due-only task on its single day', () => {
    expect(taskSpan({ start_at: null, due_at: '2026-09-24T23:59:00' })).toEqual({
      start: '2026-09-24',
      end: '2026-09-24',
    });
  });

  it('ignores a task with neither date', () => {
    expect(taskSpan({ start_at: null, due_at: null })).toBeNull();
  });
});

describe('project span', () => {
  it('uses the drawn start and deadline as plain days', () => {
    expect(projectSpan({ start_date: '2026-10-02', deadline: '2026-10-10' }, '2026-11-01')).toEqual({
      start: '2026-10-02',
      end: '2026-10-10',
    });
  });

  it('runs an open-ended project to the last day shown', () => {
    expect(projectSpan({ start_date: '2026-10-02', deadline: null }, '2026-11-01')).toEqual({
      start: '2026-10-02',
      end: '2026-11-01',
    });
    expect(projectSpan({ start_date: '2026-12-02', deadline: null }, '2026-11-01')).toEqual({
      start: '2026-12-02',
      end: '2026-12-02',
    });
  });

  it('leaves an unscheduled project off the calendar', () => {
    expect(projectSpan({ start_date: null, deadline: '2026-10-10' }, '2026-11-01')).toBeNull();
  });
});

describe('repeating spans', () => {
  const task = (start: string | null, due: string | null, recurrence: unknown = { freq: 'daily' }) => ({
    recurrence,
    start_at: start && new Date(`${start}T09:00:00`).toISOString(),
    due_at: due && new Date(`${due}T20:00:00`).toISOString(),
  });

  it('covers every day from start to end, only when the task repeats and has both dates', () => {
    expect(repeatsOn(task('2026-12-08', '2026-12-11'), '2026-12-08')).toBe(true);
    expect(repeatsOn(task('2026-12-08', '2026-12-11'), '2026-12-10')).toBe(true);
    expect(repeatsOn(task('2026-12-08', '2026-12-11'), '2026-12-12')).toBe(false);
    expect(repeatsOn(task('2026-12-08', '2026-12-11', null), '2026-12-09')).toBe(false);
    expect(repeatsOn(task(null, '2026-12-11'), '2026-12-11')).toBe(false);
  });

  it('knows when the span has not started yet', () => {
    expect(repeatsLater(task('2026-12-08', '2026-12-11'), '2026-12-07')).toBe(true);
    expect(repeatsLater(task('2026-12-08', '2026-12-11'), '2026-12-08')).toBe(false);
  });
});

describe('countPerDay', () => {
  const repeating = { recurrence: { freq: 'daily' }, start_at: '2026-12-14T00:00:00', due_at: '2026-12-18T23:59:00' };
  const plainSpan = { recurrence: null, start_at: '2026-12-14T00:00:00', due_at: '2026-12-18T23:59:00' };
  const single = { recurrence: null, start_at: null, due_at: '2026-12-14T23:59:00' };

  it('counts a repeating span on every day of it, a plain task on its due day only', () => {
    const counts = countPerDay([repeating, plainSpan, single], '2026-12-12', '2026-12-25');
    expect(counts.get('2026-12-14')).toBe(2);
    expect(counts.get('2026-12-16')).toBe(1);
    expect(counts.get('2026-12-18')).toBe(2);
    expect(counts.get('2026-12-19')).toBeUndefined();
  });

  it('clips a span to the visible range', () => {
    const counts = countPerDay([repeating], '2026-12-16', '2026-12-17');
    expect([...counts.keys()]).toEqual(['2026-12-16', '2026-12-17']);
  });
});
