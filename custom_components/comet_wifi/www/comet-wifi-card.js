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
        groups: [
          { id: "weekdays", name: "Weekdays", days: ["monday", "tuesday", "wednesday", "thursday", "friday"], setpoints: [] },
          { id: "weekend", name: "Weekend", days: ["saturday", "sunday"], setpoints: [] },
        ],
      };
    }

    static _defaultGroups() {
      return [
        { id: "weekdays", name: "Weekdays", days: ["monday", "tuesday", "wednesday", "thursday", "friday"], setpoints: [] },
        { id: "weekend", name: "Weekend", days: ["saturday", "sunday"], setpoints: [] },
      ];
    }

    setConfig(config) {
      if (!config.entity) {
        throw new Error("You must define an entity.");
      }
      this.config = { ...config };
      if (!this.config.groups || this.config.groups.length === 0) {
        this.config.groups = CometWifiCard._defaultGroups();
      }
    }

    _getActiveGroup() {
      return this.config.groups.find(g => g.id === this._activeGroupId) || this.config.groups[0];
    }

    _loadSetpointsFromState(stateObj) {
      this.config.groups.forEach(group => {
        if (group.days.length === 0) return;
        const firstDay = group.days[0];
        const raw = stateObj.attributes[`schedule_${firstDay}`];
        group.setpoints = raw ? JSON.parse(JSON.stringify(raw)) : [];
      });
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
        this._activeGroupId = this.config.groups[0]?.id;
        this._loadSetpointsFromState(stateObj);
        this._render();
      } else if (!this._dirty) {
        this._updateFromState(stateObj);
      }
    }

    _updateFromState(stateObj) {
      const groupsChanged = this.config.groups.some(group => {
        if (group.days.length === 0) return false;
        const firstDay = group.days[0];
        const raw = stateObj.attributes[`schedule_${firstDay}`];
        const fresh = raw ? JSON.parse(JSON.stringify(raw)) : [];
        return JSON.stringify(fresh) !== JSON.stringify(group.setpoints);
      });

      if (groupsChanged) {
        this._loadSetpointsFromState(stateObj);
        this._renderSetpoints();
      }
    }

    _escapeHtml(str) {
      const d = document.createElement("div");
      d.textContent = str;
      return d.innerHTML;
    }

    _render() {
      const cardTitle = this.config.name || "Comet Wi-Fi Schedule";
      const group = this._getActiveGroup();
      const allDays = DAYS.map(d => d.charAt(0).toUpperCase() + d.slice(1));

      this.innerHTML = `
        <style>
          .comet-card { padding: 16px; border-radius: var(--ha-card-border-radius, 12px); background: var(--ha-card-background, var(--card-background-color, #ffffff)); box-shadow: var(--ha-card-box-shadow, none); border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--divider-color, #e0e0e0)); }
          .header { font-size: 18px; font-weight: 500; margin-bottom: 12px; color: var(--primary-text-color, #212121); display: flex; justify-content: space-between; align-items: center; }
          .dirty-badge { font-size: 12px; font-weight: 600; color: var(--error-color, #db4437); display: none; }
          .group-bar { display: flex; gap: 6px; align-items: center; margin-bottom: 12px; }
          .group-bar select { flex: 1; padding: 6px 8px; border-radius: 4px; border: 1px solid var(--divider-color, #e0e0e0); background: var(--card-background-color, #ffffff); color: var(--primary-text-color, #212121); font-size: 14px; }
          .group-name-row { margin-bottom: 12px; }
          .group-name-input { width: 100%; padding: 6px 8px; border-radius: 4px; border: 1px solid var(--divider-color, #e0e0e0); background: var(--card-background-color, #ffffff); color: var(--primary-text-color, #212121); font-size: 13px; box-sizing: border-box; }
          .day-grid { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
          .day-check { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; cursor: pointer; padding: 4px 8px; border-radius: 4px; border: 1px solid var(--divider-color, #e0e0e0); background: var(--secondary-background-color, #f5f5f5); color: var(--primary-text-color, #212121); user-select: none; }
          .day-check input { margin: 0; cursor: pointer; }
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

          <div class="group-bar">
            <select id="group-select">${this.config.groups.map(g => `<option value="${g.id}" ${g.id === this._activeGroupId ? "selected" : ""}>${this._escapeHtml(g.name)}</option>`).join("")}</select>
            <button class="btn btn-sm btn-outline" id="btn-add-group" title="Add group">+</button>
            <button class="btn btn-sm btn-danger" id="btn-delete-group" title="Delete group" ${this.config.groups.length <= 1 ? "disabled" : ""}>−</button>
          </div>

          <div class="group-name-row">
            <input type="text" id="group-name-input" class="group-name-input" value="${this._escapeHtml(group.name)}" placeholder="Group name">
          </div>

          <div class="section-label">Assigned Days</div>
          <div class="day-grid" id="day-grid">
            ${DAYS.map((d, i) => `
              <label class="day-check"><input type="checkbox" data-day="${d}" ${group.days.includes(d) ? "checked" : ""}> ${allDays[i]}</label>
            `).join("")}
          </div>

          <div class="section-label" style="margin-top: 16px;">Setpoints (max ${MAX_SETPOINTS})</div>
          <div class="setpoint-list" id="setpoints-container"></div>
          <button class="btn btn-add" id="btn-add-setpoint" ${group.setpoints.length >= MAX_SETPOINTS ? "disabled" : ""}>+ Add Setpoint</button>

          <div class="footer">
            <span class="status-message" id="status-text"></span>
            <button class="btn btn-outline" id="btn-reset">↺ Reset</button>
            <button class="btn btn-primary" id="btn-save">Save Group</button>
          </div>
        </div>
      `;

      this._renderSetpoints();
      this._bindEvents();
    }

    _renderSetpoints() {
      const group = this._getActiveGroup();
      const container = this.querySelector("#setpoints-container");
      const addBtn = this.querySelector("#btn-add-setpoint");
      addBtn.disabled = group.setpoints.length >= MAX_SETPOINTS;

      if (group.setpoints.length === 0) {
        container.innerHTML = `<div class="empty-state">No setpoints for this group. Add one below.</div>`;
        return;
      }

      container.innerHTML = group.setpoints.map((sp, i) => `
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
          group.setpoints[idx].time = e.target.value;
          this._setDirty();
        });
      });
      container.querySelectorAll(".temp-input").forEach(inp => {
        inp.addEventListener("change", (e) => {
          const idx = parseInt(e.target.dataset.index);
          group.setpoints[idx].temperature = parseFloat(e.target.value);
          this._setDirty();
        });
      });
      container.querySelectorAll(".btn-delete").forEach(btn => {
        btn.addEventListener("click", (e) => {
          const idx = parseInt(e.target.dataset.index);
          group.setpoints.splice(idx, 1);
          this._setDirty();
          this._renderSetpoints();
        });
      });
    }

    _bindEvents() {
      this.querySelector("#group-select").addEventListener("change", (e) => {
        this._switchGroup(e.target.value);
      });

      this.querySelector("#btn-add-group").addEventListener("click", () => this._addGroup());

      this.querySelector("#btn-delete-group").addEventListener("click", () => this._deleteGroup());

      this.querySelector("#group-name-input").addEventListener("input", (e) => {
        this._getActiveGroup().name = e.target.value;
        this._updateGroupSelectLabel();
        this._setDirty();
      });

      this.querySelectorAll("#day-grid input[type=checkbox]").forEach(cb => {
        cb.addEventListener("change", (e) => {
          const group = this._getActiveGroup();
          const day = e.target.dataset.day;
          if (e.target.checked) {
            if (!group.days.includes(day)) group.days.push(day);
          } else {
            group.days = group.days.filter(d => d !== day);
          }
          this._setDirty();
        });
      });

      this.querySelector("#btn-add-setpoint").addEventListener("click", () => {
        const group = this._getActiveGroup();
        if (group.setpoints.length >= MAX_SETPOINTS) return;
        group.setpoints.push({ time: "12:00", temperature: 20.0 });
        this._setDirty();
        this._renderSetpoints();
      });

      this.querySelector("#btn-save").addEventListener("click", () => this._saveSchedule());

      this.querySelector("#btn-reset").addEventListener("click", () => {
        const stateObj = this._hass?.states[this.config.entity];
        if (!stateObj) return;
        this._loadSetpointsFromState(stateObj);
        this._clearDirty();
        this._renderSetpoints();
        this._showStatus("Reset to saved state.", false, true);
      });
    }

    _switchGroup(groupId) {
      if (this._dirty) {
        if (!confirm("Switch group? Unsaved changes will be lost.")) {
          this.querySelector("#group-select").value = this._activeGroupId;
          return;
        }
        this._clearDirty();
      }
      this._activeGroupId = groupId;
      this._renderGroupContent();
    }

    _renderGroupContent() {
      const group = this._getActiveGroup();
      const nameInput = this.querySelector("#group-name-input");
      if (nameInput) nameInput.value = group.name;
      this.querySelectorAll("#day-grid input[type=checkbox]").forEach(cb => {
        cb.checked = group.days.includes(cb.dataset.day);
      });
      this.querySelector("#group-select").value = group.id;
      const delBtn = this.querySelector("#btn-delete-group");
      if (delBtn) delBtn.disabled = this.config.groups.length <= 1;
      const addBtn = this.querySelector("#btn-add-setpoint");
      if (addBtn) addBtn.disabled = group.setpoints.length >= MAX_SETPOINTS;
      this._renderSetpoints();
    }

    _addGroup() {
      const id = "group_" + Date.now();
      const name = "Group " + (this.config.groups.length + 1);
      this.config.groups.push({ id, name, days: [], setpoints: [] });
      this._activeGroupId = id;
      this._render();
      this._setDirty();
    }

    _deleteGroup() {
      if (this.config.groups.length <= 1) return;
      if (!confirm(`Delete group "${this._getActiveGroup().name}"?`)) return;
      this.config.groups = this.config.groups.filter(g => g.id !== this._activeGroupId);
      this._activeGroupId = this.config.groups[0].id;
      this._render();
      this._setDirty();
    }

    _updateGroupSelectLabel() {
      const select = this.querySelector("#group-select");
      const group = this._getActiveGroup();
      const option = select.querySelector(`option[value="${group.id}"]`);
      if (option) option.textContent = group.name;
    }

    async _saveSchedule() {
      const group = this._getActiveGroup();
      if (group.days.length === 0) {
        this._showStatus("Select at least one day for this group.", true);
        return;
      }

      const setpoints = group.setpoints.map(s => ({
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
          days: group.days,
          setpoints: setpoints,
        });
        this._clearDirty();
        this._showStatus("Saved successfully!", false, true);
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

  window.customCards = window.customCards || [];
  try {
    if (!window.customCards.some(c => c.type === "comet-wifi-card")) {
      window.customCards.push({
        type: "comet-wifi-card",
        name: "Comet Wi-Fi Schedule Card",
        preview: true,
        description: "A custom card to manage Eurotronic Comet Wi-Fi heating schedules with day groups.",
      });
    }
  } catch (e) {
    console.error("Failed to register comet-wifi-card in customCards:", e);
  }
}
