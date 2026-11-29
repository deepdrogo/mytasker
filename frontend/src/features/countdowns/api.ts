import { api } from '~/api/client';
import { invalidate } from '~/hooks/createQuery';
import type { Countdown, ID, ISODate } from '~/types';

export interface CountdownInput {
  title?: string;
  start_date?: ISODate;
  end_date?: ISODate;
  show_on_dashboard?: boolean;
}

export const countdownsApi = {
  list: (dashboardOnly = false) => api.get<Countdown[]>('/countdowns/', { params: dashboardOnly ? { dashboard: '1' } : {} }),
  create: async (input: CountdownInput) => {
    const countdown = await api.post<Countdown>('/countdowns/', input);
    invalidate('countdowns');
    return countdown;
  },
  update: async (id: ID, input: CountdownInput) => {
    const countdown = await api.patch<Countdown>(`/countdowns/${id}/`, input);
    invalidate('countdowns');
    return countdown;
  },
  remove: async (id: ID) => {
    await api.delete(`/countdowns/${id}/`);
    invalidate('countdowns');
  },
  /** Mark a day broken (`true`) or clear it (`false`); omit `date` for today. */
  setBroken: async (id: ID, broken: boolean, date?: ISODate) => {
    const countdown = await api.post<Countdown>(`/countdowns/${id}/broken/`, date ? { broken, date } : { broken });
    invalidate('countdowns');
    return countdown;
  },
};
