/** Register the card, its editor and its matrix, and list it in the card picker. */

import { IkeaObegransadCardEditor } from "./editor";
import { CARD_TYPE, IkeaObegransadCard } from "./ikea-obegransad-card";
import { IkeaObegransadMatrix } from "./matrix-view";

interface CustomCardEntry {
  type: string;
  name: string;
  description: string;
  preview: boolean;
  documentationURL: string;
}

declare global {
  interface Window {
    customCards?: CustomCardEntry[];
  }
}

/** Outside Home Assistant (no root element ever), define after this long. */
export const FALLBACK_DELAY = 10000;

export const ELEMENTS: [string, CustomElementConstructor][] = [
  ["ikea-obegransad-matrix", IkeaObegransadMatrix],
  [CARD_TYPE, IkeaObegransadCard],
  [`${CARD_TYPE}-editor`, IkeaObegransadCardEditor],
];

/** Define the elements in the registry the page uses now. */
export function defineElements(): void {
  const registry = window.customElements;
  for (const [name, element] of ELEMENTS) {
    if (!registry.get(name)) registry.define(name, element);
  }
}

/**
 * Define the elements once Home Assistant's app started.
 *
 * The integration loads this module from the page itself, which can run
 * before the app: the app (2026 on) then replaces window.customElements with
 * a scoped registry, which does not see the elements defined before. Its
 * root element "home-assistant" is defined after that replacement.
 */
export function defineWhenReady(registry: CustomElementRegistry = window.customElements): Promise<void> {
  const fallback = new Promise<void>((resolve) => setTimeout(resolve, FALLBACK_DELAY));
  return Promise.race([registry.whenDefined("home-assistant").then(() => undefined), fallback]).then(
    defineElements,
  );
}

export function listCard(): void {
  window.customCards = window.customCards ?? [];
  if (window.customCards.some((card) => card.type === CARD_TYPE)) return;
  window.customCards.push({
    type: CARD_TYPE,
    name: "IKEA OBEGRÄNSAD Led",
    description:
      "The live display of the lamp, with its plugins, drawing, messages, schedule and night mode.",
    preview: true,
    documentationURL: "https://github.com/lucaam/ikea-obegransad-led#dashboard-card",
  });
}

listCard();
void defineWhenReady();
