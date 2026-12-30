import { describe, expect, it, vi } from "vitest";
import "../../custom_components/comet_wifi/www/comet-wifi-holiday-card.js";
import { createHass, enter, mountCard, XSS } from "./helpers.js";

const CLIMATE = "climate.living_room";
const HOLIDAY = "binary_sensor.living_room_holiday";

/** @param {Record<string, unknown>} attributes */
function mount(state = "off", attributes = {}) {
  const hass = createHass({
    [CLIMATE]: { state: "heat", attributes: { holiday_entity: HOLIDAY } },
    [HOLIDAY]: { state, attributes },
  });
  return { hass, card: mountCard("comet-wifi-holiday-card", { climate_entity: CLIMATE }, hass) };
}

/** @param {any} card */
function status(card) {
  return card.querySelector("#status-text").innerText;
}

describe("comet-wifi-holiday-card", () => {
  it("is offered in the card picker once", () => {
    expect(window.customCards.filter((c) => c.type === "comet-wifi-holiday-card")).toHaveLength(1);
  });

  it("explains a missing configuration without rendering markup from it", () => {
    const card = mountCard("comet-wifi-holiday-card", { climate_entity: XSS }, createHass({}));
    expect(card.textContent).toContain("Configure this card");
    expect(card.textContent).toContain(XSS);
    expect(card.querySelector("img")).toBeNull();
  });

  it("shows an active holiday", () => {
    const { card } = mount("on", {
      start_date: "2026-06-01 12:00",
      end_date: "2026-06-30 00:00",
      target_temperature: 10.5,
    });
    expect(card.querySelector("#status-badge").textContent).toBe("Active");
    expect([...card.querySelectorAll(".info-value")].map((el) => el.textContent)).toEqual([
      "2026-06-01 12:00",
      "2026-06-30 00:00",
      "10.5 °C",
    ]);
  });

  it("never renders markup from holiday attributes", () => {
    const { card } = mount("on", {
      start_date: XSS,
      end_date: `2026-06-30${XSS}`,
      target_temperature: XSS,
    });
    expect(card.querySelector("img")).toBeNull();
    expect([...card.querySelectorAll(".info-value")].map((el) => el.textContent)).toEqual([
      "N/A",
      `2026-06-30${XSS}`,
      "N/A",
    ]);
  });

  it("sets a holiday", async () => {
    const { card, hass } = mount();
    enter(card.querySelector("#start-date"), "2026-07-01");
    enter(card.querySelector("#end-date"), "2026-07-14");
    enter(card.querySelector("#temp-slider"), "12.5", "input");
    expect(card.querySelector("#temp-value").textContent).toBe("12.5 °C");

    card.querySelector("#btn-set-holiday").click();
    card.querySelector("#btn-set-holiday").click();
    expect(hass.callService).toHaveBeenCalledExactlyOnceWith("comet_wifi", "set_holiday", {
      entity_id: CLIMATE,
      start_date: "2026-07-01",
      end_date: "2026-07-14",
      temperature: 12.5,
    });
    await vi.waitFor(() => expect(status(card)).toBe("Holiday set successfully!"));
    expect(card.querySelector("#btn-set-holiday").disabled).toBe(false);
  });

  it.each([
    ["", "", "Please select both start and end dates."],
    ["2026-07-14", "2026-07-01", "End date must be after start date."],
  ])("rejects the dates %j to %j", (start, end, message) => {
    const { card, hass } = mount();
    enter(card.querySelector("#start-date"), start);
    enter(card.querySelector("#end-date"), end);
    card.querySelector("#btn-set-holiday").click();
    expect(hass.callService).not.toHaveBeenCalled();
    expect(status(card)).toBe(message);
    expect(card.querySelector("#btn-set-holiday").disabled).toBe(false);
  });

  it("clears a holiday and reports errors", async () => {
    const { card, hass } = mount("on");
    hass.callService.mockRejectedValue(new Error("offline"));
    card.querySelector("#btn-clear-holiday").click();
    expect(hass.callService).toHaveBeenCalledExactlyOnceWith("comet_wifi", "clear_holiday", {
      entity_id: CLIMATE,
    });
    await vi.waitFor(() => expect(status(card)).toBe("Error: offline"));
    expect(card.querySelector("#btn-clear-holiday").disabled).toBe(false);
  });
});

describe("comet-wifi-holiday-card-editor", () => {
  it("requires a climate entity", () => {
    const editor = /** @type {any} */ (document.createElement("comet-wifi-holiday-card-editor"));
    editor.setConfig({});
    editor.hass = createHass({});
    expect(editor.textContent).toContain("Required: climate entity.");
  });
});
