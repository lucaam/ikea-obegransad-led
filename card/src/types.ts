/** The parts of Home Assistant's frontend objects the card uses. */

export interface HassEntity {
  entity_id: string;
  state: string;
  attributes: Record<string, unknown>;
}

export interface HassEntityRegistryEntry {
  entity_id: string;
  platform?: string;
}

export type Unsubscribe = () => Promise<void> | void;

export interface HomeAssistant {
  states: Record<string, HassEntity>;
  entities?: Record<string, HassEntityRegistryEntry>;
  language?: string;
  locale?: { language?: string };
  callService(
    domain: string,
    service: string,
    data?: Record<string, unknown>,
    target?: Record<string, unknown>,
  ): Promise<unknown>;
  callWS<T>(message: Record<string, unknown>): Promise<T>;
  connection: {
    subscribeMessage<T>(
      callback: (message: T) => void,
      message: Record<string, unknown>,
    ): Promise<Unsubscribe>;
  };
}

export const SECTIONS = ["draw", "message", "schedule", "night", "options"] as const;
export type Section = (typeof SECTIONS)[number];

export interface CardConfig {
  type: string;
  /** The light of the lamp. */
  entity: string;
  name?: string;
  /** The sections to show (all by default). */
  sections?: Section[];
}

export interface Plugin {
  id: number;
  name: string;
}

export interface ScheduleItem {
  pluginId: number;
  /** Seconds. */
  duration: number;
}

export interface BrightnessSchedule {
  enabled: boolean;
  startTime: string;
  endTime: string;
  brightness: number;
  active?: boolean;
}

/** What the integration sends (coordinator.card_state). */
export interface LampState {
  available: boolean;
  power: boolean | null;
  brightness: number | null;
  base_brightness: number | null;
  plugin: number | null;
  plugins: Plugin[];
  rotation: number;
  schedule_active: boolean;
  schedule: ScheduleItem[];
  brightness_schedule: BrightnessSchedule | null;
  status: number | null;
  websocket: boolean;
}

/** The answer of ikea_obegransad_led/lamp. */
export interface Lamp {
  entry_id: string;
  title: string;
  /** Entity ids by key ("light", "plugin_select", "schedule", ...). */
  entities: Record<string, string>;
  state: LampState;
}

/** An event of ikea_obegransad_led/subscribe. */
export interface LampEvent {
  state?: LampState;
  frame?: string;
  closed?: boolean;
}
