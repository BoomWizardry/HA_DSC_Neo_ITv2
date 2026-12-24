// Optional Lovelace card. The PIN lives only in the dialog and this request.
class DscBypassCard extends HTMLElement {
  constructor() {
    super();
    const root = this.attachShadow({mode: "open"});
    root.innerHTML = `
      <style>
        ha-card, dialog { color:var(--primary-text-color); padding:18px }
        header { font-size:1.1rem; font-weight:500; margin-bottom:6px }
        small { color:var(--secondary-text-color); display:block }
        button,input { font:inherit; min-height:44px; border-radius:12px; box-sizing:border-box }
        button { cursor:pointer; padding:0 16px; border:0; background:var(--primary-color);
          color:var(--text-primary-color); margin-top:12px }
        button:disabled { opacity:.5; cursor:default }
        dialog { border:0; border-radius:18px; width:min(320px,80vw);
          background:var(--card-background-color,#fff) }
        dialog::backdrop { background:#0008 }
        input { width:100%; margin-top:12px; padding:8px; text-align:center;
          background:transparent; color:inherit; border:1px solid var(--secondary-text-color);
          font-size:22px; letter-spacing:.45em }
        footer { display:flex; justify-content:space-between }
        #cancel { color:inherit; background:transparent }
        output { display:block; font-size:.9rem }
        output:not(:empty) { margin-top:8px }
        #dismiss { color:var(--primary-color); background:transparent; margin:0; padding:0 }
      </style>
      <ha-card><header></header><small></small><button id="open" disabled></button>
        <output role="status"></output><button id="dismiss" hidden>Dismiss</button></ha-card>
      <dialog aria-labelledby="title"><form>
        <header id="title"></header><small id="target"></small>
        <input type="password" inputmode="numeric" pattern="[0-9]{4,6}" maxlength="6"
          autocomplete="off" required placeholder="PIN" aria-label="User PIN">
        <footer><button type="button" id="cancel">Cancel</button>
          <button type="submit">Confirm</button></footer>
      </form></dialog>`;
    this.el = selector => root.querySelector(selector);
    this.dialog = this.el("dialog");
    this.input = this.el("input");
    this.el("#dismiss").onclick = () => this.clearNotice();
    this.el("#open").onclick = () => this.request(false);
    this.el("#cancel").onclick = () => this.clear();
    this.dialog.oncancel = () => this.clear();
    this.el("form").onsubmit = event => {
      event.preventDefault();
      this.request(true);
    };
  }
  clear() {
    this.input.value = "";
    this.dialog.close();
  }
  clearNotice() {
    clearTimeout(this.noticeTimer);
    this.confirmed = undefined;
    this.el("output").textContent = "";
    this.el("#dismiss").hidden = true;
  }
  disconnectedCallback() {
    this.clear();
    this.clearNotice();
  }
  setConfig(config) {
    if (!config.entity?.startsWith("binary_sensor.") || !Number.isInteger(config.partition)
        || config.partition < 1 || config.partition > 8) {
      throw new Error("Specify a DSC zone binary sensor and partition number (1–8).");
    }
    this.clear();
    this.config = {entity_id:config.entity, partition:config.partition};
    this.clearNotice();
    this.update();
  }
  set hass(value) { this.ha = value; this.update(); }
  update() {
    if (!this.ha || !this.config) return;
    const zone = this.ha.states[this.config.entity_id];
    const current = zone?.attributes.is_bypassed;
    const valid = ["on","off"].includes(zone?.state) && typeof current === "boolean";
    if (this.dialog.open && (!valid || current !== this.current)) this.clear();
    // The WebSocket result can arrive before HA publishes the new state.
    if (this.confirmed !== undefined) {
      if (!valid || (current !== this.current && current !== this.confirmed)) {
        this.clearNotice();
      } else if (current === this.confirmed) {
        this.el("output").textContent = current ? "Bypass confirmed." : "Removal confirmed.";
      }
    }
    this.current = valid ? current : null;
    this.el("header").textContent = zone?.attributes.friendly_name || this.config.entity_id;
    this.el("small").textContent = "Partition " + this.config.partition + " · " +
      (!valid ? "Unavailable" : current ? "Bypassed" : "Not bypassed");
    this.el("#open").disabled = this.busy || !valid || !this.ha.user?.is_admin;
    this.el("#open").textContent = this.busy ? "Checking…" : current ? "Remove bypass" : "Bypass zone";
  }
  async request(submit) {
    if (this.busy || this.current === null || (submit && !this.dialog.open)) return;
    const config = this.config;
    const before = this.current;
    const payload = {type:"dsc_neo_itv2/zone_bypass", ...config, bypass:!before};
    if (submit) {
      payload.code = this.input.value;
      this.clear();
    }
    const output = this.el("output");
    this.clearNotice();
    this.busy = true;
    this.update();
    try {
      const result = await this.ha.callWS(payload);
      if (config !== this.config || !this.isConnected) return;
      if (submit) {
        this.confirmed = result.bypassed;
        this.noticeTimer = setTimeout(() => this.clearNotice(), 3000);
      } else if (this.current === before) {
        this.el("#title").textContent = before ? "Remove bypass?" : "Bypass zone?";
        this.el("#target").textContent = this.el("header").textContent +
          " · Zone " + result.zone + " · Partition " + config.partition;
        this.dialog.showModal();
        this.input.focus();
      }
    } catch (error) {
      if (config !== this.config || !this.isConnected) return;
      this.el("#dismiss").hidden = false;
      output.textContent = ({
        debug_logging:"Turn off DSC and WebSocket debug logging first.",
        invalid_zone:"Check zone type and partition assignment.",
        invalid_code:"Enter 4 to 6 digits.",
        invalid_target:"Select an enabled DSC zone.",
        unavailable:"DSC panel unavailable."
      })[error?.code] || "Change unconfirmed. Check the keypad and user permissions.";
    } finally {
      delete payload.code;
      this.busy = false;
      this.update();
    }
  }
  getCardSize() { return 3; }
}
if (!customElements.get("dsc-bypass-card")) customElements.define("dsc-bypass-card", DscBypassCard);
