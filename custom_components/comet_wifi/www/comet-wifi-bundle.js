if (!customElements.get("comet-wifi-card-editor")) {

  const SCHEDULE_EDITOR_SCHEMA = [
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
      this._form.schema = SCHEDULE_EDITOR_SCHEMA;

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

  const DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
  const MAX_SETPOINTS = 9;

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
      DAYS.forEach(day => {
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

    _setDirty() {
      if (!this._dirty) {
        this._dirty = true;
        const el = this.querySelector("#dirty-indicator");
        if (el) el.style.display = "inline";
      }
    }

    _clearDirty() {
      this._dirty = false;
      const el = this.querySelector("#dirty-indicator");
      if (el) el.style.display = "none";
    }

    _dayLabel(day) {
      return day.charAt(0).toUpperCase() + day.slice(1, 3);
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
        this._dirty = false;
        this._selectedDay = "monday";
        this._schedules = this._extractSchedules(stateObj);
        this._applyDays = new Set(["monday"]);
        this._render();
      } else if (!this._dirty) {
        this._updateFromState(stateObj);
      }
    }

    _render() {
      const cardTitle = this.config.name || "Comet Wi-Fi Schedule";
      const count = this._applyDays.size;
      const saveLabel = count === 1 ? "Save" : `Save to ${count} days`;

      this.innerHTML = `
        <style>
          .comet-card { padding: 16px; border-radius: var(--ha-card-border-radius, 12px); background: var(--ha-card-background, var(--card-background-color, #ffffff)); box-shadow: var(--ha-card-box-shadow, none); border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--divider-color, #e0e0e0)); }
          .header { font-size: 18px; font-weight: 500; margin-bottom: 12px; color: var(--primary-text-color, #212121); display: flex; justify-content: space-between; align-items: center; }
          .dirty-badge { font-size: 12px; font-weight: 600; color: var(--error-color, #db4437); display: none; }
          .tabs { display: flex; overflow-x: auto; gap: 6px; margin-bottom: 12px; border-bottom: 1px solid var(--divider-color, #e0e0e0); padding-bottom: 8px; scrollbar-width: none; }
          .tabs::-webkit-scrollbar { display: none; }
          .tab { cursor: pointer; padding: 6px 12px; font-size: 13px; font-weight: 500; color: var(--secondary-text-color, #727272); border-radius: 6px; background: transparent; border: none; transition: all 0.2s; white-space: nowrap; }
          .tab.active { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #ffffff); }
          .section-label { font-size: 12px; font-weight: 500; color: var(--secondary-text-color, #727272); margin-bottom: 8px; text-transform: uppercase; letter-spacing: 0.5px; }
          .setpoint-list { margin-bottom: 12px; }
          .setpoint-row { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; padding: 10px; background: var(--secondary-background-color, #f5f5f5); border: 1px solid var(--divider-color, #e0e0e0); border-radius: 8px; }
          .field-group { display: flex; align-items: center; gap: 4px; }
          .field-label { font-size: 11px; color: var(--secondary-text-color, #727272); white-space: nowrap; }
          input.setpoint-input { padding: 5px 6px; border-radius: 4px; border: 1px solid var(--divider-color, #e0e0e0); background: var(--card-background-color, #ffffff); color: var(--primary-text-color, #212121); font-size: 13px; width: 70px; }
          input.temp-input { width: 65px; }
          .btn { cursor: pointer; padding: 6px 12px; border-radius: 6px; font-weight: 500; font-size: 12px; border: none; transition: background-color 0.2s, opacity 0.2s; }
          .btn:disabled { opacity: 0.5; cursor: not-allowed; }
          .btn-primary { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #ffffff); }
          .btn-danger { background: var(--error-color, #db4437); color: var(--text-primary-color, #ffffff); }
          .btn-sm { padding: 4px 8px; font-size: 14px; line-height: 1; }
          .btn-outline { background: transparent; border: 1px solid var(--divider-color, #e0e0e0); color: var(--primary-text-color, #212121); }
          .btn-add { background: var(--secondary-background-color, #f5f5f5); color: var(--primary-color, #03a9f4); border: 1px dashed var(--primary-color, #03a9f4); width: 100%; text-align: center; margin-bottom: 12px; }
          .apply-row { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-bottom: 12px; padding: 10px; background: var(--secondary-background-color, #f5f5f5); border-radius: 8px; }
          .apply-label { font-size: 12px; font-weight: 500; color: var(--secondary-text-color, #727272); margin-right: 6px; }
          .day-pill { display: inline-flex; align-items: center; gap: 4px; font-size: 11px; cursor: pointer; padding: 4px 8px; border-radius: 12px; border: 1px solid var(--divider-color, #e0e0e0); background: var(--card-background-color, #ffffff); color: var(--primary-text-color, #212121); user-select: none; transition: all 0.15s; }
          .day-pill.active { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #ffffff); border-color: var(--primary-color, #03a9f4); }
          .day-pill.current { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 1px; }
          .day-pill input { display: none; }
          .footer { display: flex; justify-content: flex-end; align-items: center; gap: 8px; }
          .status-message { font-size: 12px; font-weight: 500; display: none; margin-right: auto; }
          .status-success { color: var(--success-color, #4caf50); }
          .status-error { color: var(--error-color, #db4437); }
          .empty-state { text-align: center; color: var(--secondary-text-color, #727272); padding: 20px; font-size: 13px; }
        </style>
        <div class="comet-card">
          <div class="header">
            <span>${cardTitle}</span>
            <span class="dirty-badge" id="dirty-indicator">● Unsaved</span>
          </div>

          <div class="tabs">
            ${DAYS.map(d => `<button class="tab ${d === this._selectedDay ? "active" : ""}" data-day="${d}">${this._dayLabel(d)}</button>`).join("")}
          </div>

          <div class="section-label">Setpoints for ${this._dayLabel(this._selectedDay)} (max ${MAX_SETPOINTS})</div>
          <div class="setpoint-list" id="setpoints-container"></div>
          <button class="btn btn-add" id="btn-add-setpoint" ${(this._schedules[this._selectedDay] || []).length >= MAX_SETPOINTS ? "disabled" : ""}>+ Add Setpoint</button>

          <div class="section-label" style="margin-top: 16px;">Apply to days</div>
          <div class="apply-row" id="apply-row">
            <span class="apply-label">Save to:</span>
            ${DAYS.map(d => `
              <label class="day-pill ${this._applyDays.has(d) ? "active" : ""} ${d === this._selectedDay ? "current" : ""}" data-day="${d}">
                <input type="checkbox" data-day="${d}" ${this._applyDays.has(d) ? "checked" : ""} ${d === this._selectedDay ? "disabled" : ""}>
                ${this._dayLabel(d)}
              </label>
            `).join("")}
          </div>

          <div class="footer">
            <span class="status-message" id="status-text"></span>
            <button class="btn btn-outline" id="btn-reset">↺ Reset</button>
            <button class="btn btn-primary" id="btn-save">${saveLabel}</button>
          </div>
        </div>
      `;

      this._renderSetpoints();
      this._bindEvents();
    }

    _renderSetpoints() {
      const day = this._selectedDay;
      const container = this.querySelector("#setpoints-container");
      const setpoints = this._schedules[day] || [];
      const addBtn = this.querySelector("#btn-add-setpoint");
      addBtn.disabled = setpoints.length >= MAX_SETPOINTS;

      if (setpoints.length === 0) {
        container.innerHTML = `<div class="empty-state">No setpoints for ${this._dayLabel(day)}. Add one below.</div>`;
        return;
      }

      container.innerHTML = setpoints.map((sp, i) => `
        <div class="setpoint-row">
          <div class="field-group">
            <span class="field-label">Time</span>
            <input type="time" class="setpoint-input time-input" data-index="${i}" value="${sp.time}">
          </div>
          <div class="field-group">
            <span class="field-label">°C</span>
            <input type="number" class="setpoint-input temp-input" data-index="${i}" min="7.5" max="28.5" step="0.5" value="${sp.temperature}">
          </div>
          <button class="btn btn-danger btn-sm btn-delete" data-index="${i}" title="Delete">×</button>
        </div>
      `).join("");

      container.querySelectorAll(".time-input").forEach(inp => {
        inp.addEventListener("change", (e) => {
          const idx = parseInt(e.target.dataset.index);
          this._schedules[day][idx].time = e.target.value;
          this._setDirty();
        });
      });
      container.querySelectorAll(".temp-input").forEach(inp => {
        inp.addEventListener("change", (e) => {
          const idx = parseInt(e.target.dataset.index);
          this._schedules[day][idx].temperature = parseFloat(e.target.value);
          this._setDirty();
        });
      });
      container.querySelectorAll(".btn-delete").forEach(btn => {
        btn.addEventListener("click", (e) => {
          const idx = parseInt(e.target.dataset.index);
          this._schedules[day].splice(idx, 1);
          this._setDirty();
          this._renderSetpoints();
        });
      });
    }

    _updateSaveButton() {
      const saveBtn = this.querySelector("#btn-save");
      if (!saveBtn) return;
      const count = this._applyDays.size;
      saveBtn.textContent = count === 1 ? "Save" : `Save to ${count} days`;
    }

    _updatePills() {
      this.querySelectorAll("#apply-row .day-pill").forEach(pill => {
        const day = pill.dataset.day;
        const checked = this._applyDays.has(day);
        pill.classList.toggle("active", checked);
        const cb = pill.querySelector("input[type=checkbox]");
        if (cb) cb.checked = checked;
      });
      this._updateSaveButton();
    }

    _renderApplyRow() {
      const row = this.querySelector("#apply-row");
      if (!row) return;
      row.querySelectorAll(".day-pill").forEach(pill => {
        const day = pill.dataset.day;
        const checked = this._applyDays.has(day);
        pill.classList.toggle("active", checked);
        const cb = pill.querySelector("input[type=checkbox]");
        if (cb) cb.checked = checked;
      });
      this._updateSaveButton();
    }

    _bindEvents() {
      this.querySelectorAll(".tab").forEach(tab => {
        tab.addEventListener("click", (e) => {
          const day = e.currentTarget.dataset.day;
          if (day === this._selectedDay) return;
          if (this._dirty && !confirm("Discard unsaved changes?")) return;
          this.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
          e.currentTarget.classList.add("active");
          this._selectedDay = day;
          this._applyDays = new Set([day]);
          this._clearDirty();
          this._renderSetpoints();
          this._renderApplyRow();
        });
      });

      this.querySelectorAll("#apply-row input[type=checkbox]").forEach(cb => {
        cb.addEventListener("change", (e) => {
          const day = e.target.dataset.day;
          if (day === this._selectedDay) return;
          if (e.target.checked) {
            this._applyDays.add(day);
          } else {
            this._applyDays.delete(day);
          }
          this._updatePills();
        });
      });

      this.querySelector("#btn-add-setpoint").addEventListener("click", () => {
        const day = this._selectedDay;
        if ((this._schedules[day] || []).length >= MAX_SETPOINTS) return;
        this._schedules[day].push({ time: "12:00", temperature: 20.0 });
        this._setDirty();
        this._renderSetpoints();
      });

      this.querySelector("#btn-save").addEventListener("click", () => this._saveSchedule());

      this.querySelector("#btn-reset").addEventListener("click", () => {
        const stateObj = this._hass?.states[this.config.entity];
        if (!stateObj) return;
        this._schedules = this._extractSchedules(stateObj);
        this._clearDirty();
        this._renderSetpoints();
        this._showStatus("Reset to saved state.", false, true);
      });
    }

    async _saveSchedule() {
      const days = Array.from(this._applyDays);
      if (days.length === 0) {
        this._showStatus("Select at least one day to save to.", true);
        return;
      }

      const setpoints = this._schedules[this._selectedDay].map(s => ({
        time: s.time.length === 5 ? `${s.time}:00` : s.time,
        temperature: parseFloat(s.temperature),
      }));

      if (setpoints.length === 0) {
        this._showStatus("Add at least one setpoint.", true);
        return;
      }

      this._showStatus("Saving...");
      const saveBtn = this.querySelector("#btn-save");
      const resetBtn = this.querySelector("#btn-reset");
      saveBtn.disabled = true;
      resetBtn.disabled = true;

      try {
        await this._hass.callService("comet_wifi", "set_schedule", {
          entity_id: this.config.entity,
          days: days,
          setpoints: setpoints,
        });
        this._clearDirty();
        this._showStatus(`Saved to ${days.length === 1 ? this._dayLabel(days[0]) : days.length + " days"}!`, false, true);
        this._applyDays = new Set([this._selectedDay]);
        this._updatePills();
      } catch (err) {
        this._showStatus(`Error: ${err.message}`, true);
      } finally {
        saveBtn.disabled = false;
        resetBtn.disabled = false;
      }
    }

    _showStatus(message, isError = false, isSuccess = false) {
      const el = this.querySelector("#status-text");
      if (!el) return;
      el.textContent = message;
      el.className = "status-message";
      if (isError) el.classList.add("status-error");
      if (isSuccess) el.classList.add("status-success");
      el.style.display = "inline";
      if (isSuccess || isError) {
        setTimeout(() => { el.style.display = "none"; }, 4000);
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
}

if (!customElements.get("comet-wifi-holiday-card-editor")) {

  const HOLIDAY_EDITOR_SCHEMA = [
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
      this._form.schema = HOLIDAY_EDITOR_SCHEMA;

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

      if (climateEntity && stateObj) {
        console.log("[holiday] climate entity:", climateEntity);
        console.log("[holiday] stateObj attributes:", JSON.stringify(stateObj.attributes, null, 2));
        console.log("[holiday] holiday_entity attr:", holidayAttr);
        const holidayStates = Object.entries(hass.states).filter(([eid]) =>
          eid.toLowerCase().includes("holiday")
        ).map(([eid, s]) => `${eid}: state=${s.state} attrs=${JSON.stringify(s.attributes)}`);
        console.log("[holiday] holiday-related states:", holidayStates);
      } else {
        console.log("[holiday] climate entity not found:", climateEntity, !!stateObj);
      }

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
}

window.customCards = window.customCards || [];
try {
  if (!window.customCards.some(c => c.type === "comet-wifi-card")) {
    window.customCards.push({
      type: "comet-wifi-card",
      name: "Comet Wi-Fi Schedule Card",
      description: "A custom card to manage Eurotronic Comet Wi-Fi weekly heating schedules.",
    });
  }
} catch (e) {
  console.error("Failed to register comet-wifi-card in customCards:", e);
}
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
