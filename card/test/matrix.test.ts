import { describe, expect, it } from "vitest";

import {
  PIXELS,
  SIZE,
  bufferIndex,
  decodeFrame,
  displayFrame,
  imageToScreen,
  rotateIndices,
} from "../src/matrix";

function frameWith(index: number): Uint8Array {
  const frame = new Uint8Array(PIXELS);
  frame[index] = 255;
  return frame;
}

describe("rotation", () => {
  it("leaves the buffer as it is without rotation", () => {
    expect(rotateIndices(0)).toEqual(Array.from({ length: PIXELS }, (_, i) => i));
    expect(rotateIndices(4)).toEqual(rotateIndices(0));
  });

  it("turns like the web GUI of the firmware", () => {
    // A clockwise quarter: the top left corner shows the bottom left LED.
    const quarter = rotateIndices(1);
    expect(quarter[0]).toBe((SIZE - 1) * SIZE);
    expect(quarter[SIZE - 1]).toBe(0);
    expect(new Set(quarter).size).toBe(PIXELS);
    expect(rotateIndices(-1)).toEqual(rotateIndices(3));
    expect(rotateIndices(2)[0]).toBe(PIXELS - 1);
  });

  it("shows the frame turned, and draws where it is shown", () => {
    for (const rotation of [0, 1, 2, 3]) {
      const index = bufferIndex(3, 5, rotation);
      const shown = displayFrame(frameWith(index), rotation);
      expect(shown[5 * SIZE + 3]).toBe(255);
      expect(shown.reduce((sum, value) => sum + value, 0)).toBe(255);
    }
  });

  it("shows a short frame with the missing LEDs off", () => {
    expect(displayFrame(new Uint8Array(3), 0)[PIXELS - 1]).toBe(0);
  });
});

describe("frames", () => {
  it("decodes the frames of the integration", () => {
    const bytes = Uint8Array.from({ length: PIXELS }, (_, i) => i);
    const text = btoa(String.fromCharCode(...bytes));
    expect(decodeFrame(text)).toEqual(bytes);
  });

  it("rejects what is not a frame", () => {
    expect(decodeFrame("not base64!")).toBeNull();
    expect(decodeFrame(btoa("short"))).toBeNull();
  });
});

describe("image import", () => {
  it("lights the dark pixels", () => {
    const rgba = new Uint8ClampedArray(PIXELS * 4).fill(255);
    rgba.set([0, 0, 0, 255], 0); // black
    rgba.set([127, 128, 128, 255], 4); // 383: still dark
    rgba.set([128, 128, 128, 255], 8); // 384: light
    const screen = imageToScreen(rgba);
    expect(screen).toHaveLength(PIXELS);
    expect(screen.slice(0, 3)).toEqual([1, 1, 0]);
    expect(screen.reduce((sum, value) => sum + value, 0)).toBe(2);
  });

  it("treats missing pixels as white", () => {
    expect(imageToScreen([0, 0, 0, 255]).slice(0, 2)).toEqual([1, 0]);
  });
});
