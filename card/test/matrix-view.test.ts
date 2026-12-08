import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PIXELS } from "../src/matrix";
import { IkeaObegransadMatrix, type PixelDetail } from "../src/matrix-view";

customElements.define("ikea-obegransad-matrix", IkeaObegransadMatrix);

function fakeContext() {
  return {
    clearRect: vi.fn(),
    beginPath: vi.fn(),
    arc: vi.fn(),
    fill: vi.fn(),
    fillStyle: "",
    shadowColor: "",
    shadowBlur: 0,
  };
}

async function matrix(context: unknown = fakeContext()) {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(context as never);
  const element = document.createElement("ikea-obegransad-matrix") as IkeaObegransadMatrix;
  document.body.append(element);
  await element.updateComplete;
  const canvas = element.shadowRoot!.querySelector("canvas")!;
  vi.spyOn(canvas, "getBoundingClientRect").mockReturnValue({
    left: 10,
    top: 20,
    width: 160,
    height: 160,
  } as DOMRect);
  return { element, canvas };
}

function pointer(type: string, x: number, y: number, pointerId = 1): PointerEvent {
  return new PointerEvent(type, { clientX: x, clientY: y, pointerId, bubbles: true });
}

describe("the matrix", () => {
  let pixels: PixelDetail[];
  const listener = (event: Event) => {
    pixels.push((event as CustomEvent<PixelDetail>).detail);
  };

  beforeEach(() => {
    pixels = [];
    document.addEventListener("pixel", listener);
  });

  afterEach(() => {
    document.removeEventListener("pixel", listener);
    document.body.replaceChildren();
    vi.restoreAllMocks();
  });

  it("paints the LEDs of the frame", async () => {
    const context = fakeContext();
    const { element } = await matrix(context);
    expect(context.fill).toHaveBeenCalledTimes(PIXELS);
    expect(context.fillStyle).toBe("#222");

    const frame = new Uint8Array(PIXELS);
    frame[PIXELS - 1] = 255;
    element.frame = frame;
    await element.updateComplete;
    expect(context.fill).toHaveBeenCalledTimes(PIXELS * 2);
    expect(context.fillStyle).toBe("rgba(255, 236, 205, 1.000)");
    expect(context.shadowBlur).toBe(0);
  });

  it("paints short frames, and nothing without a canvas context", async () => {
    const context = fakeContext();
    const { element } = await matrix(context);
    element.frame = new Uint8Array(1);
    await element.updateComplete;
    expect(context.fillStyle).toBe("#222");

    vi.mocked(HTMLCanvasElement.prototype.getContext).mockReturnValue(null);
    context.fill.mockClear();
    element.paint();
    expect(context.fill).not.toHaveBeenCalled();
  });

  it("draws only while drawing", async () => {
    const { canvas } = await matrix();
    canvas.dispatchEvent(pointer("pointerdown", 15, 25));
    expect(pixels).toEqual([]);
  });

  it("draws the LEDs under the pointer", async () => {
    const { element, canvas } = await matrix();
    element.drawing = true;
    const capture = vi.fn();
    canvas.setPointerCapture = capture;

    canvas.dispatchEvent(pointer("pointerdown", 15, 25)); // LED 0, 0
    canvas.dispatchEvent(pointer("pointermove", 16, 26)); // the same LED
    canvas.dispatchEvent(pointer("pointermove", 35, 25)); // LED 2, 0
    canvas.dispatchEvent(pointer("pointermove", 35, 45, 2)); // another pointer
    canvas.dispatchEvent(pointer("pointermove", 500, 25)); // outside
    canvas.dispatchEvent(pointer("pointerup", 35, 25, 2)); // another pointer
    canvas.dispatchEvent(pointer("pointermove", 35, 35)); // LED 2, 1
    canvas.dispatchEvent(pointer("pointerup", 35, 35));
    canvas.dispatchEvent(pointer("pointermove", 165, 175)); // up: not drawing

    expect(capture).toHaveBeenCalledWith(1);
    expect(pixels).toEqual([
      { x: 0, y: 0, value: 255 },
      { x: 2, y: 0, value: 255 },
      { x: 2, y: 1, value: 255 },
    ]);
  });

  it("erases when the first LED is lit", async () => {
    const { element, canvas } = await matrix();
    const frame = new Uint8Array(PIXELS);
    frame[17] = 40;
    element.frame = frame;
    element.drawing = true;
    await element.updateComplete;

    canvas.dispatchEvent(pointer("pointerdown", 25, 35)); // LED 1, 1
    canvas.dispatchEvent(pointer("pointercancel", 25, 35));
    expect(pixels).toEqual([{ x: 1, y: 1, value: 0 }]);
  });

  it("draws over the LEDs missing from a short frame", async () => {
    const { element, canvas } = await matrix();
    element.frame = new Uint8Array(1);
    element.drawing = true;
    await element.updateComplete;
    canvas.dispatchEvent(pointer("pointerdown", 165, 175)); // LED 15, 15
    expect(pixels).toEqual([{ x: 15, y: 15, value: 255 }]);
  });

  it("ignores pointers outside the LEDs, or before the layout", async () => {
    const { element, canvas } = await matrix();
    element.drawing = true;
    canvas.dispatchEvent(pointer("pointerdown", 5, 25));
    canvas.dispatchEvent(pointer("pointerdown", 15, 181));

    vi.mocked(canvas.getBoundingClientRect).mockReturnValue({
      left: 0,
      top: 0,
      width: 0,
      height: 0,
    } as DOMRect);
    canvas.dispatchEvent(pointer("pointerdown", 0, 0));
    expect(pixels).toEqual([]);
  });

  it("works without pointer capture", async () => {
    const { element, canvas } = await matrix();
    element.drawing = true;
    (canvas as { setPointerCapture?: unknown }).setPointerCapture = undefined;
    canvas.dispatchEvent(pointer("pointerdown", 15, 25));
    expect(pixels).toHaveLength(1);
  });
});
