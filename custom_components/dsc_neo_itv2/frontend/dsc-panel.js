// DSC Panel sidebar page (E7 phase 1c). Read-only: nothing is written to the panel.
// Plain web component (no build step); talks to the integration over the
// websocket commands in panel.py. The installer code is sent once to start a
// session and is not kept in the page.

const WS = "dsc_neo_itv2/panel/";
// Revealed codes clear themselves after this long (never stored anywhere).
const CODES_SHOW_MS = 120000;
// Read in a user menu with the master code: own form on their tab, never queued.
const MASTER_AREAS = ["users", "user_schedules"];

const TAB_ICONS = {
  codes: "mdi:key-variant",
  zones: "mdi:door",
  keypads: "mdi:dialpad",
  times: "mdi:timer-outline",
  communicator: "mdi:access-point-network",
  snapshots: "mdi:content-save-outline",
  status: "mdi:information-outline",
};

// Differences between two snapshots (same shape as the saved JSON). Returns
// one row per setting whose value differs, plus items present on one side
// only. Pure function: also used by the tests.
function diffSnapshots(before, after) {
  const rows = [];
  const areas = [...new Set([...Object.keys(before.areas || {}), ...Object.keys(after.areas || {})])];
  for (const area of areas) {
    const a = before.areas?.[area] || { items: {} };
    const b = after.areas?.[area] || { items: {} };
    const areaTitle = b.title || a.title || area;
    const items = [...new Set([...Object.keys(a.items || {}), ...Object.keys(b.items || {})])]
      .sort((x, y) => Number(x) - Number(y));
    for (const item of items) {
      const ia = a.items?.[item];
      const ib = b.items?.[item];
      const itemTitle = ib?.title || ia?.title || item;
      if (!ia || !ib) {
        rows.push({ area: areaTitle, item: itemTitle, setting: "(whole item)",
          from: ia ? "present" : "not present", to: ib ? "present" : "not present" });
        continue;
      }
      const keys = [...new Set([...Object.keys(ia.settings || {}), ...Object.keys(ib.settings || {})])];
      // A setting hidden in either snapshot is not compared:
      // older snapshots still have it.
      const hiddenKeys = new Set([...(ia.hidden || []), ...(ib.hidden || [])]);
      for (const key of keys) {
        if (hiddenKeys.has(key)) continue;
        const sa = ia.settings?.[key];
        const sb = ib.settings?.[key];
        const va = sa ? JSON.stringify(sa.value ?? null) : "null";
        const vb = sb ? JSON.stringify(sb.value ?? null) : "null";
        if (va === vb) continue;
        rows.push({ area: areaTitle, item: itemTitle, setting: sb?.title || sa?.title || key,
          from: sa ? (sa.text ?? va) : "not read", to: sb ? (sb.text ?? vb) : "not read" });
      }
    }
  }
  return rows;
}
if (typeof window !== "undefined") window.__dscDiffSnapshots = diffSnapshots;

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const sameValue = (a, b) =>
  Array.isArray(a) && Array.isArray(b)
    ? [...a].sort((x, y) => x - y).join() === [...b].sort((x, y) => x - y).join()
    : a === b;

const STYLE = `
:host{display:block;min-height:100vh;background:var(--primary-background-color);color:var(--primary-text-color);font-family:var(--paper-font-body1_-_font-family,Roboto,sans-serif)}
.top{display:flex;flex-wrap:wrap;align-items:center;gap:12px;min-height:56px;padding:4px 16px;box-sizing:border-box;background:var(--app-header-background-color,var(--sidebar-background-color));color:var(--app-header-text-color,var(--primary-text-color));border-bottom:1px solid var(--divider-color)}
.top h1{margin:0;font-size:20px;font-weight:400;flex-grow:1}
.dot{display:inline-block;width:10px;height:10px;border-radius:5px;margin-right:6px}
.pill{padding:4px 12px;border-radius:14px;font-size:13px;font-weight:500}
.muted{color:var(--secondary-text-color);font-size:13px}
.btn{display:inline-flex;align-items:center;gap:8px;min-height:40px;padding:0 16px;border-radius:20px;border:1px solid var(--divider-color);background:var(--card-background-color);color:var(--primary-text-color);font:inherit;font-size:14px;font-weight:500;cursor:pointer}
.btn.pri{background:var(--primary-color);border-color:var(--primary-color);color:var(--text-primary-color,#fff)}
.btn.ghost{background:none;border-color:transparent;color:var(--primary-color)}
.btn:disabled,.chip:disabled,select:disabled,input:disabled{opacity:.5;cursor:not-allowed}
.banner{margin:16px 24px 0;padding:12px 16px;border-radius:10px;font-size:14px}
.info{background:rgba(var(--rgb-primary-color,3,169,244),.12)}
.warn{background:rgba(255,152,0,.15);color:var(--primary-text-color)}
.err{background:rgba(219,68,55,.15)}
.body{display:flex;flex-wrap:wrap;gap:24px;padding:20px 24px 24px;align-items:flex-start}
.tabs{flex:1 1 200px;max-width:230px;position:sticky;top:16px;display:flex;flex-direction:column;gap:4px}
.tab{display:flex;align-items:center;gap:14px;width:100%;min-height:44px;padding:0 14px;box-sizing:border-box;border:0;border-radius:8px;background:none;color:var(--primary-text-color);font:inherit;font-size:14px;text-align:left;cursor:pointer}
.tab:hover{background:var(--secondary-background-color)}
.tab.on{background:rgba(var(--rgb-primary-color,3,169,244),.16);color:var(--primary-color)}
.tab span.grow{flex-grow:1}
.content{flex:999 1 420px;min-width:0;display:flex;flex-direction:column;gap:16px}
.head{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap}
.head h2{margin:0;font-size:18px;font-weight:500}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:12px}
.grid.wide{grid-template-columns:repeat(auto-fill,minmax(260px,1fr))}
.card{display:flex;flex-direction:column;gap:10px;padding:16px;border-radius:12px;border:2px solid var(--divider-color);background:var(--card-background-color);color:var(--primary-text-color);font:inherit;text-align:left;min-height:120px;box-sizing:border-box}
button.card{cursor:pointer}
.card.sel{border-color:var(--primary-color)}
.card.chg{border-color:var(--warning-color,#ffa600)}
.card.sel.chg{border-color:var(--primary-color);box-shadow:0 0 0 2px var(--warning-color,#ffa600)}
.ico{width:40px;height:40px;border-radius:20px;background:var(--secondary-background-color);color:var(--primary-color);display:flex;align-items:center;justify-content:center}
.tag{font-size:12px;padding:3px 8px;border-radius:10px;background:var(--secondary-background-color);color:var(--secondary-text-color)}
.changed{font-size:11px;font-weight:700;color:var(--warning-color,#ffa600)}
.detail{flex:1 1 320px;max-width:400px;position:sticky;top:16px;max-height:calc(100vh - 170px);overflow-y:auto;background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:16px;padding:20px;box-sizing:border-box;display:flex;flex-direction:column;gap:18px}
.field{display:flex;flex-direction:column;gap:6px;font-size:13px;color:var(--secondary-text-color)}
.field .t{color:var(--primary-text-color);font-size:14px}
.was{color:var(--warning-color,#ffa600);font-size:12px}
.raw{font-size:11px;color:var(--secondary-text-color);font-family:monospace}
select,input{min-height:44px;padding:8px 12px;box-sizing:border-box;border-radius:8px;border:1px solid var(--divider-color);background:var(--secondary-background-color);color:var(--primary-text-color);font:inherit;font-size:14px;width:100%}
select.chg,input.chg{border-color:var(--warning-color,#ffa600)}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{display:inline-flex;align-items:center;min-height:36px;padding:0 12px;border-radius:18px;border:1px solid var(--divider-color);background:var(--secondary-background-color);color:var(--secondary-text-color);font:inherit;font-size:13px;cursor:pointer}
.chip.on{background:rgba(var(--rgb-primary-color,3,169,244),.18);border-color:var(--primary-color);color:var(--primary-text-color)}
.chip.chg{box-shadow:0 0 0 2px var(--warning-color,#ffa600)}
.sep{padding-top:14px;border-top:1px solid var(--divider-color);display:flex;flex-direction:column;gap:14px}
.rows{display:flex;flex-direction:column;border-radius:12px;background:var(--card-background-color);border:1px solid var(--divider-color)}
.row{display:flex;flex-wrap:wrap;gap:4px 16px;padding:14px 16px;border-bottom:1px solid var(--divider-color);font-size:14px}
.row:last-child{border-bottom:0}
.bar{position:sticky;bottom:0;background:var(--card-background-color);border-top:1px solid var(--divider-color)}
.bar .line{display:flex;flex-wrap:wrap;align-items:center;gap:12px;padding:12px 24px;min-height:64px;box-sizing:border-box}
.review{padding:16px 24px 4px;display:flex;flex-direction:column;gap:8px;max-height:300px;overflow-y:auto}
.change{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;padding:10px 12px;border-radius:10px;background:var(--secondary-background-color);font-size:14px}
.start{display:flex;justify-content:center;padding:48px 24px}
.start .card{max-width:440px;width:100%;gap:18px;padding:32px;min-height:0}
.wrap{min-height:100vh;display:flex;flex-direction:column}
.wait{display:flex;gap:12px;align-items:flex-start;padding:12px 14px;border-radius:10px;background:rgba(255,152,0,.12);font-size:13px;line-height:1.5}
.spin{flex:0 0 18px;width:18px;height:18px;margin-top:1px;border-radius:50%;border:2px solid var(--divider-color);border-top-color:var(--warning-color,#ffa600);animation:spin 1s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
.spin.sm{flex:0 0 14px;width:14px;height:14px;margin:0;border-top-color:var(--primary-color)}
.spin.md{flex:0 0 20px;width:20px;height:20px;margin:0;border-top-color:var(--primary-color)}
.shimmer{color:transparent!important;min-width:70px;background:linear-gradient(90deg,var(--secondary-background-color) 25%,var(--divider-color) 50%,var(--secondary-background-color) 75%);background-size:200% 100%;animation:shim 1.4s linear infinite}
@keyframes shim{to{background-position:-200% 0}}
.progress{margin:16px 24px 0;padding:14px 16px;border-radius:12px;background:var(--card-background-color);border:1px solid var(--divider-color);display:flex;flex-direction:column;gap:10px}
.steps{display:flex;flex-wrap:wrap;gap:8px 18px;font-size:13px}
.step{display:inline-flex;align-items:center;gap:6px;color:var(--secondary-text-color);background:none;border:0;padding:2px 0;font:inherit;cursor:pointer}
.step:hover{text-decoration:underline}
.step.now{color:var(--primary-text-color);font-weight:500}.step.done{color:var(--primary-text-color)}
.track{height:4px;border-radius:2px;background:var(--secondary-background-color);overflow:hidden}
.track span{display:block;height:100%;background:var(--primary-color);transition:width .4s}
.grow{flex-grow:1}
`;

class DscNeoPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.s = {
      info: null, session: null, code: "", reads: {}, readAt: null, loading: {},
      run: 0, plan: [], done: [], queue: [], readTimes: {}, failed: [],
      snapshots: null, snapFolder: "", saving: false, saved: "",
      cmpA: "", cmpB: "", cmp: null, cmpBusy: false,
      tab: "zones", sel: null, edits: {}, review: false, busy: false, error: "",
    };
    this.shadowRoot.addEventListener("click", (e) => this._onClick(e));
    this.shadowRoot.addEventListener("change", (e) => this._onChange(e));
    this.shadowRoot.addEventListener("input", (e) => {
      if (e.target.id === "code") this.s.code = e.target.value;
      if (e.target.id === "revealCode") this._revealCode = e.target.value;
      if (e.target.id === "revealMaster") this._revealMaster = e.target.value;
      if (e.target.id === "usersMaster") this._usersMaster = e.target.value;
      if (e.target.id === "probeInstaller") this._probeInstaller = e.target.value;
      if (e.target.id === "probeMaster") this._probeMaster = e.target.value;
      // Codes for secure snapshots: kept on the page object only, never in this.s.
      if (e.target.id === "snapInstaller") this._snapInstaller = e.target.value;
      if (e.target.id === "snapMaster") this._snapMaster = e.target.value;
      if (e.target.id === "unlockInstaller") this._unlockInstaller = e.target.value;
      if (e.target.id === "unlockMaster") this._unlockMaster = e.target.value;
    });
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._loadInfo();
    this._menu();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    this._menu();
  }

  set panel(panel) {
    this._panel = panel;
  }

  connectedCallback() {
    this._timer = setInterval(() => this._loadInfo(true), 10000);
    this._onStale = () => this._render();
    window.addEventListener("dsc-neo-panel-stale", this._onStale);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    window.removeEventListener("dsc-neo-panel-stale", this._onStale);
    this._clearCodes(false);
    this._clearUnlocked(false);
    if (this.s.session) this._ws("end", { session_id: this.s.session }).catch(() => {});
    this.s.session = null;
    this.s.run++;
    this.s.queue = [];
  }

  _ws(cmd, data = {}) {
    if (["snapshots", "snapshot_get", "snapshot_delete"].includes(cmd)) {
      data = {...data, entry_id:this.s.info.entry_id};
    }
    return this._hass.callWS({ type: WS + cmd, ...data });
  }

  _menu() {
    const button = this.shadowRoot.querySelector("ha-menu-button");
    if (button && this._hass) {
      button.hass = this._hass;
      button.narrow = this._narrow;
    }
  }

  // ---------------------------------------------------------------- data

  async _trace(action) {
    const target = this.shadowRoot.querySelector("#alarmTrace");
    if (!target || target.ariaBusy === "true") return;
    const entry_id = this.s.info.entry_id;
    target.ariaBusy = "true";
    const buttons = target.querySelectorAll("button");
    buttons.forEach(b => b.disabled = true);
    try {
      const result = await this._ws("trace", {entry_id, action});
      if (!this.isConnected || this.s.info?.entry_id !== entry_id) return;
      if (action === "download") {
        const link = document.createElement("a");
        link.href = URL.createObjectURL(new Blob([JSON.stringify(result)], {type:"application/json"}));
        link.download = "dsc-alarm-trace.json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
        return;
      }
      const {state, count} = result;
      const labels = {idle:"Off", recording:"Recording", stopped:"Stopped",
        limit:"Buffer full", timeout:"Time limit reached", error:"Interrupted"};
      const button = (op, text) => `<button class="btn" data-action="trace" data-op="${op}">${text}</button>`;
      target.innerHTML = `<p>${esc(labels[state])} · ${esc(count)} events</p>
        <div style="display:flex;flex-wrap:wrap;gap:8px">${state === "idle"
          ? button("start", "Start recording") : state === "recording"
          ? button("stop", "Stop recording") : button("download", "Download JSON") + button("clear", "Clear")}</div>`;
    } catch {
      target.innerHTML = 'Trace request failed. <button class="btn" data-action="trace" data-op="status">Refresh</button>';
    } finally {
      target.ariaBusy = "false";
      buttons.forEach(b => b.disabled = false);
    }
  }

  async _loadInfo(poll = false) {
    if (!this._hass) return;
    try {
      const target = this.target || this.s.info?.entry_id;
      const token = this._infoToken = Symbol();
      const info = await this._ws("info", target ? {entry_id:target} : {});
      if (this._infoToken !== token || !this.isConnected) return;
      this.choices = info.panels || [];
      if (!info.entry_id) {
        this._render();
        return;
      }
      const before = this.s.info;
      this.s.info = info;
      const changed = !before || before.armed !== info.armed
        || before.connection_state !== info.connection_state
        || JSON.stringify(before.panels) !== JSON.stringify(info.panels);
      if (!poll || changed) this._render();
      else this._trace("status");
    } catch (err) {
      if (err.code === "not_found" && this.isConnected && (this.target || this.s.info)) {
        this.dispatchEvent(new CustomEvent("select-panel"));
      } else if (!poll) { this.s.error = err.message || String(err); this._render(); }
    }
  }

  async _start() {
    this.s.busy = true; this.s.error = ""; this._render();
    try {
      const res = await this._ws("start", { entry_id: this.s.info.entry_id, code: this.s.code });
      if (!this.isConnected) {
        this._ws("end", { session_id: res.session_id }).catch(() => {});
        return;
      }
      this.s.session = res.session_id;
      this._explicit = new Set();
      this._readErrors = {};
      this.s.failed = [];
      this.s.readTimes = {};
      Object.assign(this.s, { loading: {}, queue: [], plan: [], done: [] });
      this.s.run++;
      this.s.code = "";
      this.s.busy = false;
      this.s.reads = {};
      this._loadSnapshots();
      // Menus are read when opened (user, 2026-12-12): no full read here.
      this._openTab(this.s.tab);
    } catch (err) {
      this.s.busy = false; this.s.error = err.message || String(err); this._render();
    }
  }

  // One run = the areas read in order after Start or Read from panel. Every
  // run has its own number: answers that arrive after the run was replaced
  // or the session ended are thrown away (no stale values from an old run).
  async _readRun(areas) {
    const run = ++this.s.run;
    Object.assign(this.s, { plan: areas, done: [], loading: {}, failed: [], queue: [] });
    this._render();
    for (const area of areas) {
      if (!this.s.session || run !== this.s.run) return;
      await this._readArea(area, run);
      if (run === this.s.run) this.s.done.push(area);
    }
    if (run === this.s.run) { this.s.plan = []; this.s.done = []; this._render(); }
  }

  async _readArea(area, run) {
    const session = this.s.session;
    this.s.loading[area] = true; this._render();
    try {
      const res = await this._ws("read", { session_id: session, area });
      if (run !== this.s.run || session !== this.s.session) return;
      this.s.reads[area] = res.items;
      this.s.readTimes[area] = new Date(res.read_at);
      delete this._readErrors[area];
      this.s.failed = this.s.failed.filter((a) => a !== area);
      // Users / Modules: the panel tells which items exist (item list).
      if (res.item_list) {
        const a = this._area(area);
        if (a) a.items = res.item_list;
        // Enrolled keypads ([900][001]-[016]) decide the Keypads cards.
        const keypads = this._area("keypads");
        if (area === "modules" && keypads) {
          const found = res.item_list.filter((m) => m.item >= 1 && m.item <= 16)
            .map((m) => ({ item: m.item, title: `Keypad ${m.item}` }));
          if (found.length) keypads.items = found;
        }
      }
      this.s.hidden = { ...(this.s.hidden || {}), [area]: res.hidden || {} };
      this.s.readAt = new Date(res.read_at);
      for (const key of Object.keys(this.s.edits)) {
        if (key.startsWith(area + "|")) delete this.s.edits[key];
      }

    } catch (err) {
      if (run !== this.s.run || session !== this.s.session) return;
      const reason = err?.message || err?.code || "No response from Home Assistant";
      this._readErrors[area] = reason;
      if (!this.s.failed.includes(area)) this.s.failed.push(area);
      if (err?.code === "no_session") {
        this._end();
        this.s.error = reason;
        this._render();
        return;
      }
    }
    delete this.s.loading[area];
    this._render();
  }

  // Areas in reading order, as the integration lists them (catalog order).
  // Areas without items (nothing enrolled) are skipped.
  // Users need the master code: read from their own tab, not in the run.
  _areaOrder() {
    return (this.s.info?.areas || []).filter((a) => a.items.length && !MASTER_AREAS.includes(a.area)).map((a) => a.area);
  }

  // ------------------------------------------------------------- on demand
  // A menu is read when it is opened (or with Read again); clicks queue up
  // and the queue is read one area after the other (one panel session at a
  // time). A full read (snapshot, Read from panel) replaces the queue.

  _parts(tab) {
    return [tab, ...(this.s.info?.areas || []).filter((a) => a.merged_into === tab).map((a) => a.area)]
      .filter((a) => this._area(a)?.items.length);
  }

  _openTab(tab) {
    // Drop pending automatic reads for abandoned tabs. Never interrupt a
    // running request or discard an explicit refresh.
    this.s.queue = this.s.queue.filter(a => this._explicit?.has(a));
    this.s.tab = tab; this._render();
    if (tab === "status") { this._loadStatus(); return; }
    if (this._area(tab) && !MASTER_AREAS.includes(tab)) this._enqueue(this._parts(tab), false);
  }

  _enqueue(areas, force) {
    const s = this.s;
    if (!s.session || s.info?.armed || s.info?.connection_state !== "connected" || s.plan.length || s.saving) return;
    for (const a of areas) {
      if (s.loading[a] || s.plan.includes(a)) continue;
      if (force && s.queue.includes(a)) this._explicit.add(a);
      if (s.queue.includes(a)) continue;
      if (!force && (s.reads[a] || s.failed.includes(a))) continue;
      if (force) this._explicit.add(a);
      s.queue.push(a);
    }
    this._render();
    if (!this._pumping) this._pump();
  }

  async _pump() {
    this._pumping = true;
    const run = this.s.run;
    try {
      while (this.s.queue.length && this.s.session && run === this.s.run && !this.s.plan.length) {
        if (this.s.info?.armed || this.s.info?.connection_state !== "connected") {
          this.s.queue = [];
          this._explicit.clear();
          break;
        }
        const area = this.s.queue.shift();
        this._explicit.delete(area);
        await this._readArea(area, run);
      }
    } finally {
      this._pumping = false;
      this._render();
      if (this.s.session && this.s.queue.length && run !== this.s.run && !this.s.plan.length) this._pump();
    }
  }

  _readNotice(tab) {
    const s = this.s;
    if (!this._area(tab) || MASTER_AREAS.includes(tab)) return "";
    const parts = this._parts(tab);
    if (!parts.length) return "";
    const busy = parts.some(a => s.loading[a] || s.queue.includes(a));
    const errors = parts.filter(a => this._readErrors?.[a]).map(a =>
      `<div role="alert" class="banner err"><b>${esc(this._area(a).title)}</b> — ${esc(this._readErrors[a])}</div>`).join("");
    const dates = parts.filter(a => s.readTimes[a]).map(a =>
      esc(this._area(a).title) + " " + esc(s.readTimes[a].toLocaleTimeString()));
    const missing = parts.filter(a => !s.reads[a] || this._readErrors?.[a]);
    const disabled = busy || s.plan.length || s.saving || s.info.armed || s.info.connection_state !== "connected";
    const button = missing.length || tab === "zones"
      ? `<button class="btn" data-action="${missing.length ? "retryarea" : "rereadtab"}" data-tab="${esc(tab)}" ${disabled ? "disabled" : ""}>${missing.length ? "Read missing sections" : "Read again"}</button>` : "";
    return errors + `<div class="row"><span class="muted grow">${dates.length ? "Last read · " + dates.join(" · ") : ""}</span>${button}</div>`;
  }

  async _readUsers(area = "users") {
    const master = (this._usersMaster || "").trim();
    this._usersMaster = "";
    if (!master) { this.s.usersError = "Type the master code."; this._render(); return; }
    const session = this.s.session;
    this.s.usersError = ""; this.s.loading[area] = true; this._render();
    try {
      const res = await this._ws("read_users", { session_id: session, master_code: master, area });
      if (session !== this.s.session) return;
      this.s.reads[area] = res.items;
      this.s.readTimes[area] = new Date(res.read_at);
      this.s.hidden = { ...(this.s.hidden || {}), [area]: res.hidden || {} };
      const a = this._area(area);
      if (a && res.item_list) a.items = res.item_list;
      for (const key of Object.keys(this.s.edits)) {
        if (key.startsWith(area + "|")) delete this.s.edits[key];
      }
    } catch (err) {
      this.s.usersError = err.message || String(err);
    }
    delete this.s.loading[area];
    this._render();
  }

  _usersTab(area = "users") {
    const s = this.s;
    const read = !!s.reads[area];
    const users = area === "users";
    const title = this._area(area)?.title || "Users";
    const note = users
      ? "The panel shows its user menu only with the master code, like the keypad's [*][5]. Used for this read only: not stored, not logged. No user codes are read here (they are on the Codes tab)."
      : "Auto-arm and late-to-open times are in the keypad's [*][6] user functions, which need the master code. Used for this read only: not stored, not logged.";
    const form = `<div class="card" style="max-width:440px;min-height:0;margin-bottom:16px">
      <span class="muted" style="line-height:1.5">${note}</span>
      <label class="field">Master code<input id="usersMaster" type="password" autocomplete="off" placeholder="Type the master code" value="${esc(this._usersMaster || "")}"></label>
      ${s.usersError ? `<div class="banner err" style="margin:0">${esc(s.usersError)}</div>` : ""}
      <button class="btn pri" data-action="readusers" data-area="${area}" style="align-self:flex-start" ${s.info?.armed || s.plan.length || s.loading[area] ? "disabled" : ""}>${s.loading[area] ? "Reading…" : read ? "Read again" : "Read with the master code"}</button></div>`;
    if (!read) {
      return `<div class="head"><h2>${esc(title)}</h2></div>${form}`;
    }
    if (!this._area(area).items.length) {
      return `<div class="head"><h2>${esc(title)}</h2></div>${form}<p class="muted">No programmed users found.</p>`;
    }
    return form + this._itemsTab(area, true);
  }

  // Always visible: every menu with its read state; a click opens (and
  // reads) it. During a full read (snapshot, Read from panel) it shows the
  // step of the run.
  _progress(tabNames) {
    const s = this.s;
    const menus = tabNames.filter((t) => t !== "snapshots");
    const state = (t) => {
      if (t === "status") return { done: !!s.status, at: s.statusAt };
      if (t === "codes") return { done: !!this._codes };
      const parts = MASTER_AREAS.includes(t) ? [t] : this._parts(t);
      const times = parts.map((a) => s.readTimes[a]).filter(Boolean);
      return {
        busy: parts.some((a) => s.loading[a]),
        queued: parts.some((a) => s.queue.includes(a) || (s.plan.includes(a) && !s.done.includes(a))),
        failed: parts.some((a) => s.failed.includes(a)),
        done: parts.length > 0 && parts.every((a) => s.reads[a]),
        at: times.length ? new Date(Math.min(...times)) : null,
      };
    };
    const title = (t) => t === "status" ? "Status" : t === "codes" ? "Codes" : this._area(t)?.title || t;
    const rows = menus.map((t) => ({ t, ...state(t) }));
    const read = rows.filter((r) => r.done).length;
    const now = rows.find((r) => r.busy);
    const waiting = rows.filter((r) => r.queued && !r.busy).length;
    let head;
    if (s.plan.length) {
      head = `<b>Reading every menu${s.saving ? " for the snapshot" : ""}</b>, step ${Math.min(s.done.length + 1, s.plan.length)} of ${s.plan.length}${now ? `: ${esc(title(now.t))}` : ""}. The keypad stays silent.`;
    } else if (now) {
      head = `<b>Reading from the panel</b>: ${esc(title(now.t))}${waiting ? `, ${waiting} more waiting` : ""}.`;
    } else {
      head = `<b>Reading from the panel</b>: ${read} of ${menus.length} menus read. Open a menu to read it.`;
    }
    const mark = (r) => r.busy ? '<span class="spin sm"></span>'
      : r.failed ? '<ha-icon icon="mdi:alert-circle" style="--mdc-icon-size:16px;color:var(--error-color,#db4437)"></ha-icon>'
        : r.queued ? '<ha-icon icon="mdi:clock-outline" style="--mdc-icon-size:16px"></ha-icon>'
          : r.done ? '<ha-icon icon="mdi:check-circle" style="--mdc-icon-size:16px;color:var(--success-color,#43a047)"></ha-icon>'
            : '<ha-icon icon="mdi:circle-outline" style="--mdc-icon-size:16px"></ha-icon>';
    const pct = s.plan.length ? s.done.length / s.plan.length : read / Math.max(menus.length, 1);
    return `<div class="progress" role="status" aria-live="polite">
      <span style="font-size:14px">${head}</span>
      <div class="track"><span style="width:${Math.round(pct * 100)}%"></span></div>
      <div class="steps">${rows.map((r) => `<button class="step${r.busy ? " now" : r.done ? " done" : ""}" data-action="tab" data-tab="${r.t}" title="${r.at ? "Read " + r.at.toLocaleTimeString() : r.failed ? "Reading failed" : "Not read yet"}">${mark(r)}${esc(title(r.t))}${r.at ? `<span class="muted" style="font-size:11px">${r.at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>` : ""}</button>`).join("")}</div></div>`;
  }

  // ------------------------------------------------------------- status
  // Live status the integration already receives ([*][2]/[*][3]/[*][4]
  // flags, clock), plus the read-only probe for the menus whose reply
  // layouts are unknown (event log, schedules, trouble detail, ...).

  async _loadStatus() {
    try {
      this.s.status = await this._ws("status", { entry_id: this.s.info.entry_id });
      this.s.statusAt = new Date();
      this.s.statusError = "";
    } catch (err) {
      this.s.statusError = err.message || String(err);
    }
    this._render();
  }

  // Door chime and alarm memory: status requests to the panel (no code).
  async _loadDetails() {
    this.s.detailsBusy = true; this._render();
    try {
      this.s.details = await this._ws("status_details", { entry_id: this.s.info.entry_id });
      this.s.detailsError = "";
    } catch (err) {
      this.s.detailsError = err.message || String(err);
    }
    this.s.detailsBusy = false; this._render();
  }

  async _runProbe() {
    const code = (this._probeInstaller || "").trim();
    const master = (this._probeMaster || "").trim();
    this._probeInstaller = ""; this._probeMaster = "";
    if (!code || !master) { this.s.probeError = "Type the installer code and the master code."; this._render(); return; }
    const session = this.s.session;
    Object.assign(this.s, { probing: true, probeError: "" });
    this._render();
    try {
      const res = await this._ws("probe", { session_id: session, code, master_code: master });
      if (session !== this.s.session) return;
      this.s.probe = res;
    } catch (err) {
      this.s.probeError = err.message || String(err);
    }
    this.s.probing = false;
    this._render();
  }

  _statusTab() {
    const s = this.s;
    const st = s.status;
    const yes = (v, on, off) => v === null || v === undefined ? "unknown" : v ? on : off;
    const parts = st ? st.partitions.map((p) => `<div class="card"><span style="font-size:15px;font-weight:500">Partition ${p.partition}${p.label ? ` · ${esc(p.label)}` : ""}</span>
      <div class="field"><span class="t">Armed</span><span>${yes(p.armed, "Armed", "Disarmed")}${p.last_user ? ` · last user ${p.last_user}` : ""}</span></div>
      <div class="field"><span class="t">Ready</span><span>${yes(p.ready, "Ready", "Not ready")}</span></div>
      <div class="field"><span class="t">Alarm memory [*][3]</span><span>${yes(p.alarm_memory, "Alarm in memory", "None")}${p.alarm ? " · in alarm now" : ""}</span></div>
      <div class="field"><span class="t">Troubles [*][2]</span><span>${yes(p.trouble, "Trouble present", "None")}</span></div>
      <div class="field"><span class="t">Door chime [*][4]</span><span>${yes(p.door_chime, "On", "Off")}</span></div>
      <div class="field"><span class="t">Bypass</span><span>${yes(p.bypassed, "Zones bypassed", "None")}</span></div></div>`).join("") : "";
    const sys = st ? `<div class="card"><span style="font-size:15px;font-weight:500">System</span>
      <div class="field"><span class="t">Panel clock</span><span>${st.panel_time ? esc(new Date(st.panel_time).toLocaleString()) : "not received yet"}</span></div>
      <div class="field"><span class="t">Trouble groups</span><span>${st.trouble_groups.length ? st.trouble_groups.map((g) => esc(g.name)).join(", ") : "none reported"}</span></div>
      <div class="field"><span class="t">Zones in alarm</span><span>${st.zones_in_alarm.join(", ") || "none"}</span></div>
      <div class="field"><span class="t">Zones with tamper, fault or low battery</span><span>${st.zones_trouble.join(", ") || "none"}</span></div></div>` : "";
    const rows = s.probe ? s.probe.rows.map((r) => `<tr><td>${esc(r.title)}</td><td class="muted">${esc(r.where === "none" ? "status" : r.where === "user_functions" ? "[*][6]" : "[*][8]")}</td><td>${esc(r.result)}</td><td class="raw" style="word-break:break-all">${esc(r.reply || "")}</td></tr>`).join("") : "";
    const busy = s.probing || s.info?.armed || s.plan.length;
    const d = s.details;
    const details = `<div class="card" style="max-width:640px;min-height:0;margin-top:16px">
        <span style="font-size:15px;font-weight:500">Ask the panel</span>
        <span class="muted" style="line-height:1.5">Door chime ([*][4]) and alarm memory ([*][3]) asked from the panel with status requests: no code, no programming session, nothing written.</span>
        ${s.detailsError ? `<div class="banner err" style="margin:0">${esc(s.detailsError)}</div>` : ""}
        ${d ? `<div class="field"><span class="t">Door chime ⚠️</span><span>${d.door_chime_on === null ? "no answer" : d.door_chime_on ? "On" : "Off"}</span><span class="raw">raw ${esc(d.door_chime || "-")}</span></div>
          ${d.alarm_memory.map((m) => `<div class="field"><span class="t">Alarm memory, partition ${m.partition} ⚠️</span><span>${m.refused ? `refused (code ${m.refused})` : m.raw === null ? "no answer" : m.zones.length ? "Zones " + m.zones.join(", ") : "No alarms in memory"}</span><span class="raw">raw ${esc(m.raw || "-")}</span></div>`).join("")}` : ""}
        <button class="btn" data-action="details" style="align-self:flex-start" ${s.detailsBusy || s.info?.armed ? "disabled" : ""}>${s.detailsBusy ? "Asking…" : "Ask the panel"}</button></div>`;
    return `<div class="head"><h2>Status</h2><button class="btn" data-action="status">Refresh</button></div>
      ${s.statusError ? `<div class="banner err">${esc(s.statusError)}</div>` : ""}
      <p class="muted">What the integration receives from the panel all the time: no installer session, nothing sent.</p>
      <div class="grid wide">${sys}${parts}</div>${details}
      <div class="card" style="max-width:640px;min-height:0;margin-top:16px">
        <span style="font-size:15px;font-weight:500">Read-only probe</span>
        <span class="muted" style="line-height:1.5">The event log, auto-arm and late-to-open schedules, trouble detail, alarm memory and door chime use replies whose layout is not public. The probe sends only read and status requests (nothing that writes), in the keypad's [*][6] menu (master code) and in installer programming (installer code), and saves the raw replies so they can be decoded. Codes are used for this run only.</span>
        <label class="field">Installer code<input id="probeInstaller" type="password" autocomplete="off" value="${esc(this._probeInstaller || "")}"></label>
        <label class="field">Master code<input id="probeMaster" type="password" autocomplete="off" value="${esc(this._probeMaster || "")}"></label>
        ${s.probeError ? `<div class="banner err" style="margin:0">${esc(s.probeError)}</div>` : ""}
        <button class="btn pri" data-action="probe" style="align-self:flex-start" ${busy ? "disabled" : ""}>${s.probing ? "Probing…" : "Run read-only probe"}</button>
        ${s.probe ? `<span class="muted">Saved as ${esc(s.probe.name)}: ${s.probe.rows.filter((r) => r.result === "answered").length} of ${s.probe.rows.length} answered, ${s.probe.inbound || 0} messages from the panel recorded.</span>
          <table style="width:100%;border-collapse:collapse;font-size:13px"><tr><th align="left">Request</th><th align="left">Where</th><th align="left">Result</th><th align="left">Reply</th></tr>${rows}</table>` : ""}
      </div>`;
  }

  async _rereadAll() {
    await this._readRun(this._areaOrder().filter((a) => a in this.s.reads));
  }

  async _loadSnapshots() {
    try {
      const res = await this._ws("snapshots");
      this.s.snapshots = res.snapshots; this.s.snapFolder = res.folder;
    } catch (err) { this.s.snapshots = []; }
    this._render();
  }

  // Always a fresh read of every area first (with the progress strip), so a
  // change made at the keypad since the last read is never missed.
  async _saveSnapshot() {
    const session = this.s.session;
    this.s.saving = true; this.s.saved = ""; this.s.error = ""; this._render();
    // Reads from this moment count as fresh for the backend, however long
    // the run takes (no second read of the first areas, no timeout).
    const since = new Date().toISOString();
    try {
      await this._readRun(this._areaOrder());
      if (session !== this.s.session) return;
      if (this.s.failed.length) {
        throw new Error(`Not saved: reading ${this.s.failed.map((a) => this._area(a)?.title || a).join(", ")} failed (${this.s.error}). Try again.`);
      }
      const secure = !!this.s.snapSecure;
      const code = (this._snapInstaller || "").trim();
      const master = (this._snapMaster || "").trim();
      this._snapInstaller = ""; this._snapMaster = "";
      if (secure && (!code || !master)) throw new Error("Type the installer code and the master code for a secure snapshot.");
      const res = await this._ws("snapshot", secure
        ? { session_id: session, secure: true, code, master_code: master, since }
        : { session_id: session, since });
      if (session !== this.s.session) return;
      Object.assign(this.s, { snapshots: res.snapshots, snapFolder: res.folder, saved: res.name });
    } catch (err) {
      if (session === this.s.session) this.s.error = err.message || String(err);
    }
    this.s.saving = false; this._render();
  }

  async _unlockSnapshot(name) {
    const code = (this._unlockInstaller || "").trim();
    const master = (this._unlockMaster || "").trim();
    this._unlockInstaller = ""; this._unlockMaster = "";
    if (!code || !master) { this.s.unlockError = "Type the installer code and the master code."; this._render(); return; }
    this.s.unlockBusy = true; this.s.unlockError = ""; this._render();
    try {
      const res = await this._ws("snapshot_unlock", { session_id: this.s.session, name, code, master_code: master });
      this._unlocked = { name: res.name, codes: res.codes };
      this._unlockShown = new Set();
      this._unlockUntil = new Date(Date.now() + CODES_SHOW_MS);
      clearTimeout(this._unlockTimer);
      this._unlockTimer = setTimeout(() => this._clearUnlocked(true), CODES_SHOW_MS);
      this.s.unlockName = "";
    } catch (err) {
      this.s.unlockError = err.message || String(err);
    }
    this.s.unlockBusy = false;
    this._render();
  }

  _clearUnlocked(render) {
    clearTimeout(this._unlockTimer);
    this._unlocked = null; this._unlockShown = null; this._unlockUntil = null;
    this._unlockInstaller = ""; this._unlockMaster = "";
    if (render) this._render();
  }

  async _deleteSnapshot(name) {
    try {
      const res = await this._ws("snapshot_delete", { name });
      this.s.snapshots = res.snapshots;
      if (this._unlocked?.name === name) this._clearUnlocked(false);
      if (this.s.cmpA === name) this.s.cmpA = "";
      if (this.s.cmpB === name) this.s.cmpB = "";
      this.s.cmp = null;
    } catch (err) { this.s.error = err.message || String(err); }
    this.s.confirmDelete = "";
    this._render();
  }

  // Masked code rows (Codes tab and opened secure snapshots).
  _codeRows(codes, shown, action) {
    return codes.map((c) => {
      const open = shown.has(c.key);
      const empty = c.value === null || c.value === "not programmed";
      const val = c.value === null ? '<span class="muted">no answer</span>'
        : c.value === "not programmed" ? '<span class="muted">not programmed</span>'
          : open ? `<span style="font-family:monospace;font-size:15px">${esc(c.value)}</span>`
            : '<span class="muted" style="letter-spacing:2px">••••••</span>';
      const btn = empty ? "" : `<button class="btn ghost" data-action="${action}" data-k="${esc(c.key)}" aria-pressed="${open}"><ha-icon icon="${open ? "mdi:eye-off" : "mdi:eye"}"></ha-icon>${open ? "Hide" : "Show"}</button>`;
      return `<div class="change"><span style="flex:1 1 200px">${esc(c.title)} <span class="muted" style="font-size:12px">${esc(c.source)}</span></span><span style="flex:1 1 160px">${val}</span>${btn}</div>`;
    }).join("");
  }

  async _download(name) {
    try {
      const res = await this._ws("snapshot_get", { name });
      const url = URL.createObjectURL(new Blob([res.content], { type: "application/json" }));
      const a = document.createElement("a");
      a.href = url; a.download = res.name;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) { this.s.error = err.message || String(err); this._render(); }
  }

  // The values read in this session, in the snapshot shape (for "compare
  // with the panel now").
  _currentAsSnapshot() {
    const areas = {};
    for (const [area, items] of Object.entries(this.s.reads)) {
      const info = this._area(area);
      areas[area] = { title: info?.title || area, items: {} };
      for (const [item, values] of Object.entries(items)) {
        const settings = {};
        for (const [key, v] of Object.entries(values)) {
          const st = info?.settings.find((x) => x.key === key);
          settings[key] = { title: st?.title || key, value: v.value, text: v.text };
        }
        areas[area].items[item] = { title: this._itemTitle(area, item), settings };
        const hide = this.s.hidden?.[area]?.[item];
        if (hide?.length) areas[area].items[item].hidden = hide;
      }
    }
    return { areas };
  }

  async _compare() {
    const s = this.s;
    const list = s.snapshots || [];
    const a = s.cmpA || list[0]?.name || "";
    const b = s.cmpB || "current";
    if (!a || a === b) { s.cmp = { error: "Choose two different snapshots." }; this._render(); return; }
    s.cmpBusy = true; s.cmp = null; this._render();
    try {
      const load = async (name) => (name === "current"
        ? this._currentAsSnapshot()
        : JSON.parse((await this._ws("snapshot_get", { name })).content));
      const [before, after] = [await load(a), await load(b)];
      s.cmp = { a, b, rows: diffSnapshots(before, after) };
    } catch (err) {
      s.cmp = { error: err.message || String(err) };
    }
    s.cmpBusy = false; this._render();
  }

  async _end() {
    this._clearCodes(false);
    this._clearUnlocked(false);
    this._snapInstaller = ""; this._snapMaster = "";
    this._usersMaster = ""; this.s.usersError = "";
    this._probeInstaller = ""; this._probeMaster = "";
    Object.assign(this.s, { probe: null, probeError: "", probing: false });
    const session = this.s.session;
    this.s.run++;
    Object.assign(this.s, {
      session: null, reads: {}, edits: {}, review: false, readAt: null, error: "",
      loading: {}, plan: [], done: [], queue: [], readTimes: {}, failed: [], saving: false, saved: "",
    });
    this._render();
    if (session) await this._ws("end", { session_id: session }).catch(() => {});
  }

  // ------------------------------------------------------------- helpers

  _area(area) { return this.s.info?.areas.find((a) => a.area === area); }

  _read(area, item, key) { return this.s.reads[area]?.[String(item)]?.[key]; }

  _value(area, item, key) {
    const k = `${area}|${item}|${key}`;
    return k in this.s.edits ? this.s.edits[k] : this._read(area, item, key)?.value;
  }

  _describe(setting, value) {
    if (value === null || value === undefined) return "no answer";
    if (value === "" && (setting.kind === "label" || setting.kind === "text")) return "(no name)";
    if (value === "" && ["hex", "dates", "version"].includes(setting.kind)) return "none";
    if (setting.kind === "bits") {
      const names = setting.bits.filter((b) => value.includes(b.value)).map((b) => b.label);
      return names.join(", ") || "none";
    }
    if (setting.kind === "choice") {
      const c = setting.choices.find((x) => x.value === value);
      return c ? c.label : `${value} (unknown)`;
    }
    return setting.unit ? `${value} ${setting.unit}` : String(value);
  }

  _setEdit(area, item, key, value) {
    const k = `${area}|${item}|${key}`;
    const panel = this._read(area, item, key)?.value;
    if (sameValue(value, panel)) delete this.s.edits[k];
    else this.s.edits[k] = value;
    this._render();
  }

  _itemTitle(area, item) {
    return this._area(area)?.items.find((i) => String(i.item) === String(item))?.title ?? `${item}`;
  }

  _changes() {
    return Object.entries(this.s.edits).map(([k, value]) => {
      const [area, item, key] = k.split("|");
      const setting = this._area(area).settings.find((x) => x.key === key);
      const panel = this._read(area, item, key)?.value;
      return {
        k, where: this._itemTitle(area, item), what: setting.title,
        from: this._describe(setting, panel), to: this._describe(setting, value),
      };
    });
  }

  _zoneChanged(zone) {
    return Object.keys(this.s.edits).some((k) => {
      const [area, item] = k.split("|");
      return (area === "zones" || area === "wireless") && item === String(zone);
    });
  }

  // ------------------------------------------------------------- events

  _onClick(e) {
    const el = e.target.closest("[data-action]");
    if (!el || el.disabled) return;
    const a = el.dataset.action;
    if (a === "trace") this._trace(el.dataset.op);
    else if (a === "start") this._start();
    else if (a === "end") this._end();
    else if (a === "reread") this._rereadAll();
    else if (a === "tab") this._openTab(el.dataset.tab);
    else if (a === "sel") { this.s.sel = Number(el.dataset.item); this._render(); }
    else if (a === "close") { this.s.sel = null; this._render(); }
    else if (a === "review") { this.s.review = !this.s.review; this._render(); }
    else if (a === "discard") { this.s.edits = {}; this._render(); }
    else if (a === "snapshot") this._saveSnapshot();
    else if (a === "reveal") this._revealCodes();
    else if (a === "readusers") this._readUsers(el.dataset.area || "users");
    else if (a === "retryarea") {
      const parts = this._parts(el.dataset.tab).filter(k => !this.s.reads[k] || this._readErrors?.[k]);
      this._enqueue(parts, true);
    }
    else if (a === "rereadtab") this._enqueue(this._parts(el.dataset.tab), true);
    else if (a === "details") this._loadDetails();
    else if (a === "status") this._loadStatus();
    else if (a === "probe") this._runProbe();
    else if (a === "unlockform") { this.s.unlockName = el.dataset.name; this.s.unlockError = ""; this._render(); }
    else if (a === "unlock") this._unlockSnapshot(el.dataset.name);
    else if (a === "hideunlocked") this._clearUnlocked(true);
    else if (a === "showsnapcode") {
      const shown = this._unlockShown || (this._unlockShown = new Set());
      if (shown.has(el.dataset.k)) shown.delete(el.dataset.k); else shown.add(el.dataset.k);
      this._render();
    }
    else if (a === "askdelete") { this.s.confirmDelete = el.dataset.name; this._render(); }
    else if (a === "canceldelete") { this.s.confirmDelete = ""; this._render(); }
    else if (a === "delete") this._deleteSnapshot(el.dataset.name);
    else if (a === "hidecodes") this._clearCodes(true);
    else if (a === "showcode") {
      const shown = this._codesShown || (this._codesShown = new Set());
      if (shown.has(el.dataset.k)) shown.delete(el.dataset.k); else shown.add(el.dataset.k);
      this._render();
    }
    else if (a === "download") this._download(el.dataset.name);
    else if (a === "compare") this._compare();
    else if (a === "undo") { delete this.s.edits[el.dataset.k]; this._render(); }
    else if (a === "bit") {
      const [area, item, key] = el.dataset.k.split("|");
      const bit = Number(el.dataset.bit);
      const cur = this._value(area, item, key) || [];
      this._setEdit(area, item, key, cur.includes(bit) ? cur.filter((x) => x !== bit) : [...cur, bit]);
    }
  }

  _onChange(e) {
    const el = e.target;
    if (el.id === "panelChoice" && el.value && !this.s.busy && !this.s.session) {
      this.dispatchEvent(new CustomEvent("select-panel", {detail:el.value}));
      return;
    }
    if (el.id === "snapSecure") { this.s.snapSecure = el.checked; this._render(); return; }
    if (el.dataset.cmp) {
      this.s[el.dataset.cmp === "a" ? "cmpA" : "cmpB"] = el.value;
      this.s.cmp = null;
      this._render();
      return;
    }
    if (!el.dataset.k) return;
    const [area, item, key] = el.dataset.k.split("|");
    let value = parseInt(el.value, 10);
    if (Number.isNaN(value)) { this._render(); return; }
    if (el.type === "number") value = Math.max(Number(el.min || 0), Math.min(Number(el.max || 255), value));
    this._setEdit(area, item, key, value);
  }

  // ------------------------------------------------------------- render

  _field(area, item, setting, readOnly) {
    // Respect hidden fields from older servers.
    if (this.s.hidden?.[area]?.[String(item)]?.includes(setting.key)) return "";
    const k = `${area}|${item}|${setting.key}`;
    const read = this._read(area, item, setting.key);
    if (area === "wireless") {
      const source = esc(setting.source.replace("[zone]", "[" + String(item).padStart(3, "0") + "]"));
      const device = this._area("zones").items.find(z => z.item === item)?.device;
      if (device) {
        if (!device.settings.includes(setting.key)) return "";
        const value = read?.value;
        const row = (label, text) => `<div style="display:flex;justify-content:space-between;gap:12px;padding:4px 0">
          <span>${esc(label)}</span><strong style="text-align:right">${esc(text)}</strong></div>`;
        const flag = (bit, yes = "On", no = "Off") =>
          Array.isArray(value) ? (value.includes(bit) ? yes : no) : "Unavailable";
        let rows;
        if (setting.key === "wl_camera_toggles") {
          rows = row("Image colour", flag(1)) + row("Resolution", flag(2, "High", "Low"))
            + row("Image quality", flag(3, "Low", "High")) + row("Microphone", flag(4))
            + row("AC power", flag(9));
        } else if (setting.key === "wl_device_options") {
          rows = setting.bits.filter(b => device.option_bits.includes(b.value))
            .map(b => row(b.value === 3 ? "External input" : b.label, flag(b.value))).join("");
        } else {
          const label = setting.key === "wl_disarm_activity" ? "High traffic shutdown" : setting.title;
          let text = value == null ? "Unavailable" : read.text;
          if (value != null && setting.key === "wl_event_counter") text = String(value);
          if (value === 4 && ["wl_image_brightness", "wl_image_contrast"].includes(setting.key)) text = "0 (neutral)";
          rows = row(label, text);
        }
        return `<div class="field"><div>${rows}</div>
          <span class="raw">${source}${read?.raw ? " · raw " + esc(read.raw) : ""}</span></div>`;
      }
      if (!read) return "";
      const result = read?.raw ? "raw " + esc(read.raw) : "no answer";
      return `<div class="field"><span class="raw">${source} · ${result}</span></div>`;
    }
    const value = this._value(area, item, setting.key);
    const changed = k in this.s.edits;
    const title = esc(setting.title) + (setting.verified || setting.title.includes("⚠️") ? "" : " ⚠️");
    const raw = read?.raw ? `<span class="raw">${esc(setting.source)} · raw ${esc(read.raw)}</span>` : "";
    const help = setting.help ? `<span>${esc(setting.help)}</span>` : "";
    const was = changed ? `<span class="was">On the panel: ${esc(this._describe(setting, read?.value))}</span>` : "";
    if (!this.s.reads[area]) {
      return `<div class="field"><span class="t">${title}</span><span class="tag shimmer">Reading…</span></div>`;
    }
    if (value === null || value === undefined) {
      return `<div class="field"><span class="t">${title}</span><span>no answer</span></div>`;
    }
    if (readOnly || setting.locked) {
      const text = !changed && read?.text ? read.text : this._describe(setting, value);
      return `<div class="field"><span class="t">${title}</span>${help}<span>${esc(text)}</span>${raw}</div>`;
    }
    const dis = this.s.info.armed ? "disabled" : "";
    const cls = changed ? "chg" : "";
    let control = "";
    if (setting.kind === "choice") {
      const choices = setting.choices.some((c) => c.value === value)
        ? setting.choices : [...setting.choices, { value, label: `${value} (unknown)` }];
      control = `<select class="${cls}" data-k="${esc(k)}" ${dis}>${choices.map((c) =>
        `<option value="${c.value}" ${c.value === value ? "selected" : ""}>${esc(c.label)}</option>`).join("")}</select>`;
    } else if (setting.kind === "number") {
      control = `<span style="display:flex;align-items:center;gap:8px"><input type="number" class="${cls}" data-k="${esc(k)}" value="${value}" min="${setting.minimum}" max="${setting.maximum}" style="max-width:120px" ${dis}>${setting.unit ? `<span>${esc(setting.unit === "s" ? "seconds" : setting.unit)}</span>` : ""}</span>`;
    } else if (setting.kind === "bits") {
      const panel = read?.value || [];
      // Option names that depend on another setting (PGM attributes by type).
      const names = read?.names;
      const bits = names ? Object.entries(names).map(([v, label]) => ({ value: Number(v), label })) : setting.bits;
      control = `<div class="chips">${bits.map((b) => {
        const on = value.includes(b.value);
        const c = "chip" + (on ? " on" : "") + (on !== panel.includes(b.value) ? " chg" : "");
        return `<button class="${c}" data-action="bit" data-k="${esc(k)}" data-bit="${b.value}" aria-pressed="${on}" ${dis}>${esc(b.label)}</button>`;
      }).join("")}</div>`;
    } else {
      control = `<span>${esc(this._describe(setting, value))}</span>`;
    }
    return `<div class="field"><span class="t">${title}</span>${help}${control}${was}${raw}</div>`;
  }

  _zonesTab() {
    const zones = this._area("zones");
    const pending = a => this.s.loading[a] || this.s.queue.includes(a)
      || (this.s.plan.includes(a) && !this.s.done.includes(a));
    const loading = this._parts("zones").some(pending);
    const cards = zones.items.map((z) => {
      const type = this._read("zones", z.item, "zone_type");
      const typeText = type ? this._describe(zones.settings[0], this._value("zones", z.item, "zone_type")) : pending("zones") ? "Reading…" : "Unavailable";
      const changed = this._zoneChanged(z.item);
      const cls = "card" + (this.s.sel === z.item ? " sel" : "") + (changed ? " chg" : "");
      return `<button class="${cls}" data-action="sel" data-item="${z.item}" aria-pressed="${this.s.sel === z.item}">
        <div style="display:flex;align-items:center;gap:10px"><span class="ico"><ha-icon icon="${esc(z.device?.icon || "mdi:shield-outline")}"></ha-icon></span>
        <span class="muted grow">Zone ${z.item}</span>${changed ? '<span class="changed">CHANGED</span>' : ""}</div>
        <span style="font-size:15px;font-weight:500">${esc(z.title)}</span>
        ${z.device?.enrollment === "enrolled" ? `<span class="muted">${esc(z.device.family || "Wireless device")} · ${esc(z.device.prefix)}</span>` : ""}
        <div style="display:flex;flex-wrap:wrap;gap:6px"><span class="tag${type || !pending("zones") ? "" : " shimmer"}">${esc(typeText)}</span></div>
      </button>`;
    }).join("");
    return `<div class="head"><h2>Zones</h2><span class="muted">${loading ? "Reading from the panel…" : "[001] type · [002] attributes · [804] wireless. Choose a zone."}</span></div>
      <div class="grid">${cards}</div>`;
  }

  _detail() {
    const zone = this.s.sel;
    const zones = this._area("zones");
    const item = zones.items.find((z) => z.item === zone);
    if (!item) return "";
    const wl = this._area("wireless");
    const waiting = this.s.loading.wireless || this.s.queue.includes("wireless");
    const device = item.device;
    const wlPart = device?.enrollment === "none" ? ""
      : device && !device.family ? `<p class="sep muted">Wireless prefix ${esc(device.prefix)} · No device profile available.</p>`
      : !this.s.reads.wireless
      ? `<div class="sep muted">${waiting ? "Reading wireless settings…" : "Wireless settings unavailable."}</div>`
      : device ? `<div class="sep"><strong>${esc(device.family)} · ${esc(device.prefix)}</strong>
        ${wl.settings.map(setting => this._field("wireless", zone, setting, true)).join("")}</div>`
      : `<details class="sep"><summary>Wireless data [804] · raw replies</summary>
        <p class="muted">Enrollment unknown. Wired zones can also return values here.
        Device-specific settings cannot be verified.</p>
        ${wl.settings.map((setting) => this._field("wireless", zone, setting, true)).join("")}</details>`;
    return `<aside class="detail" aria-label="Zone details">
      <div style="display:flex;align-items:center;gap:10px"><div class="grow"><div class="muted">Zone ${zone}</div>
      <h2 style="margin:2px 0 0;font-size:19px;font-weight:500">${esc(item.title)}</h2></div>
      <button class="btn ghost" data-action="close" aria-label="Close zone details"><ha-icon icon="mdi:close"></ha-icon></button></div>
      ${zones.settings.map((s) => this._field("zones", zone, s)).join("")}
      ${wlPart}
    </aside>`;
  }

  // One tab: the area plus the areas merged into it (same items), each as
  // a titled part of every item card. Locked parts are shown read-only.
  _itemsTab(areaName, noReread = false) {
    const area = this._area(areaName);
    const parts = [area, ...this.s.info.areas.filter((a) => a.merged_into === areaName)];
    const loading = parts.some((p) => this.s.loading[p.area]);
    const notes = [...new Set(parts.filter((p) => p.locked && p.lock_note).map((p) => p.lock_note))]
      .map((n) => `<div class="banner warn" style="margin:0"><ha-icon icon="mdi:lock"></ha-icon> ${esc(n)}</div>`).join("");
    const cards = area.items.map((it) => {
      const body = parts.map((p) => {
        const head = parts.length > 1
          ? `<div class="sep" style="display:flex;align-items:center;gap:8px;font-weight:500"><ha-icon icon="${p.icon}" style="--mdc-icon-size:18px"></ha-icon>${esc(p.title)}${p.locked ? ' <ha-icon icon="mdi:lock" style="--mdc-icon-size:14px;color:var(--secondary-text-color)"></ha-icon>' : ""}</div>`
          : "";
        if (!this.s.reads[p.area]) {
          const busy = this.s.loading[p.area];
          const queued = this.s.plan.includes(p.area) || this.s.queue.includes(p.area);
          return `${head}<div class="row" style="gap:12px">${busy || queued ? '<span class="spin sm"></span>' : ""}<span class="muted">${busy ? "Reading from the panel…" : queued ? "Waiting its turn: the areas are read one after the other." : "Not read yet."}</span></div>`;
        }
        return head + p.settings.map((st) => this._field(p.area, it.item, st, p.locked)).join("");
      }).join("");
      return `<div class="card"><span style="font-size:15px;font-weight:500">${esc(it.title)}</span>${body}</div>`;
    }).join("");
    const many = area.items.length > 1;
    const again = noReread ? "" : `<button class="btn" data-action="rereadtab" data-tab="${areaName}" ${loading || this.s.plan.length || this.s.info?.armed ? "disabled" : ""}><ha-icon icon="mdi:refresh"></ha-icon>Read again</button>`;
    return `<div class="head"><h2>${esc(area.title)}</h2><span class="muted grow">${loading ? "Reading from the panel…" : ""}</span>${again}</div>
      ${notes}<div class="${many ? "grid wide" : ""}">${cards}</div>`;
  }


  // ------------------------------------------------------------- codes
  // The never-read code sections. The installer code is typed again and
  // checked by the panel; the values live only in this page object (not in
  // this.s, the session, snapshots or compare), masked until tapped, and
  // are wiped after CODES_SHOW_MS, on End session and when the page closes.

  async _revealCodes() {
    const code = (this._revealCode || "").trim();
    const master = (this._revealMaster || "").trim();
    this._revealCode = ""; this._revealMaster = "";
    if (!code || !master) {
      this.s.codesError = "Type the installer code and the master code."; this._render(); return;
    }
    this.s.codesBusy = true; this.s.codesError = ""; this._render();
    try {
      const res = await this._ws("reveal_codes", { session_id: this.s.session, code, master_code: master });
      this._codes = res.codes;
      this._codesUsersKnown = res.users_known;
      this._codesShown = new Set();
      this._codesUntil = new Date(Date.now() + CODES_SHOW_MS);
      clearTimeout(this._codesTimer);
      this._codesTimer = setTimeout(() => this._clearCodes(true), CODES_SHOW_MS);
    } catch (err) {
      this.s.codesError = err.message || String(err);
    }
    this.s.codesBusy = false;
    this._render();
  }

  _clearCodes(render) {
    clearTimeout(this._codesTimer);
    this._codes = null; this._codesShown = null; this._codesUntil = null; this._revealCode = ""; this._revealMaster = "";
    if (render) this._render();
  }

  _codesTab() {
    const s = this.s;
    const head = `<h2 style="margin:0 0 4px;font-size:18px;font-weight:500">Codes (never read)</h2>
      <p class="muted" style="margin:0 0 16px;line-height:1.5">Access codes, phone numbers, account codes, DLS/SA codes and the TL280 integration ID and keys. They are not part of the session, snapshots or compare. Showing them needs the installer code and the master code; values stay masked until tapped and clear after ${CODES_SHOW_MS / 60000} minutes.</p>`;
    if (!this._codes) {
      return `${head}<div class="card" style="max-width:440px;min-height:0">
        <label class="field">Installer code<input id="revealCode" type="password" autocomplete="off" placeholder="Type the installer code" value="${esc(this._revealCode || "")}"></label>
        <label class="field">Master code<input id="revealMaster" type="password" autocomplete="off" placeholder="Type the master code" value="${esc(this._revealMaster || "")}"></label>
        <span class="muted" style="font-size:12px">The panel checks the installer code; Home Assistant compares the master code with the panel's. Not stored, not logged. Three wrong master codes lock this tab until a new session. Refused while debug logging is on.</span>
        ${s.codesError ? `<div class="banner err" style="margin:0">${esc(s.codesError)}</div>` : ""}
        <button class="btn pri" data-action="reveal" style="align-self:flex-start" ${s.info?.armed || s.plan.length || s.codesBusy ? "disabled" : ""}>${s.codesBusy ? "Checking…" : "Verify and show"}</button></div>`;
    }
    const rows = this._codeRows(this._codes, this._codesShown || new Set(), "showcode");
    const usersNote = this._codesUsersKnown ? "" : '<div class="banner info" style="margin:0 0 12px">User codes appear once the Users tab has been read in this session.</div>';
    return `${head}${usersNote}<div class="banner warn" style="margin:0 0 12px">Shown until ${this._codesUntil.toLocaleTimeString()}. Do not screenshot or share this screen.</div>
      ${rows}<div style="margin-top:12px"><button class="btn" data-action="hidecodes"><ha-icon icon="mdi:eye-off"></ha-icon>Hide all now</button></div>`;
  }

  _snapshotsTab() {
    const s = this.s;
    const list = s.snapshots;
    const fmt = (name) => {
      const m = name.match(/snapshot-(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})/);
      return m ? `${m[1]}-${m[2]}-${m[3]} ${m[4]}:${m[5]}:${m[6]}` : name;
    };
    const rows = list === null ? '<div class="row"><span class="spin sm"></span><span class="muted">Loading the list…</span></div>'
      : list.length === 0 ? '<div class="row muted">No snapshots yet.</div>'
        : list.map((f) => {
          const lock = f.secure ? ' <ha-icon icon="mdi:lock" title="Secure: holds encrypted codes" style="--mdc-icon-size:16px;color:var(--warning-color,#ff9800)"></ha-icon>' : "";
          const confirm = s.confirmDelete === f.name
            ? `<span class="banner warn" style="margin:0;padding:6px 10px">Delete ${esc(f.name)}? This cannot be undone (HA backups keep older copies).</span><button class="btn" data-action="delete" data-name="${esc(f.name)}"><ha-icon icon="mdi:delete"></ha-icon>Delete</button><button class="btn ghost" data-action="canceldelete">Cancel</button>`
            : `${f.secure ? `<button class="btn ghost" data-action="unlockform" data-name="${esc(f.name)}"><ha-icon icon="mdi:lock-open-variant"></ha-icon>Secure values</button>` : ""}<button class="btn ghost" data-action="download" data-name="${esc(f.name)}"><ha-icon icon="mdi:download"></ha-icon>Download</button><button class="btn ghost" data-action="askdelete" data-name="${esc(f.name)}" aria-label="Delete ${esc(f.name)}"><ha-icon icon="mdi:delete-outline"></ha-icon>Delete</button>`;
          const unlockForm = s.unlockName === f.name ? `<div class="card" style="min-height:0;flex:1 1 100%;max-width:440px">
            <label class="field">Installer code<input id="unlockInstaller" type="password" autocomplete="off" value="${esc(this._unlockInstaller || "")}"></label>
            <label class="field">Master code<input id="unlockMaster" type="password" autocomplete="off" value="${esc(this._unlockMaster || "")}"></label>
            <span class="muted" style="font-size:12px">The codes decrypt the file here in Home Assistant; nothing is read from the panel. Three wrong tries lock codes for this session.</span>
            ${s.unlockError ? `<div class="banner err" style="margin:0">${esc(s.unlockError)}</div>` : ""}
            <button class="btn pri" data-action="unlock" data-name="${esc(f.name)}" style="align-self:flex-start" ${s.unlockBusy ? "disabled" : ""}>${s.unlockBusy ? "Opening…" : "Open secure values"}</button></div>` : "";
          const opened = this._unlocked?.name === f.name ? `<div style="flex:1 1 100%"><div class="banner warn" style="margin:0 0 8px">Shown until ${this._unlockUntil.toLocaleTimeString()}. Do not screenshot or share this screen.</div>${this._codeRows(this._unlocked.codes, this._unlockShown || new Set(), "showsnapcode")}<div style="margin-top:8px"><button class="btn" data-action="hideunlocked"><ha-icon icon="mdi:eye-off"></ha-icon>Hide all now</button></div></div>` : "";
          return `<div class="row" style="align-items:center;flex-wrap:wrap"><span style="flex:1 1 200px">${esc(fmt(f.name))}${lock}${f.name === s.saved ? ' <span class="changed" style="color:var(--success-color,#43a047)">NEW</span>' : ""}</span><span class="muted" style="flex:1 1 220px">${esc(f.name)} · ${(f.size / 1024).toFixed(1)} kB</span>${confirm}${unlockForm}${opened}</div>`;
        }).join("");
    const busy = s.plan.length > 0 || s.saving || s.info?.armed || this._pumping;
    const names = (list || []).map((f) => f.name);
    const readAll = this._areaOrder().every((x) => x in s.reads);
    const cmpA = s.cmpA || names[0] || "";
    const cmpB = s.cmpB || "current";
    const option = (value, label, sel) => `<option value="${esc(value)}" ${value === sel ? "selected" : ""}>${esc(label)}</option>`;
    const choices = (sel, withCurrent) => (withCurrent ? option("current", readAll ? "Panel now (this session's read)" : "Panel now (still reading…)", sel) : "")
      + names.map((n) => option(n, fmt(n), sel)).join("");
    let cmpOut = "";
    if (s.cmpBusy) cmpOut = '<div class="row"><span class="spin sm"></span><span class="muted">Comparing…</span></div>';
    else if (s.cmp?.error) cmpOut = `<div class="banner err" style="margin:0">${esc(s.cmp.error)}</div>`;
    else if (s.cmp) {
      const label = (n) => (n === "current" ? "the panel now" : fmt(n));
      cmpOut = `<span style="font-size:14px"><b>${s.cmp.rows.length}</b> ${s.cmp.rows.length === 1 ? "difference" : "differences"} between ${esc(label(s.cmp.a))} and ${esc(label(s.cmp.b))}.</span>`
        + (s.cmp.rows.length ? `<div class="rows">${s.cmp.rows.map((r) => `<div class="row"><span style="flex:1 1 220px"><span class="muted">${esc(r.area)} ·</span> ${esc(r.item)}</span><span style="flex:1 1 160px">${esc(r.setting)}</span><span style="flex:2 1 280px"><span class="muted">${esc(r.from)}</span> → <span class="was" style="font-size:14px">${esc(r.to)}</span></span></div>`).join("")}</div>`
          : '<span class="muted">Everything is the same.</span>');
    }
    const compare = `<div class="card" style="min-height:0;gap:12px">
      <span style="font-size:15px;font-weight:500">Compare</span>
      <span class="muted">Shows only what differs: for example the snapshot from before a keypad change against the panel now.</span>
      <div style="display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end">
        <label class="field" style="flex:1 1 220px">Before<select data-cmp="a" ${names.length ? "" : "disabled"}>${choices(cmpA, false)}</select></label>
        <label class="field" style="flex:1 1 220px">After<select data-cmp="b">${choices(cmpB, true)}</select></label>
        <button class="btn" data-action="compare" ${!names.length || s.cmpBusy || (cmpB === "current" && !readAll) ? "disabled" : ""}><ha-icon icon="mdi:compare-horizontal"></ha-icon>Compare</button>
      </div>${cmpOut}</div>`;
    return `<div class="head"><h2>Snapshots</h2><span class="muted">A read-only copy of every installer setting shown here, saved as a file.</span></div>
      <div class="card" style="min-height:0;gap:12px">
        <span style="line-height:1.5">First reads <b>every</b> setting fresh from the panel (a minute or two, whatever tabs you opened), then saves them to
        <b>/config/${esc(s.snapFolder || "dsc_neo_itv2/snapshots")}</b>. Being in Home Assistant's config folder, the files are part of the
        daily backups. Without the option below, no codes are read. Save one before and after keypad changes to compare.</span>
        <label style="display:flex;gap:8px;align-items:center"><input id="snapSecure" type="checkbox" ${s.snapSecure ? "checked" : ""}> Include secure values (the Codes tab: access codes, user codes, TL280 keys…)</label>
        ${s.snapSecure ? `<div style="display:flex;flex-direction:column;gap:10px;max-width:440px">
          <label class="field">Installer code<input id="snapInstaller" type="password" autocomplete="off" value="${esc(this._snapInstaller || "")}"></label>
          <label class="field">Master code<input id="snapMaster" type="password" autocomplete="off" value="${esc(this._snapMaster || "")}"></label>
          <span class="muted" style="font-size:12px">Checked like the Codes tab. The values are encrypted with a key made from both codes; neither code is stored, so the file in a backup is unreadable without them. Users are read fresh with the master code. Refused while debug logging is on.</span></div>` : ""}
        <button class="btn pri" data-action="snapshot" style="align-self:flex-start" ${busy ? "disabled" : ""}>${s.saving ? `<span class="spin sm"></span>${s.plan.length ? "Reading all settings…" : "Saving…"}` : '<ha-icon icon="mdi:content-save-outline"></ha-icon>Save snapshot'}</button>
        ${s.saved ? `<span style="color:var(--success-color,#43a047)">Saved ${esc(s.saved)}.</span>` : ""}
      </div>
      <div class="rows">${rows}</div>
      ${compare}`;
  }

  _render() {
    const s = this.s;
    const info = s.info;
    const connected = info?.connection_state === "connected";
    const multi = this.choices?.length > 1;
    const choice = multi && !s.session ? `<label class="field">Panel
      <select id="panelChoice" ${s.busy ? "disabled" : ""}>
        ${info ? "" : '<option disabled selected value="">Choose a panel</option>'}
        ${this.choices.map((p, i) => `<option value="${esc(p.entry_id)}" ${p.entry_id === info?.entry_id ? "selected" : ""}>${i+1}. ${esc(p.title)} · TCP ${esc(p.port)}</option>`).join("")}
      </select></label>` : "";
    const selected = this.choices?.find(p => p.entry_id === info?.entry_id);
    const top = `<div class="top"><ha-menu-button></ha-menu-button><h1>DSC Panel</h1>
      ${multi && selected ? `<strong>${esc(selected.title)} · TCP ${esc(selected.port)}</strong>` : ""}
      ${info ? `<span class="muted"><span class="dot" style="background:${connected ? "var(--success-color,#43a047)" : "var(--error-color,#db4437)"}"></span>Panel ${connected ? "connected" : esc(info.connection_state)}</span>
      <span class="pill" style="background:${info.armed ? "rgba(255,152,0,.18)" : "rgba(67,160,71,.16)"}">${info.armed ? "Armed" : "Disarmed"}</span>` : ""}
      ${s.session ? `<span class="muted">${s.readAt ? "Read " + s.readAt.toLocaleTimeString() : ""}</span>
      <button class="btn" data-action="reread" ${info?.armed || s.plan.length || this._pumping || s.saving ? "disabled" : ""}><ha-icon icon="mdi:refresh"></ha-icon>Read from panel</button>
      <button class="btn ghost" data-action="end">End session</button>` : ""}</div>`;
    const error = (window.__dscNeoPanelStale ? '<div class="banner warn">A new version of this page is installed. Reload the page (F5) to use it.</div>' : "")
      + (s.error ? `<div class="banner err">${esc(s.error)}</div>` : "");
    const waitNote = info && !connected ? `<div class="wait" role="status"><span class="spin" aria-hidden="true"></span><span>
      <b>Waiting for the panel to connect${info.connection_state === "handshaking" ? " (handshake in progress)" : ""}.</b>
      The TL280 communicator dials in to Home Assistant by itself; after a restart of Home Assistant or the panel this can take a few minutes.
      Please be patient: this page checks every 10 seconds and the button becomes available once the panel is connected.</span></div>` : "";
    let main = "";
    if (!info) {
      main = multi ? `<div class="start"><div class="card">${choice}</div></div>`
        : `<div class="start"><span class="muted">Loading…</span></div>`;
    } else if (!s.session) {
      main = `<div class="start"><div class="card">
        <span class="ico" style="width:56px;height:56px;border-radius:28px"><ha-icon icon="mdi:shield-home"></ha-icon></span>
        <h2 style="margin:0;font-size:22px;font-weight:500">Panel maintenance</h2>
        <p style="margin:0;line-height:1.5" class="muted">Reads installer settings from the panel and shows them like the keypad's installer menu. The panel must be disarmed. Nothing is written to the panel.</p>
        ${choice}
        <section style="border-block:1px solid var(--divider-color);padding:12px 0">
          <strong>Diagnostic trace</strong>
          <p class="muted">Records alarm updates, zone openings and closings, arming readiness, recovery reads and maintenance steps. Recording works even while armed and needs no installer code.
          Stops after 5 minutes or when full. Cleared 15 minutes after stopping.
          Keep downloaded files private.</p>
          <div id="alarmTrace" aria-live="polite"></div>
        </section>
        <label class="field">Installer code<input id="code" type="password" autocomplete="off" placeholder="${info.has_stored_code ? "Leave empty to use the stored code" : "Type the installer code"}" value="${esc(s.code)}"></label>
        <span class="muted" style="font-size:12px">Held in memory for this visit only. Never stored, never logged.</span>
        ${waitNote}
        <button class="btn pri" data-action="start" style="align-self:flex-start" ${info.armed || !connected || s.busy ? "disabled" : ""}>${s.busy ? "Checking…" : connected ? "Start read-only session" : "Waiting for the panel…"}</button>
      </div></div>`;
    } else {
      // Areas merged into another tab (wireless is shown inside the zone cards).
      const tabNames = [...info.areas.filter((a) => !a.merged_into && (a.items.length || a.area === "users")).map((a) => a.area), "status", "snapshots", "codes"];
      const tabs = tabNames.map((t) => {
        if (t === "codes") {
          return `<button class="tab ${s.tab === t ? "on" : ""}" data-action="tab" data-tab="${t}" role="tab" aria-selected="${s.tab === t}"><ha-icon icon="${TAB_ICONS[t]}"></ha-icon><span class="grow">Codes</span>${this._codes ? '<ha-icon icon="mdi:eye" style="--mdc-icon-size:16px;color:var(--warning-color,#ff9800)"></ha-icon>' : '<ha-icon icon="mdi:lock" style="--mdc-icon-size:16px;color:var(--secondary-text-color)"></ha-icon>'}</button>`;
        }
        if (t === "status") {
          return `<button class="tab ${s.tab === t ? "on" : ""}" data-action="tab" data-tab="${t}" role="tab" aria-selected="${s.tab === t}" style="margin-top:12px"><ha-icon icon="${TAB_ICONS[t]}"></ha-icon><span class="grow">Status</span>${s.probing ? '<span class="spin sm"></span>' : ""}</button>`;
        }
        if (t === "snapshots") {
          const n = s.snapshots ? s.snapshots.length : "";
          return `<button class="tab ${s.tab === t ? "on" : ""}" data-action="tab" data-tab="${t}" role="tab" aria-selected="${s.tab === t}" style="margin-top:12px"><ha-icon icon="${TAB_ICONS[t]}"></ha-icon><span class="grow">Snapshots</span>${s.saving ? '<span class="spin sm"></span>' : `<span class="muted">${n}</span>`}</button>`;
        }
        const area = this._area(t);
        const count = t === "zones" ? area.items.length : "";
        const busy = s.loading[t] || (t === "zones" && s.loading.wireless);
        const queued = !busy && ((s.plan.includes(t) && !s.done.includes(t)) || s.queue.includes(t));
        const status = busy ? '<span class="spin sm" aria-label="reading"></span>'
          : queued ? '<span class="muted" aria-label="waiting">…</span>'
            : area.locked ? '<ha-icon icon="mdi:lock" style="--mdc-icon-size:16px;color:var(--secondary-text-color)"></ha-icon>'
              : `<span class="muted">${count}</span>`;
        return `<button class="tab ${s.tab === t ? "on" : ""}" data-action="tab" data-tab="${t}" role="tab" aria-selected="${s.tab === t}"><ha-icon icon="${area.icon || TAB_ICONS[t] || "mdi:cog-outline"}"></ha-icon><span class="grow">${esc(area.title)}</span>${status}</button>`;
      }).join("");
      const content = s.tab === "zones" ? this._zonesTab()
        : s.tab === "snapshots" ? this._snapshotsTab()
          : s.tab === "codes" ? this._codesTab()
          : s.tab === "status" ? this._statusTab()
            : MASTER_AREAS.includes(s.tab) ? this._usersTab(s.tab) : this._itemsTab(s.tab);
      const detail = s.tab === "zones" && s.sel !== null ? this._detail() : "";
      const changes = this._changes();
      const review = s.review ? `<div class="review"><h2 style="margin:0;font-size:16px;font-weight:500">Review changes</h2>
        ${changes.length ? changes.map((c) => `<div class="change"><span style="flex:1 1 160px">${esc(c.where)}</span><span style="flex:2 1 260px" class="muted">${esc(c.what)}: ${esc(c.from)} → <span class="was" style="font-size:14px">${esc(c.to)}</span></span><button class="btn ghost" data-action="undo" data-k="${esc(c.k)}"><ha-icon icon="mdi:undo"></ha-icon>Undo</button></div>`).join("") : '<p class="muted" style="margin:0">No changes: everything matches the panel.</p>'}</div>` : "";
      const progress = this._progress(tabNames);
      main = `${waitNote ? `<div style="margin:16px 24px 0">${waitNote}</div>` : ""}${progress}${info.armed ? '<div class="banner warn">The system is armed. Values are shown as last read; reading and changes are blocked until it is disarmed.</div>' : '<div class="banner info">Read-only session. Changes show in the bar below; saving to the panel comes in phase 2.</div>'}
        <div class="body grow"><div class="tabs" role="tablist" aria-label="Installer sections">${tabs}</div>
        <section class="content">${this._readNotice(s.tab)}${content}</section>${detail}</div>
        <div class="bar">${review}<div class="line"><span class="grow"><span class="was" style="font-size:14px;font-weight:700">${changes.length}</span> ${changes.length === 1 ? "change" : "changes"} not on the panel</span>
        <button class="btn" data-action="review">${s.review ? "Hide review" : "Review changes"}</button>
        <button class="btn ghost" data-action="discard" ${changes.length ? "" : "disabled"}>Discard all</button>
        <button class="btn pri" disabled title="Saving comes in phase 2">Save to panel (phase 2)</button></div></div>`;
    }
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><div class="wrap">${top}${error}${main}</div>`;
    this._menu();
    this._trace("status");
  }
}

// Keep each panel's reads, credentials, timers and pending replies on its
// own element. Replacing it invokes disconnectedCallback on the old view.
class DscPanelHost extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this.select();
  }
  select(entryId) {
    const view = document.createElement("dsc-neo-panel-view");
    view.target = entryId;
    view.addEventListener("select-panel", event => {
      if (view === this.view) this.select(event.detail);
    });
    this.view = view;
    this.shadowRoot.replaceChildren(view);
    view.narrow = this._narrow;
    view.panel = this._panel;
    if (this._hass) view.hass = this._hass;
  }
  set hass(value) { this._hass = value; this.view.hass = value; }
  set narrow(value) { this._narrow = value; this.view.narrow = value; }
  set panel(value) { this._panel = value; this.view.panel = value; }
}
if (!customElements.get("dsc-neo-panel")) {
  customElements.define("dsc-neo-panel-view", DscNeoPanel);
  customElements.define("dsc-neo-panel", DscPanelHost);
}
else {
  // A newer copy of this script was loaded while the page was open (HA
  // restarted after an update): the browser keeps the old element until the
  // page is reloaded (seen 2026-12-12). The open page shows a banner.
  window.__dscNeoPanelStale = true;
  window.dispatchEvent(new Event("dsc-neo-panel-stale"));
}
