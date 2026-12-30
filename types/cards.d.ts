/* Types for the Home Assistant frontend APIs used by the Lovelace cards. Not shipped. */

interface HassEntityState {
  state: string;
  attributes: Record<string, any>;
}

interface Hass {
  states: Record<string, HassEntityState>;
  callService(domain: string, service: string, data?: Record<string, unknown>): Promise<unknown>;
}

interface HaFormElement extends HTMLElement {
  hass: Hass;
  data: Record<string, unknown>;
  schema: Record<string, unknown>[];
}

interface HTMLElementTagNameMap {
  "ha-form": HaFormElement;
}

interface HTMLElementEventMap {
  "value-changed": CustomEvent<{ value: Record<string, unknown> }>;
}

interface Window {
  customCards?: { type: string; name: string; description: string }[];
}

/** Event of a listener bound directly to a control of the card. */
type ControlEvent = Event & { target: HTMLInputElement; currentTarget: HTMLElement };
