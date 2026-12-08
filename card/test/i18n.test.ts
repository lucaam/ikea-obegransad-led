import { describe, expect, it } from "vitest";

import { TRANSLATIONS, format, texts } from "../src/i18n";

describe("texts", () => {
  it("follows the language of Home Assistant", () => {
    expect(texts("it").off).toBe("Spenta");
    expect(texts("nb-NO")).toBe(TRANSLATIONS.nb);
    expect(texts("FR")).toBe(TRANSLATIONS.fr);
  });

  it("falls back to English", () => {
    expect(texts(undefined)).toBe(TRANSLATIONS.en);
    expect(texts("de")).toBe(TRANSLATIONS.en);
  });

  it("has every text in every language", () => {
    const keys = Object.keys(TRANSLATIONS.en).sort();
    for (const [language, dictionary] of Object.entries(TRANSLATIONS)) {
      expect(Object.keys(dictionary).sort(), language).toEqual(keys);
      for (const [key, text] of Object.entries(dictionary)) {
        expect(text, `${language}.${key}`).not.toBe("");
        // The same placeholders as in English.
        expect(text.match(/\{\w+\}/g), `${language}.${key}`).toEqual(
          TRANSLATIONS.en[key as keyof typeof TRANSLATIONS.en].match(/\{\w+\}/g),
        );
      }
    }
  });

  it("fills in the placeholders", () => {
    expect(format("{entity} is {state}", { entity: "light.lamp", state: "on" })).toBe(
      "light.lamp is on",
    );
    expect(format("{missing}")).toBe("{missing}");
  });
});
