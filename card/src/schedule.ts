/** The plugin schedule being edited: a list of plugins and durations. */

import type { Plugin, ScheduleItem } from "./types";

export const MIN_DURATION = 1;
export const MAX_DURATION = 86400;
export const DEFAULT_DURATION = 60;

export function clampDuration(seconds: number): number {
  if (!Number.isFinite(seconds)) return DEFAULT_DURATION;
  return Math.min(MAX_DURATION, Math.max(MIN_DURATION, Math.round(seconds)));
}

export function addItem(items: ScheduleItem[], plugins: Plugin[]): ScheduleItem[] {
  const plugin = plugins[0];
  if (plugin === undefined) return items;
  return [...items, { pluginId: plugin.id, duration: DEFAULT_DURATION }];
}

export function removeItem(items: ScheduleItem[], index: number): ScheduleItem[] {
  return items.filter((_, i) => i !== index);
}

export function moveItem(items: ScheduleItem[], index: number, offset: number): ScheduleItem[] {
  const target = index + offset;
  if (index < 0 || index >= items.length || target < 0 || target >= items.length) {
    return items;
  }
  const next = [...items];
  [next[index], next[target]] = [next[target], next[index]];
  return next;
}

export function updateItem(
  items: ScheduleItem[],
  index: number,
  change: Partial<ScheduleItem>,
): ScheduleItem[] {
  return items.map((item, i) => {
    if (i !== index) return item;
    const next = { ...item, ...change };
    return { pluginId: next.pluginId, duration: clampDuration(next.duration) };
  });
}

export function sameSchedule(a: ScheduleItem[], b: ScheduleItem[]): boolean {
  return (
    a.length === b.length &&
    a.every((item, i) => item.pluginId === b[i].pluginId && item.duration === b[i].duration)
  );
}

/** "1 h 5 min", "90 s"... */
export function formatDuration(seconds: number): string {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  const parts = [h ? `${h} h` : "", m ? `${m} min` : "", s ? `${s} s` : ""];
  return parts.filter(Boolean).join(" ") || "0 s";
}
