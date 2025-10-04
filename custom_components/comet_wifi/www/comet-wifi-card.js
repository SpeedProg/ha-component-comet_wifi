if (!customElements.get("comet-wifi-card-editor")) {

  const EDITOR_SCHEMA = [
    {
      name: "entity",
      selector: { entity: { domain: "climate" } },
    },
    {
      name: "name",
      selector: { text: {} },
    },
  ];

  class CometWifiCardEditor extends HTMLElement {
    setConfig(config) {
      this._config = config;
      this.render();
    }

    set hass(hass) {
      this._hass = hass;
      if (this._form) {
        this._form.hass = hass;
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
        const config = ev.detail.value;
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
      if (!config || !config.entity) {
        this._validationMsg.textContent = "A climate entity is required.";
        this._validationMsg.style.display = "block";
      } else {
        this._validationMsg.style.display = "none";
      }
    }
  }

  customElements.define("comet-wifi-card-editor", CometWifiCardEditor);
}

if (!customElements.get("comet-wifi-card")) {

  class CometWifiCard extends HTMLElement {
    static getConfigElement() {
      return document.createElement("comet-wifi-card-editor");
    }

    static getStubConfig() {
      return {
        type: "custom:comet-wifi-card",
        entity: "",
        name: "",
      };
    }

    setConfig(config) {
      if (!config.entity) {
        throw new Error("You must define an entity.");
      }
      this.config = config;
    }

    _extractSchedules(stateObj) {
      const schedules = {};
      const days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
      days.forEach(day => {
        const raw = stateObj.attributes[`schedule_${day}`];
        schedules[day] = raw ? JSON.parse(JSON.stringify(raw)) : [];
      });
      return schedules;
    }

    _updateFromState(stateObj) {
      const fresh = this._extractSchedules(stateObj);
      const day = this._selectedDay;
      if (JSON.stringify(fresh[day]) !== JSON.stringify(this._schedules[day])) {
        this._schedules = fresh;
        this._renderSetpoints();
      }
    }

    set hass(hass) {
      this._hass = hass;
      const entityId = this.config.entity;
      const stateObj = hass.states[entityId];

      if (!stateObj) {
        this.innerHTML = `<ha-card style="color: var(--error-color, #db4437); padding: 16px;">Entity <b>${entityId}</b> not found</ha-card>`;
        return;
      }

      if (!this._initialized) {
        this._initialized = true;
        this._selectedDay = "monday";
        this._schedules = this._extractSchedules(stateObj);
        this._render();
      } else {
        this._updateFromState(stateObj);
      }
    }

    _render() {
      const cardTitle = this.config.name || "Comet Wi-Fi Schedule";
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
          .tabs {
            display: flex;
            overflow-x: auto;
            gap: 6px;
            margin-bottom: 16px;
            border-bottom: 1px solid var(--divider-color, #e0e0e0);
            padding-bottom: 8px;
            scrollbar-width: none;
          }
          .tabs::-webkit-scrollbar {
            display: none;
          }
          .tab {
            cursor: pointer;
            padding: 6px 12px;
            font-size: 13px;
            font-weight: 500;
            color: var(--secondary-text-color, #727272);
            border-radius: 6px;
            background: transparent;
            border: none;
            transition: all 0.2s ease;
            white-space: nowrap;
          }
          .tab.active {
            background-color: var(--primary-color, #03a9f4);
            color: var(--text-primary-color, #ffffff);
          }
          .setpoint-list {
            margin-bottom: 16px;
          }
          .setpoint-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            margin-bottom: 12px;
            padding: 12px;
            background-color: var(--secondary-background-color, #f5f5f5);
            border: 1px solid var(--divider-color, #e0e0e0);
            border-radius: 8px;
          }
          .setpoint-inputs {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 12px;
          }
          .field-group {
            display: flex;
            align-items: center;
            gap: 6px;
          }
          .field-label {
            font-size: 12px;
            color: var(--secondary-text-color, #727272);
          }
          input.setpoint-input {
            padding: 6px 8px;
            border-radius: 4px;
            border: 1px solid var(--divider-color, #e0e0e0);
            background-color: var(--card-background-color, #ffffff);
            color: var(--primary-text-color, #212121);
            font-size: 13px;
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
          }
          .btn-danger {
            background-color: var(--error-color, #db4437);
            color: var(--text-primary-color, #ffffff);
            padding: 6px 10px;
          }
          .btn-add {
            background-color: var(--secondary-background-color, #f5f5f5);
            color: var(--primary-color, #03a9f4);
            border: 1px dashed var(--primary-color, #03a9f4);
            width: 100%;
            text-align: center;
            margin-bottom: 16px;
          }
          .footer {
            display: flex;
            justify-content: flex-end;
            align-items: center;
            gap: 12px;
          }
          .status-message {
            font-size: 13px;
            font-weight: 500;
            display: none;
          }
          .status-success {
            color: var(--success-color, #4caf50);
          }
          .status-error {
            color: var(--error-color, #db4437);
          }
          .toggle-container {
            display: flex;
            align-items: center;
            gap: 6px;
            font-size: 13px;
            color: var(--primary-text-color, #212121);
          }
        </style>
        <div class="comet-card">
          <div class="header">
            <span>${cardTitle}</span>
          </div>

          <div class="tabs">
            ${["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
              .map(day => `<button class="tab ${day === this._selectedDay ? "active" : ""}" data-day="${day}">${day.charAt(0).toUpperCase() + day.slice(1, 3)}</button>`)
              .join("")}
          </div>

          <div class="setpoint-list" id="setpoints-container"></div>

          <button class="btn btn-add" id="btn-add-setpoint">+ Add Setpoint</button>

          <div class="footer">
            <span class="status-message" id="status-text"></span>
            <button class="btn btn-primary" id="btn-save">Save Schedule</button>
          </div>
        </div>
      `;

      this._bindEvents();
      this._renderSetpoints();
    }

    _bindEvents() {
      this.querySelectorAll(".tab").forEach(tab => {
        tab.addEventListener("click", (e) => {
          this.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
          e.target.classList.add("active");
          this._selectedDay = e.target.getAttribute("data-day");
          this._renderSetpoints();
        });
      });

      this.querySelector("#btn-add-setpoint").addEventListener("click", () => {
        const day = this._selectedDay;
        const limit = ["saturday", "sunday"].includes(day) ? 3 : 2;
        if (this._schedules[day].length >= limit) {
          this._showStatus(`Limit of ${limit} setpoints reached for this day.`, true);
          return;
        }

        this._schedules[day].push({
          time: "12:00",
          temperature: 20.0
        });
        this._renderSetpoints();
      });

      this.querySelector("#btn-save").addEventListener("click", () => {
        this._saveSchedule();
      });
    }

    _renderSetpoints() {
      const day = this._selectedDay;
      const container = this.querySelector("#setpoints-container");
      const setpoints = this._schedules[day];
      const limit = ["saturday", "sunday"].includes(day) ? 3 : 2;

      const btnAdd = this.querySelector("#btn-add-setpoint");
      btnAdd.disabled = setpoints.length >= limit;

      if (setpoints.length === 0) {
        container.innerHTML = `<div style="text-align: center; color: var(--secondary-text-color); padding: 16px; font-size: 13px;">No setpoints set. Click add to create one.</div>`;
        return;
      }

      container.innerHTML = setpoints.map((setpoint, index) => `
        <div class="setpoint-row">
          <div class="setpoint-inputs">
            <div class="field-group">
              <span class="field-label">Time</span>
              <input type="time" class="setpoint-input time-input" data-index="${index}" value="${setpoint.time}">
            </div>
            <div class="field-group">
              <span class="field-label">Temp (°C)</span>
              <input type="number" class="setpoint-input temp-input" data-index="${index}" min="7.5" max="28.5" step="0.5" value="${setpoint.temperature}">
            </div>
          </div>
          <button class="btn btn-danger btn-delete" data-index="${index}">Delete</button>
        </div>
      `).join("");

      container.querySelectorAll(".time-input").forEach(input => {
        input.addEventListener("change", (e) => {
          const idx = e.target.getAttribute("data-index");
          this._schedules[day][idx].time = e.target.value;
        });
      });

      container.querySelectorAll(".temp-input").forEach(input => {
        input.addEventListener("change", (e) => {
          const idx = e.target.getAttribute("data-index");
          this._schedules[day][idx].temperature = parseFloat(e.target.value);
        });
      });

      container.querySelectorAll(".btn-delete").forEach(btn => {
        btn.addEventListener("click", (e) => {
          const idx = e.target.getAttribute("data-index");
          this._schedules[day].splice(idx, 1);
          this._renderSetpoints();
        });
      });
    }

    async _saveSchedule() {
      const day = this._selectedDay;
      const setpoints = this._schedules[day].map(s => {
        let timeStr = s.time;
        if (timeStr.length === 5) {
          timeStr = `${timeStr}:00`;
        }
        return {
          time: timeStr,
          temperature: parseFloat(s.temperature)
        };
      });

      const statusText = this.querySelector("#status-text");
      this._showStatus("Saving...", false);

      try {
        await this._hass.callService("comet_wifi", "set_schedule", {
          entity_id: this.config.entity,
          day: day,
          setpoints: setpoints
        });
        this._showStatus("Saved successfully!", false, true);
      } catch (err) {
        this._showStatus(`Error: ${err.message}`, true);
      }
    }

    _showStatus(message, isError = false, isSuccess = false) {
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

  customElements.define("comet-wifi-card", CometWifiCard);

  window.customCards = window.customCards || [];
  try {
    if (!window.customCards.some(c => c.type === "comet-wifi-card")) {
      window.customCards.push({
        type: "comet-wifi-card",
        name: "Comet Wi-Fi Schedule Card",
        preview: true,
        description: "A custom card to manage Eurotronic Comet Wi-Fi weekly heating schedules."
      });
    }
  } catch (e) {
    console.error("Failed to register comet-wifi-card in customCards:", e);
  }
}
