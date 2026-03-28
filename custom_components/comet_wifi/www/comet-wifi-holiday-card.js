if (!customElements.get("comet-wifi-holiday-card-editor")) {

  const EDITOR_SCHEMA = [
    {
      name: "climate_entity",
      selector: { entity: { domain: "climate" } },
    },
  ];

  class CometWifiHolidayCardEditor extends HTMLElement {
    setConfig(config) {
      this._config = config;
      this.render();
    }

    set hass(hass) {
      this._hass = hass;
      if (this._form) {
        this._form.hass = hass;
      } else {
        this.render();
      }
    }

    render() {
      if (!this._config || !this._hass) return;
      this.innerHTML = "";

      this._form = document.createElement("ha-form");
      this._form.hass = this._hass;
      this._form.data = this._config;
      this._form.schema = EDITOR_SCHEMA;

      this._form.addEventListener("value-changed", (ev) => {
        const config = { ...this._config, ...ev.detail.value };
        const event = new CustomEvent("config-changed", {
          detail: { config },
          bubbles: true,
          composed: true,
        });
        this.dispatchEvent(event);
        this._validate(config);
      });

      this.appendChild(this._form);

      this._validationMsg = document.createElement("div");
      this._validationMsg.style.cssText = "color: var(--error-color, #db4437); font-size: 12px; margin-top: 8px;";
      this.appendChild(this._validationMsg);

      this._validate(this._config);
    }

    _validate(config) {
      if (!config) {
        this._validationMsg.style.display = "none";
        return;
      }
      const missing = [];
      if (!config.climate_entity) missing.push("climate entity");
      if (missing.length > 0) {
        this._validationMsg.textContent = "Required: " + missing.join(", ") + ".";
        this._validationMsg.style.display = "block";
      } else {
        this._validationMsg.style.display = "none";
      }
    }
  }

  customElements.define("comet-wifi-holiday-card-editor", CometWifiHolidayCardEditor);
}

if (!customElements.get("comet-wifi-holiday-card")) {

  class CometWifiHolidayCard extends HTMLElement {
    static getConfigElement() {
      return document.createElement("comet-wifi-holiday-card-editor");
    }

    static getStubConfig() {
      return {
        type: "custom:comet-wifi-holiday-card",
        climate_entity: "",
      };
    }

    setConfig(config) {
      this.config = config || {};
    }

    set hass(hass) {
      this._hass = hass;

      const climateEntity = this.config.climate_entity;
      const stateObj = climateEntity && hass.states[climateEntity];
      const holidayAttr = stateObj?.attributes?.holiday_entity;
      const holidayEntity = this.config.holiday_entity || holidayAttr;

      if (!climateEntity || !holidayEntity) {
        this.innerHTML = `<ha-card style="padding: 16px; color: var(--secondary-text-color, #727272);">Configure this card in the visual editor — select a climate entity and a holiday binary sensor.</ha-card>`;
        return;
      }

      const holidayState = hass.states[holidayEntity];
      if (!holidayState) {
        this.innerHTML = `<ha-card style="color: var(--error-color, #db4437); padding: 16px;">Holiday entity <b>${holidayEntity}</b> not found</ha-card>`;
        return;
      }

      if (!this._initialized) {
        this._initialized = true;
        this._temperature = 20.0;
        this._saving = false;
        this._render();
      }

      this._updateState(holidayState);
    }

    _render() {
      this.innerHTML = `
        <style>
          .comet-card {
            padding: 16px;
            border-radius: var(--ha-card-border-radius, 12px);
            background: var(--ha-card-background, var(--card-background-color, #ffffff));
            box-shadow: var(--ha-card-box-shadow, none);
            border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--divider-color, #e0e0e0));
          }
          .header {
            font-size: 18px;
            font-weight: 500;
            margin-bottom: 16px;
            color: var(--primary-text-color, #212121);
            display: flex;
            justify-content: space-between;
            align-items: center;
          }
          .status-badge {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 4px 12px;
            border-radius: 12px;
            font-size: 13px;
            font-weight: 500;
          }
          .status-active {
            background-color: var(--error-color, #db4437);
            color: var(--text-primary-color, #ffffff);
          }
          .status-inactive {
            background-color: var(--disabled-text-color, #9e9e9e);
            color: var(--text-primary-color, #ffffff);
          }
          .info-row {
            display: flex;
            justify-content: space-between;
            padding: 8px 0;
            font-size: 14px;
            color: var(--primary-text-color, #212121);
            border-bottom: 1px solid var(--divider-color, #e0e0e0);
          }
          .info-row:last-of-type {
            border-bottom: none;
          }
          .info-label {
            color: var(--secondary-text-color, #727272);
          }
          .info-value {
            font-weight: 500;
          }
          .form-section {
            margin-top: 16px;
            padding-top: 16px;
            border-top: 1px solid var(--divider-color, #e0e0e0);
          }
          .form-section-title {
            font-size: 14px;
            font-weight: 500;
            color: var(--primary-text-color, #212121);
            margin-bottom: 12px;
          }
          .field-group {
            margin-bottom: 12px;
          }
          .field-label {
            display: block;
            font-size: 12px;
            color: var(--secondary-text-color, #727272);
            margin-bottom: 4px;
          }
          .field-input {
            width: 100%;
            padding: 8px;
            border-radius: 4px;
            border: 1px solid var(--divider-color, #e0e0e0);
            background-color: var(--card-background-color, #ffffff);
            color: var(--primary-text-color, #212121);
            font-size: 14px;
            box-sizing: border-box;
          }
          .field-input[type="number"] {
            width: 100%;
          }
          .btn-row {
            display: flex;
            gap: 8px;
            margin-top: 16px;
          }
          .btn {
            cursor: pointer;
            padding: 8px 14px;
            border-radius: 6px;
            font-weight: 500;
            font-size: 13px;
            border: none;
            transition: background-color 0.2s ease, opacity 0.2s ease;
          }
          .btn:disabled {
            opacity: 0.5;
            cursor: not-allowed;
          }
          .btn-primary {
            background-color: var(--primary-color, #03a9f4);
            color: var(--text-primary-color, #ffffff);
            flex: 1;
          }
          .btn-danger {
            background-color: var(--error-color, #db4437);
            color: var(--text-primary-color, #ffffff);
            flex: 1;
          }
          .status-message {
            font-size: 13px;
            font-weight: 500;
            display: none;
            margin-top: 8px;
          }
          .status-success {
            color: var(--success-color, #4caf50);
          }
          .status-error {
            color: var(--error-color, #db4437);
          }
          .temp-display {
            font-size: 36px;
            font-weight: 300;
            color: var(--primary-text-color, #212121);
            text-align: center;
            padding: 8px 0;
          }
        </style>
        <div class="comet-card">
          <div class="header">
            <span>Holiday Mode</span>
            <span class="status-badge status-inactive" id="status-badge">Inactive</span>
          </div>
          <div id="holiday-info">
            <div style="text-align: center; color: var(--secondary-text-color); padding: 16px; font-size: 13px;">No active holiday</div>
          </div>
          <div class="form-section">
            <div class="form-section-title">Set New Holiday</div>
            <div class="field-group">
              <label class="field-label">Start Date</label>
              <input type="date" class="field-input" id="start-date" />
            </div>
            <div class="field-group">
              <label class="field-label">End Date</label>
              <input type="date" class="field-input" id="end-date" />
            </div>
            <div class="field-group">
              <label class="field-label">Temperature</label>
              <input type="range" id="temp-slider" min="7.5" max="28.5" step="0.5" value="20.0" style="width: 100%;" />
              <div style="text-align: center; font-size: 14px; color: var(--primary-text-color, #212121);" id="temp-value">20.0 °C</div>
            </div>
            <div class="btn-row">
              <button class="btn btn-primary" id="btn-set-holiday">Set Holiday</button>
              <button class="btn btn-danger" id="btn-clear-holiday">Clear Holiday</button>
            </div>
            <div class="status-message" id="status-text"></div>
          </div>
        </div>
      `;

      this._bindEvents();
    }

    _bindEvents() {
      this.querySelector("#btn-set-holiday").addEventListener("click", () => this._setHoliday());
      this.querySelector("#btn-clear-holiday").addEventListener("click", () => this._clearHoliday());

      this.querySelector("#temp-slider").addEventListener("input", (e) => {
        this._temperature = parseFloat(e.target.value);
        this.querySelector("#temp-value").textContent = `${this._temperature.toFixed(1)} °C`;
      });


    }

    _updateState(holidayState) {
      const badge = this.querySelector("#status-badge");
      const isActive = holidayState.state === "on";
      const infoDiv = this.querySelector("#holiday-info");

      badge.textContent = isActive ? "Active" : "Inactive";
      badge.className = `status-badge ${isActive ? "status-active" : "status-inactive"}`;

      if (isActive && holidayState.attributes) {
        const attrs = holidayState.attributes;
        infoDiv.innerHTML = `
          <div class="info-row">
            <span class="info-label">Start Date</span>
            <span class="info-value">${attrs.start_date || "N/A"}</span>
          </div>
          <div class="info-row">
            <span class="info-label">End Date</span>
            <span class="info-value">${attrs.end_date || "N/A"}</span>
          </div>
          <div class="info-row">
            <span class="info-label">Target Temperature</span>
            <span class="info-value">${attrs.target_temperature ? attrs.target_temperature + " °C" : "N/A"}</span>
          </div>
        `;
      } else {
        infoDiv.innerHTML = `<div style="text-align: center; color: var(--secondary-text-color); padding: 16px; font-size: 13px;">No active holiday</div>`;
      }
    }

    _showStatus(message, isError, isSuccess) {
      const statusText = this.querySelector("#status-text");
      statusText.innerText = message;
      statusText.className = "status-message";

      if (isError) statusText.classList.add("status-error");
      if (isSuccess) statusText.classList.add("status-success");

      statusText.style.display = "inline";
      if (isSuccess || isError) {
        setTimeout(() => {
          statusText.style.display = "none";
        }, 4000);
      }
    }

    async _setHoliday() {
      if (this._saving) return;
      this._saving = true;
      this._setButtonsDisabled(true);

      const startDate = this.querySelector("#start-date").value;
      const endDate = this.querySelector("#end-date").value;

      if (!startDate || !endDate) {
        this._showStatus("Please select both start and end dates.", true);
        this._saving = false;
        this._setButtonsDisabled(false);
        return;
      }

      if (endDate < startDate) {
        this._showStatus("End date must be after start date.", true);
        this._saving = false;
        this._setButtonsDisabled(false);
        return;
      }

      this._showStatus("Setting holiday...", false);

      try {
        await this._hass.callService("comet_wifi", "set_holiday", {
          entity_id: this.config.climate_entity,
          start_date: startDate,
          end_date: endDate,
          temperature: this._temperature,
        });
        this._showStatus("Holiday set successfully!", false, true);
      } catch (err) {
        this._showStatus(`Error: ${err.message}`, true);
      } finally {
        this._saving = false;
        this._setButtonsDisabled(false);
      }
    }

    _setButtonsDisabled(disabled) {
      const setBtn = this.querySelector("#btn-set-holiday");
      const clearBtn = this.querySelector("#btn-clear-holiday");
      if (setBtn) setBtn.disabled = disabled;
      if (clearBtn) clearBtn.disabled = disabled;
    }

    async _clearHoliday() {
      if (this._saving) return;
      this._saving = true;
      this._setButtonsDisabled(true);

      this._showStatus("Clearing holiday...", false);

      try {
        await this._hass.callService("comet_wifi", "clear_holiday", {
          entity_id: this.config.climate_entity,
        });
        this._showStatus("Holiday cleared!", false, true);
      } catch (err) {
        this._showStatus(`Error: ${err.message}`, true);
      } finally {
        this._saving = false;
        this._setButtonsDisabled(false);
      }
    }

    getCardSize() {
      return 3;
    }

    getGridOptions() {
      return {
        columns: 6,
        rows: 3,
        min_columns: 3,
        min_rows: 3,
      };
    }
  }

  customElements.define("comet-wifi-holiday-card", CometWifiHolidayCard);

  // HA uses a scoped CustomElementRegistry for the card picker.
  // The scoped registry doesn't see globally-defined elements.
  // Debug: trace ALL calls to find which registry HA actually uses.
  (function debugRegistry(CTOR) {
    const TAG = "comet-wifi-holiday-card";
    console.log("[holiday] debugRegistry running, CTOR=", CTOR);

    // 1. customElements.get log
    if (typeof customElements.get === "function") {
      const _get = customElements.get.bind(customElements);
      customElements.get = function(name) {
        const result = _get(name);
        if (name && name.includes("comet")) {
          console.log("[holiday] GET '%s' => %s (typeof=%s)", name, !!result, typeof result);
        }
        if (!result && name === TAG) {
          console.log("[holiday] GET fallback for '%s', returning CTOR", name);
          return CTOR;
        }
        return result;
      };
    }

    // 2. document.createElement log
    if (typeof document.createElement === "function") {
      const _ce = document.createElement.bind(document);
      document.createElement = function(name, opts) {
        const el = _ce(name, opts);
        if (name && name.includes("comet")) {
          console.log("[holiday] CREATE '%s' => ctor=%s instanceof=%s", name, el.constructor.name, el instanceof CTOR);
        }
        if (name === TAG && !(el instanceof CTOR)) {
          Object.setPrototypeOf(el, CTOR.prototype);
          console.log("[holiday] CREATE setPrototypeOf for", name);
        }
        return el;
      };
    }

    // 3. Try loadCardHelpers for scoped registry access
    async function tryViaHelpers() {
      console.log("[holiday] trying loadCardHelpers...");
      try {
        if (typeof window.loadCardHelpers !== "function") {
          console.log("[holiday] loadCardHelpers not available");
          return;
        }
        const helpers = await window.loadCardHelpers();
        console.log("[holiday] loadCardHelpers keys:", Object.keys(helpers));
        for (const key of Object.keys(helpers)) {
          const val = helpers[key];
          if (val && typeof val === "object") {
            if (typeof val.get === "function" && typeof val.define === "function") {
              console.log("[holiday] FOUND scoped registry at helpers." + key, val);
              try {
                val.define(TAG, CTOR);
                console.log("[holiday] defined element in helpers." + key);
              } catch (e) {
                console.log("[holiday] define on helpers." + key + " failed:", e.message);
              }
            }
          }
        }
      } catch (e) {
        console.warn("[holiday] loadCardHelpers error:", e.message);
      }
    }
    tryViaHelpers();
  })(CometWifiHolidayCard);

  window.customCards = window.customCards || [];
  try {
    if (!window.customCards.some(c => c.type === "comet-wifi-holiday-card")) {
      window.customCards.push({
        type: "comet-wifi-holiday-card",
        name: "Comet Wi-Fi Holiday Mode",
        description: "Manage holiday mode for your Eurotronic Comet Wi-Fi thermostat.",
      });
    }
  } catch (e) {
    console.error("Failed to register comet-wifi-holiday-card in customCards:", e);
  }
}
