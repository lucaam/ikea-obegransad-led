/** The visual editor of the card: the lamp, a name, the sections. */

import { LitElement, html, nothing, type TemplateResult } from "lit";

import { texts } from "./i18n";
import { SECTIONS, type CardConfig, type HomeAssistant } from "./types";

const DOMAIN = "ikea_obegransad_led";

export class IkeaObegransadCardEditor extends LitElement {
  declare hass?: HomeAssistant;
  declare protected _config?: CardConfig;

  static override properties = {
    hass: { attribute: false },
    _config: { state: true },
  };

  setConfig(config: CardConfig): void {
    this._config = config;
  }

  private get _schema(): Record<string, unknown>[] {
    const t = texts(this.hass?.locale?.language ?? this.hass?.language);
    return [
      {
        name: "entity",
        required: true,
        selector: { entity: { domain: "light", integration: DOMAIN } },
      },
      { name: "name", selector: { text: {} } },
      {
        name: "sections",
        selector: {
          select: {
            multiple: true,
            mode: "list",
            options: SECTIONS.map((section) => ({ value: section, label: t[section] })),
          },
        },
      },
    ];
  }

  private _label = (field: { name: string }): string => {
    const t = texts(this.hass?.locale?.language ?? this.hass?.language);
    const labels: Record<string, string> = {
      entity: t.editor_entity,
      name: t.editor_name,
      sections: t.editor_sections,
    };
    return labels[field.name] ?? field.name;
  };

  override render(): TemplateResult | typeof nothing {
    if (!this.hass || !this._config) return nothing;
    const data = { ...this._config, sections: this._config.sections ?? [...SECTIONS] };
    return html`<ha-form
      .hass=${this.hass}
      .data=${data}
      .schema=${this._schema}
      .computeLabel=${this._label}
      @value-changed=${this._changed}
    ></ha-form>`;
  }

  private _changed(event: CustomEvent<{ value: CardConfig }>): void {
    event.stopPropagation();
    const config: CardConfig = { ...event.detail.value };
    if (!config.name) delete config.name;
    const sections = config.sections ?? [...SECTIONS];
    if (sections.length === SECTIONS.length && SECTIONS.every((s) => sections.includes(s))) {
      delete config.sections;
    } else {
      // Keep the order of the card, whatever the order of the clicks.
      config.sections = SECTIONS.filter((section) => sections.includes(section));
    }
    this._config = config;
    this.dispatchEvent(
      new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }),
    );
  }
}
