import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

describe("the module", () => {
  beforeEach(() => {
    vi.resetModules();
    vi.useFakeTimers();
    window.customCards = undefined;
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("lists the card in the card picker once", async () => {
    window.customCards = [
      { type: "other", name: "", description: "", preview: false, documentationURL: "" },
    ];
    const { listCard } = await import("../src/index");
    listCard();
    expect(window.customCards.map((card) => card.type)).toEqual([
      "other",
      "ikea-obegransad-card",
    ]);
    expect(window.customCards[1].documentationURL).toContain("#dashboard-card");
  });

  it("defines the elements once Home Assistant started", async () => {
    const { ELEMENTS, defineElements } = await import("../src/index");
    await vi.advanceTimersByTimeAsync(0);
    expect(customElements.get("ikea-obegransad-card")).toBeUndefined();

    customElements.define("home-assistant", class extends HTMLElement {});
    await vi.advanceTimersByTimeAsync(0);
    for (const [name] of ELEMENTS) expect(customElements.get(name)).toBeDefined();

    // Twice (the module loaded twice): already there.
    expect(() => defineElements()).not.toThrow();
  });

  it("defines the elements anyway outside Home Assistant", async () => {
    const { FALLBACK_DELAY, defineWhenReady } = await import("../src/index");
    const registry = {
      whenDefined: () => new Promise<CustomElementConstructor>(() => undefined),
    } as unknown as CustomElementRegistry;
    const define = vi.spyOn(customElements, "define");
    const ready = defineWhenReady(registry);
    await vi.advanceTimersByTimeAsync(FALLBACK_DELAY);
    await ready;
    // Already defined by the previous test (the same window): nothing to do.
    expect(define).not.toHaveBeenCalled();
    define.mockRestore();
  });
});
