/** The display of the lamp: 16x16 LEDs on a canvas, drawable with a pointer. */

import { LitElement, css, html } from "lit";

import { PIXELS, SIZE } from "./matrix";

/** Canvas pixels per LED (the canvas is scaled to the width of the card). */
const PITCH = 30;

export interface PixelDetail {
  x: number;
  y: number;
  /** 255: draw, 0: erase. */
  value: number;
}

export class IkeaObegransadMatrix extends LitElement {
  /** The frame as displayed (already turned by the rotation). */
  declare frame: Uint8Array;
  declare drawing: boolean;
  declare dimmed: boolean;

  static override properties = {
    frame: { attribute: false },
    drawing: { type: Boolean, reflect: true },
    dimmed: { type: Boolean, reflect: true },
  };

  static override styles = css`
    :host {
      display: block;
    }
    canvas {
      display: block;
      width: 100%;
      aspect-ratio: 1;
      border-radius: var(--ha-card-border-radius, 12px);
      background: #0b0b0b;
      transition: opacity 0.3s;
    }
    :host([dimmed]) canvas {
      opacity: 0.4;
    }
    :host([drawing]) canvas {
      cursor: crosshair;
      touch-action: none;
    }
  `;

  private _pointer: number | null = null;
  private _value = 255;
  private _last = -1;

  constructor() {
    super();
    this.frame = new Uint8Array(PIXELS);
    this.drawing = false;
    this.dimmed = false;
  }

  override render() {
    return html`<canvas
      width=${SIZE * PITCH}
      height=${SIZE * PITCH}
      role="img"
      @pointerdown=${this._down}
      @pointermove=${this._move}
      @pointerup=${this._up}
      @pointercancel=${this._up}
    ></canvas>`;
  }

  override updated(): void {
    this.paint();
  }

  /** Draw the LEDs of the frame. */
  paint(): void {
    const canvas = this.renderRoot.querySelector("canvas");
    const context = canvas?.getContext("2d");
    if (!context) return;
    context.clearRect(0, 0, SIZE * PITCH, SIZE * PITCH);
    for (let i = 0; i < PIXELS; i++) {
      const value = this.frame[i] ?? 0;
      const x = (i % SIZE) * PITCH + PITCH / 2;
      const y = Math.floor(i / SIZE) * PITCH + PITCH / 2;
      context.beginPath();
      context.arc(x, y, PITCH * 0.36, 0, Math.PI * 2);
      if (value > 0) {
        const alpha = 0.35 + (0.65 * value) / 255;
        context.fillStyle = `rgba(255, 236, 205, ${alpha.toFixed(3)})`;
        context.shadowColor = "rgba(255, 190, 110, 0.9)";
        context.shadowBlur = PITCH * 0.4 * (value / 255);
      } else {
        context.fillStyle = "#222";
        context.shadowBlur = 0;
      }
      context.fill();
    }
    context.shadowBlur = 0;
  }

  private _cell(event: PointerEvent): number | null {
    const canvas = event.currentTarget as HTMLCanvasElement;
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    const x = Math.floor(((event.clientX - rect.left) / rect.width) * SIZE);
    const y = Math.floor(((event.clientY - rect.top) / rect.height) * SIZE);
    if (x < 0 || y < 0 || x >= SIZE || y >= SIZE) return null;
    return y * SIZE + x;
  }

  private _down(event: PointerEvent): void {
    if (!this.drawing) return;
    const cell = this._cell(event);
    if (cell === null) return;
    this._pointer = event.pointerId;
    (event.currentTarget as HTMLCanvasElement).setPointerCapture?.(event.pointerId);
    // The first LED decides: drawing over an off LED, erasing over a lit one.
    this._value = (this.frame[cell] ?? 0) > 0 ? 0 : 255;
    this._emit(cell);
  }

  private _move(event: PointerEvent): void {
    if (this._pointer !== event.pointerId) return;
    const cell = this._cell(event);
    if (cell === null || cell === this._last) return;
    this._emit(cell);
  }

  private _up(event: PointerEvent): void {
    if (this._pointer === event.pointerId) {
      this._pointer = null;
      this._last = -1;
    }
  }

  private _emit(cell: number): void {
    this._last = cell;
    const detail: PixelDetail = {
      x: cell % SIZE,
      y: Math.floor(cell / SIZE),
      value: this._value,
    };
    this.dispatchEvent(new CustomEvent("pixel", { detail, bubbles: true, composed: true }));
  }
}
