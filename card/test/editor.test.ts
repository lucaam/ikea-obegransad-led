import { afterEach, describe, expect, it } from "vitest";

import { IkeaObegransadCardEditor } from "../src/editor";
import type { CardConfig, HomeAssistant } from "../src/types";

customElements.define("ikea-obegransad-card-editor", IkeaObegransadCardEditor);

interface Form extends HTMLElement {
  data: CardConfig;
  schema: { name: string; selector: Record<string, { options?: { label: string }[] }> }[];
  computeLabel: (field: { name: string }) => string;
}

const CONFIG: CardConfig = { type: "custom:ikea-obegransad-card", entity: "light.wall" };

async function editor(hass?: Partial<HomeAssistant>, config: CardConfig | null = CONFIG) {
  const element = document.createElement(
    "ikea-obegransad-card-editor",
  ) as IkeaObegransadCardEditor;
  if (hass) element.hass = hass as HomeAssistant;
  if (config) element.setConfig(config);
  document.body.append(element);
  await element.updateComplete;
  const changes: CardConfig[] = [];
  element.addEventListener("config-changed", (event) => {
    changes.push((event as CustomEvent<{ config: CardConfig }>).detail.config);
  });
  const form = element.shadowRoot!.querySelector("ha-form") as Form | null;
  const change = async (value: Partial<CardConfig>) => {
    form!.dispatchEvent(new CustomEvent("value-changed", { detail: { value } }));
    await element.updateComplete;
  };
  return { element, form, changes, change };
}

describe("the card editor", () => {
  afterEach(() => {
    document.body.replaceChildren();
  });

  it("waits for Home Assistant and the configuration", async () => {
    expect((await editor(undefined)).form).toBeNull();
    expect((await editor({ language: "en" }, null)).form).toBeNull();
  });

  it("shows the lamp, the name and the sections", async () => {
    const { form } = await editor({ locale: { language: "it" } });
    expect(form!.data).toEqual({ ...CONFIG, sections: ["draw", "message", "schedule", "night", "options"] });
    expect(form!.schema.map((field) => field.name)).toEqual(["entity", "name", "sections"]);
    expect(form!.schema[0].selector.entity).toEqual({
      domain: "light",
      integration: "ikea_obegransad_led",
    });
    expect(form!.schema[2].selector.select.options![0].label).toBe("Disegno");
    expect(form!.computeLabel({ name: "entity" })).toBe("Lampada (la sua luce)");
    expect(form!.computeLabel({ name: "other" })).toBe("other");
  });

  it("speaks English by default", async () => {
    const { form } = await editor({});
    expect(form!.computeLabel({ name: "sections" })).toBe("Sections");
  });

  it("keeps only what differs from the defaults", async () => {
    const { change, changes } = await editor({ language: "en" });

    await change({ ...CONFIG, name: "", sections: ["options", "draw", "message", "night", "schedule"] });
    await change({ ...CONFIG, name: "Wall", sections: ["night", "draw"] });
    await change({ ...CONFIG });
    expect(changes).toEqual([CONFIG, { ...CONFIG, name: "Wall", sections: ["draw", "night"] }, CONFIG]);
  });
});
