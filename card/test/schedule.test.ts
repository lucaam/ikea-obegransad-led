import { describe, expect, it } from "vitest";

import {
  DEFAULT_DURATION,
  MAX_DURATION,
  addItem,
  clampDuration,
  formatDuration,
  moveItem,
  removeItem,
  sameSchedule,
  updateItem,
} from "../src/schedule";

const items = [
  { pluginId: 1, duration: 10 },
  { pluginId: 2, duration: 20 },
  { pluginId: 3, duration: 30 },
];

describe("schedule", () => {
  it("keeps durations in the firmware's range", () => {
    expect(clampDuration(0)).toBe(1);
    expect(clampDuration(12.6)).toBe(13);
    expect(clampDuration(1e9)).toBe(MAX_DURATION);
    expect(clampDuration(Number.NaN)).toBe(DEFAULT_DURATION);
  });

  it("adds the first plugin", () => {
    expect(addItem([], [{ id: 4, name: "Rain" }])).toEqual([
      { pluginId: 4, duration: DEFAULT_DURATION },
    ]);
    expect(addItem(items, [])).toBe(items);
  });

  it("removes and moves items", () => {
    expect(removeItem(items, 1).map((item) => item.pluginId)).toEqual([1, 3]);
    expect(moveItem(items, 0, 1).map((item) => item.pluginId)).toEqual([2, 1, 3]);
    expect(moveItem(items, 2, -1).map((item) => item.pluginId)).toEqual([1, 3, 2]);
    expect(moveItem(items, 0, -1)).toBe(items);
    expect(moveItem(items, 2, 1)).toBe(items);
    expect(moveItem(items, -1, 1)).toBe(items);
    expect(moveItem(items, 3, -1)).toBe(items);
  });

  it("updates an item", () => {
    expect(updateItem(items, 1, { pluginId: 7, duration: 0 })).toEqual([
      items[0],
      { pluginId: 7, duration: 1 },
      items[2],
    ]);
  });

  it("compares schedules", () => {
    expect(sameSchedule(items, items.map((item) => ({ ...item })))).toBe(true);
    expect(sameSchedule(items, items.slice(1))).toBe(false);
    expect(sameSchedule(items, updateItem(items, 0, { duration: 11 }))).toBe(false);
    expect(sameSchedule(items, updateItem(items, 0, { pluginId: 9 }))).toBe(false);
  });

  it("formats durations", () => {
    expect(formatDuration(90)).toBe("1 min 30 s");
    expect(formatDuration(3900)).toBe("1 h 5 min");
    expect(formatDuration(45)).toBe("45 s");
    expect(formatDuration(0)).toBe("0 s");
  });
});
