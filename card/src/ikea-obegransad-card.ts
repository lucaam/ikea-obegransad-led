/**
 * The dashboard card of an IKEA OBEGRÄNSAD Led lamp.
 *
 * Most of what the lamp's web GUI does: the live display, power, brightness,
 * plugins, rotation, drawing, messages, the plugin schedule, the night mode
 * (scheduled brightness) and the options of the plugins. Everything goes
 * through Home Assistant: the integration's WebSocket API for the state, the
 * frames and drawing, its actions and entities for the rest.
 */

import { LitElement, html, nothing, type TemplateResult } from "lit";

import { format, texts, type TextKey } from "./i18n";
import { readImagePixels } from "./image";
import {
  PIXELS,
  bufferIndex,
  decodeFrame,
  displayFrame,
  imageToScreen,
} from "./matrix";
import type { PixelDetail } from "./matrix-view";
import {
  addItem,
  formatDuration,
  moveItem,
  removeItem,
  sameSchedule,
  updateItem,
} from "./schedule";
import { cardStyles } from "./styles";
import {
  SECTIONS,
  type CardConfig,
  type HomeAssistant,
  type Lamp,
  type LampEvent,
  type LampState,
  type ScheduleItem,
  type Section,
  type Unsubscribe,
} from "./types";

export const DOMAIN = "ikea_obegransad_led";
export const CARD_TYPE = "ikea-obegransad-card";
/** A lamp not found, or unloaded (reloaded, reconfigured): look again after this long. */
export const RETRY_DELAY = 5000;
/** Errors of actions are shown this long. */
export const ERROR_DELAY = 6000;
const DRAW_PLUGIN = "Draw";
const OPTION_PLUGINS = { GameOfLife: "game_of_life_delay", ArtNet: "artnet_universe" } as const;

const SECTION_ICONS: Record<Section, string> = {
  draw: "mdi:draw",
  message: "mdi:message-text",
  schedule: "mdi:calendar-clock",
  night: "mdi:weather-night",
  options: "mdi:tune-variant",
};

function percent(value: number): number {
  return Math.round((value * 100) / 255);
}

/**
 * What a lamp that is off shows: no LED lit. Its firmware keeps running the
 * plugin while the display is off, so the frames it streams are not what the
 * LEDs show.
 */
const DARK_FRAME = new Uint8Array(PIXELS);

function errorCode(error: unknown): unknown {
  return typeof error === "object" && error !== null && "code" in error
    ? (error as { code: unknown }).code
    : undefined;
}

function errorText(error: unknown): string {
  if (error instanceof Error) return error.message;
  if (typeof error === "object" && error !== null && "message" in error) {
    return String((error as { message: unknown }).message);
  }
  return String(error);
}

export class IkeaObegransadCard extends LitElement {
  declare hass?: HomeAssistant;
  declare protected _config?: CardConfig;
  declare protected _lamp?: Lamp;
  declare protected _state?: LampState;
  declare protected _frame: Uint8Array;
  declare protected _section?: Section;
  declare protected _error?: string;
  declare protected _schedule?: ScheduleItem[];
  declare protected _options: Record<string, number>;
  /** Whether this card receives the state and the frames now. */
  declare protected _subscribed: boolean;

  static override properties = {
    hass: { attribute: false },
    _config: { state: true },
    _lamp: { state: true },
    _state: { state: true },
    _frame: { state: true },
    _section: { state: true },
    _error: { state: true },
    _schedule: { state: true },
    _options: { state: true },
    _subscribed: { state: true },
  };

  static override styles = cardStyles;

  private _unsubscribe?: Unsubscribe;
  private _loading?: string;
  /** No lookup before this time (Home Assistant updates hass on every change). */
  private _retryAfter = 0;
  private _retry?: ReturnType<typeof setTimeout>;
  private _errorTimer?: ReturnType<typeof setTimeout>;

  constructor() {
    super();
    this._frame = new Uint8Array(PIXELS);
    this._options = { game_of_life_delay: 150, artnet_universe: 1 };
    this._subscribed = false;
  }

  // -- Lovelace ----------------------------------------------------------
  static getConfigElement(): HTMLElement {
    return document.createElement(`${CARD_TYPE}-editor`);
  }

  static getStubConfig(hass: HomeAssistant): Partial<CardConfig> {
    const entity =
      Object.values(hass.entities ?? {}).find(
        (entry) => entry.platform === DOMAIN && entry.entity_id.startsWith("light."),
      )?.entity_id ?? "";
    return { entity };
  }

  setConfig(config: CardConfig): void {
    if (!config) throw new Error("Invalid configuration");
    const entityChanged = config.entity !== this._config?.entity;
    this._config = config;
    if (entityChanged) {
      this._close();
      this._lamp = undefined;
      this._state = undefined;
      this._error = undefined;
      this._retryAfter = 0;
      this._load();
    }
  }

  getCardSize(): number {
    return 9;
  }

  getGridOptions(): Record<string, number> {
    return { columns: 12, min_columns: 6, min_rows: 6 };
  }

  // -- life cycle --------------------------------------------------------
  override connectedCallback(): void {
    super.connectedCallback();
    // Home Assistant attaches the same card again when one comes back to its
    // view: follow the lamp again, at once.
    this._retryAfter = 0;
    this._load();
  }

  override disconnectedCallback(): void {
    super.disconnectedCallback();
    this._close();
    clearTimeout(this._retry);
    clearTimeout(this._errorTimer);
  }

  override willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("hass") && !this._unsubscribe) this._load();
  }

  private get _t(): Record<TextKey, string> {
    return texts(this.hass?.locale?.language ?? this.hass?.language);
  }

  /**
   * Find the lamp of the configured light and subscribe to it.
   *
   * Again after the card was detached (its subscription ends with it): the
   * lamp and its last state stay on screen until the new state comes.
   */
  private async _load(): Promise<void> {
    const entity = this._config?.entity;
    if (!this.hass || !entity || !this.isConnected) return;
    if (this._loading === entity || this._unsubscribe || Date.now() < this._retryAfter) return;
    this._loading = entity;
    try {
      const lamp = await this.hass.callWS<Lamp>({ type: `${DOMAIN}/lamp`, entity_id: entity });
      if (this._config?.entity !== entity || !this.isConnected) return;
      this._lamp = lamp;
      this._state = lamp.state;
      this._error = undefined;
      const unsubscribe = await this.hass.connection.subscribeMessage<LampEvent>(
        (event) => this._event(event),
        { type: `${DOMAIN}/subscribe`, entry_id: lamp.entry_id },
      );
      if (this._lamp === lamp && this.isConnected) {
        this._unsubscribe = unsubscribe;
        this._subscribed = true;
      } else {
        await unsubscribe();
      }
    } catch (error) {
      if (this._config?.entity === entity) {
        this._lamp = undefined;
        this._retryAfter = Date.now() + RETRY_DELAY;
        if (errorCode(error) === "unavailable") {
          // The lamp is off or off the network: Home Assistant keeps trying,
          // and so does the card (also without changes to wake it up).
          this._error = format(this._t.lamp_unreachable, { name: this._displayName(entity) });
          clearTimeout(this._retry);
          this._retry = setTimeout(() => this._load(), RETRY_DELAY);
        } else {
          this._error = format(this._t.not_a_lamp, { entity });
        }
      }
    } finally {
      if (this._loading === entity) this._loading = undefined;
    }
  }

  /** The name of the card before the lamp is known. */
  private _displayName(entity: string): string {
    const friendly = this.hass?.states[entity]?.attributes.friendly_name;
    return this._config?.name ?? (typeof friendly === "string" ? friendly : entity);
  }

  private _close(): void {
    const unsubscribe = this._unsubscribe;
    this._unsubscribe = undefined;
    this._subscribed = false;
    if (unsubscribe) void Promise.resolve(unsubscribe()).catch(() => undefined);
  }

  private _event(event: LampEvent): void {
    if (event.state) this._state = event.state;
    if (event.frame) {
      const frame = decodeFrame(event.frame);
      if (frame) this._frame = frame;
    }
    if (event.closed) {
      this._unsubscribe = undefined;
      this._subscribed = false;
      this._lamp = undefined;
      this._retryAfter = Date.now() + RETRY_DELAY;
      clearTimeout(this._retry);
      this._retry = setTimeout(() => this._load(), RETRY_DELAY);
    }
  }

  // -- actions -----------------------------------------------------------
  /** Run an action, show its error: true if it worked. */
  private async _run(action: () => Promise<unknown>): Promise<boolean> {
    try {
      await action();
      return true;
    } catch (error) {
      this._error = format(this._t.failed, { error: errorText(error) });
      clearTimeout(this._errorTimer);
      this._errorTimer = setTimeout(() => {
        this._error = undefined;
      }, ERROR_DELAY);
      return false;
    }
  }

  private _entity(key: string): string | undefined {
    return this._lamp?.entities[key];
  }

  private _service(service: string, data: Record<string, unknown> = {}): Promise<boolean> {
    return this._run(() =>
      this.hass!.callService(DOMAIN, service, {
        config_entry_id: this._lamp!.entry_id,
        ...data,
      }),
    );
  }

  private _entityService(
    domain: string,
    service: string,
    key: string,
    data: Record<string, unknown> = {},
  ): Promise<boolean> {
    const entity_id = this._entity(key);
    if (!entity_id) return Promise.resolve(false);
    return this._run(() => this.hass!.callService(domain, service, data, { entity_id }));
  }

  private _ws(type: string, data: Record<string, unknown>): Promise<boolean> {
    return this._run(() =>
      this.hass!.callWS({ type: `${DOMAIN}/${type}`, entry_id: this._lamp!.entry_id, ...data }),
    );
  }

  private _togglePower(): Promise<boolean> {
    return this._entityService("light", this._isOn ? "turn_off" : "turn_on", "light");
  }

  private _brightness(event: Event): Promise<boolean> {
    const value = Number((event.target as HTMLInputElement).value);
    return this._entityService("light", "turn_on", "light", { brightness: value });
  }

  private _selectPlugin(name: string): Promise<boolean> {
    if (this._entity("plugin_select")) {
      return this._entityService("select", "select_option", "plugin_select", { option: name });
    }
    return this._entityService("light", "turn_on", "light", { effect: name });
  }

  private _rotate(direction: "left" | "right"): Promise<boolean> {
    return this._service("rotate_display", { direction });
  }

  private _pixel(event: CustomEvent<PixelDetail>): Promise<boolean> {
    const { x, y, value } = event.detail;
    // Drawing needs the display, shown with the state.
    const index = bufferIndex(x, y, this._state!.rotation);
    const frame = Uint8Array.from(this._frame);
    frame[index] = value;
    this._frame = frame;
    return this._ws("draw", { action: "pixel", index, value });
  }

  private async _importImage(event: Event): Promise<boolean> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = "";
    if (!file) return false;
    return this._run(async () => {
      const screen = imageToScreen(await readImagePixels(file));
      await this.hass!.callWS({
        type: `${DOMAIN}/draw`,
        entry_id: this._lamp!.entry_id,
        action: "screen",
        data: screen,
      });
    });
  }

  private async _sendMessage(event: Event): Promise<boolean> {
    event.preventDefault();
    const form = event.target as HTMLFormElement;
    const field = (name: string) =>
      (form.elements.namedItem(name) as HTMLInputElement).value.trim();
    const message = field("text");
    const graph = field("graph");
    if (!message && !graph) return false;
    const data: Record<string, unknown> = {
      message,
      repeat: Number(field("repeat")) || 1,
      delay: Number(field("delay")) || 70,
    };
    if (graph) data.graph = graph;
    const sent = await this._service("send_message", data);
    if (sent) (form.elements.namedItem("text") as HTMLInputElement).value = "";
    return sent;
  }

  private _toggleSchedule(on: boolean): Promise<boolean> {
    if (this._entity("schedule")) {
      return this._entityService("switch", on ? "turn_on" : "turn_off", "schedule");
    }
    return this._service(on ? "start_schedule" : "stop_schedule");
  }

  /** Run a schedule action; once it worked, the draft is the lamp's again. */
  private async _scheduleService(service: string, data?: Record<string, unknown>): Promise<boolean> {
    const done = await this._service(service, data);
    if (done) this._schedule = undefined;
    return done;
  }

  private _setOption(option: string, event: Event): Promise<boolean> {
    const value = Number((event.target as HTMLInputElement).value);
    this._options = { ...this._options, [option]: value };
    return this._ws("plugin_option", { option, value });
  }

  // -- state -------------------------------------------------------------
  private get _isOn(): boolean {
    const state = this._state;
    if (!state?.available) return false;
    if (state.power === false) return false;
    return (state.brightness ?? 0) > 0;
  }

  private get _pluginName(): string | undefined {
    const state = this._state;
    return state?.plugins.find((plugin) => plugin.id === state.plugin)?.name;
  }

  private get _sections(): readonly Section[] {
    return this._config?.sections ?? SECTIONS;
  }

  // -- rendering ---------------------------------------------------------
  override render(): TemplateResult {
    const t = this._t;
    const name = this._config?.name ?? this._lamp?.title ?? "IKEA OBEGRÄNSAD";
    if (!this._config?.entity) {
      return html`<ha-card><div class="message">${t.no_entity}</div></ha-card>`;
    }
    const state = this._state;
    if (!this._lamp || !state) {
      return html`<ha-card>
        <div class="message">${this._error ?? t.loading}</div>
      </ha-card>`;
    }
    const on = this._isOn;
    const secondary = !state.available
      ? t.unavailable
      : on
        ? `${this._pluginName ?? "—"} · ${percent(state.brightness!)}%`
        : t.off;
    const brightness = state.base_brightness ?? state.brightness ?? 0;
    const drawing = this._section === "draw" && this._canDraw;
    // Live: the lamp streams to Home Assistant, and Home Assistant to this card.
    const live = state.websocket && this._subscribed;
    return html`<ha-card>
      <div class="header">
        <div class="shape ${on ? "on" : ""}"><ha-icon icon="mdi:dots-grid"></ha-icon></div>
        <div class="info">
          <div class="name">${name}</div>
          <div class="secondary">${secondary}</div>
        </div>
        <span class="badge ${live ? "live" : ""}">${live ? t.live : t.offline}</span>
        <button
          class="icon-button ${on ? "on" : ""}"
          title=${on ? t.turn_off : t.turn_on}
          aria-label=${on ? t.turn_off : t.turn_on}
          ?disabled=${!state.available}
          @click=${this._togglePower}
        >
          <ha-icon icon="mdi:power"></ha-icon>
        </button>
      </div>
      <input
        class="slider"
        type="range"
        min="1"
        max="255"
        aria-label=${t.brightness}
        .value=${String(brightness)}
        style="--value: ${percent(brightness)}%"
        ?disabled=${!state.available}
        @change=${this._brightness}
      />
      <ikea-obegransad-matrix
        .frame=${on || drawing ? displayFrame(this._frame, state.rotation) : DARK_FRAME}
        ?drawing=${drawing}
        ?dimmed=${!on}
        @pixel=${this._pixel}
      ></ikea-obegransad-matrix>
      <div class="chips">
        <label class="chip grow" title=${t.plugin}>
          <ha-icon icon="mdi:puzzle"></ha-icon>
          <select
            aria-label=${t.plugin}
            @change=${(event: Event) =>
              this._selectPlugin((event.target as HTMLSelectElement).value)}
          >
            ${state.plugins.map(
              (plugin) =>
                html`<option value=${plugin.name} ?selected=${plugin.id === state.plugin}>
                  ${plugin.name}
                </option>`,
            )}
          </select>
        </label>
        ${this._chip("mdi:rotate-left", t.rotate_left, () => this._rotate("left"))}
        ${this._chip("mdi:rotate-right", t.rotate_right, () => this._rotate("right"))}
        ${this._chip("mdi:content-save", t.persist, () => this._service("persist_plugin"))}
      </div>
      ${this._sections.length
        ? html`<div class="tabs" role="tablist">
            ${this._sections.map(
              (section) =>
                html`<button
                  class="tab ${section === this._section ? "active" : ""}"
                  role="tab"
                  aria-selected=${section === this._section}
                  @click=${() => {
                    this._section = section === this._section ? undefined : section;
                  }}
                >
                  <ha-icon icon=${SECTION_ICONS[section]}></ha-icon>
                  <span>${t[section]}</span>
                </button>`,
            )}
          </div>`
        : nothing}
      ${this._section && this._sections.includes(this._section)
        ? this._panel(this._section)
        : nothing}
      ${this._error ? html`<div class="error">${this._error}</div>` : nothing}
    </ha-card>`;
  }

  private _chip(icon: string, label: string, action: () => void): TemplateResult {
    return html`<button class="chip" title=${label} aria-label=${label} @click=${action}>
      <ha-icon icon=${icon}></ha-icon>
    </button>`;
  }

  private get _canDraw(): boolean {
    return this._pluginName === DRAW_PLUGIN && !this._state?.schedule_active;
  }

  private _panel(section: Section): TemplateResult {
    switch (section) {
      case "draw":
        return this._drawPanel();
      case "message":
        return this._messagePanel();
      case "schedule":
        return this._schedulePanel();
      case "night":
        return this._nightPanel();
      case "options":
        return this._optionsPanel();
    }
  }

  private _drawPanel(): TemplateResult {
    const t = this._t;
    if (this._state?.schedule_active) {
      return html`<div class="panel">
        <div class="hint">${t.drawing_stops_schedule}</div>
        <div class="row">
          <button class="button secondary" @click=${() => this._toggleSchedule(false)}>
            ${t.schedule_running} ✕
          </button>
        </div>
      </div>`;
    }
    if (!this._canDraw) {
      return html`<div class="panel">
        <div class="hint">${t.drawing_needs_draw}</div>
        <div class="row">
          <button class="button" @click=${() => this._selectPlugin(DRAW_PLUGIN)}>
            ${t.start_drawing}
          </button>
        </div>
      </div>`;
    }
    return html`<div class="panel">
      <div class="hint">${t.drawing_hint}</div>
      <div class="row">
        <button class="button secondary" @click=${() => this._ws("draw", { action: "clear" })}>
          ${t.clear}
        </button>
        <button class="button secondary" @click=${() => this._ws("draw", { action: "persist" })}>
          ${t.save}
        </button>
        <button class="button secondary" @click=${() => this._ws("draw", { action: "load" })}>
          ${t.load}
        </button>
        <label class="button secondary" style="display:flex;align-items:center">
          ${t.import_image}
          <input type="file" accept="image/*" @change=${this._importImage} />
        </label>
      </div>
    </div>`;
  }

  private _messagePanel(): TemplateResult {
    const t = this._t;
    return html`<form class="panel" @submit=${this._sendMessage}>
      <input class="input" name="text" placeholder=${t.text} aria-label=${t.text} />
      <div class="row">
        <label class="field"
          >${t.repeat}<input class="input" name="repeat" type="number" min="1" value="1"
        /></label>
        <label class="field"
          >${t.speed}<input class="input" name="delay" type="number" min="10" value="70"
        /></label>
      </div>
      <input class="input" name="graph" placeholder=${t.graph} aria-label=${t.graph} />
      <div class="row"><button class="button" type="submit">${t.send}</button></div>
    </form>`;
  }

  private _schedulePanel(): TemplateResult {
    const t = this._t;
    const state = this._state!;
    const items = this._schedule ?? state.schedule;
    const changed = this._schedule !== undefined && !sameSchedule(this._schedule, state.schedule);
    const edit = (next: ScheduleItem[]) => {
      this._schedule = next;
    };
    return html`<div class="panel">
      <label class="toggle">
        <span>${t.schedule_running}</span>
        <input
          type="checkbox"
          .checked=${state.schedule_active}
          ?disabled=${!state.schedule.length}
          @change=${(event: Event) =>
            this._toggleSchedule((event.target as HTMLInputElement).checked)}
        />
      </label>
      ${items.length
        ? items.map(
            (item, index) =>
              html`<div class="row item">
                <select
                  class="input grow"
                  aria-label=${t.plugin}
                  @change=${(event: Event) =>
                    edit(
                      updateItem(items, index, {
                        pluginId: Number((event.target as HTMLSelectElement).value),
                      }),
                    )}
                >
                  ${state.plugins.map(
                    (plugin) =>
                      html`<option value=${plugin.id} ?selected=${plugin.id === item.pluginId}>
                        ${plugin.name}
                      </option>`,
                  )}
                </select>
                <input
                  class="input seconds"
                  type="number"
                  min="1"
                  title=${formatDuration(item.duration)}
                  aria-label=${t.duration}
                  .value=${String(item.duration)}
                  @change=${(event: Event) =>
                    edit(
                      updateItem(items, index, {
                        duration: Number((event.target as HTMLInputElement).value),
                      }),
                    )}
                />
                ${this._chip("mdi:arrow-up", t.move_up, () => edit(moveItem(items, index, -1)))}
                ${this._chip("mdi:arrow-down", t.move_down, () =>
                  edit(moveItem(items, index, 1)),
                )}
                ${this._chip("mdi:close", t.remove, () => edit(removeItem(items, index)))}
              </div>`,
          )
        : html`<div class="hint">${t.schedule_empty}</div>`}
      <div class="row">
        <button class="button secondary" @click=${() => edit(addItem(items, state.plugins))}>
          ${t.add}
        </button>
        <button
          class="button"
          ?disabled=${!changed || !items.length}
          @click=${() => this._scheduleService("set_schedule", { schedule: items })}
        >
          ${t.save_schedule}
        </button>
        <button
          class="button secondary"
          ?disabled=${!state.schedule.length}
          @click=${() => this._scheduleService("clear_schedule")}
        >
          ${t.clear_schedule}
        </button>
      </div>
    </div>`;
  }

  private _nightPanel(): TemplateResult {
    const t = this._t;
    const schedule = this._state?.brightness_schedule;
    if (!schedule || !this._entity("scheduled_brightness")) {
      return html`<div class="panel"><div class="hint">${t.not_supported}</div></div>`;
    }
    const time = (key: string) => (event: Event) => {
      const value = (event.target as HTMLInputElement).value;
      return this._entityService("time", "set_value", key, { time: `${value}:00` });
    };
    const level = percent(schedule.brightness);
    return html`<div class="panel">
      <label class="toggle">
        <span
          >${t.night_enabled}
          ${schedule.active ? html`<span class="pill">${t.night_active}</span>` : nothing}</span
        >
        <input
          type="checkbox"
          .checked=${schedule.enabled}
          @change=${(event: Event) =>
            this._entityService(
              "switch",
              (event.target as HTMLInputElement).checked ? "turn_on" : "turn_off",
              "scheduled_brightness",
            )}
        />
      </label>
      <div class="row">
        <label class="field"
          >${t.night_start}<input
            class="input"
            type="time"
            .value=${schedule.startTime}
            @change=${time("scheduled_brightness_start")}
        /></label>
        <label class="field"
          >${t.night_end}<input
            class="input"
            type="time"
            .value=${schedule.endTime}
            @change=${time("scheduled_brightness_end")}
        /></label>
      </div>
      <label class="field"
        >${t.night_level} · ${level}%
        <input
          class="slider small"
          type="range"
          min="0"
          max="100"
          .value=${String(level)}
          style="--value: ${level}%"
          @change=${(event: Event) =>
            this._entityService("number", "set_value", "scheduled_brightness_level", {
              value: Number((event.target as HTMLInputElement).value),
            })}
      /></label>
    </div>`;
  }

  private _optionsPanel(): TemplateResult {
    const t = this._t;
    const name = this._pluginName;
    if (name === "GameOfLife") {
      const option = OPTION_PLUGINS.GameOfLife;
      return html`<div class="panel">
        <label class="field"
          >${t.gol_delay} · ${this._options[option]}
          <input
            class="slider small"
            type="range"
            min="1"
            max="4000"
            .value=${String(this._options[option])}
            style="--value: ${(this._options[option] * 100) / 4000}%"
            @change=${(event: Event) => this._setOption(option, event)}
        /></label>
      </div>`;
    }
    if (name === "ArtNet") {
      const option = OPTION_PLUGINS.ArtNet;
      return html`<div class="panel">
        <label class="field"
          >${t.artnet_universe}
          <input
            class="input"
            type="number"
            min="0"
            max="255"
            .value=${String(this._options[option])}
            @change=${(event: Event) => this._setOption(option, event)}
        /></label>
      </div>`;
    }
    return html`<div class="panel"><div class="hint">${t.no_options}</div></div>`;
  }
}
