import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  CARD_TYPE,
  ERROR_DELAY,
  IkeaObegransadCard,
  RETRY_DELAY,
} from "../src/ikea-obegransad-card";
import { readImagePixels } from "../src/image";
import { PIXELS, bufferIndex } from "../src/matrix";
import { IkeaObegransadMatrix } from "../src/matrix-view";
import type {
  CardConfig,
  HomeAssistant,
  Lamp,
  LampEvent,
  LampState,
  Unsubscribe,
} from "../src/types";

vi.mock("../src/image", () => ({ readImagePixels: vi.fn() }));

customElements.define(CARD_TYPE, IkeaObegransadCard);
customElements.define("ikea-obegransad-matrix", IkeaObegransadMatrix);

const DOMAIN = "ikea_obegransad_led";

function lampState(change: Partial<LampState> = {}): LampState {
  return {
    available: true,
    power: true,
    brightness: 120,
    base_brightness: 200,
    plugin: 4,
    plugins: [
      { id: 1, name: "Draw" },
      { id: 2, name: "GameOfLife" },
      { id: 3, name: "ArtNet" },
      { id: 4, name: "Rain" },
    ],
    rotation: 0,
    schedule_active: false,
    schedule: [{ pluginId: 4, duration: 30 }],
    brightness_schedule: {
      enabled: false,
      startTime: "22:00",
      endTime: "07:00",
      brightness: 20,
      active: false,
    },
    status: 1,
    websocket: true,
    ...change,
  };
}

const ENTITIES = {
  light: "light.wall",
  plugin_select: "select.wall_plugin",
  schedule: "switch.wall_schedule",
  scheduled_brightness: "switch.wall_scheduled_brightness",
  scheduled_brightness_start: "time.wall_start",
  scheduled_brightness_end: "time.wall_end",
  scheduled_brightness_level: "number.wall_level",
};

function lamp(change: Partial<Lamp> = {}): Lamp {
  return {
    entry_id: "entry",
    title: "Wall",
    entities: { ...ENTITIES },
    state: lampState(),
    ...change,
  };
}

interface FakeHass extends HomeAssistant {
  callService: ReturnType<typeof vi.fn> & HomeAssistant["callService"];
  callWS: ReturnType<typeof vi.fn> & HomeAssistant["callWS"];
}

let listener: ((event: LampEvent) => void) | undefined;
let unsubscribe: ReturnType<typeof vi.fn<Unsubscribe>>;

function fakeHass(answer: Lamp | Error = lamp(), change: Partial<HomeAssistant> = {}): FakeHass {
  return {
    states: {},
    entities: {
      "sensor.other": { entity_id: "sensor.other", platform: "demo" },
      "sensor.wall_uptime": { entity_id: "sensor.wall_uptime", platform: DOMAIN },
      "light.wall": { entity_id: "light.wall", platform: DOMAIN },
    },
    language: "en",
    callService: vi.fn().mockResolvedValue(undefined),
    callWS: vi.fn(async (message: Record<string, unknown>) => {
      if (message.type !== `${DOMAIN}/lamp`) return null;
      if (answer instanceof Error) throw answer;
      return answer;
    }),
    connection: {
      subscribeMessage: vi.fn(async (callback: (event: LampEvent) => void) => {
        listener = callback;
        return unsubscribe;
      }) as never,
    },
    ...change,
  } as FakeHass;
}

const CONFIG: CardConfig = { type: `custom:${CARD_TYPE}`, entity: "light.wall" };

async function settle(card: IkeaObegransadCard): Promise<void> {
  for (let i = 0; i < 3; i++) {
    await new Promise((resolve) => setTimeout(resolve, 0));
    await card.updateComplete;
  }
}

async function setup(
  options: { config?: Partial<CardConfig>; hass?: FakeHass; connect?: boolean } = {},
) {
  const hass = options.hass ?? fakeHass();
  const card = document.createElement(CARD_TYPE) as IkeaObegransadCard;
  card.setConfig({ ...CONFIG, ...options.config });
  card.hass = hass;
  if (options.connect !== false) {
    document.body.append(card);
    await settle(card);
  }
  const root = card.shadowRoot!;
  const $ = <T extends Element = HTMLElement>(selector: string) =>
    root.querySelector(selector) as T;
  const text = () => root.textContent!.replace(/\s+/g, " ");
  const push = async (event: LampEvent) => {
    listener!(event);
    await settle(card);
  };
  const button = (label: string) =>
    [...root.querySelectorAll("button")].find(
      (element) => element.textContent!.trim() === label || element.title === label,
    ) as HTMLButtonElement;
  const click = async (label: string) => {
    button(label).click();
    await settle(card);
  };
  const tab = async (label: string) => {
    [...root.querySelectorAll<HTMLButtonElement>(".tab")]
      .find((element) => element.textContent!.trim() === label)!
      .click();
    await settle(card);
  };
  const change = async (element: Element, value: string | boolean) => {
    if (typeof value === "boolean") (element as HTMLInputElement).checked = value;
    else (element as HTMLInputElement).value = value;
    element.dispatchEvent(new Event("change"));
    await settle(card);
  };
  return { card, hass, root, $, text, push, button, click, tab, change };
}

beforeEach(() => {
  listener = undefined;
  unsubscribe = vi.fn<Unsubscribe>();
});

afterEach(() => {
  document.body.replaceChildren();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("Lovelace", () => {
  it("has an editor and a stub configuration", () => {
    expect(IkeaObegransadCard.getConfigElement().tagName.toLowerCase()).toBe(
      `${CARD_TYPE}-editor`,
    );
    expect(IkeaObegransadCard.getStubConfig(fakeHass())).toEqual({ entity: "light.wall" });
    expect(IkeaObegransadCard.getStubConfig(fakeHass(lamp(), { entities: undefined }))).toEqual({
      entity: "",
    });
  });

  it("has a size", async () => {
    const { card } = await setup();
    expect(card.getCardSize()).toBe(9);
    expect(card.getGridOptions()).toEqual({ columns: 12, min_columns: 6, min_rows: 6 });
  });

  it("needs a configuration", () => {
    const card = document.createElement(CARD_TYPE) as IkeaObegransadCard;
    expect(() => card.setConfig(undefined as unknown as CardConfig)).toThrow(
      "Invalid configuration",
    );
  });

  it("asks for a lamp", async () => {
    const { text, hass } = await setup({ config: { entity: "" } });
    expect(text()).toContain("Choose the light of an IKEA OBEGRÄNSAD Led lamp.");
    expect(hass.callWS).not.toHaveBeenCalled();
  });

  it("speaks the language of the user", async () => {
    const { text } = await setup({
      config: { entity: "" },
      hass: fakeHass(lamp(), { language: "en", locale: { language: "it" } }),
    });
    expect(text()).toContain("Scegli la luce");
  });

  it("speaks English without Home Assistant", async () => {
    const card = document.createElement(CARD_TYPE) as IkeaObegransadCard;
    card.setConfig({ ...CONFIG, entity: "" });
    document.body.append(card);
    await card.updateComplete;
    expect(card.shadowRoot!.textContent).toContain("Choose the light");
  });
});

describe("loading", () => {
  it("finds the lamp of the light and follows it", async () => {
    const { hass, text, $ } = await setup();
    expect(hass.callWS).toHaveBeenCalledWith({ type: `${DOMAIN}/lamp`, entity_id: "light.wall" });
    expect(hass.connection.subscribeMessage).toHaveBeenCalledWith(expect.any(Function), {
      type: `${DOMAIN}/subscribe`,
      entry_id: "entry",
    });
    expect($(".name").textContent).toBe("Wall");
    expect(text()).toContain("Rain · 47%");
    expect(text()).toContain("Live");
    expect($<HTMLInputElement>(".slider").value).toBe("200");
  });

  it("shows the configured name", async () => {
    const { $ } = await setup({ config: { name: "Studio" } });
    expect($(".name").textContent).toBe("Studio");
  });

  it("loads only once at a time", async () => {
    let answer: (lamp: Lamp) => void = () => undefined;
    const hass = fakeHass();
    hass.callWS.mockImplementation(() => new Promise((resolve) => (answer = resolve)));
    const { card, text } = await setup({ hass });
    expect(text()).toContain("Loading…");

    card.hass = { ...hass } as FakeHass; // Home Assistant changed: still loading
    await settle(card);
    expect(hass.callWS).toHaveBeenCalledTimes(1);

    answer(lamp());
    await settle(card);
    card.hass = { ...hass } as FakeHass; // loaded: nothing to do
    await settle(card);
    expect(hass.callWS).toHaveBeenCalledTimes(1);
    expect(text()).toContain("Wall");
  });

  it("waits to be on the page", async () => {
    const { card, hass } = await setup({ connect: false });
    expect(hass.callWS).not.toHaveBeenCalled();
    document.body.append(card);
    await settle(card);
    expect(hass.callWS).toHaveBeenCalledTimes(1);
  });

  it("says when the light is not of a lamp, and tries again later", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const hass = fakeHass(new Error("not found"));
    const { card, text } = await setup({ hass });
    expect(text()).toContain("light.wall is not a loaded IKEA OBEGRÄNSAD Led lamp.");

    // Home Assistant updates hass on every change: no lookup on each one.
    card.hass = { ...hass } as FakeHass;
    await settle(card);
    expect(hass.callWS).toHaveBeenCalledTimes(1);

    vi.setSystemTime(Date.now() + RETRY_DELAY);
    hass.callWS.mockResolvedValue(lamp());
    card.hass = { ...hass } as FakeHass;
    await settle(card);
    expect(hass.callWS).toHaveBeenCalledTimes(2);
    expect(text()).toContain("Rain · 47%");
  });

  it("says when the lamp cannot be reached, and tries again by itself", async () => {
    // The card's own timer: faked before it starts (short waits still pass).
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"], shouldAdvanceTime: true });
    const hass = fakeHass();
    hass.callWS.mockRejectedValueOnce({ code: "unavailable", message: "cannot be reached" });
    const { card, text } = await setup({ hass, config: { name: "Studio" } });
    expect(text()).toContain(
      "Cannot reach Studio: Home Assistant keeps trying, and the card shows it as soon as it is back.",
    );
    expect(hass.callWS).toHaveBeenCalledTimes(1);

    // No change in Home Assistant needed: the timer looks again.
    await vi.advanceTimersByTimeAsync(RETRY_DELAY);
    await card.updateComplete;
    await vi.advanceTimersByTimeAsync(0);
    await card.updateComplete;
    expect(hass.callWS).toHaveBeenCalledTimes(2);
    expect(text()).toContain("Rain · 47%");
  });

  it("names an unreachable lamp after its light", async () => {
    const unavailable = { code: "unavailable", message: "cannot be reached" };
    const named = fakeHass(new Error(), {
      states: {
        "light.wall": {
          entity_id: "light.wall",
          state: "unavailable",
          attributes: { friendly_name: "Wall light" },
        },
      },
    });
    named.callWS.mockRejectedValue(unavailable);
    expect((await setup({ hass: named })).text()).toContain("Cannot reach Wall light:");

    const odd = fakeHass(new Error(), {
      states: {
        "light.wall": { entity_id: "light.wall", state: "unavailable", attributes: { friendly_name: 7 } },
      },
    });
    odd.callWS.mockRejectedValue(unavailable);
    expect((await setup({ hass: odd })).text()).toContain("Cannot reach light.wall:");

    const unknown = fakeHass();
    unknown.callWS.mockRejectedValue(unavailable);
    expect((await setup({ hass: unknown })).text()).toContain("Cannot reach light.wall:");
  });

  it("takes any other failure for a light that is not of a lamp", async () => {
    for (const failure of ["timeout", null, { message: "no code" }]) {
      const hass = fakeHass();
      hass.callWS.mockRejectedValue(failure);
      const { text } = await setup({ hass });
      expect(text()).toContain("light.wall is not a loaded IKEA OBEGRÄNSAD Led lamp.");
      document.body.replaceChildren();
    }
  });

  it("follows a new light right away", async () => {
    const hass = fakeHass(new Error("not found"));
    const { card } = await setup({ hass });
    card.setConfig({ ...CONFIG, entity: "light.other" });
    await settle(card);
    expect(hass.callWS).toHaveBeenLastCalledWith({
      type: `${DOMAIN}/lamp`,
      entity_id: "light.other",
    });
  });

  it("keeps the lamp when only the name changes", async () => {
    const { card, hass, $ } = await setup();
    card.setConfig({ ...CONFIG, name: "Studio" });
    await settle(card);
    expect(hass.callWS).toHaveBeenCalledTimes(1);
    expect($(".name").textContent).toBe("Studio");
  });

  it("forgets an answer for a light no longer configured", async () => {
    const answers: ((value: Lamp) => void)[] = [];
    const failures: ((error: Error) => void)[] = [];
    const hass = fakeHass();
    hass.callWS.mockImplementation(
      () =>
        new Promise((resolve, reject) => {
          answers.push(resolve);
          failures.push(reject);
        }),
    );
    const { card, text } = await setup({ hass });

    card.setConfig({ ...CONFIG, entity: "light.other" });
    await settle(card);
    card.setConfig({ ...CONFIG, entity: "light.third" });
    await settle(card);
    answers[0](lamp({ title: "Old" })); // light.wall: no longer configured
    failures[1](new Error("not found")); // light.other: no longer configured
    await settle(card);
    expect(text()).toContain("Loading…");
    expect(hass.connection.subscribeMessage).not.toHaveBeenCalled();

    answers[2](lamp({ title: "Third" }));
    await settle(card);
    expect(text()).toContain("Third");
  });

  it("drops a subscription that came too late", async () => {
    let subscribed: (value: Unsubscribe) => void = () => undefined;
    const hass = fakeHass();
    hass.connection.subscribeMessage = vi.fn(
      () => new Promise<Unsubscribe>((resolve) => (subscribed = resolve)),
    ) as never;
    const { card } = await setup({ hass });
    card.remove();
    subscribed(unsubscribe);
    await settle(card);
    expect(unsubscribe).toHaveBeenCalledTimes(1);
  });

  it("follows the lamp again when it comes back to the page", async () => {
    // Home Assistant detaches the card when one leaves its view, and attaches
    // the same card again when one comes back.
    unsubscribe.mockRejectedValue(new Error("connection lost"));
    const { card, hass, push, $ } = await setup();
    card.remove();
    await settle(card);
    expect(unsubscribe).toHaveBeenCalledTimes(1);

    document.body.append(card);
    await settle(card);
    expect(hass.callWS).toHaveBeenCalledTimes(2);
    expect(hass.connection.subscribeMessage).toHaveBeenCalledTimes(2);
    // The frames reach the card again.
    const bytes = new Uint8Array(PIXELS);
    bytes[0] = 255;
    await push({ frame: btoa(String.fromCharCode(...bytes)) });
    expect($<IkeaObegransadMatrix>("ikea-obegransad-matrix").frame[0]).toBe(255);
    expect($(".badge").textContent!.trim()).toBe("Live");
  });

  it("shows the lamp, not live, until it follows it again", async () => {
    const { card, hass, $, text } = await setup();
    let subscribed: (value: Unsubscribe) => void = () => undefined;
    hass.connection.subscribeMessage = vi.fn(
      () => new Promise<Unsubscribe>((resolve) => (subscribed = resolve)),
    ) as never;
    card.remove();
    await settle(card);

    document.body.append(card);
    await settle(card);
    // The last state stays on screen, but nothing comes yet.
    expect(text()).toContain("Rain · 47%");
    expect($(".badge").textContent!.trim()).toBe("Not live");

    subscribed(unsubscribe);
    await settle(card);
    expect($(".badge").textContent!.trim()).toBe("Live");
  });

  it("is live only while it follows the lamp", async () => {
    let subscribed: (value: Unsubscribe) => void = () => undefined;
    const hass = fakeHass();
    hass.connection.subscribeMessage = vi.fn(
      () => new Promise<Unsubscribe>((resolve) => (subscribed = resolve)),
    ) as never;
    const { card, $, text } = await setup({ hass });
    // The lamp pushes to Home Assistant, which sends this card nothing yet.
    expect(text()).toContain("Rain · 47%");
    expect($(".badge").textContent!.trim()).toBe("Not live");

    subscribed(unsubscribe);
    await settle(card);
    expect($(".badge").textContent!.trim()).toBe("Live");
  });

  it("looks for the lamp at once when it comes back after a failure", async () => {
    const hass = fakeHass();
    hass.callWS.mockRejectedValue({ code: "unavailable", message: "cannot be reached" });
    const { card, text } = await setup({ hass });
    expect(hass.callWS).toHaveBeenCalledTimes(1);
    card.remove();
    await settle(card);

    hass.callWS.mockResolvedValue(lamp());
    document.body.append(card);
    await settle(card);
    expect(hass.callWS).toHaveBeenCalledTimes(2);
    expect(text()).toContain("Rain · 47%");
  });

  it("looks for the lamp again once it is reloaded", async () => {
    const { card, hass, text } = await setup();
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
    const settled = async () => {
      await vi.advanceTimersByTimeAsync(0);
      await card.updateComplete;
    };
    expect(hass.callWS).toHaveBeenCalledTimes(1);
    listener!({ closed: true });
    await settled();
    expect(text()).toContain("Loading…");

    await vi.advanceTimersByTimeAsync(RETRY_DELAY);
    await settled();
    expect(hass.callWS).toHaveBeenCalledTimes(2);
    expect(text()).toContain("Rain");
  });
});

describe("the live display", () => {
  it("shows the frames turned like the lamp", async () => {
    const { push, $ } = await setup();
    const bytes = new Uint8Array(PIXELS);
    bytes[0] = 255;
    await push({ frame: btoa(String.fromCharCode(...bytes)) });
    const matrix = $<IkeaObegransadMatrix>("ikea-obegransad-matrix");
    expect(matrix.frame[0]).toBe(255);

    await push({ state: lampState({ rotation: 2 }) });
    expect(matrix.frame[0]).toBe(0);
    expect(matrix.frame[PIXELS - 1]).toBe(255);

    await push({ frame: "broken" });
    expect(matrix.frame[PIXELS - 1]).toBe(255);
  });

  it("shows the LEDs of a lamp that is off dark, though its plugin keeps running", async () => {
    const { push, tab, $ } = await setup();
    const bytes = new Uint8Array(PIXELS);
    bytes[0] = 255;
    const lit = btoa(String.fromCharCode(...bytes));
    const matrix = $<IkeaObegransadMatrix>("ikea-obegransad-matrix");

    await push({ state: lampState({ power: false }) });
    await push({ frame: lit });
    expect(matrix.frame.every((value) => value === 0)).toBe(true);

    await push({ state: lampState({ power: true }) });
    expect(matrix.frame[0]).toBe(255);

    // a drawing stays visible on the card while the display is off
    await push({ state: lampState({ power: false, plugin: 1 }) });
    await tab("Draw");
    expect(matrix.drawing).toBe(true);
    expect(matrix.frame[0]).toBe(255);
  });

  it("dims the display of a lamp that is off, or unavailable", async () => {
    const { push, $, text, button } = await setup();
    const matrix = $<IkeaObegransadMatrix>("ikea-obegransad-matrix");
    expect(matrix.dimmed).toBe(false);

    await push({ state: lampState({ power: false }) });
    expect(matrix.dimmed).toBe(true);
    expect(text()).toContain("Off");
    expect(button("Turn on")).toBeDefined();

    await push({ state: lampState({ brightness: null, base_brightness: null }) });
    expect(text()).toContain("Off");
    expect($<HTMLInputElement>(".slider").value).toBe("1"); // the minimum of the slider

    await push({ state: lampState({ brightness: 0, base_brightness: null }) });
    expect(text()).toContain("Off");

    await push({ state: lampState({ available: false, websocket: false }) });
    expect(text()).toContain("Unavailable");
    expect(text()).toContain("Not live");
    expect(button("Turn on").disabled).toBe(true);
  });

  it("shows a plugin it does not know", async () => {
    const { push, text } = await setup();
    await push({ state: lampState({ plugin: 99 }) });
    expect(text()).toContain("— · 47%");
  });
});

describe("controls", () => {
  it("turns the lamp off and on", async () => {
    const { hass, click, push } = await setup();
    await click("Turn off");
    expect(hass.callService).toHaveBeenLastCalledWith("light", "turn_off", {}, {
      entity_id: "light.wall",
    });
    await push({ state: lampState({ power: false }) });
    await click("Turn on");
    expect(hass.callService).toHaveBeenLastCalledWith("light", "turn_on", {}, {
      entity_id: "light.wall",
    });
  });

  it("sets the brightness", async () => {
    const { hass, $, change } = await setup();
    await change($(".slider"), "128");
    expect(hass.callService).toHaveBeenLastCalledWith(
      "light",
      "turn_on",
      { brightness: 128 },
      { entity_id: "light.wall" },
    );
  });

  it("chooses the plugin", async () => {
    const { hass, $, change } = await setup();
    const select = $<HTMLSelectElement>(".chip select");
    expect(select.querySelector("option[selected]")!.getAttribute("value")).toBe("Rain");
    await change(select, "Draw");
    expect(hass.callService).toHaveBeenLastCalledWith(
      "select",
      "select_option",
      { option: "Draw" },
      { entity_id: "select.wall_plugin" },
    );
  });

  it("chooses the plugin with the light without its select", async () => {
    const { plugin_select: _, ...entities } = ENTITIES;
    const { hass, $, change } = await setup({ hass: fakeHass(lamp({ entities })) });
    await change($(".chip select"), "Draw");
    expect(hass.callService).toHaveBeenLastCalledWith(
      "light",
      "turn_on",
      { effect: "Draw" },
      { entity_id: "light.wall" },
    );
  });

  it("does nothing without the entity", async () => {
    const { hass, click } = await setup({ hass: fakeHass(lamp({ entities: {} })) });
    await click("Turn off");
    expect(hass.callService).not.toHaveBeenCalled();
  });

  it("turns the display and keeps the plugin", async () => {
    const { hass, click } = await setup();
    await click("Rotate left");
    expect(hass.callService).toHaveBeenLastCalledWith(DOMAIN, "rotate_display", {
      config_entry_id: "entry",
      direction: "left",
    });
    await click("Rotate right");
    expect(hass.callService).toHaveBeenLastCalledWith(DOMAIN, "rotate_display", {
      config_entry_id: "entry",
      direction: "right",
    });
    await click("Start with this plugin");
    expect(hass.callService).toHaveBeenLastCalledWith(DOMAIN, "persist_plugin", {
      config_entry_id: "entry",
    });
  });

  it("shows the errors for a while", async () => {
    const { card, hass, $, button } = await setup();
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const settled = async () => {
      await vi.advanceTimersByTimeAsync(0);
      await card.updateComplete;
    };

    hass.callService.mockRejectedValueOnce(new Error("lamp offline"));
    button("Rotate left").click();
    await settled();
    expect($(".error").textContent).toBe("That did not work: lamp offline");

    hass.callService.mockRejectedValueOnce({ message: "not allowed" });
    button("Rotate left").click();
    await settled();
    expect($(".error").textContent).toBe("That did not work: not allowed");

    hass.callService.mockRejectedValueOnce("timeout");
    button("Rotate left").click();
    await settled();
    expect($(".error").textContent).toBe("That did not work: timeout");

    await vi.advanceTimersByTimeAsync(ERROR_DELAY);
    await card.updateComplete;
    expect($(".error")).toBeNull();
  });
});

describe("sections", () => {
  it("opens and closes the sections", async () => {
    const { $, tab, root } = await setup();
    expect(root.querySelectorAll(".tab")).toHaveLength(5);
    expect($(".panel")).toBeNull();
    await tab("Message");
    expect($(".tab.active").textContent!.trim()).toBe("Message");
    expect($("form.panel")).not.toBeNull();
    await tab("Message");
    expect($(".panel")).toBeNull();
  });

  it("shows only the configured sections", async () => {
    const { card, root, tab, $ } = await setup({ config: { sections: ["night"] } });
    expect(root.querySelectorAll(".tab")).toHaveLength(1);
    await tab("Night mode");
    expect($(".panel")).not.toBeNull();

    card.setConfig({ ...CONFIG, sections: [] });
    await settle(card);
    expect($(".tabs")).toBeNull();
    expect($(".panel")).toBeNull();
  });
});

describe("drawing", () => {
  it("switches to the Draw plugin first", async () => {
    const { hass, tab, text, click, $ } = await setup();
    await tab("Draw");
    expect(text()).toContain("Drawing switches the lamp to the Draw plugin.");
    expect($<IkeaObegransadMatrix>("ikea-obegransad-matrix").drawing).toBe(false);
    await click("Draw on the lamp");
    expect(hass.callService).toHaveBeenLastCalledWith(
      "select",
      "select_option",
      { option: "Draw" },
      { entity_id: "select.wall_plugin" },
    );
  });

  it("asks to stop the schedule", async () => {
    const { hass, tab, text, push, click } = await setup();
    await push({ state: lampState({ plugin: 1, schedule_active: true }) });
    await tab("Draw");
    expect(text()).toContain("Stop the schedule to draw.");
    await click("Running ✕");
    expect(hass.callService).toHaveBeenLastCalledWith("switch", "turn_off", {}, {
      entity_id: "switch.wall_schedule",
    });
  });

  it("draws on the lamp", async () => {
    const { hass, tab, push, $, click } = await setup();
    await push({ state: lampState({ plugin: 1, rotation: 1 }) });
    await tab("Draw");
    const matrix = $<IkeaObegransadMatrix>("ikea-obegransad-matrix");
    expect(matrix.drawing).toBe(true);

    matrix.dispatchEvent(new CustomEvent("pixel", { detail: { x: 2, y: 0, value: 255 } }));
    await settle(matrix as unknown as IkeaObegransadCard);
    const index = bufferIndex(2, 0, 1);
    expect(hass.callWS).toHaveBeenLastCalledWith({
      type: `${DOMAIN}/draw`,
      entry_id: "entry",
      action: "pixel",
      index,
      value: 255,
    });
    // Shown right away, before the next frame of the lamp.
    expect(matrix.frame[2]).toBe(255);

    for (const [label, action] of [
      ["Clear", "clear"],
      ["Save", "persist"],
      ["Load", "load"],
    ]) {
      await click(label);
      expect(hass.callWS).toHaveBeenLastCalledWith({
        type: `${DOMAIN}/draw`,
        entry_id: "entry",
        action,
      });
    }
  });

  it("imports an image", async () => {
    const pixels = new Uint8ClampedArray(PIXELS * 4).fill(255);
    pixels.set([0, 0, 0, 255], 4);
    vi.mocked(readImagePixels).mockResolvedValue(pixels);
    const { hass, tab, push, $, card } = await setup();
    await push({ state: lampState({ plugin: 1 }) });
    await tab("Draw");
    const input = $<HTMLInputElement>('input[type="file"]');
    const file = new File(["png"], "smile.png");

    Object.defineProperty(input, "files", { value: [file], configurable: true });
    input.dispatchEvent(new Event("change"));
    await settle(card);
    expect(readImagePixels).toHaveBeenCalledWith(file);
    const data = new Array(PIXELS).fill(0);
    data[1] = 1;
    expect(hass.callWS).toHaveBeenLastCalledWith({
      type: `${DOMAIN}/draw`,
      entry_id: "entry",
      action: "screen",
      data,
    });

    // The dialog closed without a file.
    Object.defineProperty(input, "files", { value: [], configurable: true });
    input.dispatchEvent(new Event("change"));
    await settle(card);
    expect(readImagePixels).toHaveBeenCalledTimes(1);
  });
});

describe("messages", () => {
  async function send(fields: Record<string, string>) {
    const view = await setup();
    await view.tab("Message");
    const form = view.$<HTMLFormElement>("form");
    for (const [name, value] of Object.entries(fields)) {
      (form.elements.namedItem(name) as HTMLInputElement).value = value;
    }
    const event = new Event("submit", { cancelable: true });
    form.dispatchEvent(event);
    await settle(view.card);
    return { ...view, form, event };
  }

  it("sends a message", async () => {
    const { hass, form, event } = await send({ text: " Hello ", repeat: "2", delay: "50" });
    expect(event.defaultPrevented).toBe(true);
    expect(hass.callService).toHaveBeenLastCalledWith(DOMAIN, "send_message", {
      config_entry_id: "entry",
      message: "Hello",
      repeat: 2,
      delay: 50,
    });
    expect((form.elements.namedItem("text") as HTMLInputElement).value).toBe("");
  });

  it("sends a graph, with the default repeat and delay", async () => {
    const { hass } = await send({ graph: "1,2,3", repeat: "", delay: "x" });
    expect(hass.callService).toHaveBeenLastCalledWith(DOMAIN, "send_message", {
      config_entry_id: "entry",
      message: "",
      repeat: 1,
      delay: 70,
      graph: "1,2,3",
    });
  });

  it("sends nothing without a text or a graph", async () => {
    const { hass } = await send({ text: "  " });
    expect(hass.callService).not.toHaveBeenCalled();
  });

  it("keeps the text when the message was not sent", async () => {
    const hass = fakeHass();
    hass.callService.mockRejectedValue(new Error("lamp offline"));
    const { card, tab, $ } = await setup({ hass });
    await tab("Message");
    const form = $<HTMLFormElement>("form");
    (form.elements.namedItem("text") as HTMLInputElement).value = "Hello";
    form.dispatchEvent(new Event("submit", { cancelable: true }));
    await settle(card);
    expect((form.elements.namedItem("text") as HTMLInputElement).value).toBe("Hello");
  });
});

describe("the schedule", () => {
  const rows = (root: ShadowRoot) => [...root.querySelectorAll(".row.item")];

  it("starts and stops the schedule", async () => {
    const { hass, tab, $, change } = await setup();
    await tab("Schedule");
    const toggle = $<HTMLInputElement>('.toggle input[type="checkbox"]');
    await change(toggle, true);
    expect(hass.callService).toHaveBeenLastCalledWith("switch", "turn_on", {}, {
      entity_id: "switch.wall_schedule",
    });
    await change(toggle, false);
    expect(hass.callService).toHaveBeenLastCalledWith("switch", "turn_off", {}, {
      entity_id: "switch.wall_schedule",
    });
  });

  it("starts and stops the schedule with the actions without its switch", async () => {
    const { schedule: _, ...entities } = ENTITIES;
    const { hass, tab, $, change } = await setup({ hass: fakeHass(lamp({ entities })) });
    await tab("Schedule");
    const toggle = $<HTMLInputElement>('.toggle input[type="checkbox"]');
    await change(toggle, true);
    expect(hass.callService).toHaveBeenLastCalledWith(DOMAIN, "start_schedule", {
      config_entry_id: "entry",
    });
    await change(toggle, false);
    expect(hass.callService).toHaveBeenLastCalledWith(DOMAIN, "stop_schedule", {
      config_entry_id: "entry",
    });
  });

  it("edits the schedule and saves it", async () => {
    const { hass, tab, root, button, click, change } = await setup();
    await tab("Schedule");
    expect(rows(root)).toHaveLength(1);
    expect(button("Save and start").disabled).toBe(true);

    await click("Add");
    expect(rows(root)).toHaveLength(2);
    await change(rows(root)[1].querySelector("select")!, "2");
    await change(rows(root)[1].querySelector("input")!, "90");
    expect(rows(root)[1].querySelector("input")!.title).toBe("1 min 30 s");
    rows(root)[1].querySelector<HTMLButtonElement>('[title="Move up"]')!.click();
    await settle(root.host as IkeaObegransadCard);
    rows(root)[0].querySelector<HTMLButtonElement>('[title="Move down"]')!.click();
    await settle(root.host as IkeaObegransadCard);
    rows(root)[0].querySelector<HTMLButtonElement>('[title="Move up"]')!.click();
    await settle(root.host as IkeaObegransadCard);
    await click("Add");
    rows(root)[2].querySelector<HTMLButtonElement>('[title="Remove"]')!.click();
    await settle(root.host as IkeaObegransadCard);

    await click("Save and start");
    expect(hass.callService).toHaveBeenLastCalledWith(DOMAIN, "set_schedule", {
      config_entry_id: "entry",
      // Up, down, then up from the top: nothing to do.
      schedule: [
        { pluginId: 4, duration: 30 },
        { pluginId: 2, duration: 90 },
      ],
    });
    // Saved: the card shows the schedule of the lamp again.
    expect(rows(root)).toHaveLength(1);
  });

  it("keeps the edits when they were not saved", async () => {
    const hass = fakeHass();
    hass.callService.mockRejectedValue(new Error("lamp offline"));
    const { tab, root, click } = await setup({ hass });
    await tab("Schedule");
    await click("Add");
    await click("Save and start");
    expect(rows(root)).toHaveLength(2);
  });

  it("clears the schedule", async () => {
    const { hass, tab, root, click, push, text, button } = await setup();
    await tab("Schedule");
    await click("Add");
    await click("Clear");
    expect(hass.callService).toHaveBeenLastCalledWith(DOMAIN, "clear_schedule", {
      config_entry_id: "entry",
    });
    await push({ state: lampState({ schedule: [] }) });
    expect(rows(root)).toHaveLength(0);
    expect(text()).toContain("No plugins in the schedule yet.");
    expect(button("Clear").disabled).toBe(true);
    expect(root.querySelector<HTMLInputElement>(".toggle input")!.disabled).toBe(true);
  });
});

describe("the night mode", () => {
  it("dims the display at night", async () => {
    const { hass, tab, $, root, change, text, push } = await setup();
    await tab("Night mode");
    expect(text()).not.toContain("Dimming now");
    await change($('.toggle input[type="checkbox"]'), true);
    expect(hass.callService).toHaveBeenLastCalledWith("switch", "turn_on", {}, {
      entity_id: "switch.wall_scheduled_brightness",
    });
    await change($('.toggle input[type="checkbox"]'), false);
    expect(hass.callService).toHaveBeenLastCalledWith("switch", "turn_off", {}, {
      entity_id: "switch.wall_scheduled_brightness",
    });

    const [start, end] = root.querySelectorAll<HTMLInputElement>('input[type="time"]');
    expect(start.value).toBe("22:00");
    await change(start, "23:30");
    expect(hass.callService).toHaveBeenLastCalledWith(
      "time",
      "set_value",
      { time: "23:30:00" },
      { entity_id: "time.wall_start" },
    );
    await change(end, "06:15");
    expect(hass.callService).toHaveBeenLastCalledWith(
      "time",
      "set_value",
      { time: "06:15:00" },
      { entity_id: "time.wall_end" },
    );

    const level = $<HTMLInputElement>(".slider.small");
    expect(level.value).toBe("8");
    await change(level, "50");
    expect(hass.callService).toHaveBeenLastCalledWith(
      "number",
      "set_value",
      { value: 50 },
      { entity_id: "number.wall_level" },
    );

    await push({
      state: lampState({
        brightness_schedule: { ...lampState().brightness_schedule!, enabled: true, active: true },
      }),
    });
    expect(text()).toContain("Dimming now");
  });

  it("needs a firmware with the scheduled brightness", async () => {
    const { tab, text, push } = await setup();
    await push({ state: lampState({ brightness_schedule: null }) });
    await tab("Night mode");
    expect(text()).toContain("The firmware of the lamp does not have this.");
  });

  it("needs its entities", async () => {
    const { scheduled_brightness: _, ...entities } = ENTITIES;
    const { tab, text } = await setup({ hass: fakeHass(lamp({ entities })) });
    await tab("Night mode");
    expect(text()).toContain("The firmware of the lamp does not have this.");
  });
});

describe("plugin options", () => {
  it("sets the speed of Game of Life", async () => {
    const { hass, tab, push, $, change, text } = await setup();
    await push({ state: lampState({ plugin: 2 }) });
    await tab("Options");
    expect(text()).toContain("Game of Life step (ms) · 150");
    await change($(".slider.small"), "400");
    expect(hass.callWS).toHaveBeenLastCalledWith({
      type: `${DOMAIN}/plugin_option`,
      entry_id: "entry",
      option: "game_of_life_delay",
      value: 400,
    });
    expect(text()).toContain("Game of Life step (ms) · 400");
  });

  it("sets the ArtNet universe", async () => {
    const { hass, tab, push, $, change } = await setup();
    await push({ state: lampState({ plugin: 3 }) });
    await tab("Options");
    await change($('input[type="number"]'), "7");
    expect(hass.callWS).toHaveBeenLastCalledWith({
      type: `${DOMAIN}/plugin_option`,
      entry_id: "entry",
      option: "artnet_universe",
      value: 7,
    });
  });

  it("has no options for the other plugins", async () => {
    const { tab, text } = await setup();
    await tab("Options");
    expect(text()).toContain("Game of Life and ArtNet have options: choose one of them.");
  });
});
