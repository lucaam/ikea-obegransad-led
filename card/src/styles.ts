/** The look of the card: Mushroom-like tiles, chips and sliders. */

import { css } from "lit";

export const cardStyles = css`
  :host {
    --ikea-on: var(--state-light-active-color, var(--amber-color, #ffc107));
    --ikea-fill: rgba(var(--rgb-primary-text-color, 33, 33, 33), 0.06);
    --ikea-radius: 12px;
    --ikea-height: 42px;
  }
  ha-card {
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 12px;
    box-sizing: border-box;
  }
  .header {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .shape {
    flex: none;
    width: var(--ikea-height);
    height: var(--ikea-height);
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    background: var(--ikea-fill);
    color: var(--disabled-color, #9e9e9e);
    transition:
      background 0.3s,
      color 0.3s;
  }
  .shape.on {
    background: color-mix(in srgb, var(--ikea-on) 22%, transparent);
    color: var(--ikea-on);
  }
  .info {
    flex: 1;
    min-width: 0;
  }
  .name {
    font-size: 14px;
    font-weight: 600;
    color: var(--primary-text-color);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .secondary {
    font-size: 12px;
    color: var(--secondary-text-color);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  button {
    font: inherit;
    color: inherit;
  }
  .icon-button {
    flex: none;
    width: var(--ikea-height);
    height: var(--ikea-height);
    border: none;
    border-radius: var(--ikea-radius);
    background: var(--ikea-fill);
    color: var(--primary-text-color);
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .icon-button.on {
    background: color-mix(in srgb, var(--ikea-on) 22%, transparent);
    color: var(--ikea-on);
  }
  .slider {
    -webkit-appearance: none;
    appearance: none;
    width: 100%;
    height: var(--ikea-height);
    margin: 0;
    border-radius: var(--ikea-radius);
    background: linear-gradient(
      to right,
      color-mix(in srgb, var(--ikea-on) 70%, transparent) var(--value, 0%),
      var(--ikea-fill) var(--value, 0%)
    );
    cursor: pointer;
    outline: none;
  }
  .slider.small {
    height: 28px;
  }
  .slider::-webkit-slider-thumb {
    -webkit-appearance: none;
    width: 6px;
    height: 60%;
    border-radius: 3px;
    background: var(--card-background-color, #fff);
    box-shadow: 0 0 2px rgba(0, 0, 0, 0.4);
  }
  .slider::-moz-range-thumb {
    width: 6px;
    height: 24px;
    border: none;
    border-radius: 3px;
    background: var(--card-background-color, #fff);
  }
  .badge {
    flex: none;
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 2px 8px;
    border-radius: 10px;
    background: var(--ikea-fill);
    color: var(--secondary-text-color);
    font-size: 11px;
  }
  .badge::before {
    content: "";
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #9e9e9e;
  }
  .badge.live::before {
    background: var(--success-color, #43a047);
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .chip {
    height: 36px;
    min-width: 36px;
    padding: 0 12px;
    border: none;
    border-radius: 18px;
    background: var(--ikea-fill);
    color: var(--primary-text-color);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    font-size: 13px;
    cursor: pointer;
    box-sizing: border-box;
  }
  .chip.grow {
    flex: 1;
    min-width: 140px;
    justify-content: flex-start;
  }
  .chip select {
    flex: 1;
    min-width: 0;
    border: none;
    background: transparent;
    color: inherit;
    font: inherit;
    outline: none;
    cursor: pointer;
  }
  .chip select option {
    color: var(--primary-text-color);
    background: var(--card-background-color);
  }
  .tabs {
    display: flex;
    gap: 4px;
  }
  .tab {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 2px;
    padding: 6px 2px;
    border: none;
    border-radius: var(--ikea-radius);
    background: transparent;
    color: var(--secondary-text-color);
    font-size: 11px;
    cursor: pointer;
  }
  .tab span {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .tab.active {
    background: color-mix(in srgb, var(--primary-color) 14%, transparent);
    color: var(--primary-color);
  }
  .panel {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .row.item {
    flex-wrap: nowrap;
  }
  label.field {
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: 12px;
    color: var(--secondary-text-color);
    flex: 1;
    min-width: 90px;
  }
  .input {
    height: 36px;
    min-width: 0;
    padding: 0 10px;
    border: 1px solid var(--divider-color, #e0e0e0);
    border-radius: 10px;
    background: var(--card-background-color, #fff);
    color: var(--primary-text-color);
    font: inherit;
    font-size: 14px;
    box-sizing: border-box;
  }
  .input.grow {
    flex: 1;
  }
  .input.seconds {
    width: 84px;
  }
  .button {
    height: 36px;
    padding: 0 14px;
    border: none;
    border-radius: 18px;
    background: var(--primary-color);
    color: var(--text-primary-color, #fff);
    font-weight: 500;
    cursor: pointer;
  }
  .button.secondary {
    background: var(--ikea-fill);
    color: var(--primary-text-color);
  }
  button:disabled,
  .button:disabled {
    opacity: 0.5;
    cursor: default;
  }
  .toggle {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    font-size: 14px;
    color: var(--primary-text-color);
    cursor: pointer;
  }
  .toggle input {
    appearance: none;
    -webkit-appearance: none;
    flex: none;
    width: 40px;
    height: 22px;
    margin: 0;
    border-radius: 11px;
    background: var(--ikea-fill);
    position: relative;
    cursor: pointer;
    transition: background 0.2s;
  }
  .toggle input::after {
    content: "";
    position: absolute;
    top: 3px;
    left: 3px;
    width: 16px;
    height: 16px;
    border-radius: 50%;
    background: var(--secondary-text-color);
    transition: transform 0.2s;
  }
  .toggle input:checked {
    background: color-mix(in srgb, var(--primary-color) 40%, transparent);
  }
  .toggle input:checked::after {
    transform: translateX(18px);
    background: var(--primary-color);
  }
  .hint {
    font-size: 12px;
    color: var(--secondary-text-color);
  }
  .error {
    font-size: 12px;
    color: var(--error-color, #db4437);
  }
  .message {
    padding: 8px 0;
    font-size: 14px;
    color: var(--secondary-text-color);
  }
  .pill {
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 10px;
    background: color-mix(in srgb, var(--ikea-on) 22%, transparent);
    color: var(--primary-text-color);
  }
  input[type="file"] {
    display: none;
  }
`;
