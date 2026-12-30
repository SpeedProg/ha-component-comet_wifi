import { vi } from "vitest";

export const XSS = '"><img src=x onerror=alert(1)>';

/**
 * Create a fake Home Assistant frontend object.
 * @param {Record<string, HassEntityState>} states
 */
export function createHass(states) {
  return { states, callService: vi.fn().mockResolvedValue(undefined) };
}

/**
 * Create a configured card, attach it to the page and give it its first state.
 * @param {string} tag
 * @param {Record<string, unknown>} config
 * @param {Hass} hass
 * @returns {any}
 */
export function mountCard(tag, config, hass) {
  const card = /** @type {any} */ (document.createElement(tag));
  card.setConfig(config);
  document.body.replaceChildren(card);
  card.hass = hass;
  return card;
}

/**
 * Change the value of an input the way a user does.
 * @param {HTMLInputElement} input
 * @param {string} value
 * @param {string} type
 */
export function enter(input, value, type = "change") {
  input.value = value;
  input.dispatchEvent(new Event(type, { bubbles: true }));
}
