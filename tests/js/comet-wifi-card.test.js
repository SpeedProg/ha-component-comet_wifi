import { describe, expect, it, vi } from "vitest";
import "../../custom_components/comet_wifi/www/comet-wifi-card.js";
import { createHass, enter, mountCard, XSS } from "./helpers.js";

const ENTITY = "climate.living_room";
const MONDAY = [
  { time: "06:00", temperature: 21.5 },
  { time: "22:00", temperature: 17 },
];

/** @param {Record<string, unknown>} attributes */
function states(attributes = { schedule_monday: MONDAY }) {
  return { [ENTITY]: { state: "heat", attributes } };
}

/** @param {Record<string, unknown>} [attributes] */
function mount(attributes, config = {}) {
  const hass = createHass(states(attributes));
  return { hass, card: mountCard("comet-wifi-card", { entity: ENTITY, ...config }, hass) };
}

/** @param {any} card */
function shownSetpoints(card) {
  return [...card.querySelectorAll(".setpoint-row")].map((row) => [
    row.querySelector(".time-input").value,
    row.querySelector(".temp-input").value,
  ]);
}

describe("comet-wifi-card", () => {
  it("is offered in the card picker once", () => {
    expect(window.customCards.filter((c) => c.type === "comet-wifi-card")).toHaveLength(1);
  });

  it("requires an entity", () => {
    const card = /** @type {any} */ (document.createElement("comet-wifi-card"));
    expect(() => card.setConfig({})).toThrow("You must define an entity.");
  });

  it("shows the setpoints of the selected day", () => {
    const { card } = mount({
      schedule_monday: MONDAY,
      schedule_tuesday: [{ time: "08:00", temperature: 19 }],
    });
    expect(shownSetpoints(card)).toEqual([
      ["06:00", "21.5"],
      ["22:00", "17"],
    ]);
    card.querySelector('.tab[data-day="tuesday"]').click();
    expect(shownSetpoints(card)).toEqual([["08:00", "19"]]);
  });

  it("escapes the card title and an unknown entity ID", () => {
    const { card } = mount(undefined, { name: XSS });
    expect(card.querySelector("img")).toBeNull();
    expect(card.querySelector(".header span").textContent).toBe(XSS);

    const missing = mountCard("comet-wifi-card", { entity: XSS }, createHass({}));
    expect(missing.querySelector("img")).toBeNull();
    expect(missing.textContent).toContain(XSS);
  });

  it("replaces invalid setpoint values instead of rendering them", () => {
    const { card } = mount({ schedule_monday: [{ time: XSS, temperature: XSS }] });
    expect(card.querySelector("img")).toBeNull();
    expect(shownSetpoints(card)).toEqual([["00:00", "20"]]);
  });

  it("saves edited setpoints to all chosen days", async () => {
    const { card, hass } = mount();
    enter(card.querySelector(".time-input"), "06:30");
    enter(card.querySelector(".temp-input"), "22.5");
    const friday = card.querySelector('#apply-row input[data-day="friday"]');
    friday.checked = true;
    friday.dispatchEvent(new Event("change", { bubbles: true }));
    expect(card.querySelector("#btn-save").textContent).toBe("Save to 2 days");

    card.querySelector("#btn-save").click();
    expect(hass.callService).toHaveBeenCalledExactlyOnceWith("comet_wifi", "set_schedule", {
      entity_id: ENTITY,
      days: ["monday", "friday"],
      setpoints: [
        { time: "06:30:00", temperature: 22.5 },
        { time: "22:00:00", temperature: 17 },
      ],
    });
    await vi.waitFor(() =>
      expect(card.querySelector("#status-text").textContent).toBe("Saved to 2 days!"),
    );
    expect(card.querySelector("#dirty-indicator").style.display).toBe("none");
  });

  it("keeps the changes and allows a retry when saving fails", async () => {
    const { card, hass } = mount();
    hass.callService.mockRejectedValue(new Error("offline"));
    enter(card.querySelector(".temp-input"), "25");
    card.querySelector("#btn-save").click();
    expect(card.querySelector("#btn-save").disabled).toBe(true);
    await vi.waitFor(() => expect(card.querySelector("#btn-save").disabled).toBe(false));
    expect(card.querySelector("#status-text").textContent).toBe("Error: offline");
    expect(card.querySelector("#dirty-indicator").style.display).toBe("inline");
    expect(shownSetpoints(card)[0]).toEqual(["06:00", "25"]);
  });

  it("does not save an empty day", () => {
    const { card, hass } = mount({});
    card.querySelector("#btn-save").click();
    expect(hass.callService).not.toHaveBeenCalled();
    expect(card.querySelector("#status-text").textContent).toBe("Add at least one setpoint.");
  });

  it("follows state updates only while there are no unsaved changes", () => {
    const { card } = mount();
    card.hass = createHass(states({ schedule_monday: [{ time: "07:00", temperature: 20 }] }));
    expect(shownSetpoints(card)).toEqual([["07:00", "20"]]);

    enter(card.querySelector(".temp-input"), "23");
    card.hass = createHass(states());
    expect(shownSetpoints(card)).toEqual([["07:00", "23"]]);

    card.querySelector("#btn-reset").click();
    expect(shownSetpoints(card)).toEqual([
      ["06:00", "21.5"],
      ["22:00", "17"],
    ]);
  });

  it("asks before discarding unsaved changes on a day switch", () => {
    const { card } = mount();
    const confirm = vi.fn().mockReturnValue(false);
    vi.stubGlobal("confirm", confirm);
    card.querySelector(".btn-delete").click();
    card.querySelector('.tab[data-day="sunday"]').click();
    expect(confirm).toHaveBeenCalledOnce();
    expect(card.querySelector(".tab.active").dataset.day).toBe("monday");
    expect(shownSetpoints(card)).toEqual([["22:00", "17"]]);
    vi.unstubAllGlobals();
  });

  it("allows at most nine setpoints", () => {
    const { card } = mount({});
    const add = card.querySelector("#btn-add-setpoint");
    for (let i = 0; i < 10; i++) {
      add.click();
    }
    expect(shownSetpoints(card)).toHaveLength(9);
    expect(add.disabled).toBe(true);
  });
});

describe("comet-wifi-card-editor", () => {
  it("reports changes and requires an entity", () => {
    const editor = /** @type {any} */ (document.createElement("comet-wifi-card-editor"));
    editor.hass = createHass({});
    editor.setConfig({ entity: "" });
    expect(editor.textContent).toContain("A climate entity is required.");

    const changed = vi.fn();
    editor.addEventListener("config-changed", changed);
    editor
      .querySelector("ha-form")
      .dispatchEvent(new CustomEvent("value-changed", { detail: { value: { entity: ENTITY } } }));
    expect(changed.mock.calls[0][0].detail).toEqual({ config: { entity: ENTITY } });
    expect(editor.lastElementChild.style.display).toBe("none");
  });
});
