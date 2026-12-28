import groupBy from 'lodash/groupBy';

export const byDay = (xs: { day: string }[]) => groupBy(xs, 'day');
