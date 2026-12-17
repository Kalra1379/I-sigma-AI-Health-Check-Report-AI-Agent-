/* iSigma dashboard. Plain JavaScript, no build step. Hash routes:
   #/                     overview (all sites) or onboarding
   #/check[/scanId]       free health check of any URL
   #/site/:id[/tab]       site workspace: overview | report | approvals | security | database | fixes | updates | monitor | connect | settings
   #/fix/:id              fix receipt
*/
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const view = () => $("#view");
  let CUR_FIX_SITE = null;
  let H = {}, SITES = [], META = {}, POLL = null, CHAT = { open: false, msgs: [], site: null, busy: false };
  let DOCK = { timer: null, seen: {}, active: [] };
  // Admin mode (default, stored as "simple") shows grades, plain-language issues and one-click fixes; Developer mode adds the technical layer.
  let ME = null; // the signed-in user: super admin (everything) or a company admin (own sites)
  const SUPERU = () => !ME || ME.role === "super";
  let MODE = localStorage.getItem("isigma_mode") === "dev" ? "dev" : "simple";
  const DEV = () => MODE === "dev";
  document.body.classList.toggle("dev", DEV());
  const LOGO = "/assets/logo.jpg";
  const APP_VERSION = "2.2.2"; // keep in sync with backend/isigma/__init__.py
  const ICON = {
    home: '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z"/>',
    check: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    site: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/>',
    bolt: '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
    shield: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    wrench: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z"/>',
    receipt: '<path d="M5 3h14v18l-3-2-2 2-2-2-2 2-2-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
    chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
    db: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    plug: '<path d="M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4"/>',
    file: '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
    box: '<path d="m21 8-9-5-9 5 9 5zM3 8v8l9 5 9-5V8M12 13v8"/>',
    pulse: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
    building: '<path d="M4 21V5a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v16M15 9h4a1 1 0 0 1 1 1v11M3 21h18M8 8h3M8 12h3M8 16h3"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
    code: '<path d="m8 8-4 4 4 4M16 8l4 4-4 4M14 5l-4 14"/>',
    tick: '<path d="M20 6 9 17l-5-5"/>',
    smile: '<circle cx="12" cy="12" r="9"/><path d="M8.5 14a4 4 0 0 0 7 0M9 9.5h.01M15 9.5h.01"/>',
  };
  const svg = (k, cls = "ic") => `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICON[k] || ""}</svg>`;

  // ---------------------------------------------------------------- live fix progress
  const FSTEPS = ["Prepare & baseline", "Restore point", "Change in WordPress", "Clear caches", "Verify pages", "Result"];
  const stepIdx = (p) => (p < 45 ? 0 : p < 55 ? 1 : p < 66 ? 2 : p < 75 ? 3 : p < 100 ? 4 : 5);
  const FINAL = { verified: ["ok", "Verified and kept"], rolled_back: ["warn", "Rolled back safely"], blocked: ["warn", "Stopped before changing anything"],
    failed: ["bad", "Failed: nothing kept"], rejected: ["", "Declined"], undone: ["", "Undone"], superseded: ["", "No longer needed"] };
  function fixProgress(fx, compact) {
    const running = ["running", "queued"].includes(fx.status);
    const waiting = fx.status === "awaiting_approval";
    const p = running ? Math.max(3, fx.progress || (fx.status === "queued" ? 3 : 8)) : waiting ? 0 : 100;
    const fin = FINAL[fx.status];
    const cls = running ? "run" : fin ? fin[0] : "";
    const last = (fx.timeline || []).slice(-1)[0] || {};
    const now = running ? (fx.status === "queued" ? "Queued: waiting for the fix before it to finish" : (last.title || "Starting…") + (last.detail ? " · " + last.detail : ""))
      : waiting ? "Waiting for your approval" : (fin ? fin[1] : fx.status) + (last.title && fin ? " · " + last.title : "");
    if (compact) return `<div class="inline-prog"><div class="lbl"><span>${esc(running ? (fx.last_step || last.title || (fx.status === "queued" ? "Queued" : "Starting")) : fin ? fin[1] : "")}</span><span>${p}%</span></div>
      <div class="progress thin ${cls}"><div style="width:${p}%"></div></div></div>`;
    const cur = stepIdx(p);
    const bad = ["rolled_back", "failed", "blocked"].includes(fx.status);
    return `<div class="fxp"><div class="head"><div><div class="label">${running ? "Fixing now" : waiting ? "Not started" : "Finished"}</div>
        <b style="font-size:15px">${esc(fx.change || fx.title || "")}</b></div><span class="pct ${bad ? "c-mid" : fx.status === "verified" ? "c-good" : ""}">${p}%</span></div>
      <div class="progress ${cls}"><div style="width:${p}%"></div></div>
      <div class="now">${running ? '<span class="spin"></span> ' : ""}${esc(now).slice(0, 260)}</div>
      <div class="stepper">${FSTEPS.map((t, i) => {
        let st = "";
        if (running) st = i < cur ? "done" : i === cur ? "now" : "";
        else if (fx.status === "verified") st = "done";
        else if (bad) { const b = fx.status === "rolled_back" ? 4 : Math.min(4, stepIdx(fx.stopped_at || 0)); st = i < b ? "done" : i === b ? "bad" : ""; }
        return `<div class="st ${st}"><i>${st === "done" ? "✓" : st === "bad" ? "!" : i + 1}</i>${t}</div>`; }).join("")}</div></div>`;
  }
  // Poll one fix and keep a container updated until it finishes. Returns a stop function.
  function trackFix(id, el, onDone) {
    let stop = false;
    const tick = async () => {
      if (stop || !el.isConnected) return;
      try {
        const fx = await api("/fixes/" + id);
        el.innerHTML = fixProgress(fx);
        // just-approved fixes in a batch can still read "awaiting approval" for a moment: keep following them
        if (["running", "queued", "awaiting_approval"].includes(fx.status)) setTimeout(tick, fx.status === "awaiting_approval" ? 2000 : 1200);
        else if (onDone) onDone(fx);
      } catch (e) { el.innerHTML = `<div class="notice bad">${esc(e.message)}</div>`; }
    };
    tick();
    return () => { stop = true; };
  }
  function progressModal(title, ids, siteId) {
    const m = document.createElement("div");
    m.className = "modal-bg";
    m.innerHTML = `<div class="modal" role="dialog" aria-label="Fix progress"><div class="row between"><h2>${esc(title)}</h2><button class="btn sm" data-close>✕</button></div>
      <p class="mut small">Each fix: baseline of your key pages → restore point → the change inside WordPress → caches cleared → pages verified on desktop and phone →
      kept, or rolled back automatically. You can close this window: the agent keeps working and the live panel at the bottom right follows it.</p>
      <div class="stack" style="margin-top:14px">${ids.map((id) => `<div class="card" style="padding:16px" data-track="${esc(id)}"><div class="skel" style="height:60px"></div></div>`).join("")}</div>
      <div class="row" style="margin-top:16px" id="pm-acts"><button class="btn" data-close>Close</button></div></div>`;
    document.body.appendChild(m);
    const close = () => { closeModal(m); if (siteId && (location.hash || "").includes(siteId)) setTimeout(route, 200); };
    m._esc = close;
    $$("[data-close]", m).forEach((b) => (b.onclick = close));
    let left = ids.length;
    const results = [];
    $$("[data-track]", m).forEach((el) => trackFix(el.dataset.track, el, (fx) => {
      results.push(fx.status);
      el.insertAdjacentHTML("beforeend", `<div class="row" style="margin-top:10px"><a class="btn sm" href="#/fix/${esc(fx.id)}">Open the receipt →</a>
        ${fx.status === "verified" && fx.restore_point ? '<span class="small mut">Undo is one click on the receipt.</span>' : ""}</div>`);
      $$("a", el).forEach((a) => (a.onclick = () => m.remove()));
      if (--left === 0) {
        const good = results.filter((x) => x === "verified").length;
        const all = good === results.length;
        $(".modal", m).insertAdjacentHTML("afterbegin", `<div class="celebrate ${all ? "ok" : "warn"}"><svg viewBox="0 0 52 52"><circle cx="26" cy="26" r="24"/>${all ? '<path d="M15 27l7 7 15-15"/>' : '<path d="M26 14v16M26 37v1"/>'}</svg>
          <div><b>${all ? (good > 1 ? `All ${good} fixes verified and kept` : "Fixed and verified") : `${good} of ${results.length} kept`}</b>
          <span>${all ? "Your key pages passed every check after the change." : "The rest were not kept: anything changed was rolled back, so the site is as before for those. Open each receipt to see why."}</span></div></div>`);
        $("#pm-acts", m).insertAdjacentHTML("afterbegin", pill(all ? "green" : "amber", all ? "All done" : "Finished"));
        if (all && good) confetti();
        pollDock();
      }
    }));
    pollDock();
    return m;
  }

  // ---------------------------------------------------------------- api
  const token = () => localStorage.getItem("isigma_token") || "";
  let PENDING = 0;
  const loading = (d) => { PENDING = Math.max(0, PENDING + d); document.body.classList.toggle("loading", PENDING > 0); };
  async function api(path, opts = {}) {
    const quiet = path === "/fixes/active" || /^\/fixes\/[^/]+$/.test(path);
    if (!quiet) loading(1);
    try { return await api0(path, opts); } finally { if (!quiet) loading(-1); }
  }
  async function api0(path, opts = {}) {
    const r = await fetch("/api" + path, {
      method: opts.method || (opts.body ? "POST" : "GET"),
      headers: { "Content-Type": "application/json", ...(token() ? { Authorization: "Bearer " + token() } : {}) },
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    if (r.status === 401 && !path.startsWith("/health")) { login(); throw new Error("Sign in required"); }
    if (r.status === 402) { location.href = "/checkout"; throw new Error("Payment required"); }
    const data = await r.json().catch(() => ({}));
    if (r.status === 404 && data.detail === "Not Found")  // the page is newer than the running server process
      throw new Error("The iSigma server running now is older than this page, so it does not know this feature yet. Restart it: in the terminal running iSigma press Ctrl+C, then run ./start.sh again (PowerShell: .\\start.ps1), and reload this page.");
    if (!r.ok) throw new Error(data.detail || `Request failed (${r.status})`);
    return data;
  }
  // Notifications: stacked, top right, with an icon, a countdown bar and a close button.
  function toast(msg, ms = 4200, kind) {
    let box = $("#toasts");
    if (!box) { box = document.createElement("div"); box.id = "toasts"; box.className = "toasts"; box.setAttribute("aria-live", "polite"); document.body.appendChild(box); }
    msg = String(msg ?? "");
    kind = kind || (/^✓|saved|ready|connected|verified|resolved|restored|sent to|started|approved|all key pages ok/i.test(msg) ? "ok"
      : /^↺|rolled back|skipped|declined|problem|switched off/i.test(msg) ? "warn" : "info");
    const t = document.createElement("div");
    t.className = "toast " + kind; t.style.setProperty("--ms", ms + "ms");
    t.innerHTML = `<span class="ti">${{ ok: "✓", warn: "!", bad: "✕", info: "i" }[kind]}</span><div class="tm">${esc(msg.replace(/^[✓↺]\s*/, ""))}</div>
      <button class="tx" aria-label="Dismiss">✕</button><i class="tbar"></i>`;
    box.appendChild(t);
    while (box.children.length > 4) box.firstChild.remove();
    const close = () => { t.classList.add("out"); setTimeout(() => t.remove(), 260); };
    $(".tx", t).onclick = close;
    setTimeout(close, ms);
  }

  // A dialog that returns a promise with the value of the button pressed (null when dismissed).
  function modal({ title, icon, kind = "info", html = "", actions = [["Close", "", null]], dismiss = true }) {
    return new Promise((resolve) => {
      const m = document.createElement("div");
      m.className = "modal-bg";
      m.innerHTML = `<div class="modal narrow" role="dialog" aria-modal="true" aria-label="${esc(title)}">
        ${icon ? `<div class="m-icon ${kind}">${icon}</div>` : ""}<h2 class="m-title">${esc(title)}</h2><div class="m-body">${html}</div>
        <div class="row m-acts">${actions.map(([label, cls], i) => `<button class="btn ${cls}" data-v="${i}">${label}</button>`).join("")}</div></div>`;
      document.body.appendChild(m);
      const done = (v) => { closeModal(m); resolve(v); };
      if (dismiss) m.addEventListener("mousedown", (e) => { if (e.target === m) done(null); });
      m._esc = () => dismiss && done(null);
      $$("[data-v]", m).forEach((b) => (b.onclick = () => done(actions[+b.dataset.v][2])));
      setTimeout(() => { const p = $(".m-acts .primary, .m-acts .danger-solid", m); if (p) p.focus(); }, 60);
    });
  }
  const confirmBox = (title, html, ok = "Confirm", danger = false) => modal({ title, icon: danger ? "!" : "?", kind: danger ? "bad" : "info",
    html: `<p>${html}</p>`, actions: [["Cancel", "", false], [ok, danger ? "danger-solid" : "primary", true]] }).then(Boolean);
  function closeModal(m) { if (!m || m._closing) return; m._closing = true; m.classList.add("out"); setTimeout(() => m.remove(), 180); }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { const ms = $$(".modal-bg"); const m = ms[ms.length - 1]; if (m) { if (m._esc) m._esc(); else closeModal(m); } }
    if ((e.key === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName))) { e.preventDefault(); palette(); }
  });

  // Small confetti burst from the middle of the screen (only for fixes that were verified).
  function confetti() {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const box = document.createElement("div"); box.className = "confetti";
    const cols = ["#1f6fb2", "#2f8a3b", "#e0662b", "#f5a524", "#4aa3ec", "#0f172a"];
    box.innerHTML = Array.from({ length: 70 }, () => `<i style="--x:${(Math.random() * 2 - 1) * 420}px;--y:${-120 - Math.random() * 320}px;--r:${Math.random() * 720}deg;--d:${0.9 + Math.random() * 0.8}s;background:${cols[Math.floor(Math.random() * cols.length)]};${Math.random() > 0.5 ? "border-radius:50%;" : ""}"></i>`).join("");
    document.body.appendChild(box);
    setTimeout(() => box.remove(), 2200);
  }

  // Responsive tables: every data table scrolls inside its own box (never the page), and on phones each row
  // becomes a card with the column name in front of every value. Runs on everything rendered, including re-renders.
  function fitTables(root) {
    $$("table.t", root).forEach((t) => {
      if (!t.parentElement.classList.contains("tscroll")) {
        const w = document.createElement("div"); w.className = "tscroll";
        t.parentElement.insertBefore(w, t); w.appendChild(t);
      }
      const heads = $$("thead th", t).map((th) => th.textContent.trim());
      if (!heads.length) { t.classList.add("plain"); return; }
      t.classList.add("cards-sm");
      $$("tbody tr", t).forEach((tr) => [...tr.children].forEach((td, i) => { if (!td.hasAttribute("data-label")) td.setAttribute("data-label", heads[i] || ""); }));
    });
  }
  new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes) if (n.nodeType === 1 && (n.matches("table.t") || n.querySelector("table.t"))) fitTables(n.matches("table.t") ? n.parentElement : n); })
    .observe(document.body, { childList: true, subtree: true });

  // Ripple on every button press.
  document.addEventListener("pointerdown", (e) => {
    const b = e.target.closest(".btn"); if (!b || b.disabled) return;
    const r = b.getBoundingClientRect(), d = Math.max(r.width, r.height) * 2;
    const w = document.createElement("span"); w.className = "ripple";
    w.style.cssText = `width:${d}px;height:${d}px;left:${e.clientX - r.left - d / 2}px;top:${e.clientY - r.top - d / 2}px`;
    b.appendChild(w); setTimeout(() => w.remove(), 600);
  });

  // Page entrance: cards rise in once per navigation, numbers count up, bars grow.
  function animateIn() {
    const v = view();
    v.classList.remove("enter"); void v.offsetWidth; v.classList.add("enter");
    clearTimeout(v._t); v._t = setTimeout(() => v.classList.remove("enter"), 1100);
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    $$(".kpi .val, .stat .big, .donut .v b, [data-count]", v).forEach((el) => {
      const node = [...el.childNodes].find((n) => n.nodeType === 3 && /^\s*\d+(\.\d+)?/.test(n.textContent));
      if (!node) return;
      const txt = node.textContent, m = txt.match(/^(\s*)(\d+(?:\.\d+)?)(.*)$/s), end = parseFloat(m[2]), dec = (m[2].split(".")[1] || "").length;
      if (!end) return;
      const t0 = performance.now(), dur = 800;
      const step = (t) => { const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
        node.textContent = m[1] + (end * e).toFixed(dec) + m[3]; if (k < 1 && node.isConnected) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    });
  }

  // Command palette (Ctrl+K or /): jump to any site, tab or action.
  function palette() {
    if ($(".palette-bg")) return;
    const cur = (location.hash || "#/").split("/");
    const siteId = cur[1] === "site" ? cur[2] : null;
    const items = [
      ["home", "Command center", "#/", "Overview of every site"],
      ["grid", "All sites", "#/sites", "Search, filter and open any site"],
      ["wrench", "Fix center (all sites)", "#/fixcenter", "Every fix waiting for approval"],
      ["receipt", "Activity & receipts", "#/activity", "Every change on every site"],
      ["shield", "Needs attention", "#/attention", "Incidents, disconnected or outdated sites"],
      ["check", "Run a free health check", "#/check", "Any website, nothing installed"],
      ["plus", "Add a site", "#/add", "Start caring for a new website"],
      ...SITES.map((x) => ["site", x.name, "#/site/" + x.id, x.url + (x.approvals ? ` · ${x.approvals} waiting` : "")]),
      ...SITES.filter((x) => x.approvals).map((x) => ["wrench", `Fix center: ${x.name}`, `#/site/${x.id}/approvals`, `${x.approvals} fix${x.approvals > 1 ? "es" : ""} waiting for approval`]),
      ...(siteId ? TAB_LIST.map(([k, l, ic]) => [ic, l, `#/site/${siteId}/${k}`, "This site"]) : []),
    ];
    const bg = document.createElement("div");
    bg.className = "modal-bg palette-bg";
    bg.innerHTML = `<div class="palette" role="dialog" aria-label="Search"><div class="pin">${svg("search", "")}<input type="text" placeholder="Jump to a site, tab or action…" aria-label="Search" autocomplete="off"><kbd>Esc</kbd></div><div class="plist"></div>
      <div class="pfoot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>Enter</kbd> open</span><span><kbd>Ctrl</kbd><kbd>K</kbd> anywhere</span></div></div>`;
    document.body.appendChild(bg);
    const inp = $("input", bg), list = $(".plist", bg);
    let sel = 0, hits = items;
    const draw = () => {
      const q = inp.value.trim().toLowerCase();
      hits = items.filter((i) => !q || (i[1] + " " + i[3]).toLowerCase().includes(q)).slice(0, 12);
      sel = Math.min(sel, Math.max(0, hits.length - 1));
      list.innerHTML = hits.map((i, n) => `<a href="${esc(i[2])}" class="${n === sel ? "on" : ""}">${svg(i[0])}<span><b>${esc(i[1])}</b><small>${esc(i[3])}</small></span><span class="ret">↵</span></a>`).join("")
        || '<div class="empty small">Nothing matches.</div>';
      $$("a", list).forEach((a) => (a.onclick = () => closeModal(bg)));
    };
    inp.oninput = () => { sel = 0; draw(); };
    inp.onkeydown = (e) => {
      if (e.key === "ArrowDown") { sel = Math.min(hits.length - 1, sel + 1); draw(); e.preventDefault(); }
      if (e.key === "ArrowUp") { sel = Math.max(0, sel - 1); draw(); e.preventDefault(); }
      if (e.key === "Enter" && hits[sel]) { location.hash = hits[sel][2]; closeModal(bg); }
    };
    bg.addEventListener("mousedown", (e) => { if (e.target === bg) closeModal(bg); });
    draw(); inp.focus();
  }

  // ---------------------------------------------------------------- charts: one hue per chart, thin marks, hover tooltips
  // Horizontal bars: rows = [{label, value, text, tip, flag}] (largest first). Value text sits right of the track.
  function hbars(rows, opts = {}) {
    if (!rows.length) return `<div class="empty small">${esc(opts.empty || "No data yet.")}</div>`;
    const max = Math.max(...rows.map((r) => r.value), opts.max || 0) || 1;
    return `<div class="hb">${rows.map((r) => `<div class="hb-row" data-tip="${esc(r.tip || r.label + ": " + r.text)}">
      <span class="hb-l" title="${esc(r.label)}">${esc(r.label)}${r.flag ? " " + r.flag : ""}</span>
      <span class="hb-t"><i style="width:${Math.max(1.5, (r.value / max) * 100)}%"></i></span><span class="hb-v">${esc(r.text)}</span></div>`).join("")}</div>`;
  }
  // Meter against a budget (e.g. autoloaded settings vs 800 KB): status colour + label, never colour alone.
  function meter(value, budget, unit) {
    const pct = Math.min(100, (value / (budget * 2)) * 100), over = value > budget;
    return `<div class="meter" data-tip="${esc(`${value.toLocaleString()} ${unit} of a ${budget.toLocaleString()} ${unit} budget`)}"><div class="mt"><i class="${over ? "bad" : "ok"}" style="width:${pct}%"></i><b style="left:50%"></b></div>
      <div class="row between tiny mut"><span>0</span><span>budget ${budget.toLocaleString()} ${unit}</span><span>${(budget * 2).toLocaleString()}+</span></div>
      <div class="small" style="margin-top:4px">${over ? "⚠" : "✓"} <b>${value.toLocaleString()} ${unit}</b> · ${over ? "over budget" : "within budget"}</div></div>`;
  }
  // Line over time: points = [{t, v}], one series, y from 0, hover crosshair with tooltip.
  function lineChart(points, fmt, label) {
    if (points.length < 2) return `<div class="empty small">The trend appears after the next analysis${points.length ? ` (now ${esc(fmt(points[0].v))})` : ""}.</div>`;
    const W = 600, Hh = 170, L = 46, R = 12, T = 12, B = 26;
    const t0 = points[0].t, t1 = points[points.length - 1].t, vmax = Math.max(...points.map((p) => p.v)) * 1.15 || 1;
    const x = (t) => L + ((t - t0) / (t1 - t0 || 1)) * (W - L - R), y = (v) => T + (1 - v / vmax) * (Hh - T - B);
    const grid = [0, 0.5, 1].map((k) => `<line x1="${L}" x2="${W - R}" y1="${y(vmax * k)}" y2="${y(vmax * k)}" class="gl"/><text x="${L - 6}" y="${y(vmax * k) + 4}" class="ax" text-anchor="end">${esc(fmt(vmax * k))}</text>`).join("");
    const path = points.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ");
    const data = esc(JSON.stringify(points.map((p) => [x(p.t), y(p.v), date(p.t) + " " + time(p.t), fmt(p.v)])));
    return `<div class="lc" data-pts="${data}" aria-label="${esc(label)}"><svg viewBox="0 0 ${W} ${Hh}" role="img">
      ${grid}<path d="${path}" class="ln"/>${points.map((p) => `<circle cx="${x(p.t)}" cy="${y(p.v)}" r="4" class="pt"/>`).join("")}
      <line class="xh" x1="0" x2="0" y1="${T}" y2="${Hh - B}" style="display:none"/>
      <text x="${L}" y="${Hh - 6}" class="ax">${esc(date(t0))}</text><text x="${W - R}" y="${Hh - 6}" class="ax" text-anchor="end">${esc(date(t1))}</text></svg></div>`;
  }
  // one floating tooltip for every chart
  (() => {
    const tip = document.createElement("div"); tip.className = "ctip"; document.body.appendChild(tip);
    const show = (html, e) => { tip.innerHTML = html; tip.style.display = "block"; const w = tip.offsetWidth;
      tip.style.left = Math.min(innerWidth - w - 8, e.clientX + 14) + "px"; tip.style.top = e.clientY + 14 + "px"; };
    document.addEventListener("mousemove", (e) => {
      const t = e.target.closest && e.target.closest("[data-tip]");
      const lc = e.target.closest && e.target.closest(".lc");
      $$(".lc .xh").forEach((l) => { if (!lc || !lc.contains(l)) l.style.display = "none"; });
      if (lc) {
        const svgEl = $("svg", lc), r = svgEl.getBoundingClientRect(), pts = JSON.parse(lc.dataset.pts);
        const vx = ((e.clientX - r.left) / r.width) * 600;
        const p = pts.reduce((a, b) => (Math.abs(b[0] - vx) < Math.abs(a[0] - vx) ? b : a));
        const xh = $(".xh", lc); xh.setAttribute("x1", p[0]); xh.setAttribute("x2", p[0]); xh.style.display = "";
        return show(`<b>${esc(p[3])}</b><span>${esc(p[2])}</span>`, e);
      }
      if (t) return show(esc(t.dataset.tip), e);
      tip.style.display = "none";
    });
  })();

  // The database bloat report: charts + the common problems checklist (used in the Database tab and the reports).
  const DBST = { found: ["bad", "⚠", "Problem found"], warn: ["warn", "!", "Worth a look"], ok: ["ok", "✓", "OK"], unknown: ["unk", "?", "Not checked yet"] };
  function commonProblems(list, compact) {
    const n = (k) => list.filter((c) => c.status === k).length;
    return `<div class="row" style="gap:8px;margin:6px 0 12px">${["found", "warn", "ok", "unknown"].filter((k) => n(k)).map((k) => `<span class="dbs ${DBST[k][0]}">${DBST[k][1]} ${n(k)} ${DBST[k][2].toLowerCase()}</span>`).join("")}</div>
      <div class="dbcommon ${compact ? "compact" : ""}">${list.map((c) => `<div class="dbc ${DBST[c.status][0]}"><span class="ic">${DBST[c.status][1]}</span>
        <div><b>${esc(c.title)}</b><small>${esc(c.why)}</small></div><span class="dbd"><span class="dbs ${DBST[c.status][0]}">${DBST[c.status][2]}</span><span class="tiny mut">${esc(c.detail || "")}</span></span></div>`).join("")}</div>`;
  }
  function bloatReport(r) {
    const b = r.bloat || {}, mbf = (x) => (x >= 1024 ? (x / 1024).toFixed(1) + " GB" : x >= 10 ? Math.round(x) + " MB" : (+x).toFixed(1) + " MB");
    const OWNF = { leftover: '<span class="pill red">leftover</span>', inactive: '<span class="pill amber">inactive</span>' };
    const has = b.top_tables && b.top_tables.length;
    const hist = (r.history || []).filter((h) => h.size_mb != null);
    return `<div class="card" style="margin-top:16px"><div class="row between"><div><h2>Database bloat report</h2>
        <div class="mut small">Where the space goes, what the clutter is made of, and how it changes over time.</div></div>
        ${b.total_mb != null ? `<span class="pill">${mbf(b.total_mb)} in total · ${mbf(b.overhead_mb || 0)} reclaimable</span>` : ""}</div>
      ${has ? `<div class="grid g2" style="margin-top:16px">
        <div><div class="label">Largest tables</div>${hbars(b.top_tables.map((t) => ({ label: t.name, value: t.mb, text: mbf(t.mb), flag: OWNF[t.status] || "",
            tip: `${t.name}: ${mbf(t.mb)} · ${(t.rows || 0).toLocaleString()} rows · ${t.owner || "unknown owner"}${t.overhead_mb >= 1 ? " · " + mbf(t.overhead_mb) + " reclaimable" : ""}` }))
            .concat(b.other_mb > 0 ? [{ label: "All other tables", value: b.other_mb, text: mbf(b.other_mb) }] : []))}</div>
        <div><div class="label">Space by owner</div>${hbars((b.by_owner || []).map(([k, v]) => ({ label: k, value: v, text: mbf(v) })))}</div>
        <div><div class="label">What the clutter is made of (rows)</div>${hbars((b.clutter || []).map(([k, v]) => ({ label: k, value: v, text: v.toLocaleString() })), { empty: "No clutter found. ✓" })}</div>
        <div><div class="label">Settings loaded on every page (autoload)</div>${b.autoload_kb != null ? meter(b.autoload_kb, 800, "KB") : '<div class="empty small">Not measured.</div>'}
          <div class="label" style="margin-top:18px">Database size over time</div>${lineChart(hist.map((h) => ({ t: h.t, v: h.size_mb })), mbf, "Database size over time")}</div>
      </div>` : `<div class="notice" style="margin-top:12px">The charts appear after the first inside analysis (Connect WordPress, or add a read-only database connection, then press <b>Analyze now</b>).</div>`}
      <h3 style="margin-top:20px">Common database problems on WordPress and PHP sites</h3>
      ${commonProblems(r.common || [])}</div>`;
  }

  // ---------------------------------------------------------------- site switcher (searchable, for any number of sites)
  function bindSwitcher(id, tab) {
    const btn = $("#swBtn"), pop = $("#swPop"), q = $("#swQ"), list = $("#swList");
    if (!btn) return;
    let sel = 0, hits = [];
    const draw = () => {
      const t = q.value.trim().toLowerCase();
      const rec = recent();
      hits = [...SITES].filter((x) => !t || (x.name + " " + x.url).toLowerCase().includes(t))
        .sort((a, b) => (t ? 0 : ((rec.indexOf(a.id) + 1 || 99) - (rec.indexOf(b.id) + 1 || 99))) || a.name.localeCompare(b.name)).slice(0, 50);
      sel = Math.min(sel, Math.max(0, hits.length - 1));
      list.innerHTML = hits.map((x, n) => `<a href="#/site/${x.id}/${tab}" class="${x.id === id ? "cur" : ""} ${n === sel ? "on" : ""}"><span class="grade g-${gradeOf(x.last_score)} sm">${gradeOf(x.last_score)}</span>
        <span class="t"><b>${esc(x.name)}</b><small>${esc(x.url.replace(/^https?:\/\//, ""))}</small></span>${x.approvals ? `<span class="count">${x.approvals}</span>` : ""}${x.id === id ? '<span class="here">current</span>' : ""}</a>`).join("")
        || '<div class="empty small">No site matches.</div>';
    };
    const close = (ev) => { if (ev && pop.contains(ev.target)) return; pop.classList.remove("open"); btn.setAttribute("aria-expanded", "false"); document.removeEventListener("click", close); };
    btn.onclick = (e) => {
      e.stopPropagation();
      if (pop.classList.contains("open")) return close();
      pop.classList.add("open"); btn.setAttribute("aria-expanded", "true"); q.value = ""; sel = 0; draw(); q.focus();
      setTimeout(() => document.addEventListener("click", close), 0);
    };
    q.oninput = () => { sel = 0; draw(); };
    q.onkeydown = (e) => {
      if (e.key === "ArrowDown") { sel = Math.min(hits.length - 1, sel + 1); draw(); e.preventDefault(); }
      if (e.key === "ArrowUp") { sel = Math.max(0, sel - 1); draw(); e.preventDefault(); }
      if (e.key === "Enter" && hits[sel]) location.hash = `#/site/${hits[sel].id}/${tab}`;
      if (e.key === "Escape") { close(); e.stopPropagation(); }
    };
  }

  // ---------------------------------------------------------------- fleet pages (work across every site)
  const siteStatus = (x) => [
    x.running ? `<span class="pill blue"><span class="spin"></span> ${x.running} running</span>` : x.approvals ? pill("amber", x.approvals + " to approve") : "",
    !usesConnector(x) ? pill("", "Checked by link") : !x.connector.connected ? pill("", "Not connected") : pluginOutdated(x.connector) ? pill("amber", "Connector update") : "",
    x.incidents_open ? pill("red", x.incidents_open + " incident" + (x.incidents_open > 1 ? "s" : "")) : "",
    x.paused ? pill("amber", "Paused") : "",
  ].filter(Boolean).join(" ") || pill("green", "Nothing pending");

  // Bulk actions on All sites: [key, button label, confirm title, confirm text, danger]
  const BULK = {
    scan: ["Run health check", "Run a health check on {n}?", "Each selected site gets a full health check (3 run at the same time; the rest wait in line). Sites already being checked are skipped. Nothing on the websites changes.", false],
    pause: ["Pause monitoring", "Pause {n}?", "iSigma stops monitoring the key pages, stops automatic health checks, the monthly report and scheduled email reports for these sites until you resume them. Their history, reports and settings are kept.", false],
    resume: ["Resume monitoring", "Resume {n}?", "Monitoring, automatic health checks, monthly reports and scheduled email reports start again on the usual schedule.", false],
    delete: ["Delete", "Delete {n}?", "This removes the selected sites and all their health checks, fixes, receipts, reports and schedules from iSigma. Nothing on the websites themselves changes, and an installed Connector plugin stays on WordPress. This cannot be undone.", true],
  };
  const siteCount = (n) => `${n} site${n === 1 ? "" : "s"}`;
  function sitesCsv(list) {
    const q = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const rows = [["Name", "Address", "Grade", "Score", "Last checked", "Waiting for approval", "Fixed (30 days)", "Open incidents", "Connector", "Paused"]]
      .concat(list.map((x) => [x.name, x.url, x.last_score != null ? gradeOf(x.last_score) : "", x.last_score ?? "", x.last_scan ? new Date(x.last_scan * 1000).toISOString().slice(0, 16).replace("T", " ") : "never",
        x.approvals || 0, x.fixed_30d || 0, x.incidents_open || 0, x.connector.connected ? "connected" : "not connected", x.paused ? "yes" : "no"]));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["﻿" + rows.map((r) => r.map(q).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" }));
    a.download = `isigma-sites-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }

  function viewSites() {
    const FILTERS = [["all", "All", () => true], ["approve", "Needs approval", (x) => x.approvals], ["running", "Fix running", (x) => x.running],
      ["low", "Grade D or F", (x) => x.last_score != null && x.last_score < 70], ["incident", "Incidents", (x) => x.incidents_open],
      ["disconnected", "Not connected", (x) => !x.connector.connected], ["update", "Connector update", (x) => pluginOutdated(x.connector)],
      ["paused", "Paused", (x) => x.paused]];
    const SORTS = { attention: ["Needs attention first", (a, b) => (b.approvals || 0) + (b.incidents_open || 0) * 5 - (a.approvals || 0) - (a.incidents_open || 0) * 5 || (a.last_score ?? 101) - (b.last_score ?? 101)],
      health: ["Lowest health first", (a, b) => (a.last_score ?? 101) - (b.last_score ?? 101)], name: ["Name A–Z", (a, b) => a.name.localeCompare(b.name)],
      checked: ["Checked longest ago", (a, b) => (a.last_scan || 0) - (b.last_scan || 0)] };
    const st = viewSites.st || (viewSites.st = { q: "", f: "all", sort: "attention", page: 0 });
    const PER = 25;
    // selection survives search, filters and pages; sites that no longer exist drop out
    st.sel = new Set([...(st.sel || [])].filter((id) => SITES.some((x) => x.id === id)));
    let rows = [];
    view().innerHTML = `<div class="topbar"><div><div class="eyebrow">Fleet</div><h1>All sites</h1><div class="purpose">Every website under care. Search, filter and open any site; tick sites to check, pause, export or delete many at once.</div></div>
        <a class="btn primary" href="#/add">+ Add a site</a></div>
      <div class="card" style="padding:0;overflow:hidden">
        <div class="fleet-tools"><div class="fsearch">${svg("search", "")}<input type="text" id="fq" placeholder="Search by name or address…" value="${esc(st.q)}"></div>
          <div class="chips" id="fchips">${FILTERS.map(([k, l, fn]) => `<button class="${st.f === k ? "on" : ""}" data-f="${k}">${l} <span>${SITES.filter(fn).length}</span></button>`).join("")}</div>
          <select id="fsort">${Object.entries(SORTS).map(([k, [l]]) => `<option value="${k}" ${st.sort === k ? "selected" : ""}>${l}</option>`).join("")}</select></div>
        <div class="bulkbar" id="bulkbar" role="toolbar" aria-label="Bulk actions" hidden>
          <b id="bsel"></b><span class="small" id="ball"></span>
          <div class="row bulk-acts">
            <button class="btn sm" data-bulk="scan">${svg("search", "")} Run health check</button>
            <select id="bauto" aria-label="How the agent fixes"><option value="">How the agent fixes…</option>${Object.entries(META.autonomy || {}).map(([k, v]) => `<option value="${k}">${esc(v.split(" — ")[0])}</option>`).join("")}</select>
            <button class="btn sm" data-bulk="pause">Pause monitoring</button>
            <button class="btn sm" data-bulk="resume">Resume monitoring</button>
            <button class="btn sm" id="bcsv">Export CSV</button>
            <button class="btn sm danger" data-bulk="delete">Delete</button>
            <button class="btn sm ghost" id="bclear">Clear selection</button></div></div>
        <div style="overflow-x:auto"><table class="t fleet"><thead><tr><th class="cb"><input type="checkbox" id="fall" aria-label="Select all sites on this page"></th><th>Site</th><th>Health</th><th>Status</th><th>Fixed (30 d)</th><th>Checked</th><th></th></tr></thead><tbody id="frows"></tbody></table></div>
        <div class="row between fleet-foot"><span class="small mut" id="fcount"></span><div class="row" id="fpages"></div></div></div>`;
    const draw = () => {
      const t = st.q.trim().toLowerCase();
      const fn = (FILTERS.find((x) => x[0] === st.f) || FILTERS[0])[2];
      rows = SITES.filter((x) => fn(x) && (!t || (x.name + " " + x.url).toLowerCase().includes(t))).sort(SORTS[st.sort][1]);
      const pages = Math.max(1, Math.ceil(rows.length / PER));
      st.page = Math.min(st.page, pages - 1);
      $("#frows").innerHTML = rows.slice(st.page * PER, st.page * PER + PER).map((x) => `<tr class="click ${st.sel.has(x.id) ? "sel" : ""}" data-go="#/site/${x.id}">
        <td class="cb"><input type="checkbox" data-sel="${x.id}" ${st.sel.has(x.id) ? "checked" : ""} aria-label="Select ${esc(x.name)}"></td>
        <td><span class="site"><span class="grade g-${gradeOf(x.last_score)}">${gradeOf(x.last_score)}</span><span><b>${esc(x.name)}</b><span>${esc(x.url)}</span></span></span></td>
        <td><div class="row" style="gap:8px;flex-wrap:nowrap"><b>${x.last_score ?? "–"}</b><div class="mini-bar"><div class="b-${scoreCls(x.last_score || 0)}" style="width:${x.last_score || 0}%"></div></div></div></td>
        <td>${siteStatus(x)}</td>
        <td>${x.fixed_30d ? `<b>${x.fixed_30d}</b> <span class="mut small">verified</span>` : '<span class="mut small">–</span>'}</td>
        <td class="mut small">${ago(x.last_scan)}</td>
        <td style="text-align:right;white-space:nowrap">${x.approvals ? `<a class="btn sm primary" href="#/site/${x.id}/approvals">Review ${x.approvals}</a>` : `<a class="btn sm" href="#/site/${x.id}">Open</a>`}</td></tr>`).join("")
        || `<tr><td colspan="7"><div class="empty">${SITES.length ? "No site matches this search or filter." : 'No sites yet. <a href="#/add">Add your first site →</a>'}</div></td></tr>`;
      $("#fcount").textContent = `${rows.length} of ${SITES.length} site${SITES.length === 1 ? "" : "s"}`;
      $("#fpages").innerHTML = pages > 1 ? Array.from({ length: pages }, (_, i) => `<button class="btn sm ${i === st.page ? "primary" : ""}" data-p="${i}">${i + 1}</button>`).join("") : "";
      $$("[data-p]").forEach((b) => (b.onclick = () => { st.page = +b.dataset.p; draw(); }));
      $$("tr.click").forEach((tr) => (tr.onclick = (e) => { if (!e.target.closest("a, input, td.cb")) location.hash = tr.dataset.go; }));
      $$("#frows [data-sel]").forEach((c) => (c.onchange = () => { c.checked ? st.sel.add(c.dataset.sel) : st.sel.delete(c.dataset.sel); c.closest("tr").classList.toggle("sel", c.checked); bar(); }));
      $$("#frows td.cb").forEach((td) => (td.onclick = (e) => { if (e.target === td) { const c = $("input", td); c.checked = !c.checked; c.onchange(); } }));
      bar();
    };
    const pageIds = () => rows.slice(st.page * PER, st.page * PER + PER).map((x) => x.id);
    // the toolbar, the header checkbox and the "select all N" offer follow the selection
    const bar = () => {
      const n = st.sel.size, onPage = pageIds(), hdr = $("#fall");
      const picked = onPage.filter((id) => st.sel.has(id)).length;
      hdr.checked = onPage.length > 0 && picked === onPage.length;
      hdr.indeterminate = picked > 0 && picked < onPage.length;
      hdr.disabled = !onPage.length;
      $("#bulkbar").hidden = !n;
      if (!n) return;
      $("#bsel").textContent = `${siteCount(n)} selected`;
      const notSel = rows.filter((x) => !st.sel.has(x.id)).length;
      $("#ball").innerHTML = notSel && hdr.checked ? `<button class="linkbtn" id="ballb">Select all ${rows.length} sites that match</button>` : n === SITES.length && n > 1 ? '<span class="mut">every site is selected</span>' : "";
      if ($("#ballb")) $("#ballb").onclick = () => { rows.forEach((x) => st.sel.add(x.id)); draw(); };
      const chosen = SITES.filter((x) => st.sel.has(x.id));
      $('[data-bulk="pause"]').hidden = !chosen.some((x) => !x.paused);
      $('[data-bulk="resume"]').hidden = !chosen.some((x) => x.paused);
    };
    $("#fall").onchange = (e) => { pageIds().forEach((id) => (e.target.checked ? st.sel.add(id) : st.sel.delete(id))); draw(); };
    $("#bclear").onclick = () => { st.sel.clear(); draw(); };
    $("#bcsv").onclick = () => { const l = SITES.filter((x) => st.sel.has(x.id)); sitesCsv(l); toast(`Exported ${siteCount(l.length)}`, 3000, "ok"); };
    const runBulk = async (btn, action, value, label) => {
      const chosen = SITES.filter((x) => st.sel.has(x.id));
      if (!chosen.length) return;
      const [, title, text, danger] = BULK[action] || [null, `Change ${siteCount(chosen.length)}?`, `The agent will use “${esc(label)}” on the selected sites. You can change it per site in Settings at any time.`, false];
      const names = chosen.slice(0, 8).map((x) => `<li><b>${esc(x.name)}</b> <span class="mut small">${esc(x.url)}</span></li>`).join("") + (chosen.length > 8 ? `<li class="mut">and ${chosen.length - 8} more</li>` : "");
      if (!(await confirmBox(title.replace("{n}", siteCount(chosen.length)), `${text}</p><ul class="bulk-names">${names}</ul><p>`,
        action === "delete" ? `Delete ${siteCount(chosen.length)}` : action === "autonomy" ? "Apply" : BULK[action][0], danger))) return;
      await act(btn, async () => {
        const r = await api("/sites/bulk-action", { body: { action, site_ids: chosen.map((x) => x.id), ...(value ? { value } : {}) } });
        const verb = { delete: "deleted", scan: "queued for a health check", pause: "paused", resume: "resumed", autonomy: "updated" }[action];
        const bad = r.results.filter((x) => !x.ok), skipped = r.results.filter((x) => x.ok && /already/.test(x.message));
        toast(`${siteCount(r.done - skipped.length)} ${verb}` + (skipped.length ? ` · ${skipped.length} already being checked` : "") + (bad.length ? ` · ${bad.length} failed: ${bad[0].message}` : ""), 6000, bad.length ? "warn" : "ok");
        if (action === "delete") r.results.filter((x) => x.ok).forEach((x) => st.sel.delete(x.site_id));
        SITES = await api("/sites");
        renderSide((location.hash || "#/").split("/"));
        $$("#fchips button").forEach((b) => { const f = FILTERS.find((x) => x[0] === b.dataset.f); $("span", b).textContent = SITES.filter(f[2]).length; });
        st.sel = new Set([...st.sel].filter((id) => SITES.some((x) => x.id === id)));
        draw();
      });
    };
    $$("[data-bulk]").forEach((b) => (b.onclick = () => runBulk(b, b.dataset.bulk)));
    $("#bauto").onchange = (e) => { const v = e.target.value; if (!v) return; const label = e.target.selectedOptions[0].textContent; e.target.value = ""; runBulk(null, "autonomy", v, label); };
    $("#fq").oninput = (e) => { st.q = e.target.value; st.page = 0; draw(); };
    $("#fsort").onchange = (e) => { st.sort = e.target.value; draw(); };
    $$("#fchips button").forEach((b) => (b.onclick = () => { st.f = b.dataset.f; st.page = 0; $$("#fchips button").forEach((x) => x.classList.toggle("on", x === b)); draw(); }));
    draw();
    $("#fq").focus();
  }

  // One approval queue for every site, grouped by site.
  async function viewFleetFix() {
    const r = await api("/fixes?status=awaiting_approval&limit=1000");
    const by = {};
    r.fixes.forEach((f) => (by[f.site_id] = by[f.site_id] || []).push(f));
    const groups = Object.entries(by).sort((a, b) => b[1].length - a[1].length);
    view().innerHTML = `<div class="topbar"><div><div class="eyebrow">Fleet</div><h1>Fix center</h1><div class="purpose">Every fix waiting for your approval, on every site. Approving checks that site's WordPress connection live first.</div></div>
        <span class="pill ${r.fixes.length ? "amber" : "green"}">${r.fixes.length ? `${r.fixes.length} waiting on ${groups.length} site${groups.length > 1 ? "s" : ""}` : "Nothing waiting"}</span></div>
      ${groups.length ? groups.map(([sid, list]) => { const x = SITES.find((y) => y.id === sid) || { name: list[0].site_name, connector: {} };
        return `<div class="card fgroup"><div class="row between"><div class="row"><span class="grade g-${gradeOf(x.last_score)}">${gradeOf(x.last_score)}</span><div><h2>${esc(x.name)}</h2>
            <div class="small mut">${list.length} waiting · ${x.connector.connected ? "connected" : '<span class="c-mid">not connected: fixes cannot run</span>'}</div></div></div>
            <div class="row"><a class="btn sm" href="#/site/${sid}/approvals">Open Fix center</a><button class="btn sm primary" data-all="${sid}">Approve all ${list.length}</button></div></div>
          ${list.map((f) => `<div class="fx-row"><span></span><span class="pri ${f.tier === "L2" ? "P2" : "P3"}">${f.tier || ""}</span>
            <div class="fx-main"><b>${esc(f.change || f.title)}</b><div class="small mut">${esc(f.title)} · waiting ${ago(f.created)}</div></div>
            <div class="row fx-acts"><a class="btn sm ghost" href="#/fix/${f.id}">Details</a><button class="btn sm" data-dec="${f.id}">Decline</button><button class="btn sm primary" data-one="${f.id}" data-site="${sid}">Approve</button></div></div>`).join("")}</div>`; }).join("")
        : `<div class="card"><div class="empty"><div class="m-icon ok" style="margin:0 auto 12px">✓</div><b>Nothing is waiting for approval.</b><br>When the agent proposes a fix on any site, it appears here.</div></div>`}`;
    $$("[data-one]").forEach((b) => (b.onclick = () => { const f = r.fixes.find((x) => x.id === b.dataset.one);
      approveFlow(b.dataset.site, { title: "Approve this fix?", items: [{ change: f.change || f.title }], run: async () => [(await api(`/fixes/${f.id}/approve`, { body: {} })).id] }); }));
    $$("[data-all]").forEach((b) => (b.onclick = () => { const list = by[b.dataset.all];
      approveFlow(b.dataset.all, { title: `Approve all ${list.length} fixes on this site?`, items: list.map((f) => ({ change: f.change || f.title })), ok: `Approve ${list.length} and fix`,
        run: async () => { const x = await api(`/sites/${b.dataset.all}/approvals/approve-all`, { body: {} }); return x.approved ? list.map((f) => f.id) : []; } }); }));
    $$("[data-dec]").forEach((b) => (b.onclick = async () => {
      if (!(await confirmBox("Decline this fix?", "The agent will not apply it. You can approve it again later from the site's Fix center.", "Decline"))) return;
      act(b, async () => { await api(`/fixes/${b.dataset.dec}/reject`, { body: {} }); toast("Declined"); viewFleetFix(); }); }));
  }

  // Every change on every site, newest first, with filters.
  async function viewActivity() {
    const r = await api("/fixes?limit=500");
    const st = viewActivity.st || (viewActivity.st = { f: "all", q: "" });
    const F = [["all", "All"], ["verified", "Verified"], ["rolled_back", "Rolled back"], ["failed", "Failed"], ["running,queued", "Running"], ["awaiting_approval", "Waiting"], ["undone", "Undone"]];
    view().innerHTML = `<div class="topbar"><div><div class="eyebrow">Fleet</div><h1>Activity & receipts</h1><div class="purpose">Every change the agent made or proposed, on every site, with its receipt and undo.</div></div></div>
      <div class="card" style="padding:0;overflow:hidden"><div class="fleet-tools"><div class="fsearch">${svg("search", "")}<input type="text" id="aq" placeholder="Search changes or sites…" value="${esc(st.q)}"></div>
        <div class="chips" id="achips">${F.map(([k, l]) => `<button class="${st.f === k ? "on" : ""}" data-f="${k}">${l}</button>`).join("")}</div></div>
        <div style="overflow-x:auto"><table class="t"><thead><tr><th>When</th><th>Site</th><th>Change</th><th>Result</th><th>Receipt</th></tr></thead><tbody id="arows"></tbody></table></div></div>`;
    const draw = () => {
      const t = st.q.trim().toLowerCase(), want = st.f === "all" ? null : st.f.split(",");
      const rows = r.fixes.filter((f) => (!want || want.includes(f.status)) && (!t || ((f.change || "") + " " + (f.title || "") + " " + (f.site_name || "")).toLowerCase().includes(t))).slice(0, 200);
      $("#arows").innerHTML = rows.map((f) => `<tr><td class="small">${date(f.created)} ${time(f.created)}</td><td><a href="#/site/${f.site_id}">${esc(f.site_name || "")}</a></td>
        <td>${esc(f.change || f.title)}</td><td>${statusPill(f.status)}</td><td><a href="#/fix/${f.id}">${esc(f.receipt_no || "Open")}</a></td></tr>`).join("")
        || '<tr><td colspan="5"><div class="empty">Nothing matches.</div></td></tr>';
    };
    $("#aq").oninput = (e) => { st.q = e.target.value; draw(); };
    $$("#achips button").forEach((b) => (b.onclick = () => { st.f = b.dataset.f; $$("#achips button").forEach((x) => x.classList.toggle("on", x === b)); draw(); }));
    draw();
  }

  // Sites with a problem the owner must handle: incidents, not connected, Connector outdated, very low grade.
  function viewAttention() {
    const rows = [];
    SITES.forEach((x) => {
      if (x.incidents_open) rows.push([0, x, "red", `${x.incidents_open} open incident${x.incidents_open > 1 ? "s" : ""}`, "A key page failed. See what happened and what the agent did.", `#/site/${x.id}/monitor`, "Open monitoring"]);
      if (usesConnector(x) && x.check_mode !== "link" && !x.connector.connected) rows.push([1, x, "amber", "Not connected", "The agent can only look from outside. Connect WordPress to let it fix things.", `#/site/${x.id}/connect`, "Connect"]);
      else if (pluginOutdated(x.connector)) rows.push([2, x, "amber", `Connector ${x.connector.plugin_version} is outdated`, `Upload ${H.latest_plugin} for native fixes and the newest security checks.`, `#/site/${x.id}/connect`, "Update"]);
      if (x.last_score != null && x.last_score < 60) rows.push([3, x, "red", `Health ${x.last_score} (grade F)`, "Start with the Fix center: safe fixes raise the score fastest.", `#/site/${x.id}/approvals`, "Fix center"]);
      if (!x.last_scan) rows.push([4, x, "", "Never checked", "Run the first health check.", `#/site/${x.id}`, "Open"]);
    });
    rows.sort((a, b) => a[0] - b[0]);
    view().innerHTML = `<div class="topbar"><div><div class="eyebrow">Fleet</div><h1>Needs attention</h1><div class="purpose">Problems on any site that the agent cannot solve alone, most urgent first.</div></div></div>
      <div class="card">${rows.length ? rows.map(([, x, c, t, d, href, cta]) => `<div class="att"><span class="grade g-${gradeOf(x.last_score)}">${gradeOf(x.last_score)}</span>
          <div class="fx-main"><div class="row" style="gap:8px"><b>${esc(x.name)}</b>${pill(c, t)}</div><div class="small mut">${esc(d)}</div></div><a class="btn sm ${c === "red" ? "primary" : ""}" href="${href}">${cta}</a></div>`).join("")
        : '<div class="empty"><div class="m-icon ok" style="margin:0 auto 12px">✓</div><b>Every site is connected, up to date and healthy enough.</b></div>'}</div>`;
  }

  // ---------------------------------------------------------------- what's new in this version
  const RELEASE = {
    "2.2.2": [
      ["chart", "Fix progress in the Fix center", "See how many issues were fixed automatically, after your approval and manually, against what is still open, with a progress bar."],
      ["wrench", "Clear “fix it manually” messages", "When the agent cannot make a change, the Fix center says so plainly. Fix it yourself, press Mark as fixed manually, and the next health check confirms it."],
      ["tick", "Bulk select in approvals", "Tick fixes waiting for approval, or select all in an area, then approve or decline them together. The Fix center also has Select all and bulk Mark as fixed manually."],
      ["grid", "Bulk actions on All sites", "Tick sites, or select all, then run a health check, change how the agent fixes, pause or resume monitoring, export a CSV or delete them, all at once with a confirmation."],
      ["plug", "Connector download always works", "The isigma-connector.zip button downloads directly, also from a new tab or right after signing in again (it no longer answers “Sign in required”)."],
      ["file", "Clear WordPress install steps, no guessed links", "Connect WordPress explains each step in WordPress instead of opening /wp-admin, so sites with their own sign-in address work too."],
      ["wrench", "Approved fixes are confirmed inside WordPress", "After a fix, iSigma reads the setting or version back from WordPress and keeps the change only when it is really there; otherwise it rolls back."],
    ],
    "2.2.1": [
      ["file", "A clearer, business-focused PDF report", "A clean header, a plain-language summary, the important issues explained in full (why it matters, the exact fix and where we found it), optional items in a short list, and the technical details in an appendix."],
      ["shield", "More exact findings", "Every issue now shows the exact element or file, for example which embedded map has no title or which video makes the page heavy. Requests the browser cancelled itself are no longer reported as broken files."],
    ],
    "2.2.0": [
      ["home", "A landing page for iSigma", "The website at / shows the platform with a 3D globe, a live free health check, the features, how it works and pricing. The dashboard moved to /app."],
      ["user", "Sign-in for the super admin and for companies", "Companies register on the website, choose a plan and pay. They then get their own dashboard that starts empty and only shows their own websites."],
      ["building", "Companies page", "See every company that registered: plan, payment, websites, health checks, fixes and their activity. Confirm bank transfers, suspend or add companies."],
      ["file", "Payments", "Razorpay (UPI, cards, net banking), Stripe (cards) or bank transfer, with a test mode for trying it locally."],
    ],
    "2.1.0": [
      ["smile", "Admin and Developer mode", "Admin (the default) shows grades and every problem in plain words, with “Fix it for me”. Developer adds fix steps, evidence, risk tiers and the technical sections. Switch at the top of the page."],
      ["calendar", "Scheduled email reports", "Each site can email its PDF health report daily, weekly or monthly at the time you choose, to as many addresses as you like. Failed emails are retried."],
      ["mail", "Email set up in the dashboard", "Connect Gmail, Outlook, Zoho, Brevo, SendGrid or your host's mail server, and send a test email. No .env editing needed."],
      ["bolt", "Speed grade like GTmetrix", "Speed grade = 70% Performance (Lighthouse scoring of the phone test) + 30% Structure (speed best practices), with Web Vitals, fully loaded time, page size and requests."],
    ],
    "2.0.0": [
      ["grid", "Built for any number of sites", "The left sidebar is the same everywhere: Command center, All sites (search, filters, sorting, pages), one Fix center and one Activity log for every site, and Needs attention. Inside a site, its own section menu sits next to the content, and the site switcher searches all your sites."],
      ["plug", "Approve with a live connection check", "Approving first checks WordPress live: connected, fixes allowed, and where the change will be written."],
      ["wrench", "Fixes inside WordPress", "Design fixes go into the Elementor element or Additional CSS, scoped to one element, with live progress and a result screen."],
      ["shield", "Stronger security (Connector 1.5)", "Firewall runs before other plugins and checks JSON and cookies; deeper malware scan (wp-config, .htaccess, Elementor and ACF data, hidden admins, cron); signed method and query; optional IP allowlist."],
      ["file", "Better reports", "Executive summary, who-fixes-what and the agent's recent work, with the iSigma logo."],
    ],
  };
  function whatsNew(force) {
    const v = H.version, items = RELEASE[v];
    if (!SUPERU()) return; // company admins start fresh: no release notes about the platform
    if (!items || (!force && localStorage.getItem("isigma_seen") === v)) return;
    localStorage.setItem("isigma_seen", v);
    modal({ title: `What's new in iSigma ${v}`, icon: "✦", kind: "ok",
      html: `<div class="wn">${items.map(([ic, t, d]) => `<div>${svg(ic)}<span><b>${esc(t)}</b><small>${esc(d)}</small></span></div>`).join("")}</div>
        <p class="small mut" style="margin-top:14px">Update the Connector on each site to ${esc(H.latest_plugin)} (Connect WordPress → Download zip) to get every feature.</p>`,
      actions: [["Got it", "primary", true]] });
  }

  // ---------------------------------------------------------------- approve: live connection check, then fix
  // Right before anything is approved, the agent checks the WordPress connection live (signed request) and
  // shows where the change will be written. The Approve button only unlocks when WordPress accepts fixes.
  function approveFlow(siteId, { title, items = [], ok = "Approve and fix", run, after }) {
    const site = SITES.find((x) => x.id === siteId) || {};
    const m = document.createElement("div");
    m.className = "modal-bg";
    m.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="row between"><h2>${esc(title)}</h2><button class="btn sm ghost" data-close aria-label="Close">✕</button></div>
      <div class="handshake">
        <div class="hs-step now" data-s="0"><i></i><div><b>Connecting to ${esc(site.name || "WordPress")}</b><span>Signed request to the iSigma Connector…</span></div></div>
        <div class="hs-step" data-s="1"><i></i><div><b>Fixes allowed in WordPress</b><span>Waiting…</span></div></div>
        <div class="hs-step" data-s="2"><i></i><div><b>Where the change is written</b><span>Waiting…</span></div></div>
      </div>
      ${items.length ? `<div class="label" style="margin-top:18px">${items.length} fix${items.length > 1 ? "es" : ""} · run one after another</div>
        <ol class="ap-list">${items.map((f) => `<li><b>${esc(f.change || f.title)}</b>${f.note ? ` <span class="mut small">${esc(f.note)}</span>` : ""}</li>`).join("")}</ol>` : ""}
      <div class="label" style="margin-top:16px">For each fix</div>
      <div class="flow"><span>Restore point</span><span>Change inside WordPress</span><span>Clear caches</span><span>Verify pages</span><span>Keep or roll back</span></div>
      <div class="row" style="margin-top:20px"><button class="btn primary" data-go disabled>${esc(ok)}</button><button class="btn" data-close>Cancel</button><span class="small mut" id="hsnote">Checking the connection…</span></div></div>`;
    document.body.appendChild(m);
    $$("[data-close]", m).forEach((b) => (b.onclick = () => closeModal(m)));
    m.addEventListener("mousedown", (e) => { if (e.target === m) closeModal(m); });
    const step = (i, cls, head, txt) => { const el = $(`[data-s="${i}"]`, m); if (!el) return; el.className = "hs-step " + cls; if (head) $("b", el).textContent = head; $("span", el).innerHTML = txt; };
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    (async () => {
      let h;
      try { h = await api(`/sites/${siteId}/handshake`, { body: {} }); } catch (e) { h = { ok: false, connected: false, problem: e.message }; }
      if (!m.isConnected) return;
      if (!h.connected || (h.problem && !h.plugin_version)) {
        step(0, "bad", h.connected ? "WordPress did not answer" : "Not connected yet", esc(h.problem) + (h.connected ? "" : ` <a href="#/site/${esc(siteId)}/connect">Connect WordPress →</a>`));
        step(1, "", null, "Skipped"); step(2, "", null, "Skipped");
        $("#hsnote", m).textContent = "Nothing was changed."; return;
      }
      step(0, "done", `Connected to WordPress ${esc(h.wp_version || "")}`, `Connector ${esc(h.plugin_version)} answered a signed request in ${h.latency_ms} ms${h.outdated ? ` · <b class="c-mid">update to ${esc(H.latest_plugin)} for native fixes</b>` : ""}`);
      await wait(260); step(1, "now", null, "Reading the Connector settings…"); await wait(260);
      if (!h.writes_allowed) {
        step(1, "bad", "Fixes are switched off in WordPress", `Sign in to your WordPress dashboard, open <b>Settings → iSigma Connector</b>, tick <b>Allow iSigma to apply fixes</b>, save, then try again.`);
        step(2, "", null, "Skipped"); $("#hsnote", m).textContent = "Nothing was changed."; return;
      }
      step(1, "done", null, "The site owner allows iSigma to apply fixes");
      await wait(260); step(2, "now", null, "…"); await wait(220);
      const n = h.native;
      step(2, "done", null, !n ? "Design fixes go into an iSigma style block (Connector older than 1.4). Updates, settings and database changes go into WordPress itself."
        : (n.elementor ? `<b>Elementor ${esc(n.elementor_ver || "")}</b>: colour fixes go into that element's own setting (global colours untouched). ` : "")
          + `${n.additional_css ? "Other design fixes go into <b>Additional CSS</b>, one marked block per fix." : ""} Theme <b>${esc(n.theme || "")}</b> files are never edited. Each rule is counted on your key pages first: if it would reach any other element, the fix stops.`);
      const go = $("[data-go]", m);
      go.disabled = false; go.classList.add("ready"); go.focus();
      $("#hsnote", m).textContent = "Ready. A restore point is taken before every change.";
      go.onclick = () => act(go, async () => {
        const ids = (await run()) || [];
        closeModal(m);
        if (after) return after(ids);
        if (ids.length) progressModal(`${ids.length} fix${ids.length > 1 ? "es" : ""} approved: the agent is fixing ${ids.length > 1 ? "them" : "it"}`, ids, siteId);
        else toast("Nothing was started", 4000, "warn");
      });
    })();
  }
  async function act(btn, fn) {
    const old = btn && btn.innerHTML; if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spin"></span> ' + old; }
    try { return await fn(); } catch (e) { toast(e.message, 7000, "bad"); } finally { if (btn && btn.isConnected) { btn.disabled = false; btn.innerHTML = old; } }
  }

  // ---------------------------------------------------------------- formatting
  const scoreCls = (s) => (s >= 80 ? "good" : s >= 60 ? "mid" : "bad");
  const ago = (t) => { if (!t) return "never"; const s = Date.now() / 1000 - t; if (s < 60) return "just now"; if (s < 3600) return Math.round(s / 60) + " min ago"; if (s < 86400) return Math.round(s / 3600) + " h ago"; return Math.round(s / 86400) + " days ago"; };
  const date = (t) => new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const time = (t) => new Date(t * 1000).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  const CAT = { security: "Security", malware: "Malware & blacklist", updates: "Updates & plugins", performance: "Speed", ui: "UI & broken parts", seo: "SEO basics", accessibility: "Accessibility", email: "Domain & email" };
  const SEV_LABEL = { P1: "Critical", P2: "High", P3: "Medium", P4: "Low" };
  const DECISION = {
    auto: ["green", "Agent fixes automatically"], approval: ["blue", "Agent fixes after your OK"],
    report: ["", "Connect WordPress to auto-fix"], human: ["amber", "Expert task"], manual: ["", "Needs you (hosting / DNS)"],
    resolved: ["green", "Resolved by you"],
  };
  const STATUS = {
    verified: ["green", "Verified"], rolled_back: ["amber", "Rolled back safely"], blocked: ["amber", "Blocked on staging"],
    failed: ["red", "Failed"], running: ["blue", "Running"], queued: ["blue", "Queued"], awaiting_approval: ["amber", "Needs approval"],
    rejected: ["", "Declined"], undone: ["", "Undone"], superseded: ["", "No longer needed"],
  };
  // "1.10.0" > "1.9.2": compare versions number by number, never as text
  const vkey = (v) => String(v || "0").split(".").map((x) => String(parseInt(x, 10) || 0).padStart(5, "0")).join(".");
  const pluginOutdated = (c) => !!(c && c.connected && c.plugin_version && H.latest_plugin && vkey(c.plugin_version) < vkey(H.latest_plugin));
  const gradeOf = (s) => (s == null ? "–" : s >= 90 ? "A" : s >= 80 ? "B" : s >= 70 ? "C" : s >= 60 ? "D" : "F");
  const gbadge = (g, size = "") => `<span class="grade g-${esc(g)} ${size}">${esc(g)}</span>`;
  const link = (path) => path + (token() ? (path.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(token()) : "");
  const pill = (cls, txt) => `<span class="pill ${cls}">${esc(txt)}</span>`;
  const statusPill = (s) => pill(...(STATUS[s] || ["", s]));

  function donut(score, label, grade) {
    const r = 70, c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, score));
    const col = { good: "#12704e", mid: "#b45309", bad: "#b42318" }[scoreCls(v)];
    return `<div class="donut"><svg width="168" height="168" viewBox="0 0 168 168"><circle cx="84" cy="84" r="${r}" fill="none" stroke="#e4e7ee" stroke-width="16"/>
      <circle cx="84" cy="84" r="${r}" fill="none" stroke="${col}" stroke-width="16" stroke-linecap="round" class="arc" stroke-dasharray="${(c * v) / 100} ${c}"/></svg>
      <div class="v"><b>${v}</b><span>out of 100</span></div></div>
      <div style="text-align:center;margin-top:10px">${grade ? `${gbadge(grade)} ` : ""}${pill(scoreCls(v) === "good" ? "green" : scoreCls(v) === "mid" ? "amber" : "red", label)}</div>`;
  }

  // ---------------------------------------------------------------- shell
  function login() {
    localStorage.removeItem("isigma_token");
    location.href = "/login?next=" + encodeURIComponent("/app" + (location.hash || ""));
  }


  // Platform: what a site is built with. Sites added before 2.0 have none ("auto") and keep the WordPress behaviour.
  const PLAT_ICON = { wordpress: "W", javascript: "JS", php: "PHP", cms: "CMS", hosted: "☁", static: "</>", other: "?" };
  const platOf = (x) => (x && x.platform && x.platform !== "auto" ? x.platform : null);
  const usesConnector = (x) => !platOf(x) || platOf(x) === "wordpress"; // only WordPress sites can install the Connector
  function platformPicker(cur, detected) {
    const P = META.platforms || {};
    return `<div class="plats">${Object.entries(P).map(([k, v]) => `<label class="opt plat ${k === cur ? "on" : ""}"><input type="radio" name="platform" value="${k}" ${k === cur ? "checked" : ""}>
      <span class="pi">${esc(PLAT_ICON[k] || "?")}</span><b>${esc(v.label)}${detected === k ? ' <span class="pill green">detected</span>' : ""}</b><span class="mut small">${esc(v.examples)}</span></label>`).join("")}</div>`;
  }

  // Recently opened sites (the sidebar shows these, never the whole list: it must work for 3 sites or 300).
  const recent = () => { try { return JSON.parse(localStorage.getItem("isigma_recent") || "[]"); } catch (e) { return []; } };
  const touchRecent = (id) => localStorage.setItem("isigma_recent", JSON.stringify([id, ...recent().filter((x) => x !== id)].slice(0, 8)));
  const dotCol = (sc) => (sc == null ? "#64748b" : sc >= 80 ? "#22c55e" : sc >= 60 ? "#f59e0b" : "#ef4444");

  function renderSide(r) {
    const [, page, id] = r;
    const sum = (k) => SITES.reduce((a, x) => a + (x[k] || 0), 0);
    const notConnected = SITES.filter((x) => !x.connector.connected).length;
    const openSite = page === "site" ? id : page === "fix" ? CUR_FIX_SITE : null;
    const rec = recent().map((x) => SITES.find((y) => y.id === x)).filter(Boolean);
    const quick = (rec.length ? rec : [...SITES].sort((a, b) => (b.approvals || 0) - (a.approvals || 0))).slice(0, 5);
    const item = (href, on, ic, label, extra = "") => `<a class="${on ? "on" : ""}" href="${href}">${svg(ic)}<span class="t">${label}</span>${extra}</a>`;
    $("#side").innerHTML = `
      <a class="brand" href="#/"><span class="brand-logo"><img src="${LOGO}" alt="iSigma logo"></span><span>iSigma<small>${SUPERU() ? "Super admin" : esc((ME.company || {}).name || "Admin")}</small></span></a>
      <nav class="nav">
        <div class="nav-label">Fleet</div>
        ${item("#/", !page, "home", "Command center")}
        ${item("#/sites", page === "sites", "grid", "All sites", `<span class="num">${SITES.length}</span>`)}
        ${item("#/fixcenter", page === "fixcenter", "wrench", "Fix center", sum("approvals") ? `<span class="count">${sum("approvals")}</span>` : sum("running") ? '<span class="spin"></span>' : "")}
        ${item("#/schedules", page === "schedules", "calendar", "Scheduled reports")}
        ${SUPERU() && ME && ME.login ? item("#/companies", page === "companies" || page === "company", "building", "Companies") : ""}
        ${item("#/activity", page === "activity", "receipt", "Activity & receipts")}
        ${item("#/attention", page === "attention", "shield", "Needs attention", (sum("incidents_open") + notConnected) ? `<span class="count red">${sum("incidents_open") + notConnected}</span>` : "")}
        <div class="nav-label">Tools</div>
        ${item("#/check", page === "check", "check", "Free health check")}
        ${item("#/add", page === "add", "plus", "Add a site")}
        <div class="nav-label">${rec.length ? "Recent sites" : "Sites"}</div>
        ${quick.map((x) => `<a class="${openSite === x.id ? "on" : ""}" href="#/site/${x.id}" title="${esc(x.url)}"><span class="site-dot" style="background:${dotCol(x.last_score)}"></span><span class="t">${esc(x.name)}</span>${x.running ? '<span class="spin"></span>' : x.approvals ? `<span class="count">${x.approvals}</span>` : ""}</a>`).join("")
          || '<span class="small" style="padding:0 12px;color:#6582ad">No sites yet</span>'}
        ${SITES.length > quick.length ? `<a href="#/sites" class="more">${svg("search")}<span class="t">Find a site… (${SITES.length})</span></a>` : ""}
      </nav>
      <div class="side-foot">
        <div><span class="dot ${H.ai?.enabled ? "g" : "a"}"></span>Agent: ${H.ai?.enabled ? "Claude · " + esc(H.ai.model) : "built-in rule engine"}</div>
        <div><span class="dot ${H.browser_checks ? "g" : "gr"}"></span>Real-browser checks ${H.browser_checks ? "on" : "off"}</div>
        <div><span class="dot ${H.vulnerability_feeds?.length ? "g" : "gr"}"></span>Vulnerability feed: ${H.vulnerability_feeds?.length ? esc(H.vulnerability_feeds.join(", ")) : "not set"}</div>
        <div class="tiny" style="color:#5f7aa3"><kbd class="dk">Ctrl</kbd><kbd class="dk">K</kbd> search anything</div>
        <a class="tiny ver" href="#" id="whatsnew">iSigma v${esc(H.version || "")} · Connector ${esc(H.latest_plugin || "")} · What's new</a>
      </div>`;
    $("#whatsnew").onclick = (e) => { e.preventDefault(); whatsNew(true); };
    $("#side").classList.remove("open");
  }

  function renderAppbar(r) {
    const [, page, id, tab] = r;
    const site = page === "site" ? SITES.find((x) => x.id === id) : null;
    const PAGES = { sites: "All sites", fixcenter: "Fix center (all sites)", activity: "Activity & receipts", attention: "Needs attention", schedules: "Scheduled reports", companies: "Companies", company: "Company" };
    const crumb = !page ? "Command center" : PAGES[page] ? PAGES[page] : page === "check" ? "Free health check" : page === "add" ? "Add a site" : page === "fix" ? "Fix receipt"
      : site ? `<a href="#/site/${site.id}">${esc(site.name)}</a></b> <span>/</span> <b>${esc((TAB_LIST.find((t) => t[0] === (tab || "overview")) || ["", "Overview"])[1])}` : "Site";
    $("#appbar").innerHTML = `<button class="menu-btn" id="menuBtn" aria-label="Menu">☰</button><div class="crumbs"><span>iSigma</span><span>/</span><b>${crumb}</b></div>
      <button class="search-btn" id="gsearch" aria-label="Search">${svg("search", "")}<span>Search or jump to…</span><kbd>Ctrl K</kbd></button>
      <div class="mode" role="group" aria-label="View mode">
        <button data-mode="simple" class="${DEV() ? "" : "on"}" title="Admin: grades, plain-language results and one-click fixes">${svg("smile")}<span>Admin</span></button>
        <button data-mode="dev" class="${DEV() ? "on" : ""}" title="Developer: every technical detail, fix steps and raw evidence">${svg("code")}<span>Developer</span></button></div>
      <span class="live" id="livepill" title="Fixes running right now"><span class="pulse"></span><span id="livetxt">Agent idle</span></span>
      <a class="btn sm primary" href="#/check">Run a free check</a>
      ${ME && ME.login ? `<div class="um"><button class="um-btn" id="umBtn" aria-label="Account">${esc((ME.name || ME.email || "?").trim()[0].toUpperCase())}</button>
        <div class="um-pop" id="umPop"><div class="um-head"><b>${esc(ME.name || "")}</b><span class="small mut">${esc(ME.email || "")}</span>
          <span>${SUPERU() ? pill("violet", "Super admin") : pill("blue", "Admin · " + ((ME.company || {}).name || ""))}</span>
          ${ME.company ? `<span class="small mut">${esc(ME.company.plan_name || "")} plan · ${ME.company.paid ? "paid until " + new Date(ME.company.paid_until * 1000).toLocaleDateString() : "payment due"}</span>` : ""}</div>
          <button data-um="pw">${svg("gear")} Change password</button>${ME.company ? `<a href="/checkout">${svg("file")} Plan & billing</a>` : ""}<a href="/" target="_blank">${svg("link")} Website</a>
          <button data-um="out">${svg("plug")} Sign out</button></div></div>` : ""}`;
    $("#gsearch").onclick = palette;
    $$("[data-mode]").forEach((b) => (b.onclick = () => setMode(b.dataset.mode)));
    if ($("#umBtn")) {
      $("#umBtn").onclick = (e) => { e.stopPropagation(); $("#umPop").classList.toggle("open");
        setTimeout(() => document.addEventListener("click", function off(ev) { if (!$("#umPop") || !$("#umPop").contains(ev.target)) { $("#umPop") && $("#umPop").classList.remove("open"); document.removeEventListener("click", off); } }), 0); };
      $("[data-um=out]").onclick = async () => { await api("/auth/logout", { body: {} }).catch(() => {}); localStorage.removeItem("isigma_token"); location.href = "/login"; };
      $("[data-um=pw]").onclick = () => changePassword();
    }
    if (ME && ME.default_password && !$("#defpw")) document.body.insertAdjacentHTML("afterbegin",
      `<div id="defpw" class="oldsrv"><b>Change the super admin password.</b> You are signed in with the starting password, which anyone who reads the setup notes knows. <a href="#" id="defpwgo">Change it now</a></div>`);
    if ($("#defpwgo")) $("#defpwgo").onclick = (e) => { e.preventDefault(); changePassword(); };
    $("#menuBtn").onclick = (e) => {
      e.stopPropagation();
      const side = $("#side");
      side.classList.toggle("open");
      // tap anywhere outside the drawer closes it
      if (side.classList.contains("open")) setTimeout(() => document.addEventListener("click", function off(ev) {
        if (!side.contains(ev.target)) { side.classList.remove("open"); document.removeEventListener("click", off); }
      }), 0);
    };
    $("#livepill").onclick = () => { const a = DOCK.active[0]; if (a) location.hash = "#/fix/" + a.id; };
    renderLive();
  }

  // The live panel: every fix running on any site, with its progress, on every page.
  function renderLive() {
    const n = DOCK.active.filter((f) => ["running", "queued"].includes(f.status)).length;
    const pill = $("#livepill");
    if (pill) { pill.classList.toggle("on", n > 0); $("#livetxt").textContent = n ? `${n} fix${n > 1 ? "es" : ""} running` : "Agent idle"; }
    const dock = $("#dock");
    if (!dock) return;
    dock.innerHTML = DOCK.active.slice(0, 4).map((f) => `<a class="item" href="#/fix/${esc(f.id)}"><b>${esc(f.change || f.title)}</b>
      ${fixProgress(f, true)}<span class="tiny"><span>${esc(f.site_name || "")}</span><span>${["running", "queued"].includes(f.status) ? "live" : ago(f.finished)}</span></span></a>`).join("");
  }
  async function pollDock() {
    clearTimeout(DOCK.timer);
    try {
      const r = await api("/fixes/active");
      for (const f of r.fixes) {
        const was = DOCK.seen[f.id];
        if (was && ["running", "queued"].includes(was) && !["running", "queued"].includes(f.status)) {
          toast(`${f.status === "verified" ? "✓ Fixed and verified" : f.status === "rolled_back" ? "↺ Rolled back safely" : "Fix finished: " + f.status.replace("_", " ")}: ${f.change}`, 6000,
            f.status === "verified" ? "ok" : f.status === "failed" ? "bad" : "warn");
          // refresh the site page, but never under an open dialog (the progress window shows the result itself)
          if ((location.hash || "").startsWith("#/site/" + f.site_id) && !$(".modal-bg")) route();
        }
        DOCK.seen[f.id] = f.status;
      }
      // finished ones stay visible for a short while, running ones always
      DOCK.active = r.fixes.filter((f) => ["running", "queued"].includes(f.status) || (Date.now() / 1000 - (f.finished || 0) < 25));
    } catch (e) { /* signed out or offline: try again later */ }
    renderLive();
    const busy = DOCK.active.some((f) => ["running", "queued"].includes(f.status));
    DOCK.timer = setTimeout(pollDock, busy ? 2000 : 12000);
  }

  let LAST_PAGE = null;
  const SKELETON = `<div class="skel" style="height:74px;margin-bottom:18px"></div><div class="grid g4">${'<div class="skel" style="height:120px"></div>'.repeat(4)}</div>
    <div class="grid g-main" style="margin-top:16px"><div class="skel" style="height:260px"></div><div class="skel" style="height:260px"></div></div>`;
  async function route() {
    clearTimeout(POLL);
    $$(".modal-bg").forEach((m) => m.remove()); // a preview or confirmation never stays open on another page
    const r = (location.hash || "#/").split("/");
    const pageKey = r.slice(1, 4).join("/");
    const changed = pageKey !== LAST_PAGE;
    if (changed && LAST_PAGE !== null) view().innerHTML = SKELETON;
    LAST_PAGE = pageKey;
    try {
      if (!H.version) {
        H = await api("/health"); META = await api("/meta").catch(() => ({}));
        ME = await api("/auth/me").catch(() => null);
        if (new URLSearchParams(location.search).get("welcome")) { history.replaceState(null, "", "/app" + location.hash); setTimeout(() => toast("✓ Payment received. Welcome to iSigma: add your first website to start.", 7000, "ok"), 600); }
        // the page was updated but the server process is still the old one: say so once, clearly, at the top
        if (H.version !== APP_VERSION && !$("#oldsrv")) document.body.insertAdjacentHTML("afterbegin",
          `<div id="oldsrv" class="oldsrv"><b>Restart iSigma to finish the update.</b> This page is version ${APP_VERSION}, but the server still runs ${esc(H.version || "an older version")}, so some pages will not load.
          In the terminal running iSigma press Ctrl+C, then run <code>.\\start.ps1</code> (or <code>./start.sh</code>) and reload this page.</div>`);
      }
      SITES = await api("/sites");
    } catch (e) { if (e.message === "Sign in required") return; }
    renderSide(r);
    renderAppbar(r);
    if (LAST_PAGE === pageKey && !route._wn) { route._wn = 1; setTimeout(() => whatsNew(false), 900); }
    if (!DOCK.timer) pollDock();
    renderChatFab(r[1] === "site" ? r[2] : null);
    window.scrollTo(0, 0);
    const [, page, id, tab] = r;
    try {
      const fn = !page ? viewHome : page === "sites" ? viewSites : page === "fixcenter" ? viewFleetFix : page === "activity" ? viewActivity
        : page === "attention" ? viewAttention : page === "schedules" ? viewSchedules : page === "companies" ? viewCompanies : page === "company" ? () => viewCompany(id) : page === "check" ? () => viewCheck(id) : page === "add" ? viewAdd
        : page === "site" ? () => viewSite(id, tab || "overview") : page === "fix" ? () => viewFix(id) : null;
      if (!fn) { view().innerHTML = '<div class="empty">Page not found</div>'; return; }
      await fn();
      if (changed) animateIn();
    } catch (e) { view().innerHTML = `<div class="notice bad">${esc(e.message)}</div>`; }
  }
  window.addEventListener("hashchange", route);

  // ---------------------------------------------------------------- home / onboarding
  function checkForm(id = "cf") {
    return `<form class="check-form" id="${id}"><input type="text" name="url" placeholder="yourwebsite.com" aria-label="Website address" required>
      <select name="platform" aria-label="What the site is built with" title="What the site is built with"><option value="auto">Detect platform</option>
        ${Object.entries(META.platforms || {}).map(([k, v]) => `<option value="${k}">${esc(v.label)}</option>`).join("")}</select>
      <button class="btn primary">Run free health check</button></form>`;
  }
  function bindCheckForm(id = "cf") {
    const f = $("#" + id); if (!f) return;
    f.onsubmit = (e) => { e.preventDefault(); act(f.querySelector("button"), async () => {
      const r = await api("/check", { body: { url: f.url.value, platform: f.platform ? f.platform.value : "auto" } }); location.hash = "#/check/" + r.id; }); };
  }

  function viewHome() {
    const features = [
      ["🛡", "Security", "Known plugin flaws, exposed files, headers, usernames, SSL"],
      ["⚡", "Speed", "Real phone load time, heavy images, caching, render-blocking files"],
      ["🧩", "Broken UI and CSS", "Stylesheets that fail, JavaScript errors, layouts wider than phones"],
      ["🔄", "Updates and unused plugins", "Core, plugins, themes, abandoned and unused components"],
      ["🔎", "SEO and accessibility", "Indexing, titles, sitemap, broken links, WCAG issues"],
      ["✉️", "Domain and email", "SPF, DMARC, DKIM and domain expiry so emails reach the inbox"],
    ];
    if (!SITES.length) {
      view().innerHTML = `
        <section class="hero"><span class="pill blue">AI site reliability for WordPress</span>
          <h1 style="margin-top:16px">Fixed, not flagged.</h1>
          <p>iSigma checks your website like a visitor, a hacker and Google would, explains what matters in plain words, and fixes the safe things inside WordPress itself, with a restore point and automatic rollback.</p>
          ${checkForm()}
          <div class="chips"><span class="pill">No login needed for the check</span><span class="pill">About 30 seconds</span><span class="pill">Nothing on your site is changed</span></div>
        </section>
        <h2 style="margin:24px 0 14px">What the agent checks and fixes</h2>
        <div class="grid g3">${features.map(([i, t, d]) => `<div class="card feature"><div class="ficon">${i}</div><b>${t}</b><span class="mut small">${d}</span></div>`).join("")}</div>`;
      return bindCheckForm();
    }
    const scored = SITES.filter((s) => s.last_score != null);
    const avg = scored.length ? Math.round(scored.reduce((a, s) => a + s.last_score, 0) / scored.length) : null;
    const sum = (k) => SITES.reduce((a, s) => a + (s[k] || 0), 0);
    const connected = SITES.filter((s) => s.connector.connected).length;
    const atRisk = SITES.filter((s) => s.last_score != null && s.last_score < 60).length;
    const kpi = (ico, cls, val, lbl, extra = "") => `<div class="card kpi"><div class="ico ${cls}">${ico}</div><div class="val">${val}</div><div class="lbl">${lbl}</div>${extra}</div>`;
    const rows = [...SITES].sort((a, b) => (b.approvals || 0) - (a.approvals || 0) || (a.last_score ?? 101) - (b.last_score ?? 101)).slice(0, 8).map((s) => {
      const sc = s.last_score;
      return `<tr><td><a class="site" href="#/site/${s.id}" style="color:inherit"><span class="grade g-${gradeOf(sc)}">${gradeOf(sc)}</span><span><b>${esc(s.name)}</b><span>${esc(s.url)}</span></span></a></td>
        <td><div class="row" style="gap:8px;flex-wrap:nowrap"><b>${sc ?? "–"}</b><div class="mini-bar"><div class="b-${scoreCls(sc || 0)}" style="width:${sc || 0}%"></div></div></div></td>
        <td>${s.connector.connected ? pill("green", s.autonomy === "autopilot" ? "Autopilot" : "Connected") : pill("", "Outside only")}${pluginOutdated(s.connector) ? " " + pill("amber", "Connector update") : ""}</td>
        <td>${s.running ? `<span class="pill blue"><span class="spin"></span> ${s.running} running</span>` : s.approvals ? pill("amber", s.approvals + " to approve") : '<span class="mut small">–</span>'}</td>
        <td>${s.fixed_30d ? `<b>${s.fixed_30d}</b> <span class="mut small">verified</span>` : '<span class="mut small">–</span>'}${s.rolled_back_30d ? ` <span class="small c-mid">· ${s.rolled_back_30d} rolled back</span>` : ""}</td>
        <td>${s.incidents_open ? pill("red", s.incidents_open + " open") : pill("green", "None")}</td>
        <td class="mut small">${ago(s.last_scan)}</td>
        <td style="text-align:right"><a class="btn sm" href="#/site/${s.id}/approvals">Fix center</a></td></tr>`;
    }).join("");
    view().innerHTML = `
      <section class="command"><div><div class="eyebrow">Command center</div><h1>Good ${new Date().getHours() < 12 ? "morning" : new Date().getHours() < 18 ? "afternoon" : "evening"}. ${sum("approvals") ? `${sum("approvals")} fix${sum("approvals") > 1 ? "es are" : " is"} waiting for you.` : "Everything is under control."}</h1>
        <p>${SITES.length} site${SITES.length > 1 ? "s" : ""} under care · ${connected} connected · every change backed up, verified and reversible.</p></div>
        ${checkForm()}</section>
      <div class="grid g5" style="margin-top:18px">
        ${kpi("📊", "blue", avg ?? "–", "Average health score", avg != null ? `<span class="trend">${gbadge(gradeOf(avg), "sm")}</span>` : "")}
        ${kpi("✅", "green", sum("fixed_30d"), "Fixes verified (30 days)", sum("rolled_back_30d") ? `<div class="tiny mut">${sum("rolled_back_30d")} rolled back safely</div>` : "")}
        ${kpi("⏳", "orange", sum("approvals"), "Waiting for approval")}
        ${kpi("⚠️", atRisk ? "red" : "green", atRisk, "Sites below grade D")}
        ${kpi("🚨", sum("incidents_open") ? "red" : "violet", sum("incidents_open"), "Open incidents")}
      </div>
      <div class="card" style="margin-top:16px;padding:0;overflow:hidden"><div class="row between" style="padding:18px 22px"><div><h2>Fleet</h2><div class="mut small">The ${Math.min(8, SITES.length)} sites that need you most</div></div>
        <div class="row"><a class="btn sm" href="#/sites">View all ${SITES.length} sites →</a><a class="btn sm" href="#/add">+ Add a site</a></div></div>
        <div style="overflow-x:auto"><table class="t fleet"><thead><tr><th>Site</th><th>Health</th><th>Connection</th><th>Agent</th><th>Fixed (30 d)</th><th>Incidents</th><th>Checked</th><th></th></tr></thead><tbody>${rows}</tbody></table></div></div>
      <h2 style="margin:28px 0 14px">What the agent checks and fixes</h2>
      <div class="grid g3">${features.map(([i, t, d]) => `<div class="card feature"><div class="ficon">${i}</div><b>${t}</b><span class="mut small">${d}</span></div>`).join("")}</div>`;
    bindCheckForm();
  }

  // Add one site, or many at once (paste a list, or load a .txt / .csv file). Checks run 3 at a time.
  function viewAdd() {
    const mode = viewAdd.mode || "one";
    view().innerHTML = `<div class="topbar"><div><div class="eyebrow">Tools</div><h1>Add sites to monitor</h1>
        <div class="purpose">iSigma runs a full health check on every new site and then watches it around the clock. Connect WordPress afterwards to unlock fixes.</div></div></div>
      <div class="seg" role="tablist"><button class="${mode === "one" ? "on" : ""}" data-m="one">One website</button><button class="${mode === "many" ? "on" : ""}" data-m="many">Many websites at once</button></div>
      ${mode === "one" ? `<form class="card stack" id="af" style="max-width:980px">
        <div class="steps3"><span class="on">1 Address</span><span id="st2">2 Platform</span><span id="st3">3 How to check</span></div>
        <div class="field"><label>Website address</label><div class="row" style="flex-wrap:nowrap"><input type="text" name="url" placeholder="https://yourwebsite.com" required autofocus>
          <button type="button" class="btn" id="detect">Continue</button></div></div>
        <div id="plstep" hidden>
          <div class="notice" id="detnote" style="margin-bottom:12px"></div>
          <div class="field"><label>What is the site built with? <span class="mut small">Please confirm: the report and the checks follow this choice.</span></label><div id="plpick"></div></div>
          <div class="field" id="modefield" hidden><label>How should iSigma check this WordPress site?</label>
            <div class="grid g2"><label class="opt on"><input type="radio" name="check_mode" value="link" checked><b>Website link only</b><span class="mut small">Nothing to install. Full outside health check: security, speed, SEO, accessibility, broken parts, WordPress versions visible from outside. Monitoring around the clock.</span></label>
              <label class="opt"><input type="radio" name="check_mode" value="connector"><b>Link + iSigma Connector plugin</b><span class="mut small">Everything above, plus the inside view (inactive plugins, PHP, database, malware scan of files) and fixes with restore points. You install the free plugin after adding the site.</span></label></div></div>
          <div class="field"><label>Name <span class="mut small">(optional)</span></label><input type="text" name="name" placeholder="Juniper & Oak Pantry"></div>
          <div class="field"><label>How much should the agent do on its own?</label>${autonomyPicker("approve")}</div>
          <div><button class="btn primary" id="addgo">Add site and run health check</button></div></div></form>`
      : `<form class="card stack" id="bf">
        <div class="field"><label>Website addresses <span class="mut small">one per line, or separated by commas · up to 500</span></label>
          <textarea name="urls" rows="9" placeholder="acme-dental.com&#10;https://blue-fork-bistro.com&#10;cedarlaw.ca, delta-yoga.com"></textarea>
          <div class="row between"><span class="small mut" id="bcount">0 addresses</span>
            <label class="btn sm" style="cursor:pointer">Load from a .txt or .csv file<input type="file" id="bfile" accept=".txt,.csv,text/plain,text/csv" hidden></label></div></div>
        <div class="field"><label>How much should the agent do on its own? <span class="mut small">(for all of them, change per site later)</span></label>${autonomyPicker("approve")}</div>
        <div class="field"><label>What are these sites built with?</label><select name="platform"><option value="auto">Detect it for each site (recommended for a mixed list)</option>
          ${Object.entries(META.platforms || {}).map(([k, v]) => `<option value="${k}">All are: ${esc(v.label)}</option>`).join("")}</select>
          <span class="mut small">Each site's platform can be changed later in its Settings. WordPress sites start with the link-only check; install the Connector on any of them for fixes.</span></div>
        <label class="row" style="gap:8px"><input type="checkbox" name="scan" checked> Run a health check on each new site (3 run at the same time, the rest wait in line)</label>
        <div><button class="btn primary" id="bgo">Add these sites</button></div></form>
        <div id="bres"></div>`}`;
    $$(".seg button").forEach((b) => (b.onclick = () => { viewAdd.mode = b.dataset.m; viewAdd(); }));
    bindAutonomy();
    if (mode === "one") {
      const f = $("#af");
      const bindPlat = () => {
        $$("input[name=platform]", f).forEach((i) => (i.onchange = () => {
          $$(".plat", f).forEach((o) => o.classList.toggle("on", o.contains(i) && i.checked));
          $("#modefield").hidden = i.value !== "wordpress"; $("#st3").classList.add("on");
        }));
        $$("input[name=check_mode]", f).forEach((i) => (i.onchange = () => $$("#modefield .opt", f).forEach((o) => o.classList.toggle("on", o.contains(i) && i.checked))));
      };
      const detect = () => act($("#detect"), async () => {
        if (!f.url.value.trim()) return toast("Enter the website address first", 4000, "warn");
        const d = await api("/detect", { body: { url: f.url.value } });
        const pick = d.platform || "other";
        $("#detnote").className = "notice " + (d.platform ? "" : "warn");
        $("#detnote").innerHTML = d.platform
          ? `We had a quick look: this looks like <b>${esc(d.name)}</b> (${esc((META.platforms[d.platform] || {}).label || "")}), found in the ${esc((d.evidence || []).join(", "))}${d.also && d.also.length ? `; also seen: ${esc(d.also.join(", "))}` : ""}. <b>Please confirm or pick the right one.</b>`
          : `We could not look at the site (${esc(d.message || "no answer")}). Pick what it is built with; you can change it later in Settings.`;
        $("#plpick").innerHTML = platformPicker(pick, d.platform);
        $("#plstep").hidden = false; $("#st2").classList.add("on"); $("#detect").textContent = "Look again";
        $("#modefield").hidden = pick !== "wordpress";
        bindPlat(); bindAutonomy();
      });
      $("#detect").onclick = detect;
      f.url.onkeydown = (e) => { if (e.key === "Enter" && $("#plstep").hidden) { e.preventDefault(); detect(); } };
      f.onsubmit = (e) => { e.preventDefault(); if ($("#plstep").hidden) return detect(); act($("#addgo"), async () => {
        const platform = (f.querySelector("input[name=platform]:checked") || {}).value || "auto";
        const check_mode = platform === "wordpress" ? f.querySelector("input[name=check_mode]:checked").value : "link";
        const site = await api("/sites", { body: { url: f.url.value, name: f.name.value || undefined, autonomy: f.autonomy.value, platform, check_mode } });
        if (check_mode === "connector") toast("Site added. Next: install the Connector plugin (steps on this page).", 6000, "ok");
        location.hash = "#/site/" + site.id + (check_mode === "connector" ? "/connect" : ""); }); };
      return;
    }
    const ta = $("#bf textarea");
    const list = () => ta.value.split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean);
    const count = () => { const n = list().length; $("#bcount").textContent = `${n} address${n === 1 ? "" : "es"}`; };
    ta.oninput = count;
    $("#bfile").onchange = async (e) => {
      const f = e.target.files[0]; if (!f) return;
      const text = await f.text();
      // keep anything that looks like a website address (CSV columns, quotes and headers are ignored)
      const found = text.match(/(https?:\/\/)?([a-z0-9-]+\.)+[a-z]{2,}(\/[^\s,;"']*)?/gi) || [];
      ta.value = [...new Set([...list(), ...found])].join("\n"); count();
      toast(`${found.length} address${found.length === 1 ? "" : "es"} loaded from ${f.name}`, 4000, "ok");
    };
    $("#bf").onsubmit = (e) => { e.preventDefault(); const f = e.target; act($("#bgo"), async () => {
      if (!list().length) return toast("Paste at least one website address", 4000, "warn");
      const r = await api("/sites/bulk", { body: { urls: list(), autonomy: f.autonomy.value, scan: f.scan.checked, platform: f.platform.value } });
      const ST = { added: ["green", "Added"], exists: ["blue", "Already monitored"], duplicate: ["", "Listed twice"], invalid: ["red", "Not an address"] };
      $("#bres").innerHTML = `<div class="card" style="margin-top:16px"><div class="row between"><h2>${r.added} site${r.added === 1 ? "" : "s"} added</h2>
          <a class="btn sm primary" href="#/sites">Open All sites →</a></div>
        <p class="mut small">${f.scan.checked ? "Health checks run 3 at a time; each site's grade appears in All sites as soon as its check finishes." : "No health checks were started."}</p>
        <table class="t"><thead><tr><th>You entered</th><th>Website</th><th>Result</th><th></th></tr></thead><tbody>
        ${r.results.map((x) => `<tr><td class="small">${esc(x.input)}</td><td class="small">${esc(x.url || "–")}</td><td>${pill(...ST[x.status])} <span class="tiny mut">${esc(x.message || "")}</span></td>
          <td style="text-align:right">${x.site_id ? `<a class="btn sm" href="#/site/${x.site_id}">Open</a>` : ""}</td></tr>`).join("")}</tbody></table></div>`;
      if (r.added) { toast(`${r.added} site${r.added === 1 ? "" : "s"} added`, 4000, "ok"); SITES = await api("/sites"); renderSide((location.hash || "#/").split("/")); }
    }); };
    count();
  }
  function autonomyPicker(cur) {
    return `<div class="grid g3">${Object.entries(META.autonomy || {}).map(([k, v]) => {
      const [t, d] = v.split(" — ");
      return `<label class="opt ${k === cur ? "on" : ""}"><input type="radio" name="autonomy" value="${k}" ${k === cur ? "checked" : ""}><b>${esc(t)}</b><span class="mut small">${esc(d)}</span></label>`;
    }).join("")}</div>`;
  }
  function bindAutonomy() { $$(".opt input").forEach((i) => (i.onchange = () => { $$(".opt").forEach((o) => o.classList.toggle("on", o.contains(i) ? i.checked : false)); })); }

  // ---------------------------------------------------------------- free check + progress
  async function viewCheck(scanId) {
    if (!scanId) {
      view().innerHTML = `<section class="hero"><h1>Free website health check</h1>
        <p>Security, speed on phones, broken CSS and UI, updates, SEO, accessibility and email deliverability. Checked from the outside: we don't log in or change anything.</p>${checkForm()}</section>`;
      return bindCheckForm();
    }
    const scan = await api("/scans/" + scanId);
    if (scan.status === "running") { renderProgress(scan); POLL = setTimeout(() => viewCheck(scanId), 1500); return; }
    if (scan.status === "error") { view().innerHTML = `<div class="notice bad">The check failed: ${esc(scan.error)}</div>`; return; }
    renderReport(scan, null);
  }
  const STEPS = ["Loading the home page", "Crawling key pages", "Reading WordPress, plugins and themes", "Running security, asset, browser and speed checks", "Checking speed, SEO and accessibility", "Writing the report"];
  function renderProgress(scan, target) {
    const idx = STEPS.indexOf(scan.step);
    (target || view()).innerHTML = `<div class="card" style="max-width:620px;margin:40px auto"><div class="label">Health check in progress</div>
      <h2 style="margin:8px 0 6px">${esc(scan.url)}</h2><p class="mut small">Takes 20–60 seconds. Real browser checks run on desktop and phone.</p>
      <div class="progress"><div style="width:${scan.progress || 3}%"></div></div>
      <div class="steps">${STEPS.map((s, i) => `<div class="${i < idx ? "done" : i === idx ? "now" : ""}">${i < idx ? "✓" : i === idx ? '<span class="spin"></span>' : "○"} ${s}</div>`).join("")}</div></div>`;
  }

  // ---------------------------------------------------------------- report
  const PLAT_TEXT = {
    wordpress: "WordPress core, plugin and theme versions, known vulnerabilities, abandoned and unused plugins, XML-RPC, public usernames, version leaks, and (with the Connector) the inside view.",
    javascript: "Whether the content is in the HTML before JavaScript runs (search engines, link previews), public source maps, the size of the app's own JavaScript, framework version disclosure and hydration errors in a real browser.",
    php: "PHP end of life, debug / error pages that leak code and secrets, PHP warnings printed on pages, and public Composer, artisan and log files.",
    cms: "Public version files, end-of-life CMS versions and the default admin login address.",
    hosted: "Apps and third-party scripts. Server settings (security headers, compression, caching) are run by the platform: they are shown for information and do not lower the grade.",
    static: "A static site has no server-side code, so most server risks do not apply; the core checks cover the rest.",
    other: "The core health check, plus secrets in the code and soft 404s.",
  };
  // Report card: what the site is built with, how it was checked, and the checks for that platform.
  function platformCard(scan) {
    const P = scan.platform;
    if (!P) return "";
    const ck = P.checks || [];
    const mark = (ok) => (ok === true ? '<span class="c-good">✓</span>' : ok === false ? '<span class="c-bad">✕</span>' : '<span class="mut">–</span>');
    return `<div class="card" style="margin-top:16px"><div class="row between"><div><h2>${esc(P.label || "Platform")} checks</h2>
        <div class="mut small">${esc(P.name || P.label)} · ${P.mode === "connector" ? "checked by link and through the iSigma Connector plugin" : "checked by its link only (nothing installed)"}
        ${P.declared && P.declared !== "auto" ? " · platform confirmed by you" : " · platform detected automatically"}</div></div>
        <span class="plat-badge">${esc(PLAT_ICON[P.used] || "?")}</span></div>
      <p class="small" style="margin:10px 0 6px"><b>What we look at on top of the standard health check:</b> ${esc(PLAT_TEXT[P.used] || PLAT_TEXT.other)}</p>
      ${ck.length ? `<div class="pcheck">${ck.map((c) => `<div>${mark(c.ok)}<span><b>${esc(c.name)}</b>${c.detail ? `<small>${esc(c.detail)}</small>` : ""}</span></div>`).join("")}</div>` : ""}
      ${P.used === "wordpress" && P.mode !== "connector" ? `<p class="small mut" style="margin-top:10px">Install the free iSigma Connector to add the inside view (inactive plugins, PHP, database, malware scan of files) and fixes with restore points.</p>` : ""}</div>`;
  }

  // Report card: hosting facts, how fast pages are built (cached vs uncached) and the database bloat / common problems.
  function serverDbCard(scan) {
    const m = scan.metrics || {}, tls = (scan.security_info || {}).tls || {}, dbo = (scan.database || {}).outside || {}, rep = scan.db_report || {};
    const facts = [["Hosting / platform", m.host_platform], ["Web server", m.server], ["PHP (from headers)", m.powered_by],
      ["Encryption", tls.protocol ? `${tls.protocol} · ${tls.issuer || ""} · ${tls.days_left} days left` : null], ["Compression", m.compression],
      ["Page cache", dbo.page_cache || (dbo.ttfb_cached_ms ? "no page-cache header seen" : null)],
      ["Third-party domains", Array.isArray(m.third_party) ? m.third_party.length : m.third_party],
      ["Page weight", m.page_bytes ? `${(m.page_bytes / 1048576).toFixed(2)} MB in ${m.requests} requests` : null]].filter((x) => x[1] != null && x[1] !== "");
    const times = [["Cached page", dbo.ttfb_cached_ms], ["Uncached page (database + PHP)", dbo.ttfb_uncached_ms]].filter((x) => x[1]);
    if (!facts.length && !times.length && !(rep.common || []).length) return "";
    const hasBloat = rep.bloat && rep.bloat.top_tables && rep.bloat.top_tables.length;
    return `<div class="card" style="margin-top:16px"><h2>Server, hosting and database</h2>
      <div class="grid g2" style="margin-top:12px"><div><div class="label">Hosting facts</div>${facts.map(([k, v]) => `<div class="checkrow"><span class="small mut">${esc(k)}</span><span class="small" style="text-align:right">${esc(v)}</span></div>`).join("")}</div>
        <div><div class="label">How fast the server builds pages</div><p class="small mut" style="margin:4px 0 0">A slow uncached page with a fast cached one points at the database or PHP. Target: under 0.8 s.</p>
          ${hbars(times.map(([k, v]) => ({ label: k, value: v, text: (v / 1000).toFixed(2) + " s", tip: `${k}: ${v} ms` })), { max: 1500, empty: "Not measured." })}</div></div>
      ${hasBloat ? bloatReport({ ...rep, history: [] }).replace('<div class="card" style="margin-top:16px">', '<div style="margin-top:16px">') : `<h3 style="margin-top:18px">Common database problems</h3>${commonProblems(rep.common || [])}`}</div>`;
  }

  function renderReport(scan, site, target) {
    if (scan.reachable === false) {
      const f = scan.findings[0] || {};
      (target || view()).innerHTML = `<div class="card unreach"><div class="m-icon ${scan.blocked ? "" : "bad"}">${scan.blocked ? "🛡" : "!"}</div>
        <h1>${esc(scan.blocked ? "This site's bot protection blocked the check" : "We could not reach this site")}</h1>
        <p class="mut">${esc(scan.url)} · ${scan.started ? date(scan.started) + " " + time(scan.started) : ""}</p>
        <div class="notice ${scan.blocked ? "warn" : "bad"}" style="text-align:left"><b>Why:</b> ${esc(f.detail || "No answer from the server.")}</div>
        <div class="grid g2" style="text-align:left;margin-top:14px">
          <div><div class="label">What it means</div><p>${esc(f.impact || "")}</p></div>
          <div><div class="label">What to do</div><p>${esc(f.action || "")}</p></div></div>
        <p class="small mut">No grade was given: a site that could not be checked is never scored as healthy or broken.${site ? " The last real score of this site is kept." : ""}</p>
        <div class="row" style="justify-content:center;margin-top:8px"><button class="btn primary" id="retry">Try again</button>${site ? `<a class="btn" href="#/site/${site.id}/connect">Connect WordPress</a>` : ""}</div></div>`;
      $("#retry").onclick = (e) => act(e.target, async () => {
        if (site) { await api(`/sites/${site.id}/scan`, { body: {} }); toast("Health check started"); viewSite(site.id, "report"); }
        else { const r = await api("/check", { body: { url: scan.url } }); location.hash = "#/check/" + r.id; }
      });
      return;
    }
    if (!DEV()) return renderSimpleReport(scan, site, target);
    const s = scan.score, cats = s.categories, n = scan.narrative || {};
    const real = scan.findings.filter((f) => f.severity !== "info" && !f.resolution);
    const top = real.slice(0, 3);
    const host = new URL(scan.url).hostname;
    const fixable = (f) => site && f.fix && f.decision && ["auto", "approval"].includes(f.decision.decision);
    const issueCard = (f) => `<div class="card issue ${f.priority}"><div class="row"><span class="pri ${f.priority}">${f.priority} · ${SEV_LABEL[f.priority]}</span><span class="mut small">${esc(CAT[f.category])}</span></div>
      <h3>${esc(f.title)}</h3><div class="cols"><div><div class="label">What it means for your business</div><p>${esc(f.impact)}</p></div>
      <div><div class="label">What we would do</div><p>${esc(f.action)}</p></div></div>
      <div class="foot">${f.effort ? `<span><b>Effort:</b> ${esc(f.effort)}</span>` : ""}${f.decision ? `<span><b>Who fixes it:</b> ${esc(DECISION[f.decision.decision][1])}</span>` : ""}
      <span style="margin-left:auto" class="row">${f.resolution ? `${pill("green", f.resolution.label)}<button class="btn sm" data-reopen="${esc(f.id)}">Reopen</button>`
        : `${site && f.severity !== "info" ? `<button class="btn sm" data-resolve="${esc(f.id)}">Resolve…</button>` : ""}${fixable(f) ? `<button class="btn sm primary" data-fix="${esc(f.id)}">Fix this now</button>` : ""}`}</span></div></div>`;
    const groups = Object.keys(CAT).map((c) => {
      const fs = real.filter((f) => f.category === c);
      return fs.length ? `<tr><td><b>${CAT[c]}</b></td><td>${fs.length}</td><td><span class="pri ${fs[0].priority}">${fs[0].priority}</span></td><td class="mut">${esc(fs[0].title)}</td></tr>` : "";
    }).join("");
    const wp = scan.wp || {};
    const m = scan.metrics || {};
    const shots = scan.render?.screenshots || {};
    const G = scan.grades;
    const html = `
      <div class="row between no-print" style="margin-bottom:16px"><div class="row"><span class="logo"><img src="${LOGO}" alt=""></span><div><b>iSigma</b><div class="mut tiny">Website Health Check</div></div></div>
        <div class="row"><span class="mut small">${new Date((scan.started || scan.created) * 1000).toLocaleString()}</span>
        <span class="repver" id="repver"></span>
        <a class="btn sm primary" href="${link(`/api/scans/${scan.id}/report.pdf?download=1`)}">⬇ Download PDF report</a>
        <a class="btn sm" target="_blank" rel="noopener" href="${link(`/api/scans/${scan.id}/report.html`)}">Open printable report</a>
        <a class="btn sm" href="${link(`/api/scans/${scan.id}/report.csv`)}">Issues (CSV)</a>
        ${site ? `<button class="btn sm primary" id="rescan">Run again</button>` : ""}</div></div>
      <div class="card report-head"><div><div class="label">Prepared for ${esc(site?.name || host)}</div>
        <h1>${esc(n.headline || "Health check results")}</h1><p>${esc(n.summary || "")}</p>
        <div class="row small mut" style="margin-top:14px">${scan.platform ? pill("blue", (scan.platform.name || scan.platform.label) + (wp.is_wp && wp.core?.version ? " " + wp.core.version : "")) : wp.is_wp ? pill("blue", "WordPress " + (wp.core?.version || "")) : pill("", "Not WordPress")}
          ${scan.sources?.connector ? pill("green", "Link + iSigma Connector") : pill("", "Checked by link only")}
          ${scan.sources?.browser ? pill("", "Real-browser checks") : ""}${n.source === "claude" ? pill("blue", "Written by Claude") : ""}
          <span>${scan.pages?.length || 1} pages · ${scan.duration}s</span></div></div>
        <div>${donut(s.overall, G ? G.grade.label : s.label, G ? G.grade.letter : null)}</div></div>
      <div class="grid g4" style="margin-top:16px">${Object.entries(cats).map(([k, c]) => G && G.checklist[k] && G.checklist[k].total === 0 && !c.count
        ? `<div class="card cat na"><div class="top"><b>${esc(CAT[k])}</b><span class="mut small">Not applicable</span></div><div class="bar"><div style="width:0"></div></div><div class="mut small">No checks of this kind apply to this platform.</div></div>`
        : `<div class="card cat"><div class="top"><b>${esc(CAT[k])}</b><span class="row" style="gap:8px">${gbadge(gradeOf(c.score), "sm")}<span class="c-${scoreCls(c.score)}">${c.score}</span></span></div>
        <div class="bar"><div class="b-${scoreCls(c.score)}" style="width:${c.score}%"></div></div><div class="mut small">${G ? `${G.checklist[k].passed}/${G.checklist[k].total} checks passed · ` : ""}${c.count ? c.count + " issue" + (c.count > 1 ? "s" : "") : "no issues"}</div></div>`).join("")}
        <div class="card cat"><div class="top"><b>Phone speed</b><span class="c-${m.lcp_mobile_ms ? (m.lcp_mobile_ms <= 2500 ? "good" : m.lcp_mobile_ms <= 4000 ? "mid" : "bad") : "mid"}">${m.lcp_mobile_ms ? (m.lcp_mobile_ms / 1000).toFixed(1) + "s" : "–"}</span></div>
          <div class="mut small">Main content visible on a phone. Google target: 2.5 s. Server answers in ${m.ttfb_ms ? (m.ttfb_ms / 1000).toFixed(2) + " s" : "–"}.</div></div></div>
      ${shots.desktop ? `<div class="shots" style="margin-top:16px"><div class="shot"><img src="${esc(shots.desktop)}" alt="Desktop screenshot of ${esc(host)}" loading="lazy"><div class="cap">Desktop, as a visitor sees it</div></div>
        <div class="shot"><img src="${esc(shots.mobile)}" alt="Phone screenshot of ${esc(host)}" loading="lazy"><div class="cap">Phone</div></div></div>` : ""}
      ${scan.compare ? compareCard(scan.compare, G) : ""}
      ${top.length ? `<h2 style="margin:30px 0 14px">The ${top.length} issue${top.length > 1 ? "s" : ""} to fix first</h2>${top.map(issueCard).join("")}` : `<div class="card" style="margin-top:16px"><h2>No issues found 🎉</h2></div>`}
      ${platformCard(scan)}
      ${G && G.speed ? `<div class="card" style="margin-top:16px">${speedPanel(G.speed, true)}</div>` : ""}
      ${G ? insightCards(G) : ""}
      ${serverDbCard(scan)}
      ${groups ? `<div class="card" style="margin-top:16px"><h2 style="margin-bottom:12px">Everything else we found</h2><table class="t"><thead><tr><th>Area</th><th>Findings</th><th>Highest priority</th><th>Example</th></tr></thead><tbody>${groups}</tbody></table></div>` : ""}
      <div class="card" style="margin-top:16px"><div class="row between"><h2>All findings</h2>${site && site.connector?.connected ? `<button class="btn sm green" id="autopilot">Fix all safe issues now</button>` : ""}</div>
        <div class="filters" style="margin-top:14px"><button class="on" data-f="">All (${real.length})</button>${Object.keys(CAT).map((c) => { const k = real.filter((f) => f.category === c).length; return k ? `<button data-f="${c}">${CAT[c]} (${k})</button>` : ""; }).join("")}</div>
        <div id="flist">${scan.findings.map((f) => findingRow(f, site)).join("")}</div></div>
      ${wp.is_wp ? wpPanel(wp, scan, site) : ""}
      ${!site ? `<div class="cta" style="margin-top:16px"><h2>Want these fixed?</h2><p>Add this site, install the free iSigma Connector plugin, and the agent fixes the safe issues itself, tests every change, rolls back anything that breaks, and watches your site around the clock.</p>
        <div class="row" style="margin-top:16px"><button class="btn primary" id="adopt">Add this site and fix it</button><a class="btn" href="#/check">Check another site</a></div></div>` : ""}
      <p class="small mut" style="margin-top:20px"><b>How we checked:</b> ${scan.sources?.connector ? "an outside scan plus the site's own inventory through the iSigma Connector." : "an outside scan only. We did not log in or change anything."} Scores are a snapshot and change as the site changes.
        ${scan.sources?.vulnerability_feed ? "" : " Known-vulnerability matching needs a WPScan or Wordfence key on the server; without it we flag abandoned, closed and outdated components."}</p>`;
    const el = target || view();
    api(`/scans/${scan.id}/report-meta`).then((m) => {
      const x = $("#repver"); if (!x || !m.version) return;
      x.innerHTML = `<b>Report ${esc(m.label)}</b> · ${esc(m.report_id)}${m.previous ? ` · previous v${m.previous.version}: ${esc(m.previous.grade)} ${m.previous.score}` : ""}`;
      x.title = `${m.platform} · ${m.mode} · iSigma v${m.app_version}`;
    }).catch(() => {});
    el.innerHTML = html;
    $$("[data-f]", el).forEach((b) => (b.onclick = () => { $$("[data-f]", el).forEach((x) => x.classList.toggle("on", x === b));
      $$(".f-row", el).forEach((r) => (r.style.display = !b.dataset.f || r.dataset.cat === b.dataset.f ? "" : "none")); }));
    bindFixButtons(el, site);
    if ($("#adopt", el)) $("#adopt", el).onclick = (e) => act(e.target, async () => { const s2 = await api("/sites", { body: { url: scan.url } }); location.hash = "#/site/" + s2.id + "/connect"; });
    if ($("#rescan", el)) $("#rescan", el).onclick = (e) => act(e.target, async () => { await api(`/sites/${site.id}/scan`, { body: {} }); route(); });
    if ($("#autopilot", el)) $("#autopilot", el).onclick = (e) => act(e.target, async () => {
      const r = await api(`/sites/${site.id}/autopilot`, { body: {} }); toast(r.count ? `${r.count} fixes started or sent for approval` : "Nothing to fix automatically right now"); setTimeout(route, 1200); });
  }

  function compareCard(c, G) {
    const d = c.score_delta;
    return `<div class="card" style="margin-top:16px"><div class="row between"><h2>What changed since the last check</h2><span class="mut small">${new Date(c.previous_date * 1000).toLocaleDateString()}</span></div>
      <div class="grid g3" style="margin-top:14px">
        <div><div class="label">Score</div><div style="font:700 26px var(--display)" class="${d >= 0 ? "c-good" : "c-bad"}">${d > 0 ? "+" : ""}${d}</div><div class="small mut">Grade ${esc(c.previous_grade)} → ${esc(G ? G.grade.letter : "")}</div></div>
        <div><div class="label">Resolved (${c.resolved.length})</div>${c.resolved.slice(0, 5).map((r) => `<div class="small c-good">✓ ${esc(r.title)}</div>`).join("") || '<div class="small mut">None</div>'}</div>
        <div><div class="label">New (${c.new.length})</div>${c.new.slice(0, 5).map((r) => `<div class="small"><span class="pri ${r.priority}">${r.priority}</span> ${esc(r.title)}</div>`).join("") || '<div class="small mut">None</div>'}</div></div></div>`;
  }

  function insightCards(G) {
    const cwv = G.cwv;
    const fmt = (m) => (m.value == null ? "–" : m.unit === "ms" ? (m.value >= 1000 ? (m.value / 1000).toFixed(1) + " s" : Math.round(m.value) + " ms") : m.value);
    const rc = { good: "green", "needs improvement": "amber", poor: "red" };
    const icon = { pass: ['<span class="c-good">✓</span>', ""], fail: ['<span class="c-bad">✕</span>', ""], "n/a": ["–", "mut"], unknown: ["?", "mut"] };
    return `<div class="grid g-main" style="margin-top:16px">
      <div class="card"><div class="row between"><h2>Core Web Vitals</h2>${cwv.passed ? pill("green", "Passed") : cwv.passed === false ? pill("red", "Not passed") : pill("", "Not measured")}</div>
        <p class="mut small">Google's page-experience metrics. They affect search ranking and how many visitors stay. Source: ${esc(cwv.source)}.</p>
        ${cwv.metrics.map((m) => `<div class="checkrow"><span><b>${esc(m.name)}</b><br><span class="mut small">${esc(m.what)} Target ${esc(m.target)}.</span></span>
          <span class="row" style="gap:8px;flex-wrap:nowrap"><b>${fmt(m)}</b>${m.rating ? pill(rc[m.rating], m.rating) : ""}</span></div>`).join("")}</div>
      <div class="card"><h2>Quick wins</h2><p class="mut small">Biggest improvement for the least effort.</p>
        ${G.quick_wins.map((q) => `<div class="checkrow"><span><span class="pri ${q.priority}">${q.priority}</span> <b>${esc(q.title)}</b><br><span class="mut small">${esc(q.action)}</span></span>
          <span class="small mut" style="white-space:nowrap">${esc(q.effort || "")}${q.agent ? " · agent" : ""}</span></div>`).join("") || '<div class="empty">Nothing quick left</div>'}</div></div>
      <div class="card" style="margin-top:16px"><div class="row between"><h2>Parameter checklist</h2><span class="mut small">✓ passed · ✕ failed · – not applicable · ? not checked (hover for why)</span></div>
        <div class="grid g3" style="margin-top:14px">${Object.entries(G.checklist).map(([k, c]) => `<div class="checklist"><div class="row between"><b>${esc(c.title)}</b>
          <span class="row" style="gap:6px">${gbadge(gradeOf(G.categories[k] ? G.categories[k].score : null), "sm")}<b>${c.passed}/${c.total}</b></span></div>
          ${c.items.map((i) => `<div class="ci ${icon[i.status][1]}" ${i.why ? `title="Not checked: ${esc(i.why)}"` : ""}>${icon[i.status][0]} ${esc(i.label)}${i.why ? ` <span class="tiny mut">(${esc(i.why)})</span>` : ""}</div>`).join("")}</div>`).join("")}</div></div>`;
  }

  function findingRow(f, site) {
    const d = f.decision ? DECISION[f.decision.decision] : null;
    const canFix = site && f.fix && f.decision && ["auto", "approval"].includes(f.decision.decision);
    const ev = Array.isArray(f.evidence) && f.evidence.length && typeof f.evidence[0] !== "object" ? f.evidence : null;
    return `<details class="f-row" data-cat="${f.category}"><summary><span class="pri ${f.priority}">${f.priority}</span>
      <span><b style="font-weight:600">${esc(f.title)}</b><br><span class="mut small">${esc(CAT[f.category])}${d ? " · " + d[1] : ""}</span></span>
      <span>${f.resolution ? pill("green", f.resolution.label) : canFix ? `<button class="btn sm ${f.decision.decision === "auto" ? "primary" : ""}" data-fix="${esc(f.id)}">Fix</button>` : ""}</span></summary>
      <div class="body"><div><b>Why it matters.</b> ${esc(f.impact)}</div><div><b>Fix.</b> ${esc(f.action)}</div>
      ${f.decision ? `<div class="small mut">Policy: ${esc(f.decision.reason)}${f.decision.tier ? " · risk tier " + f.decision.tier : ""}</div>` : ""}
      ${f.detail ? `<div class="detail mono">${esc(f.detail)}</div>` : ""}${ev ? `<div class="detail mono">${ev.map(esc).join("<br>")}</div>` : ""}
      ${f.resolution ? `<div class="small">${esc(f.resolution.label)}${f.resolution.note ? ": " + esc(f.resolution.note) : ""} <button class="btn sm" data-reopen="${esc(f.id)}">Reopen</button></div>`
        : site && f.severity !== "info" ? `<div><button class="btn sm" data-resolve="${esc(f.id)}">Resolve… (false positive / accepted risk)</button></div>` : ""}</div></details>`;
  }

  function bindFixButtons(el, site) {
    if (!site) return;
    // Approving always goes through the preview: see the change, then apply it with a restore point.
    $$("[data-fix]", el).forEach((b) => (b.onclick = (e) => { e.preventDefault(); e.stopPropagation(); openPreview(site, b.dataset.fix); }));
    $$("[data-resolve]", el).forEach((b) => (b.onclick = (e) => { e.preventDefault(); e.stopPropagation(); openResolve(site, b.dataset.resolve); }));
    $$("[data-reopen]", el).forEach((b) => (b.onclick = (e) => { e.preventDefault(); e.stopPropagation(); act(b, async () => {
      await api(`/sites/${site.id}/findings/${encodeURIComponent(b.dataset.reopen)}/resolve`, { method: "DELETE" }); toast("Reopened"); route(); }); }));
  }

  // Mark an issue as a false positive or an accepted risk (with a reason, shown in reports).
  function openResolve(site, fid) {
    const m = document.createElement("div");
    m.className = "modal-bg";
    const close = () => m.parentNode && m.parentNode.removeChild(m);
    m.innerHTML = `<div class="modal" role="dialog" aria-label="Resolve issue"><div class="row between"><h2>Resolve this issue</h2><button class="btn sm" data-close>✕</button></div>
      <p class="mut small">Resolved issues leave the score and the Fix center (an issue marked fixed manually comes back if the next health check still finds it), stay listed under “Resolved by you”, and can be reopened any time.
      Any fix waiting for approval for this issue is declined. A file marked as a false positive is flagged again if it changes.</p>
      <label style="display:block;margin:10px 0"><input type="radio" name="st" value="false_positive" checked> <b>False positive</b>: this is not a real problem on this site</label>
      <label style="display:block;margin:10px 0"><input type="radio" name="st" value="accepted"> <b>Accepted risk</b>: it is real, but we decided not to fix it (for now)</label>
      <label style="display:block;margin:10px 0"><input type="radio" name="st" value="fixed_manually"> <b>Fixed manually</b>: we made the change ourselves (the next health check confirms it)</label>
      <label class="small">Reason (shown in reports)<textarea id="rnote" rows="3" style="width:100%" placeholder="e.g. Encoded constant inside the Hostinger plugin's URI library, checked by our developer"></textarea></label>
      <div class="row" style="margin-top:14px"><button class="btn primary" data-go>Mark as resolved</button><button class="btn" data-close>Cancel</button></div></div>`;
    document.body.appendChild(m);
    m.onclick = (e) => { if (e.target === m) close(); };
    $$("[data-close]", m).forEach((b) => (b.onclick = close));
    $("[data-go]", m).onclick = (e) => act(e.target, async () => {
      await api(`/sites/${site.id}/findings/${encodeURIComponent(fid)}/resolve`, { body: { status: $("input[name=st]:checked", m).value, note: $("#rnote", m).value } });
      close(); toast("Marked as resolved"); route(); });
  }

  function wpPanel(wp, scan, site) {
    const fmap = {}; scan.findings.forEach((f) => { const sl = f.fix?.params?.slug; if (sl) (fmap[sl] = fmap[sl] || []).push(f); });
    const rows = (wp.plugins || []).map((p) => {
      const fs = fmap[p.slug] || [];
      const upd = fs.find((f) => f.fix.playbook === "update_plugin"), del = fs.find((f) => f.fix.playbook === "delete_plugin");
      const latest = p.update || upd?.fix?.params?.to;
      return `<tr><td><b>${esc(p.name || p.slug)}</b><div class="mut tiny">${esc(p.slug)}</div></td><td>${esc(p.version || "?")}</td>
        <td>${latest && latest !== p.version ? `<span class="c-mid">${esc(latest)}</span>` : '<span class="c-good">up to date</span>'}</td>
        <td>${p.must_use ? pill("", "must-use") : p.active ? pill("green", "active") : pill("amber", "inactive · unused")}</td>
        <td style="text-align:right">${site && upd && upd.decision && ["auto","approval"].includes(upd.decision.decision) ? `<button class="btn sm" data-fix="${esc(upd.id)}">Update</button>` : ""}
          ${site && del && del.decision && ["auto","approval"].includes(del.decision.decision) ? `<button class="btn sm danger" data-fix="${esc(del.id)}">Remove</button>` : ""}</td></tr>`;
    }).join("");
    const themes = (wp.themes || []).map((t) => `<tr><td><b>${esc(t.name || t.stylesheet)}</b></td><td>${esc(t.version || "?")}</td><td>${t.update ? esc(t.update) : "–"}</td><td>${t.active ? pill("green", "active") : pill("amber", "inactive")}</td><td></td></tr>`).join("");
    return `<div class="card" style="margin-top:16px"><div class="row between"><h2>WordPress components</h2><span class="mut small">${wp.source === "connector" ? "Exact list from the Connector" : "Detected from the outside — connect to see inactive plugins"}${wp.php ? " · PHP " + esc(wp.php) : ""}</span></div>
      <table class="t" style="margin-top:10px"><thead><tr><th>Plugin</th><th>Installed</th><th>Latest</th><th>Status</th><th></th></tr></thead><tbody>${rows || '<tr><td colspan="5" class="mut">No plugins detected</td></tr>'}</tbody></table>
      ${themes ? `<table class="t" style="margin-top:14px"><thead><tr><th>Theme</th><th>Installed</th><th>Update</th><th>Status</th><th></th></tr></thead><tbody>${themes}</tbody></table>` : ""}</div>`;
  }

  // ---------------------------------------------------------------- Admin / Developer mode
  function setMode(m) {
    if (m !== "dev" && m !== "simple") return;
    if (m === MODE) return;
    MODE = m; localStorage.setItem("isigma_mode", m); document.body.classList.toggle("dev", DEV());
    toast(DEV() ? "Developer mode: fix steps, evidence and every technical section are shown" : "Admin mode: grades, plain-language results and one-click fixes", 3500, "info");
    // a section Simple mode hides goes back to the overview
    const r = (location.hash || "#/").split("/");
    if (!DEV() && r[1] === "site" && r[3] && !SIMPLE_TABS.includes(r[3])) location.hash = `#/site/${r[2]}`;
    else route();
  }

  // A dialog with a form: onOk returns true to close it.
  function formModal({ title, icon = "✉", html, ok = "Save", onOpen, onOk, onCancel, wide }) {
    const m = document.createElement("div");
    m.className = "modal-bg";
    m.innerHTML = `<div class="modal ${wide ? "" : "narrow"}" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="m-icon info">${icon}</div><h2 class="m-title">${esc(title)}</h2>
      <form class="m-body stack" novalidate>${html}<div class="row m-acts"><button type="button" class="btn" data-x>Cancel</button><button class="btn primary">${esc(ok)}</button></div></form></div>`;
    document.body.appendChild(m);
    const f = $("form", m);
    const cancel = () => { closeModal(m); if (onCancel) onCancel(); };
    m._esc = cancel;
    m.addEventListener("mousedown", (e) => { if (e.target === m) cancel(); });
    $("[data-x]", m).onclick = cancel;
    f.onsubmit = (e) => { e.preventDefault(); act(f.querySelector(".m-acts .primary"), async () => { if (await onOk(f, m)) closeModal(m); }); };
    if (onOpen) onOpen(f, m);
    setTimeout(() => { const i = $("input:not([type=hidden]),select", f); if (i) i.focus(); }, 60);
    return m;
  }

  // Email account used for scheduled reports and alerts (SMTP). The password never comes back to the browser.
  async function mailSetup() {
    const c = await api("/settings/mail");
    const P = c.presets;
    const cur = c.configured ? c.provider : "gmail";
    return new Promise((resolve) => formModal({
      title: "Set up email sending", icon: "✉", ok: "Save and send a test",
      html: `<p class="small mut" style="margin:0">iSigma sends reports from an email account you own (SMTP), so they come from your address and land in the inbox. Pick your provider:</p>
        <div class="field"><label>Email provider</label><select name="provider">${Object.entries(P).map(([k, v]) => `<option value="${k}" ${k === cur ? "selected" : ""}>${esc(v.label)}</option>`).join("")}</select>
          <span class="small mut" id="mhelp"></span></div>
        <div class="grid g2"><div class="field"><label>SMTP server</label><input type="text" name="host" value="${esc(c.host || P[cur].host)}" placeholder="smtp.example.com"></div>
          <div class="field"><label>Port</label><select name="port"><option value="587">587 (TLS)</option><option value="465">465 (SSL)</option></select></div></div>
        <div class="field"><label>Email address / user name</label><input type="text" name="user" value="${esc(c.user)}" placeholder="reports@yourbusiness.com" autocomplete="off"></div>
        <div class="field"><label>Password ${c.password_set ? '<span class="pill green">saved</span>' : ""}</label><input type="password" name="password" placeholder="${c.password_set ? "Leave empty to keep the saved password" : "App password"}" autocomplete="new-password"></div>
        <div class="field"><label>Send from</label><input type="text" name="from" value="${esc(c.from)}" placeholder="Same as the address above"></div>
        <div class="field"><label>Send a test email to</label><input type="text" name="test" value="${esc(c.user && c.user.includes("@") ? c.user : "")}" placeholder="you@yourbusiness.com"></div>
        ${c.source === ".env" ? '<p class="small mut" style="margin:0">Now using the SMTP settings from the .env file. Saving here replaces them.</p>' : ""}`,
      onOpen: (f) => {
        f.port.value = String(c.port || P[cur].port);
        const help = () => { $("#mhelp").textContent = P[f.provider.value].help; };
        f.provider.onchange = () => { const v = P[f.provider.value]; if (v.host) { f.host.value = v.host; f.port.value = String(v.port); } help(); };
        help();
      },
      onOk: async (f) => {
        await api("/settings/mail", { method: "PUT", body: { provider: f.provider.value, host: f.host.value.trim(), port: +f.port.value, user: f.user.value.trim(), password: f.password.value, from: f.from.value.trim() } });
        H.mail_enabled = true;
        if (f.test.value.trim()) {
          try { await api("/settings/mail/test", { body: { to: f.test.value.trim() } }); toast("✓ Saved. Test email sent to " + f.test.value.trim() + ": check the inbox (and spam)", 6000, "ok"); }
          catch (e) { toast("Saved, but the test email failed: " + e.message, 9000, "bad"); return false; }
        } else toast("Email settings saved");
        resolve(true); return true;
      },
      onCancel: () => resolve(false),
    }));
  }

  // Run a health check now and email the report.
  async function quickSend(site) {
    if (!H.mail_enabled && !SUPERU()) return toast("Email sending is not switched on yet. Ask iSigma support to turn it on.", 7000, "warn");
    if (!H.mail_enabled && !(await mailSetup())) return;
    const sc = await api(`/sites/${site.id}/schedule`);
    const pre = ((sc.schedule || {}).emails || sc.suggested_emails || []).join(", ");
    formModal({ title: "Email the health report", icon: "✉", ok: "Run the check and send",
      html: `<p class="small mut" style="margin:0">iSigma runs a fresh health check of <b>${esc(site.name)}</b> and emails the PDF report. It takes about a minute.</p>
        <div class="field"><label>Send to</label><textarea name="emails" rows="2" placeholder="owner@business.com, manager@business.com">${esc(pre)}</textarea><span class="small mut">Separate addresses with commas.</span></div>`,
      onOk: async (f) => { const r = await api(`/sites/${site.id}/schedule/send-now`, { body: { emails: f.emails.value } }); toast(`Report on its way to ${r.to.join(", ")}: the check runs first`, 6000, "ok"); return true; } });
  }

  // ---------------------------------------------------------------- speed (GTmetrix-style)
  const fmtMs = (v) => (v == null ? "–" : v >= 1000 ? (v / 1000).toFixed(1) + " s" : Math.round(v) + " ms");
  const fmtMB = (b) => (b == null ? "–" : b >= 1048576 ? (b / 1048576).toFixed(2) + " MB" : Math.round(b / 1024) + " KB");
  const pctCls = (v) => (v == null ? "" : v >= 90 ? "good" : v >= 50 ? "mid" : "bad");
  const metricVal = (m) => (m.value == null ? "–" : m.unit === "ms" ? fmtMs(m.value) : String(m.value));
  function pctRing(v, label, sub) {
    const c = 2 * Math.PI * 26, k = Math.max(0, Math.min(100, v || 0));
    return `<div class="ring ${pctCls(v)}"><svg viewBox="0 0 64 64"><circle cx="32" cy="32" r="26" class="bg"/><circle cx="32" cy="32" r="26" class="fg" stroke-dasharray="${(c * k) / 100} ${c}"/></svg>
      <b>${v == null ? "–" : v + "%"}</b></div><div><div class="label">${esc(label)}</div><div class="small mut">${esc(sub)}</div></div>`;
  }
  // The speed block: grade, Performance, Structure, metrics with their score, page details. `dev` adds weights and targets.
  function speedPanel(sp, dev) {
    if (!sp) return "";
    if (!sp.available) return `<h2>Speed</h2><div class="notice" style="margin-top:10px">The speed grade could not be calculated for this check. ${esc(sp.why || "")}</div>`;
    const p = sp.page || {};
    const details = [["Fully loaded", fmtMs(p.fully_loaded_ms), "Until everything on the page finished loading"], ["Server response", fmtMs(p.ttfb_ms), "Time to the first byte from the server"],
      ["Page size", fmtMB(p.page_bytes), "Everything the browser downloads"], ["Requests", p.requests ?? "–", "Files the page needs"]].filter((x) => x[1] !== "–");
    return `<div class="row between"><h2>Speed</h2><span class="small mut">${esc(sp.source || "")}</span></div>
      <div class="sp-top"><div class="sp-grade">${gbadge(sp.grade.letter, "xl")}<div><div class="label">Speed grade</div><b>${sp.score}%</b><div class="small mut">${esc(sp.grade.label)}</div></div></div>
        <div class="sp-ring">${pctRing(sp.performance, "Performance", "How fast it loads and becomes usable")}</div>
        <div class="sp-ring">${pctRing(sp.structure, "Structure", `${sp.structure_checks.passed} of ${sp.structure_checks.total} speed best practices`)}</div></div>
      <div class="sp-metrics">${sp.metrics.map((m) => `<div class="spm ${pctCls(m.score)}" data-tip="${esc(m.what + " Good: " + m.target + (dev ? " · weight " + Math.round(m.weight * 100) + "%" : ""))}">
        <div class="small mut">${esc(m.name)}</div><b>${metricVal(m)}</b><div class="bar"><div style="width:${m.score ?? 0}%"></div></div>
        <div class="tiny mut">${m.score == null ? "not measured" : m.rating === "good" ? "Good" : m.rating === "poor" ? "Slow" : "Needs work"}${dev && m.score != null ? " · score " + m.score : ""}</div></div>`).join("")}</div>
      ${details.length ? `<div class="sp-details">${details.map(([k, v, why]) => `<div title="${esc(why)}"><span class="small mut">${k}</span><b>${esc(v)}</b></div>`).join("")}</div>` : ""}
      ${sp.structure_checks.failed.length ? `<div class="sp-fix"><b>To make it faster:</b> ${sp.structure_checks.failed.map(esc).join(" · ")}</div>` : ""}
      <p class="tiny mut" style="margin:10px 0 0">Speed grade = 70% Performance + 30% Structure, the way GTmetrix calculates it. Performance uses Google Lighthouse's scoring of the phone test. It is shown next to the health grade and does not change it.</p>`;
  }

  // ---------------------------------------------------------------- the Simple-mode report (GTmetrix-style)
  const PRI_SIMPLE = { P1: ["red", "Fix now"], P2: ["amber", "Fix soon"], P3: ["blue", "Worth fixing"], P4: ["", "Nice to have"] };
  const WHO_SIMPLE = { auto: ["green", "iSigma fixes it"], approval: ["green", "iSigma fixes it after your OK"], report: ["blue", "iSigma can fix it once WordPress is connected"],
    human: ["amber", "Needs a developer"], manual: ["", "Done in your hosting or domain account"], resolved: ["green", "Resolved by you"] };
  // A site that is not WordPress has no Connector: its developer makes every code change (the full report has the exact steps).
  const notWP = (scan, site) => (site ? !usesConnector(site) : false) || !!(scan && scan.platform && scan.platform.used && scan.platform.used !== "wordpress");
  function simpleIssue(f, site, open, nonwp) {
    const can = !nonwp && site && f.fix && f.decision && ["auto", "approval"].includes(f.decision.decision);
    const pr = PRI_SIMPLE[f.priority] || ["", f.priority];
    const dec = f.decision && f.decision.decision;
    const who = nonwp && dec !== "resolved" ? (f.owner === "you" || dec === "manual" ? ["", "You or your host can do this"] : ["amber", "Your developer (exact steps in the report)"])
      : f.decision ? WHO_SIMPLE[dec] : f.owner === "you" ? ["", "You can do this"] : ["amber", "Needs a developer"];
    return `<details class="si" data-cat="${esc(f.category)}" ${open ? "open" : ""}><summary><span class="pill ${pr[0]}">${pr[1]}</span><span class="t"><b>${esc(f.title)}</b><span class="small mut">${esc(CAT[f.category] || "")}</span></span>
        ${can ? `<button class="btn sm primary" data-fix="${esc(f.id)}">Fix it for me</button>` : ""}</summary>
      <div class="si-body"><p>${esc(f.impact || "")}</p><div class="row">${who ? pill(who[0], who[1]) : ""}${f.effort ? `<span class="small mut">About ${esc(f.effort)}</span>` : ""}
        ${site && !f.resolution ? `<button class="btn sm ghost" data-resolve="${esc(f.id)}">Not a problem for us…</button>` : ""}
        <button class="btn sm ghost" data-devmode>How to fix it (Developer mode)</button></div></div></details>`;
  }
  function renderSimpleReport(scan, site, target) {
    const el = target || view();
    const s = scan.score, G = scan.grades || {}, n = scan.narrative || {}, sp = G.speed || {};
    const real = scan.findings.filter((f) => f.severity !== "info" && !f.resolution);
    const host = new URL(scan.url).hostname;
    const shots = scan.render?.screenshots || {};
    const when = new Date((scan.started || scan.created) * 1000);
    const vit = (sp.metrics || []).filter((m) => ["lcp", "tbt", "cls"].includes(m.key));
    const cats = Object.entries(s.categories).filter(([k, c]) => !(G.checklist && G.checklist[k] && G.checklist[k].total === 0 && !c.count));
    el.innerHTML = `
      <div class="card gt-head"><div class="gt-shot">${shots.desktop ? `<img src="${esc(shots.desktop)}" alt="Screenshot of ${esc(host)}" loading="lazy">` : `<div class="gt-noshot">${svg("site", "")}</div>`}</div>
        <div class="gt-meta"><div class="label">Health report for</div><h1>${esc(site?.name || host)}</h1><a class="small" href="${esc(scan.url)}" target="_blank" rel="noopener">${esc(scan.url)} ↗</a>
          <div class="gt-facts small mut"><span>Checked ${esc(when.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }))}, ${esc(time(scan.started || scan.created))}</span>
            <span>${esc((scan.platform && (scan.platform.name || scan.platform.label)) || "Website")}</span><span>${scan.sources?.browser ? "Phone and desktop, in a real browser" : "Checked by its link"}</span><span id="repver"></span></div>
          <div class="row gt-acts"><a class="btn sm primary" href="${link(`/api/scans/${scan.id}/report.pdf?download=1`)}">⬇ Download PDF</a>
            ${site ? `<button class="btn sm" id="mailnow">${svg("mail", "ic")} Email this report</button><button class="btn sm" id="rescan">Run again</button>` : ""}</div></div></div>
      <div class="card gt-sum">
        <div class="gt-cell"><div class="label">Health grade</div><div class="gt-big">${gbadge(G.grade ? G.grade.letter : gradeOf(s.overall), "xl")}<div><b class="gt-num">${s.overall}<small>/100</small></b><div class="small mut">${esc(G.grade ? G.grade.label : s.label)}</div></div></div></div>
        <div class="gt-cell"><div class="label">Speed grade</div>${sp.available ? `<div class="gt-big">${gbadge(sp.grade.letter, "xl")}<div class="gt-pp"><div><span class="small mut">Performance</span><b class="c-${pctCls(sp.performance)}">${sp.performance}%</b></div>
            <div><span class="small mut">Structure</span><b class="c-${pctCls(sp.structure)}">${sp.structure}%</b></div></div></div>` : `<div class="small mut" style="margin-top:10px">Not measured on this check</div>`}</div>
        <div class="gt-cell wide"><div class="label">Web Vitals <span class="tiny mut" style="text-transform:none;letter-spacing:0">on a phone</span></div><div class="gt-vit">${vit.length ? vit.map((m) => `<div class="${pctCls(m.score)}" data-tip="${esc(m.what + " Good: " + m.target)}">
            <span class="small">${esc(m.key === "lcp" ? "Largest Contentful Paint" : m.key === "tbt" ? "Total Blocking Time" : "Cumulative Layout Shift")}</span><b>${metricVal(m)}</b></div>`).join("") : '<span class="small mut">Not measured</span>'}</div></div></div>
      <div class="card gt-say">${(() => { const fs = friendlySay(scan); return `<h2>${esc(fs.title)}</h2><p>${esc(fs.text)}</p>`; })()}</div>
      <div class="gt-tabs" role="tablist">${[["sum", "Summary"], ["speed", "Speed"], ["issues", `Problems (${real.length})`], ["hist", "History"]].map(([k, l], i) => `<button role="tab" data-gt="${k}" class="${i ? "" : "on"}">${l}</button>`).join("")}</div>
      <div id="gtpane"></div>
      ${!site ? `<div class="cta" style="margin-top:16px"><h2>Want these fixed?</h2><p>Add this site and iSigma fixes the safe issues, watches the site around the clock and emails you this report every week.</p>
        <div class="row" style="margin-top:16px"><button class="btn primary" id="adopt">Add this site</button><a class="btn" href="#/check">Check another site</a></div></div>` : ""}`;
    const pane = $("#gtpane", el);
    const draw = (k) => {
      $$("[data-gt]", el).forEach((b) => b.classList.toggle("on", b.dataset.gt === k));
      if (k === "sum") {
        const sch = site && site.report_schedule && site.report_schedule.enabled;
        pane.innerHTML = `<div class="gt-areas">${cats.map(([k2, c]) => `<a class="gt-area" href="#" data-area="${k2}"><span>${gbadge(gradeOf(c.score))}</span><span><b>${esc(CAT[k2])}</b>
            <small>${c.count ? `${c.count} problem${c.count > 1 ? "s" : ""}` : "No problems"}</small></span></a>`).join("")}</div>
          <div class="grid g-main gt-top-grid" style="margin-top:16px"><div class="card"><div class="row between"><h2>Top problems</h2>${real.length > 5 ? `<a href="#" data-goto="issues" class="small">See all ${real.length} →</a>` : ""}</div>
              <p class="small mut" style="margin:4px 0 10px">What to fix first and what it means for your business.</p>
              ${real.slice(0, 5).map((f, i) => simpleIssue(f, site, i === 0, notWP(scan, site))).join("") || '<div class="empty">No problems found 🎉</div>'}</div>
            <div class="stack"><div class="card">${sp.available ? `<h2>Page details</h2><div class="sp-details col">${[["Fully loaded", fmtMs(sp.page.fully_loaded_ms)], ["Page size", fmtMB(sp.page.page_bytes)], ["Requests", sp.page.requests ?? "–"], ["Server response", fmtMs(sp.page.ttfb_ms)]]
                .filter((x) => x[1] !== "–").map(([a, b]) => `<div><span class="small mut">${a}</span><b>${esc(b)}</b></div>`).join("")}</div>` : `<h2>Page details</h2><p class="small mut">Measured when the real-browser test can run.</p>`}</div>
              ${site ? `<div class="card sch-cta"><div class="row">${svg("calendar")}<h2>${sch ? "Report by email" : "Get this report by email"}</h2></div>
                <p class="small mut">${sch ? esc(site.report_schedule.emails.join(", ")) : "Every day, week or month at the time you choose: iSigma checks the site and emails the PDF."}</p>
                <a class="btn sm ${sch ? "" : "primary"}" href="#/site/${site.id}/schedule">${sch ? "Change the schedule" : "Schedule it"}</a></div>` : ""}</div></div>`;
      } else if (k === "speed") {
        pane.innerHTML = `<div class="card">${speedPanel(sp, false)}</div>
          ${G.cwv ? `<div class="card" style="margin-top:16px"><div class="row between"><h2>Google's Core Web Vitals</h2>${G.cwv.passed ? pill("green", "Passed") : G.cwv.passed === false ? pill("red", "Not passed") : pill("", "Not measured")}</div>
            <p class="small mut">Google uses these to rank pages. Passing them means visitors get a fast, stable page.</p></div>` : ""}`;
      } else if (k === "issues") {
        const areas = Object.keys(CAT).filter((c) => real.some((f) => f.category === c));
        pane.innerHTML = `<div class="card"><div class="filters"><button class="on" data-f="">All (${real.length})</button>${areas.map((c) => `<button data-f="${c}">${CAT[c]} (${real.filter((f) => f.category === c).length})</button>`).join("")}</div>
          <div id="silist">${real.map((f) => simpleIssue(f, site, false, notWP(scan, site))).join("") || '<div class="empty">No problems found 🎉</div>'}</div>
          ${scan.findings.some((f) => f.resolution) ? `<p class="small mut" style="margin-top:12px">${scan.findings.filter((f) => f.resolution).length} marked as not a problem by you (not counted in the grade).</p>` : ""}</div>`;
        $$("[data-f]", pane).forEach((b) => (b.onclick = () => { $$("[data-f]", pane).forEach((x) => x.classList.toggle("on", x === b)); $$(".si", pane).forEach((r) => (r.style.display = !b.dataset.f || r.dataset.cat === b.dataset.f ? "" : "none")); }));
      } else if (k === "hist") {
        if (!site) { pane.innerHTML = '<div class="card"><div class="empty">Add this site to keep a history of every check and see the grade over time.</div></div>'; }
        else {
          pane.innerHTML = '<div class="card"><div class="empty"><span class="spin"></span></div></div>';
          api(`/sites/${site.id}/report-versions`).then((v) => {
            const pts = v.versions.filter((x) => x.score != null).map((x) => ({ t: x.time, v: x.score })).reverse();
            pane.innerHTML = `<div class="card"><h2>Health score over time</h2>${lineChart(pts, (x) => String(Math.round(x)), "Health score")}</div>
              <div class="card" style="margin-top:16px"><h2>Every report</h2>${v.versions.length ? `<table class="t"><thead><tr><th>Report</th><th>Date</th><th>Grade</th><th>Problems</th><th></th></tr></thead><tbody>${v.versions.map((x) => `<tr><td><b>v${x.version}</b></td><td>${date(x.time)} ${time(x.time)}</td>
                <td>${gbadge(x.grade, "sm")} ${x.score ?? "–"}</td><td>${x.issues}</td><td style="text-align:right"><a class="btn sm" href="${link(`/api/scans/${x.id}/report.pdf?download=1`)}">PDF</a></td></tr>`).join("")}</tbody></table>` : '<div class="empty">No reports yet.</div>'}</div>`;
            fitTables(pane);
          }).catch((e) => { pane.innerHTML = `<div class="notice bad">${esc(e.message)}</div>`; });
        }
      }
      bindFixButtons(pane, site);
      $$("[data-devmode]", pane).forEach((b) => (b.onclick = (e) => { e.preventDefault(); setMode("dev"); }));
      $$("[data-goto]", pane).forEach((a) => (a.onclick = (e) => { e.preventDefault(); draw(a.dataset.goto); }));
      $$("[data-area]", pane).forEach((a) => (a.onclick = (e) => { e.preventDefault(); draw("issues"); const b = $(`[data-f="${a.dataset.area}"]`, pane); if (b) b.click(); }));
    };
    $$("[data-gt]", el).forEach((b) => (b.onclick = () => draw(b.dataset.gt)));
    draw("sum");
    api(`/scans/${scan.id}/report-meta`).then((m) => { const x = $("#repver", el); if (x && m.version) x.textContent = `Report ${m.label} · ${m.report_id}`; }).catch(() => {});
    if ($("#adopt", el)) $("#adopt", el).onclick = (e) => act(e.target, async () => { const s2 = await api("/sites", { body: { url: scan.url } }); location.hash = "#/site/" + s2.id; });
    if ($("#rescan", el)) $("#rescan", el).onclick = (e) => act(e.target, async () => { await api(`/sites/${site.id}/scan`, { body: {} }); toast("Health check started"); route(); });
    if ($("#mailnow", el)) $("#mailnow", el).onclick = () => quickSend(site);
  }

  // ---------------------------------------------------------------- scheduled reports
  const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const ordinal = (d) => d + (d % 100 >= 11 && d % 100 <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[d % 10] || "th");
  const DL = { sent: ["green", "Sent"], failed: ["red", "Failed"], retrying: ["amber", "Retrying"], running: ["blue", "Preparing"] };
  // The next run, computed in the browser for the live preview (the server computes the real one in the same way).
  function nextRunLocal(freq, weekday, day, hhmm) {
    const [h, m] = hhmm.split(":").map(Number), now = new Date();
    const c = new Date(now); c.setHours(h, m, 0, 0);
    for (let i = 0; i < 400; i++) {
      const wd = (c.getDay() + 6) % 7; // Monday = 0
      if ((freq === "daily" || (freq === "weekly" && wd === weekday) || (freq === "monthly" && c.getDate() === day)) && c > now) return c;
      c.setDate(c.getDate() + 1); c.setHours(h, m, 0, 0);
    }
    return null;
  }
  const whenText = (d) => d ? d.toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";
  function deliveriesTable(list) {
    return list.length ? `<table class="t"><thead><tr><th>When</th><th>Sent to</th><th>Score</th><th>Status</th></tr></thead><tbody>${list.map((x) => `<tr><td class="small">${date(x.created)} ${time(x.created)}<div class="tiny mut">${esc(x.trigger === "manual" ? "Sent now" : "Scheduled")}</div></td>
      <td class="small">${esc((x.to || []).join(", "))}</td><td>${x.score != null ? gbadge(gradeOf(x.score), "sm") + " " + x.score : "–"}</td>
      <td>${pill(...(DL[x.status] || ["", x.status]))}${x.status === "running" ? ` <span class="tiny mut">${esc(x.step || "")}</span>` : ""}${x.error ? `<div class="tiny c-bad">${esc(x.error)}</div>` : ""}${x.scan_id && x.status === "sent" ? ` <a class="tiny" href="${link(`/api/scans/${x.scan_id}/report.pdf?download=1`)}">PDF</a>` : ""}</td></tr>`).join("")}</tbody></table>`
      : '<div class="empty">Nothing sent yet.</div>';
  }
  async function scheduleTab(d) {
    const s = d.site, el = $("#sch");
    const r = await api(`/sites/${s.id}/schedule`);
    const sc = r.schedule || { enabled: true, frequency: "weekly", weekday: 0, day: 1, time: "09:00", emails: r.suggested_emails };
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
    el.innerHTML = `<div class="grid g-main"><div class="card"><div class="row between"><h2>Email the health report automatically</h2>${r.schedule ? (r.schedule.enabled ? pill("green", "On") : pill("", "Paused")) : ""}</div>
        <p class="small mut">At the time you choose, iSigma runs a full health check of ${esc(s.name)} and emails the PDF report (grade, speed, top problems, what changed) to everyone on the list.</p>
        ${r.mail_enabled ? "" : `<div class="notice warn" style="margin:12px 0"><b>Set up email sending first.</b> Connect the email account the reports are sent from (Gmail, Outlook, Zoho, Brevo, your host…). Takes a minute.
          ${SUPERU() ? '<div style="margin-top:10px"><button class="btn sm primary" id="mailset">Set up email</button></div>' : '<div class="small" style="margin-top:6px">iSigma support switches email sending on for your account. You can save the schedule now.</div>'}</div>`}
        <form id="schf" class="stack" style="margin-top:14px">
          <label class="tg"><input type="checkbox" name="enabled" ${sc.enabled !== false ? "checked" : ""}><span class="tg-ui"></span><b>Send reports on a schedule</b></label>
          <div class="field"><label>How often</label><div class="seg" id="freq">${["daily", "weekly", "monthly"].map((f) => `<button type="button" data-fq="${f}" class="${sc.frequency === f ? "on" : ""}">${f[0].toUpperCase() + f.slice(1)}</button>`).join("")}</div></div>
          <div class="grid g2"><div class="field" id="fwd"><label>Day of the week</label><select name="weekday">${WEEKDAYS.map((w, i) => `<option value="${i}" ${+sc.weekday === i ? "selected" : ""}>${w}</option>`).join("")}</select></div>
            <div class="field" id="fdm"><label>Day of the month</label><select name="day">${Array.from({ length: 28 }, (_, i) => i + 1).map((x) => `<option value="${x}" ${+sc.day === x ? "selected" : ""}>${ordinal(x)}</option>`).join("")}</select></div>
            <div class="field"><label>Time</label><input type="time" name="time" value="${esc(sc.time || "09:00")}" required></div></div>
          <div class="field"><label>Send to</label><textarea name="emails" rows="2" placeholder="owner@business.com, manager@business.com">${esc((sc.emails || []).join(", "))}</textarea>
            <span class="small mut">Separate addresses with commas (up to 20). Everyone gets the same email with the PDF attached.</span></div>
          <div class="sch-prev" id="schprev"></div>
          <div class="row"><button class="btn primary">Save schedule</button><button type="button" class="btn" id="sendnow">${svg("mail", "ic")} Send a report now</button>
            ${r.schedule ? '<button type="button" class="btn danger" id="schdel">Remove schedule</button>' : ""}</div>
          <p class="tiny mut" style="margin:0">Times are in your time zone (${esc(tz || "this computer's time")}). iSigma must be running at that time: on a laptop that sleeps, use the server install so reports never miss a slot.</p>
        </form></div>
      <div class="stack"><div class="card"><h2>What the email looks like</h2><div class="mail-mock"><div class="mm-h"><b>${esc(s.name)}: health report v3 · grade B (84/100)</b><span class="tiny mut">from your email account · PDF attached</span></div>
          <div class="mm-b"><div class="row">${gbadge("B")}<b>84/100</b><span class="small mut">Good</span><span class="small c-good">▲ +6 since the last check</span></div>
          <div class="small" style="margin-top:8px"><b>Fix these first</b><ol style="margin:4px 0 0;padding-left:18px"><li>The top 3 problems, in plain words</li><li>…with what each one means for the business</li></ol></div>
          <div class="mm-att">📎 health-report-${esc(new URL(s.url).hostname)}-v3.pdf</div></div></div></div>
        <div class="card"><div class="row between"><h2>Sent reports</h2><span class="small mut">Failed emails are retried 3 times</span></div><div id="dlist" style="margin-top:8px">${deliveriesTable(r.deliveries)}</div></div></div></div>`;
    fitTables(el);
    const f = $("#schf");
    let freq = sc.frequency || "weekly";
    const prev = () => {
      $("#fwd").style.display = freq === "weekly" ? "" : "none"; $("#fdm").style.display = freq === "monthly" ? "" : "none";
      const t = f.time.value || "09:00", wd = +f.weekday.value, dm = +f.day.value;
      const txt = freq === "daily" ? `Every day at ${t}` : freq === "weekly" ? `Every ${WEEKDAYS[wd]} at ${t}` : `On the ${ordinal(dm)} of every month at ${t}`;
      const n = f.emails.value.split(/[\s,;]+/).filter(Boolean).length;
      $("#schprev").innerHTML = f.enabled.checked ? `${svg("calendar")}<span><b>${txt}</b><br><span class="small mut">Next report: ${whenText(nextRunLocal(freq, wd, dm, t))} · to ${n} address${n === 1 ? "" : "es"}</span></span>`
        : `${svg("calendar")}<span><b>Paused</b><br><span class="small mut">No reports are sent until you switch it back on.</span></span>`;
    };
    $$("[data-fq]", f).forEach((b) => (b.onclick = () => { freq = b.dataset.fq; $$("[data-fq]", f).forEach((x) => x.classList.toggle("on", x === b)); prev(); }));
    ["weekday", "day", "time", "emails"].forEach((k) => f[k].addEventListener("input", prev)); f.enabled.onchange = prev;
    prev();
    f.onsubmit = (e) => { e.preventDefault(); act(f.querySelector(".btn.primary"), async () => {
      if (f.enabled.checked && !H.mail_enabled && SUPERU() && !(await mailSetup())) return;
      const x = await api(`/sites/${s.id}/schedule`, { method: "PUT", body: { enabled: f.enabled.checked, frequency: freq, weekday: +f.weekday.value, day: +f.day.value, time: f.time.value, emails: f.emails.value, timezone: tz } });
      toast(x.schedule.enabled ? `✓ Saved: ${x.text}. Next report ${whenText(new Date(x.next_run * 1000))}` : "Schedule paused", 6000);
      const ss = SITES.find((y) => y.id === s.id); if (ss) ss.report_schedule = x.schedule;
      scheduleTab({ ...d, site: { ...s, report_schedule: x.schedule } }); }); };
    $("#sendnow").onclick = () => quickSend(s);
    if ($("#mailset")) $("#mailset").onclick = async () => { if (await mailSetup()) scheduleTab(d); };
    if ($("#schdel")) $("#schdel").onclick = async () => {
      if (!(await confirmBox("Remove this schedule?", "No more reports are emailed for this site. The reports already sent stay listed.", "Remove", true))) return;
      await api(`/sites/${s.id}/schedule`, { method: "DELETE" }); toast("Schedule removed"); scheduleTab(d); };
    if (r.running || r.deliveries.some((x) => x.status === "running"))
      POLL = setTimeout(() => { if ((location.hash || "").endsWith("/schedule") && !$(".modal-bg")) api(`/sites/${s.id}/schedule`).then((y) => { const L = $("#dlist"); if (L) { L.innerHTML = deliveriesTable(y.deliveries); fitTables(L); } if (y.running || y.deliveries.some((x) => x.status === "running")) scheduleTab(d); }); }, 5000);
  }

  // Fleet page: every site's schedule, the email account, the last deliveries.
  async function viewSchedules() {
    const r = await api("/schedules");
    const on = r.sites.filter((x) => x.schedule && x.schedule.enabled);
    const mail = SUPERU() ? await api("/settings/mail").catch(() => ({})) : { configured: H.mail_enabled, user: "iSigma", managed: true };
    view().innerHTML = `<div class="topbar"><div><div class="eyebrow">Fleet</div><h1>Scheduled reports</h1><div class="purpose">Health reports emailed automatically, daily, weekly or monthly, for every site.</div></div></div>
      <div class="grid g3"><div class="card stat"><div class="label">Sites with a schedule</div><div class="big">${on.length}<small> of ${r.sites.length}</small></div></div>
        <div class="card stat"><div class="label">Next report</div><div class="big" style="font-size:20px">${on.length ? whenText(new Date(Math.min(...on.map((x) => x.next_run || Infinity)) * 1000)) : "–"}</div></div>
        <div class="card stat"><div class="label">Email sending</div><div style="margin:8px 0">${mail.configured ? pill("green", "Set up") + ` <span class="small mut">${esc(mail.user || mail.host)}</span>` : pill("amber", "Not set up")}</div>
          ${mail.managed ? '<div class="small mut">Sent by iSigma</div>' : `<button class="btn sm ${mail.configured ? "" : "primary"}" id="mailset">${mail.configured ? "Change email account" : "Set up email"}</button>`}</div></div>
      <div class="card" style="margin-top:16px"><table class="t"><thead><tr><th>Site</th><th>Schedule</th><th>Next report</th><th>Last report</th><th></th></tr></thead><tbody>
        ${r.sites.map((x) => { const L = x.last_delivery; return `<tr><td><b>${esc(x.name)}</b><div class="tiny mut">${esc(x.url.replace(/^https?:\/\//, ""))}</div></td>
          <td>${x.schedule ? (x.schedule.enabled ? esc(x.text) : pill("", "Paused")) : '<span class="mut small">Not scheduled</span>'}${x.schedule && x.schedule.emails ? `<div class="tiny mut">${esc(x.schedule.emails.join(", "))}</div>` : ""}</td>
          <td class="small">${x.next_run ? whenText(new Date(x.next_run * 1000)) : "–"}</td>
          <td>${L ? `${pill(...(DL[L.status] || ["", L.status]))} <span class="tiny mut">${ago(L.created)}</span>` : '<span class="mut small">–</span>'}</td>
          <td style="text-align:right"><a class="btn sm ${x.schedule ? "" : "primary"}" href="#/site/${x.site_id}/schedule">${x.schedule ? "Edit" : "Schedule"}</a></td></tr>`; }).join("") || '<tr><td colspan="5" class="empty">Add a site first.</td></tr>'}</tbody></table></div>`;
    fitTables(view());
    if ($("#mailset")) $("#mailset").onclick = async () => { if (await mailSetup()) viewSchedules(); };
  }

  // ---------------------------------------------------------------- accounts
  function changePassword() {
    formModal({ title: "Change your password", icon: "🔒", ok: "Change password",
      html: `<div class="field"><label>Current password</label><input type="password" name="cur" autocomplete="current-password"></div>
        <div class="field"><label>New password</label><input type="password" name="n1" autocomplete="new-password" placeholder="At least 8 characters"></div>
        <div class="field"><label>New password again</label><input type="password" name="n2" autocomplete="new-password"></div>`,
      onOk: async (f) => {
        if (f.n1.value !== f.n2.value) throw new Error("The two new passwords are different");
        await api("/auth/password", { body: { current: f.cur.value, new: f.n1.value } });
        toast("✓ Password changed"); ME.default_password = false; const b = $("#defpw"); if (b) b.remove(); return true; } });
  }

  // ---------------------------------------------------------------- super admin: companies
  const money = (sym, v) => sym + Number(v || 0).toLocaleString();
  const CO_ST = (c) => c.status === "suspended" ? pill("red", "Suspended") : c.paid ? pill("green", "Active") : c.awaiting_payment ? pill("amber", "Bank transfer to confirm") : pill("amber", "Payment due");
  async function viewCompanies() {
    const r = await api("/companies");
    const T = r.totals, sym = r.symbol;
    const st = { f: "", q: "" };
    const maxN = Math.max(1, ...r.signups.map((x) => x.n));
    view().innerHTML = `<div class="topbar"><div><div class="eyebrow">Super admin</div><h1>Companies</h1><div class="purpose">Every company that registered: plan, payment, websites and what they do in iSigma.</div></div>
        <div class="row"><button class="btn primary" id="coadd">${svg("plus", "ic")} Add a company</button></div></div>
      <div class="ad-stats" style="margin-top:0">
        <div class="ad-stat"><span class="label">Registered</span><b>${T.companies}</b><small>${T.new_30d} new in 30 days</small></div>
        <div class="ad-stat good"><span class="label">Active (paid)</span><b>${T.active}</b><small>${T.pending} waiting for payment</small></div>
        <div class="ad-stat"><span class="label">Revenue</span><b>${money(sym, T.revenue)}</b><small>${money(sym, T.revenue_30d)} in the last 30 days</small></div>
        <div class="ad-stat"><span class="label">Websites</span><b>${T.sites}</b><small>of companies · ${T.own_sites} your own</small></div></div>
      <div class="grid g-main" style="margin-top:16px;align-items:start">
        <div class="card"><div class="row between"><h2>Sign-ups, last 30 days</h2><span class="small mut">${(() => { const n = r.signups.reduce((a, x) => a + x.n, 0); return n + (n === 1 ? " company" : " companies"); })()}</span></div>
          <div class="co-bars">${r.signups.map((x) => `<i style="height:${Math.max(3, (x.n / maxN) * 100)}%" class="${x.n ? "on" : ""}" data-tip="${esc(x.day)}: ${x.n} sign-up${x.n === 1 ? "" : "s"}"></i>`).join("")}</div></div>
        <div class="card"><h2>Plans</h2>${Object.entries(r.plans).map(([k, n]) => `<div class="checkrow"><span><b>${esc(k[0].toUpperCase() + k.slice(1))}</b></span><span class="row" style="gap:10px"><span class="co-meter"><i style="width:${T.companies ? (n / T.companies) * 100 : 0}%"></i></span><b>${n}</b></span></div>`).join("")}</div></div>
      <div class="card" style="margin-top:16px"><div class="row between"><div class="filters" style="margin:0">${[["", "All"], ["active", "Active"], ["due", "Payment due"], ["suspended", "Suspended"]].map(([k, l]) => `<button data-cf="${k}" class="${k ? "" : "on"}">${l}</button>`).join("")}</div>
          <input type="text" id="coq" placeholder="Search companies…" style="max-width:240px"></div>
        <div id="colist" style="margin-top:12px"></div></div>`;
    const draw = () => {
      const rows = r.companies.filter((c) => (!st.f || (st.f === "active" ? c.paid : st.f === "suspended" ? c.status === "suspended" : !c.paid && c.status !== "suspended"))
        && (!st.q || (c.name + " " + (c.email || "")).toLowerCase().includes(st.q)));
      $("#colist").innerHTML = rows.length ? `<table class="t"><thead><tr><th>Company</th><th>Plan</th><th>Status</th><th>Websites</th><th>Activity (30 days)</th><th>Last sign-in</th><th></th></tr></thead><tbody>${rows.map((c) => `<tr>
          <td><a href="#/company/${c.id}"><b>${esc(c.name)}</b></a><div class="tiny mut">${esc(c.admin.email || c.email || "")} · joined ${date(c.created)}</div></td>
          <td>${esc(c.plan_name || c.plan)}<div class="tiny mut">${money(sym, c.revenue)} paid</div></td><td>${CO_ST(c)}${c.paid ? `<div class="tiny mut">until ${date(c.paid_until)}</div>` : ""}</td>
          <td><b>${c.sites}</b>${c.site_limit ? `<span class="mut small"> / ${c.site_limit}</span>` : ""}${c.avg_score != null ? `<div class="tiny">${gbadge(gradeOf(c.avg_score), "sm")} avg ${c.avg_score}</div>` : ""}</td>
          <td class="small">${c.scans_30d} checks · ${c.verified_30d} fixes${c.approvals ? ` · <span class="c-mid">${c.approvals} waiting</span>` : ""}</td>
          <td class="small">${c.admin.last_login ? ago(c.admin.last_login) : '<span class="mut">never</span>'}</td>
          <td style="text-align:right"><a class="btn sm" href="#/company/${c.id}">Open</a></td></tr>`).join("")}</tbody></table>`
        : `<div class="empty">${r.companies.length ? "No company matches." : "No company has registered yet. Share your website: companies sign up and pay on the landing page."}</div>`;
      fitTables($("#colist"));
    };
    $$("[data-cf]").forEach((b) => (b.onclick = () => { st.f = b.dataset.cf; $$("[data-cf]").forEach((x) => x.classList.toggle("on", x === b)); draw(); }));
    $("#coq").oninput = (e) => { st.q = e.target.value.toLowerCase(); draw(); };
    $("#coadd").onclick = () => addCompany();
    draw();
  }
  async function addCompany() {
    const P = await api("/public/plans");
    formModal({ title: "Add a company", icon: "🏢", ok: "Add company",
      html: `<div class="field"><label>Company name</label><input type="text" name="company"></div>
        <div class="grid g2"><div class="field"><label>Admin name</label><input type="text" name="name"></div><div class="field"><label>Phone</label><input type="text" name="phone"></div></div>
        <div class="field"><label>Admin email (their login)</label><input type="text" name="email"></div>
        <div class="field"><label>Starting password (they can change it)</label><input type="text" name="password" value="${Math.random().toString(36).slice(2, 8)}-${Math.random().toString(36).slice(2, 8)}"></div>
        <div class="field"><label>Plan</label><select name="plan">${Object.entries(P.plans).map(([k, v]) => `<option value="${k}" ${v.popular ? "selected" : ""}>${esc(v.name)} · ${P.symbol}${v.price.toLocaleString()}/month</option>`).join("")}</select></div>
        <label class="row small"><input type="checkbox" name="active" checked> Active now (paid by invoice or a free trial)</label>`,
      onOk: async (f) => { const c = await api("/companies", { body: { company: f.company.value, name: f.name.value, phone: f.phone.value, email: f.email.value, password: f.password.value, plan: f.plan.value, active: f.active.checked } });
        toast(`✓ ${c.name} added. Send them the login: ${f.email.value} / ${f.password.value}`, 12000, "ok"); viewCompanies(); return true; } });
  }
  async function viewCompany(id) {
    const r = await api("/companies/" + id), c = r.company;
    const sym = (await api("/public/plans")).symbol;
    view().innerHTML = `<div class="topbar"><div><div class="eyebrow"><a href="#/companies">Companies</a></div><h1>${esc(c.name)}</h1><div class="purpose">${esc(c.admin.name || "")} · ${esc(c.admin.email || c.email || "")}${c.phone ? " · " + esc(c.phone) : ""}</div></div>
        <div class="row">${CO_ST(c)}${!c.paid || c.awaiting_payment ? '<button class="btn primary" data-co="mark_paid">Mark payment received</button>' : ""}
          ${c.status === "suspended" ? '<button class="btn" data-co="reactivate">Reactivate</button>' : '<button class="btn danger" data-co="suspend">Suspend</button>'}</div></div>
      <div class="ad-stats" style="margin-top:0">
        <div class="ad-stat"><span class="label">Plan</span><b>${esc(c.plan_name)}</b><small>${c.paid ? "paid until " + new Date(c.paid_until * 1000).toLocaleDateString() : "payment due"}</small></div>
        <div class="ad-stat"><span class="label">Websites</span><b>${c.sites}${c.site_limit ? `<small style="font-size:14px"> / ${c.site_limit}</small>` : ""}</b><small>${c.avg_score != null ? "average score " + c.avg_score : "no checks yet"}</small></div>
        <div class="ad-stat"><span class="label">Activity, 30 days</span><b>${c.scans_30d}</b><small>health checks · ${c.verified_30d} verified fixes</small></div>
        <div class="ad-stat"><span class="label">Paid in total</span><b>${money(sym, c.revenue)}</b><small>last sign-in ${c.admin.last_login ? ago(c.admin.last_login) : "never"}</small></div></div>
      <div class="grid g-main" style="margin-top:16px;align-items:start">
        <div class="stack"><div class="card"><h2>Websites</h2>${r.sites.length ? `<table class="t"><thead><tr><th>Site</th><th>Grade</th><th>Last check</th><th></th></tr></thead><tbody>${r.sites.map((x) => `<tr><td><b>${esc(x.name)}</b><div class="tiny mut">${esc(x.url)}</div></td>
            <td>${x.last_score != null ? gbadge(gradeOf(x.last_score), "sm") + " " + x.last_score : "–"}</td><td class="small">${ago(x.last_scan)}</td><td style="text-align:right"><a class="btn sm" href="#/site/${x.id}">Open</a></td></tr>`).join("")}</tbody></table>` : '<div class="empty">No websites added yet.</div>'}</div>
          <div class="card"><h2>Payments</h2>${r.payments.length ? `<table class="t"><thead><tr><th>Date</th><th>Amount</th><th>Method</th><th>Status</th></tr></thead><tbody>${r.payments.map((p) => `<tr><td class="small">${date(p.created)}</td><td>${money(sym, p.amount)}</td><td class="small">${esc(p.provider)}</td>
            <td>${p.status === "paid" ? pill("green", "Paid") : p.status === "awaiting_confirmation" ? pill("amber", "To confirm") : pill("", p.status)}<div class="tiny mut">${esc(p.note || "")}</div></td></tr>`).join("")}</tbody></table>` : '<div class="empty">No payments yet.</div>'}</div></div>
        <div class="card"><h2>Activity</h2><div class="log" style="margin-top:8px">${r.events.map((e) => `<div><span class="t">${date(e.created)} ${time(e.created)}</span><span class="${esc(e.kind)}">${esc(e.msg)}</span></div>`).join("") || '<div class="mut">Nothing yet.</div>'}</div></div></div>`;
    fitTables(view());
    $$("[data-co]").forEach((b) => (b.onclick = async () => {
      if (b.dataset.co === "suspend" && !(await confirmBox("Suspend this company?", "Their admin cannot sign in to the dashboard until you reactivate them. Their sites and history are kept.", "Suspend", true))) return;
      act(b, async () => { await api("/companies/" + id, { method: "PATCH", body: { action: b.dataset.co } }); toast("✓ Saved"); viewCompany(id); });
    }));
  }

  // ---------------------------------------------------------------- site workspace
  // A site's sections, grouped by what the user wants to do. [key, label, icon, purpose]
  const SECTIONS = [
    ["Act", [["overview", "Overview", "grid", "Health at a glance, what needs you, what the agent did"],
             ["approvals", "Fix center", "wrench", "Preview and approve what the agent fixes"],
             ["fixes", "Fixes & receipts", "receipt", "Every change with proof, and one-click undo"]]],
    ["Inspect", [["report", "Health report", "chart", "A–F grades and every issue, by area"],
                 ["security", "Security & malware", "shield", "Malware scan, firewall, logins, restore points"],
                 ["database", "Database", "db", "Clean-up and speed for the database"],
                 ["updates", "Plugins & updates", "box", "Updates, unused and risky plugins"],
                 ["monitor", "Monitoring", "pulse", "Uptime, key-page checks and alerts"]]],
    ["Share", [["schedule", "Scheduled reports", "calendar", "Email the health report daily, weekly or monthly"],
               ["reports", "Reports", "file", "PDF health and monthly care reports"]]],
    ["Set up", [["connect", "Connect WordPress", "plug", "The Connector plugin and its key"],
                ["settings", "Settings", "gear", "Name, autonomy, key pages, schedule"]]],
  ];
  const TAB_LIST = SECTIONS.flatMap(([, items]) => items);
  // Simple mode keeps the sections a site owner needs; Developer mode shows all of them.
  const SIMPLE_TABS = ["overview", "report", "approvals", "schedule", "monitor", "reports", "connect", "settings"];
  const tabVisible = (k, cur) => DEV() || SIMPLE_TABS.includes(k) || k === cur;
  const TABS = TAB_LIST;
  async function viewSite(id, tab) {
    const d = await api("/sites/" + id);
    const s = d.site;
    CHAT.site = s;
    const running = d.running_scan;
    const busy = running || d.fixes.some((f) => ["running", "queued"].includes(f.status));
    let sec = TAB_LIST.find((t) => t[0] === tab) || TAB_LIST[0];
    if (sec[0] === "connect" && !usesConnector(s)) sec = ["connect", "How it's checked", "link", "Checked by its link: what every health check covers for this site"];
    touchRecent(id);
    const sum = SITES.find((x) => x.id === id) || {};
    const badge = (k) => k === "approvals" && d.approvals.length ? `<span class="count">${d.approvals.length}</span>`
      : k === "approvals" && busy ? '<span class="spin"></span>'
      : k === "monitor" && sum.incidents_open ? `<span class="count red">${sum.incidents_open}</span>`
      : k === "connect" && usesConnector(s) && !s.connector.connected ? '<span class="flag">!</span>'
      : k === "connect" && pluginOutdated(s.connector) ? '<span class="flag">↑</span>' : "";
    const siteNav = `<aside class="site-nav" aria-label="${esc(s.name)} sections">${SECTIONS.map(([g, items]) => [g, items.filter(([k]) => tabVisible(k, tab))]).filter(([, items]) => items.length).map(([g, items]) => `<div class="sn-label">${g}</div>${items.map(([k, l, ic, why]) =>
      `<a class="${tab === k ? "on" : ""}" href="#/site/${id}/${k}" title="${esc(why)}">${svg(ic)}<span>${k === "connect" && !usesConnector(s) ? "How it's checked" : l}</span>${badge(k)}</a>`).join("")}`).join("")}
      ${DEV() ? "" : `<button class="sn-more" id="snDev" title="Developer mode adds security, database and plugin sections">${svg("code")}<span>More sections in Developer mode</span></button>`}</aside>`;
    const switcher = `<div class="switch"><button class="switch-btn" id="swBtn" aria-expanded="false"><span class="grade g-${gradeOf(s.last_score)}">${gradeOf(s.last_score)}</span>
        <span class="t"><b>${esc(s.name)}</b><small>${esc(s.url.replace(/^https?:\/\//, ""))}</small></span><span class="chev">⌄</span></button>
      <div class="switch-pop" id="swPop"><div class="pin">${svg("search", "")}<input type="text" id="swQ" placeholder="Find a site (${SITES.length})…" autocomplete="off"></div><div class="list" id="swList"></div>
        <a class="all" href="#/sites">See all sites →</a></div></div>`;
    const head = `<div class="site-top">${switcher}<div class="row"><button class="btn primary" id="scanbtn" ${running ? "disabled" : ""}>${running ? '<span class="spin"></span> Checking…' : "Run health check"}</button>
        ${d.scan ? `<a class="btn" href="#/site/${id}/report">View report</a>` : ""}<a class="btn ghost" href="${esc(s.url)}" target="_blank" rel="noopener">Open site ↗</a></div></div>
      <div class="topbar"><div class="site-head"><div class="fav">${svg(sec[2])}</div><div><h1>${esc(sec[1])}</h1><div class="purpose">${esc(sec[3])}</div><div class="sub">
        ${s.connector.connected ? `<span class="pill green"><span class="dot g"></span>${s.autonomy === "autopilot" ? "Protected · Autopilot" : "Connected"} · last check ${ago(s.last_check || s.last_scan)}</span>` : !usesConnector(s) ? `<span class="pill blue">${esc(((META.platforms || {})[platOf(s)] || {}).label || "Website")} · checked by link · last check ${ago(s.last_scan)}</span>`
          : s.check_mode === "link" ? `<span class="pill blue">WordPress · checked by link · Connector optional</span>` : `<span class="pill amber">Outside scan only · connect WordPress to enable fixes</span>`}
        </div></div></div></div>
      <label class="msec">Section <select id="msec">${SECTIONS.map(([g, items]) => `<optgroup label="${g}">${items.filter(([k]) => tabVisible(k, tab)).map(([k, l]) => `<option value="${k}" ${k === tab ? "selected" : ""}>${l}${k === "approvals" && d.approvals.length ? ` (${d.approvals.length})` : ""}</option>`).join("")}</optgroup>`).join("")}</select></label>`;
    let body = "";
    if (tab === "overview") body = DEV() ? siteOverview(d) : adminOverview(d, running);
    else if (tab === "report") body = d.scan ? '<div id="rep"></div>' : running ? '<div id="prog"></div>' : '<div class="empty">No health check yet.</div>';
    else if (tab === "approvals") body = approvalsTab(d);
    else if (tab === "security") body = '<div id="sec"><div class="empty"><span class="spin"></span> Loading the security center…</div></div>';
    else if (tab === "database") body = '<div id="dbt"><div class="empty"><span class="spin"></span> Reading the database…</div></div>';
    else if (tab === "fixes") body = fixesTab(d);
    else if (tab === "updates") body = d.scan ? '<div id="upd"></div>' : '<div class="empty">Run a health check first.</div>';
    else if (tab === "monitor") body = monitorTab(d);
    else if (tab === "connect") body = connectTab(d);
    else if (tab === "settings") body = settingsTab(d);
    else if (tab === "reports") body = '<div id="reps"><div class="empty"><span class="spin"></span></div></div>';
    else if (tab === "schedule") body = '<div id="sch"><div class="empty"><span class="spin"></span> Loading the schedule…</div></div>';
    const pv = pluginOutdated(s.connector)
      ? `<div class="notice warn" style="margin-bottom:16px"><b>Update the iSigma Connector</b> on this site (installed ${esc(s.connector.plugin_version)}, latest ${esc(H.latest_plugin)}) to enable the malware scan, firewall, previews and the wp-admin widget.
         <a href="/api/download/connector.zip">Download the new zip</a>, then in WordPress → Plugins → Add New → Upload, choose <b>Replace current with uploaded</b>.</div>` : "";
    view().innerHTML = `<div class="site-layout">${siteNav}<div class="site-main">${head}${pv}${running && tab !== "report" ? `<div class="notice" style="margin-bottom:16px"><span class="spin"></span> Health check running: ${esc(running.step)} (${running.progress || 0}%)</div>` : ""}${body}</div></div>`;
    bindSwitcher(id, tab);
    $("#msec").onchange = (e) => (location.hash = `#/site/${id}/${e.target.value}`);
    $("#scanbtn").onclick = (e) => act(e.target, async () => { await api(`/sites/${id}/scan`, { body: {} }); toast("Health check started"); viewSite(id, tab); });
    if (tab === "report" && d.scan) renderReport(d.scan, s, $("#rep"));
    if (tab === "report" && !d.scan && running) renderProgress(running, $("#prog"));
    if (tab === "updates" && d.scan) { $("#upd").innerHTML = d.scan.wp?.is_wp ? wpPanel(d.scan.wp, d.scan, s) : '<div class="empty">This site does not look like WordPress.</div>'; bindFixButtons($("#upd"), s); }
    bindSiteTab(d, tab);
    // Tabs that load more data: never leave a spinner forever, show what went wrong instead.
    const fail = (sel) => (e) => { const el = $(sel); if (el) el.innerHTML = `<div class="notice bad">${esc(e.message)}</div>`; };
    if (tab === "reports") reportsTab(d).catch(fail("#reps"));
    if (tab === "schedule") scheduleTab(d).catch(fail("#sch"));
    if ($("#snDev")) $("#snDev").onclick = () => setMode("dev");
    if (tab === "overview" && !DEV()) bindAdminOverview(d);
    if (tab === "security") securityTab(d).catch(fail("#sec"));
    if (tab === "database") databaseTab(d).catch(fail("#dbt"));
    if (tab === "approvals") bindFixCenter(d);
    if (tab === "monitor") bindMonitor(d);
    if (busy) POLL = setTimeout(() => { if ((location.hash || "").startsWith("#/site/" + id) && !$(".modal-bg")) viewSite(id, tab); }, running ? 2500 : 2500);
  }

  // Admin mode: a friendly, plain-language summary (no "risk" or "critical" wording). The PDF and Developer mode keep the full text.
  const FRIENDLY_AREA = { performance: "making the page load faster", security: "tightening a few security settings", updates: "updating old software on the site",
    seo: "helping Google find and show your pages", accessibility: "making the site easier for everyone to use", ui: "fixing parts of the page that don't work",
    email: "making sure your emails reach the inbox", malware: "cleaning up something harmful on the site" };
  function friendlySay(scan) {
    const real = scan.findings.filter((f) => f.severity !== "info" && !f.resolution);
    const g = (scan.grades && scan.grades.grade && scan.grades.grade.letter) || gradeOf(scan.score.overall);
    const n = real.length, soon = real.filter((f) => f.priority === "P1" || f.priority === "P2").length;
    const things = (k) => `${k} thing${k === 1 ? "" : "s"}`;
    const start = real.length ? ` A good place to start: ${FRIENDLY_AREA[real[0].category] || "the first item in the list below"}.` : "";
    if (!n) return { title: "Your website is in great shape 🎉", text: "We checked everything and found nothing to improve. We'll keep an eye on it for you." };
    if (g === "A") return { title: "Your website is in great shape", text: `Everything important works well. We found ${things(n)} that could make it even better.${start}` };
    if (g === "B") return { title: "Your website is doing well", text: `It works fine for your visitors. We found ${things(n)} that would make it better.${start}` };
    if (g === "C") return { title: "Your website works, with room to improve", text: `Visitors can use it, and a few changes would make it faster and smoother. We found ${things(n)} to improve.${start}` };
    return { title: "Your website needs a little care", text: `It works, but ${soon ? things(soon) + " should be looked at soon" : "some changes would really help"} to keep visitors happy. We found ${things(n)} in total.${start}` };
  }
  // ---------------------------------------------------------------- Admin overview: one calm page with what matters
  function adminOverview(d, running) {
    const s = d.site, sc = d.scan, G = (sc && sc.grades) || {}, sp = G.speed || {};
    if (!sc) return `<div class="card ad-empty">${svg("chart", "")}<h2>${running ? "The first health check is running…" : "Let's check this site"}</h2>
      <p class="mut">${running ? "It takes about a minute. The results appear here." : "One click checks security, speed, broken parts, search and email, and grades the site A–F."}</p>
      ${running ? '<span class="spin"></span>' : '<button class="btn primary" id="adFirst">Run the first health check</button>'}</div>`;
    if (sc.reachable === false) return `<div class="card ad-empty">${svg("shield", "")}<h2>The last check could not reach the site</h2><p class="mut">${esc((sc.findings[0] || {}).detail || "")}</p><button class="btn primary" id="adFirst">Try again</button></div>`;
    const n = sc.narrative || {}, score = sc.score.overall, letter = G.grade ? G.grade.letter : gradeOf(score);
    const real = sc.findings.filter((f) => f.severity !== "info" && !f.resolution);
    const urgent = real.filter((f) => f.priority === "P1" || f.priority === "P2").length;
    const sch = s.report_schedule && s.report_schedule.enabled ? s.report_schedule : null;
    const fixed = d.fixes.filter((f) => f.status === "verified").slice(0, 4);
    const delta = s.first_score != null && score != null ? score - s.first_score : null;
    const cats = Object.entries(sc.score.categories).filter(([k, c]) => !(G.checklist && G.checklist[k] && G.checklist[k].total === 0 && !c.count));
    const stat = (cls, label, big, sub, href) => `<a class="ad-stat ${cls}" href="${href}"><span class="label">${label}</span><b>${big}</b><small>${sub}</small></a>`;
    return `
      <div class="card ad-hero ad-${letter}">
        <div class="ad-grade">${gbadge(letter, "xl")}<div><b>${score}<small>/100</small></b><span>${esc(G.grade ? G.grade.label : "")}</span></div></div>
        <div class="ad-say">${(() => { const fs = friendlySay(sc); return `<h2>${esc(fs.title)}</h2><p>${esc(fs.text)}</p>`; })()}
          <div class="ad-meta"><span>${svg("tick", "")} Checked ${ago(sc.started || sc.created)}</span>${sch ? `<span>${svg("calendar", "")} Next email report ${whenText(new Date(sch.next_run * 1000))}</span>` : ""}
            ${d.uptime != null ? `<span>${svg("pulse", "")} Online ${d.uptime}% this month</span>` : ""}</div></div></div>
      <div class="ad-stats">
        ${stat(scoreCls(score), "Health", letter + " · " + score, delta ? (delta > 0 ? `▲ ${delta} since you joined` : `▼ ${-delta} since you joined`) : "A–F grade of the whole site", `#/site/${s.id}/report`)}
        ${stat(sp.available ? scoreCls(sp.score) : "", "Speed", sp.available ? `${sp.grade.letter} · ${sp.performance}%` : "–", sp.available ? `Loads in ${fmtMs((sp.metrics.find((m) => m.key === "lcp") || {}).value)} on phones` : "Measured by the real-browser test", `#/site/${s.id}/report`)}
        ${stat(urgent ? "bad" : real.length ? "mid" : "good", "To improve", real.length, urgent ? `${urgent} worth doing soon` : real.length ? "Nothing urgent" : "All good 🎉", `#/site/${s.id}/report`)}
        ${stat(d.uptime == null ? "" : d.uptime >= 99.5 ? "good" : d.uptime >= 97 ? "mid" : "bad", "Online", d.uptime != null ? d.uptime + "%" : "–", d.uptime != null ? "Last 30 days" : "Monitoring starts soon", `#/site/${s.id}/monitor`)}
      </div>
      <div class="ad-areas">${cats.map(([k, c]) => `<a href="#/site/${s.id}/report" class="ad-area" data-tip="${esc(CAT[k] + ": " + (c.count ? c.count + " problem" + (c.count > 1 ? "s" : "") : "no problems"))}">${gbadge(gradeOf(c.score), "sm")}<span>${esc(CAT[k])}</span></a>`).join("")}</div>
      <div class="grid g-main ad-main">
        <div class="card"><div class="row between"><h2>What to do next</h2>${real.length > 3 ? `<a class="small" href="#/site/${s.id}/report">See all ${real.length} →</a>` : ""}</div>
          ${d.approvals.length ? `<div class="ad-wait"><b>${d.approvals.length} fix${d.approvals.length > 1 ? "es are" : " is"} ready for your OK</b>${d.approvals.slice(0, 2).map(decisionCard).join("")}
            ${d.approvals.length > 2 ? `<a class="small" href="#/site/${s.id}/approvals">See all ${d.approvals.length} →</a>` : ""}</div>` : ""}
          ${real.slice(0, 3).map((f, i) => simpleIssue(f, s, i === 0 && !d.approvals.length, notWP(sc, s))).join("") || '<div class="empty">Nothing to do. Your site is in great shape 🎉</div>'}</div>
        <div class="stack">
          <div class="card ad-actions"><h2>Quick actions</h2>
            <a href="#/site/${s.id}/report">${svg("chart")}<span><b>See the full report</b><small>Grades, speed and every problem</small></span></a>
            <a href="${link(`/api/scans/${sc.id}/report.pdf?download=1`)}">${svg("file")}<span><b>Download the PDF</b><small>Ready to share with a client</small></span></a>
            <a href="#" id="mailnow">${svg("mail")}<span><b>Email the report now</b><small>Runs a fresh check first</small></span></a>
            <a href="#/site/${s.id}/schedule">${svg("calendar")}<span><b>${sch ? "Change the email schedule" : "Email it every week"}</b><small>${sch ? esc(sch.emails.join(", ")) : "Daily, weekly or monthly"}</small></span></a></div>
          <div class="card"><h2>Recently fixed</h2>${fixed.length ? fixed.map((f) => `<div class="ad-fixed">${svg("tick", "")}<span>${esc(f.change || f.title)}<small>${date(f.created)}</small></span></div>`).join("")
            : `<p class="small mut" style="margin:6px 0 0">${s.connector.connected ? "Fixes you approve appear here, each one tested and reversible." : usesConnector(s) ? `Connect WordPress and iSigma fixes the safe problems for you. <a href="#/site/${s.id}/connect">Connect →</a>` : "Your developer fixes these: the full report says exactly what to change."}</p>`}</div>
        </div></div>`;
  }
  function bindAdminOverview(d) {
    const s = d.site, el = $(".site-main");
    if ($("#adFirst")) $("#adFirst").onclick = (e) => act(e.target, async () => { await api(`/sites/${s.id}/scan`, { body: {} }); toast("Health check started"); viewSite(s.id, "overview"); });
    if ($("#mailnow")) $("#mailnow").onclick = (e) => { e.preventDefault(); quickSend(s); };
    bindFixButtons(el, s);
    $$("[data-devmode]", el).forEach((b) => (b.onclick = (e) => { e.preventDefault(); setMode("dev"); }));
  }

  function siteOverview(d) {
    const s = d.site, sc = d.scan, m = sc?.metrics || {};
    const first = s.first_score, now = s.last_score;
    const hist = d.history.filter((h) => h.lcp).slice(-8);
    const maxL = Math.max(5000, ...hist.map((h) => h.lcp));
    const cells = d.checks_24h.slice(-24);
    const fixedMonth = d.fixes.filter((f) => f.created > Date.now() / 1000 - 31 * 86400);
    const linkOnly = !usesConnector(s) || (s.check_mode === "link" && !s.connector.connected);
    const steps = linkOnly ? [
      [!!sc, "Run the first health check", "Find what is wrong, graded A–F", `#/site/${s.id}/report`],
      [!!platOf(s), "Confirm the platform", "WordPress, JavaScript app, PHP, CMS, hosted builder…: the checks follow it", `#/site/${s.id}/settings`],
      [(s.key_pages || []).length > 0, "Add your key pages", "Contact, booking, shop or checkout pages: checked every few minutes", `#/site/${s.id}/settings`],
      [!!(s.alert_email || s.alert_webhook), "Turn on alerts", "Email or Slack / Discord when the site goes down or breaks", `#/site/${s.id}/monitor`],
      [!!(s.report_schedule && s.report_schedule.enabled), "Schedule email reports", "The PDF health report in your inbox every week or month", `#/site/${s.id}/schedule`],
      ...(usesConnector(s) ? [[!!s.connector.connected, "Optional: install the Connector", "Adds the inside view and fixes with restore points", `#/site/${s.id}/connect`]] : []),
    ] : [
      [!!sc, "Run the first health check", "Find what is wrong, graded A–F", `#/site/${s.id}/report`],
      [!!s.connector.connected, "Connect WordPress", "Install the free iSigma Connector and paste the Site Key", `#/site/${s.id}/connect`],
      [s.connector.writes_allowed === true, "Allow fixes in WordPress", "WP Admin → Settings → iSigma Connector → Allow iSigma to apply fixes", `#/site/${s.id}/connect`],
      [!!s.connector.connected && !pluginOutdated(s.connector), "Keep the Connector up to date", `Version ${H.latest_plugin || ""} writes design fixes into Elementor and Additional CSS`, `#/site/${s.id}/connect`],
      [d.fixes.some((f) => f.status === "verified"), "Approve your first fix", "Preview it, approve it, watch it get verified", `#/site/${s.id}/approvals`],
      [!!(s.report_schedule && s.report_schedule.enabled), "Schedule email reports", "The PDF health report in your inbox every week or month", `#/site/${s.id}/schedule`],
    ];
    const doneN = steps.filter((x) => x[0]).length;
    const onboarding = doneN < steps.length ? `<div class="card onboard"><div class="ob-ring" style="--p:${(doneN / steps.length) * 100}"><b>${doneN}/${steps.length}</b></div>
      <div style="min-width:0"><h2>Get ${esc(s.name)} fully protected</h2><p class="mut small" style="margin:4px 0 12px">${linkOnly ? "Finish these steps to get the most out of the health checks and the 24/7 monitoring." : "Finish these steps and the agent can fix issues inside WordPress for you."}</p>
      <div class="ob-steps">${steps.map(([ok, t, sub, href], i) => `<a class="ob ${ok ? "done" : i === steps.findIndex((x) => !x[0]) ? "next" : ""}" href="${href}"><i>${ok ? "✓" : i + 1}</i><span><b>${t}</b><small>${esc(sub)}</small></span></a>`).join("")}</div></div></div>` : "";
    return `${onboarding}
      ${!s.connector.connected && !onboarding ? `<div class="notice warn" style="margin-bottom:16px"><b>Connect WordPress to let the agent fix things.</b> Right now iSigma can only look from the outside. <a href="#/site/${s.id}/connect">Connect in 2 minutes →</a></div>` : ""}
      <div class="grid g4">
        <div class="card stat"><div class="row between"><div class="label">Health score</div>${now != null ? gbadge(gradeOf(now), "sm") : ""}</div><div class="big">${now ?? "–"}<small> / 100</small></div>
          <div class="small ${now != null && first != null && now >= first ? "c-good" : "mut"}">${now != null && first != null ? (now - first > 0 ? `Up ${now - first} since you joined` : now === first ? "First check" : `Down ${first - now} since you joined`) : "Run a check"}</div></div>
        <div class="card stat"><div class="label">Key-page checks passed</div><div class="big">${d.checks_passed}<small> of ${d.checks_total}</small></div><div class="small mut">Last 30 days, every ${s.monitor_minutes || 15} min</div></div>
        <div class="card stat"><div class="label">Site online</div><div class="big">${d.uptime != null ? d.uptime + "%" : "–"}</div><div class="small mut">Last 30 days</div></div>
        <div class="card stat"><div class="label">Main content on phones</div><div class="big">${m.lcp_mobile_ms ? (m.lcp_mobile_ms / 1000).toFixed(1) + " s" : "–"}</div>
          <div class="small ${m.lcp_mobile_ms && m.lcp_mobile_ms <= 2500 ? "c-good" : "c-mid"}">${hist.length > 1 ? `Was ${(hist[0].lcp / 1000).toFixed(1)} s · ` : ""}target 2.5 s</div></div>
      </div>
      <div class="grid g-main" style="margin-top:16px">
        <div class="card"><div class="row between"><h2>Needs your decision</h2><span class="mut small">Fixes wait here until you approve</span></div>
          <div style="margin-top:16px">${d.approvals.length ? d.approvals.slice(0, 4).map(decisionCard).join("") : `<div class="empty">Nothing waiting for you. ${sc && s.connector.connected ? `<br><button class="btn sm green" id="autopilot2" style="margin-top:12px">Fix all safe issues now</button>` : ""}</div>`}</div></div>
        <div class="stack">
          <div class="card"><h2>Key-page checks, last 24 hours</h2>
            <div class="cells" style="margin-top:16px">${(cells.length ? cells : []).map((c) => `<div class="${c.ok ? "ok" : "bad"}" title="${esc(new Date(c.t * 1000).toLocaleString())} ${esc(c.detail || "OK")}"></div>`).join("")}${Array(Math.max(0, 24 - cells.length)).fill("<div></div>").join("")}</div>
            <div class="legend"><span><i style="background:var(--green)"></i>Pages loaded</span><span><i style="background:var(--orange)"></i>Failure</span><span><i style="background:var(--gray-l)"></i>No data yet</span></div>
            <p class="small mut" style="margin:0">${d.incidents[0] ? `Last incident ${ago(d.incidents[0].opened)}: ${esc(d.incidents[0].detail)} ${d.incidents[0].fix_id ? `<a href="#/fix/${d.incidents[0].fix_id}">View the fix receipt</a>` : ""}` : "No incidents recorded."}</p></div>
          <div class="card"><div class="row between"><h2>Phone speed by health check</h2><span class="mut small">Seconds until the main content shows</span></div>
            ${hist.length ? `<div class="chart">${hist.map((h) => `<div class="col"><span>${(h.lcp / 1000).toFixed(1)}</span><i style="height:${Math.max(6, (h.lcp / maxL) * 100)}%;background:${h.lcp <= 2500 ? "var(--green)" : "#e9a25b"}"></i></div>`).join("")}</div>
              <div class="row between tiny mut" style="margin-top:6px">${hist.map((h) => `<span>${date(h.t)}</span>`).join("")}</div>` : '<div class="empty">Speed history appears after the first checks.</div>'}</div>
        </div></div>
      <div class="card" style="margin-top:16px"><h2>What we fixed this month</h2>
        ${fixedMonth.length ? `<table class="t" style="margin-top:12px"><thead><tr><th>Date</th><th>What we did</th><th>Result</th><th>Proof</th></tr></thead><tbody>
          ${fixedMonth.slice(0, 12).map((f) => `<tr><td>${date(f.created)}</td><td>${esc(f.change)}</td><td>${statusPill(f.status)} <span class="mut small">${f.duration ? f.duration + " s" : ""}</span></td><td><a href="#/fix/${f.id}">Receipt</a></td></tr>`).join("")}</tbody></table>`
          : '<div class="empty">No fixes yet this month.</div>'}</div>
      ${!DEV() ? "" : `<div class="card" style="margin-top:16px"><h2>Agent activity</h2><div class="log" style="margin-top:8px">${d.events.slice(0, 14).map((e) => `<div><span class="t">${date(e.created)} ${time(e.created)}</span><span class="${esc(e.kind)}">${esc(e.msg)}${e.fix_id ? ` · <a href="#/fix/${e.fix_id}">receipt</a>` : ""}</span></div>`).join("") || '<div class="mut">Nothing yet.</div>'}</div></div>`}`;
  }

  function decisionCard(f) {
    return `<div class="dec"><div class="row between"><h3>${esc(f.title)}</h3>${pill(f.severity === "critical" || f.severity === "high" ? "red" : "amber", f.tier === "L2" ? "Higher risk" : "Needs approval")}</div>
      <p><b>Change:</b> ${esc(f.change)}. ${esc(f.impact || "")}<br><span class="mut small">${esc(f.reason)}</span></p>
      <div class="row"><button class="btn primary sm" data-approve="${f.id}">Approve</button><button class="btn sm" data-reject="${f.id}">Decline</button><a class="btn sm" href="#/fix/${f.id}">Details</a></div></div>`;
  }

  const fixable = (f) => f.fix && f.decision && ["auto", "approval"].includes(f.decision.decision);

  // Shown wherever the agent could not (or never will) make a change: one plain, general instruction.
  const manualNote = (why) => `<div class="manual-note">${svg("wrench", "")}<div><b>Please fix this manually.</b>
    ${why ? esc(why) + ". " : "The agent could not make this change on your site, so nothing was changed. "}Make the change yourself in WordPress
    (or ask your developer or host), then press <b>Mark as fixed manually</b>. The next health check confirms it.</div></div>`;
  const recheckNote = (f) => f.manual_recheck ? `<div class="attempt warn-again"><b>Still found:</b> you marked this as fixed manually
    ${ago(f.manual_recheck.marked)}, but the latest health check still finds it, so it is open again.</div>` : "";

  // Fix center scoreboard: fixed automatically / after approval / manually, against what is still open.
  function fixStatsCard(st) {
    if (!st || st.fixed + st.open === 0) return "";
    const parts = [
      ["Fixed automatically", st.auto, "var(--green)", "The agent fixed these on its own (Autopilot), each with a restore point"],
      ["Fixed after your approval", st.approved, "var(--blue)", "You approved these and the agent fixed and verified them"],
      ["Fixed manually", st.manual, "var(--violet)", `Fixed by you or your developer${st.manual ? ` (${st.manual_confirmed} confirmed by a health check)` : ""}`],
      ["Being fixed now", st.running, "#7fb0dc", "Running right now"],
      ["Ready for the agent", st.agent, "#e2a640", "The agent can fix these: approve them below"],
      ["Needs a manual fix", st.needs_manual, "var(--orange)", "The agent tried and could not, or never makes this change"],
    ];
    const total = st.fixed + st.open;
    const bar = parts.filter((p) => p[1]).map(([l, n, c, t]) => `<i style="flex:${n};background:${c}" title="${esc(`${l}: ${n} (${Math.round((n / total) * 100)}%). ${t}`)}"></i>`).join("");
    const tile = ([l, n, c, t]) => `<div class="fs-tile" title="${esc(t)}"><span class="sw" style="background:${c}"></span><div><b>${n}</b><span>${esc(l)}</span></div></div>`;
    return `<div class="card fix-stats" style="margin-bottom:16px">
      <div class="row between" style="align-items:flex-end"><div><h2>Fix progress</h2><p class="mut small" style="margin:4px 0 0">Everything found on this site: what is fixed, and what is still open.</p></div>
        <div class="fs-pct"><b>${st.percent ?? 0}%</b><span>resolved · ${st.fixed} of ${total}</span></div></div>
      <div class="fs-bar" role="img" aria-label="${esc(parts.map((p) => `${p[0]}: ${p[1]}`).join(", "))}">${bar}</div>
      <div class="fs-cols">
        <div><div class="fs-h">Fixed <b>${st.fixed}</b></div><div class="fs-tiles">${parts.slice(0, 3).map(tile).join("")}</div></div>
        <div><div class="fs-h">Still open <b>${st.open}</b></div><div class="fs-tiles">${parts.slice(3).filter((p, i) => i || p[1]).map(tile).join("")}</div></div>
      </div>
      ${st.dismissed ? `<p class="tiny mut" style="margin:10px 0 0">Not counted: ${st.dismissed} marked as a false positive or an accepted risk.</p>` : ""}</div>`;
  }

  function approvalsTab(d) {
    const s = d.site, sc = d.scan;
    const fs = sc ? sc.findings.filter((f) => f.fix && f.decision && !f.resolution) : [];
    const resolvedList = sc ? sc.findings.filter((f) => f.resolution) : [];
    const blocked = fs.filter((f) => !fixable(f));
    const why = [];
    if (!s.connector.connected) why.push(`The iSigma Connector is not connected. <a href="#/site/${s.id}/connect">Connect WordPress →</a>`);
    else if (s.connector.writes_allowed === false) why.push(`<b>Fixes are switched off in WordPress.</b> Sign in to your WordPress dashboard, open <b>Settings → iSigma Connector</b>, tick <b>Allow iSigma to apply fixes</b>, press Save, then press <b>Run health check</b> here.`);
    if (pluginOutdated(s.connector)) why.push(`The Connector on the site is ${esc(s.connector.plugin_version || "old")}; version ${esc(H.latest_plugin)} adds the newest fixes (design patches, database optimization, clearer update errors, fewer false malware alarms). <a href="/api/download/connector.zip">Download it</a> and upload it with “Replace current with uploaded”.`);
    const done = {};
    d.fixes.forEach((x) => { if (!done[x.finding_id]) done[x.finding_id] = x; });
    const open = fs.filter((f) => !done[f.id] || !["verified", "running", "queued"].includes(done[f.id].status));
    const ready = open.filter(fixable);
    const manual = sc ? sc.findings.filter((f) => f.severity !== "info" && !f.fix && !f.resolution) : [];
    const row = (f) => {
      const st = done[f.id];
      const ok = fixable(f);
      const live = st && ["running", "queued"].includes(st.status);
      const busy = live || !ok;
      const handOnly = !ok && ["human", "manual"].includes(f.decision.decision);
      return `<div class="fx-row ${live ? "running" : ""}"><label class="chk"><input type="checkbox" data-sel="${esc(f.id)}" ${live ? "disabled" : ""}></label>
        <span class="pri ${f.priority}">${f.priority}</span>
        <div class="fx-main"><b>${esc(f.title)}</b><div class="small mut">${esc(f.change || f.action)}</div>
          ${recheckNote(f)}
          ${f.last_attempt ? `<div class="attempt"><b>${f.last_attempt.status === "rolled_back" ? "Last try was rolled back" : "Last try failed"} ${ago(f.last_attempt.time)}:</b> ${esc(f.last_attempt.message)}
            <div><b>What to do:</b> ${esc(f.last_attempt.hint)} <a href="#/fix/${esc(f.last_attempt.fix_id)}">Receipt →</a></div>
            ${manualNote()}
            <div class="tiny mut">Autopilot will not retry this on its own for 7 days.</div></div>`
          : handOnly ? `<div class="attempt">${manualNote(f.decision.reason)}</div>` : ""}</div>
        <div class="row fx-acts">${f.decision.tier === "L2" ? pill("amber", "Higher risk") : pill("green", "Low risk")}
          ${live ? `<a href="#/fix/${esc(st.id)}" style="text-decoration:none">${fixProgress(st, true)}</a>` : st && !(f.last_attempt && st.id === f.last_attempt.fix_id) ? statusPill(st.status) : ""}
          ${f.last_attempt || !ok ? `<button class="btn sm" data-manual="${esc(f.id)}">Mark as fixed manually</button>` : ""}
          <button class="btn sm" data-resolve="${esc(f.id)}" title="False positive, accepted risk or fixed manually">Resolve…</button>
          ${ok ? `<button class="btn sm primary" data-fix="${esc(f.id)}" ${busy ? "disabled" : ""}>${f.last_attempt ? "Retry (preview first)" : st && st.status === "awaiting_approval" ? "Preview &amp; approve (waiting)" : "Preview &amp; approve"}</button>`
               : handOnly ? "" : `<span class="small mut" title="${esc(f.decision.reason)}">Blocked: ${esc(f.decision.reason)}</span>`}</div></div>`;
    };
    // The approval list, grouped by area like the Fix center, with tick boxes for bulk approve / decline.
    const fById = Object.fromEntries((sc ? sc.findings : []).map((f) => [f.id, f]));
    const waitGroups = (() => {
      const by = {};
      d.approvals.forEach((x) => (by[x.category in CAT ? x.category : "_"] = by[x.category in CAT ? x.category : "_"] || []).push(x));
      return [...Object.keys(CAT), "_"].filter((c) => by[c]).map((c) => `<div class="fx-group" data-wgroup><div class="row between"><h3>${esc(CAT[c] || "Other")} <span class="mut small">(${by[c].length})</span></h3>
        <button class="btn sm" data-wselcat>Select all in ${esc(CAT[c] || "Other")}</button></div>
        ${by[c].map((x) => { const p = (fById[x.finding_id] || {}).priority || ""; return `<div class="fx-row"><label class="chk"><input type="checkbox" data-wsel="${esc(x.id)}"></label>
          <span class="pri ${esc(p)}">${esc(p)}</span>
          <div class="fx-main"><b>${esc(x.title)}</b><div class="small mut">${esc(x.change || "")}${x.impact ? " · " + esc(x.impact) : ""}</div></div>
          <div class="row fx-acts">${x.tier === "L2" ? pill("amber", "Higher risk") : pill("green", "Low risk")}
            <a class="btn sm" href="#/fix/${esc(x.id)}">Details</a><button class="btn sm" data-reject="${esc(x.id)}">Decline</button><button class="btn sm primary" data-approve="${esc(x.id)}">Approve</button></div></div>`; }).join("")}</div>`).join("");
    })();
    const groups = Object.keys(CAT).map((c) => {
      const items = open.filter((f) => f.category === c);
      return items.length ? `<div class="fx-group"><div class="row between"><h3>${CAT[c]} <span class="mut small">(${items.length})</span></h3>
        <button class="btn sm" data-selcat="${c}">Select all in ${esc(CAT[c])}</button></div>${items.map(row).join("")}</div>` : "";
    }).join("");
    return `${!s.connector.connected ? `<div class="notice warn" style="margin-bottom:16px"><b>Connect WordPress first.</b> Until the iSigma Connector is installed the agent can only report. <a href="#/site/${s.id}/connect">Connect →</a></div>` : ""}
      ${fixStatsCard(d.fix_stats)}
      ${d.approvals.length ? `<div class="card" style="margin-bottom:16px"><div class="row between" style="align-items:flex-start"><div><h2>Waiting for your approval (${d.approvals.length})</h2>
        <p class="mut small" style="margin:4px 0 0">Tick the fixes you want, or use <b>Select all</b> in an area, then approve or decline them together.</p></div>
        <div class="row"><span class="mut small" id="wcount">0 selected</span><button class="btn" id="wdecl" disabled>Decline selected</button>
          <button class="btn" id="wapsel" disabled>Approve selected</button><button class="btn primary" id="apwait">Approve all waiting</button></div></div>${waitGroups}</div>` : ""}
      <div class="card"><div class="row between" style="align-items:flex-start"><div><h2>Fix center</h2>
        <p class="mut small" style="max-width:620px">Pick what the agent fixes. Nothing runs until you approve. Each fix: <b>restore point → change → checks on your key pages
        (and official-file check for updates) → kept, or rolled back automatically</b>. Use <b>Preview</b> to see the effect first.
        If the agent cannot fix something, it says so: fix it yourself, then press <b>Mark as fixed manually</b>.</p></div>
        <div class="row"><button class="btn" id="selall" ${open.length ? "" : "disabled"}>Select all</button><span class="mut small" id="selcount">0 selected</span><button class="btn" id="apsel" disabled>Approve selected</button>
          <button class="btn primary" id="apall" ${ready.length ? "" : "disabled"}>Approve all (${ready.length})</button></div></div>
        ${why.length ? `<div class="notice warn" style="margin-top:14px"><b>${blocked.length ? `Why ${blocked.length} fix${blocked.length === 1 ? " is" : "es are"} blocked:` : "Good to know before you approve:"}</b><ul style="margin:6px 0 0 18px">${why.map((w) => `<li>${w}</li>`).join("")}</ul></div>` : ""}
        ${groups || `<div class="empty">${sc ? "Nothing left for the agent to fix." : "Run a health check first."}</div>`}</div>
      ${manual.length ? `<details class="card" style="margin-top:16px" open><summary style="cursor:pointer"><b>Needs you or an expert (${manual.length})</b>
        <span class="mut small"> · DNS, hosting, content or code changes the agent never makes on its own</span></summary>
        <div class="row between" style="margin-top:12px"><p class="mut small" style="margin:0">The agent never makes these changes itself. Fix them manually (or ask your developer or host), then press <b>Mark as fixed manually</b>: the next health check confirms it.</p>
          <button class="btn sm" data-selman>Select all here</button></div>
        <div class="fx-group" style="margin-top:8px">${manual.map((f) => `<div class="fx-row"><label class="chk"><input type="checkbox" data-sel="${esc(f.id)}"></label><span class="pri ${f.priority}">${f.priority}</span>
          <div class="fx-main"><b>${esc(f.title)}</b><div class="small mut">${esc(f.action)}</div>${recheckNote(f)}</div>
          <div class="row fx-acts"><span class="small mut">${esc(f.decision ? (DECISION[f.decision.decision] || ["", ""])[1] : "")}</span><button class="btn sm" data-manual="${esc(f.id)}">Mark as fixed manually</button><button class="btn sm" data-resolve="${esc(f.id)}">Resolve…</button></div></div>`).join("")}</div></details>` : ""}
      ${resolvedList.length ? `<details class="card" style="margin-top:16px"><summary style="cursor:pointer"><b>Resolved by you (${resolvedList.length})</b>
        <span class="mut small"> · fixed manually, false positives and accepted risks: not counted in the score, listed in reports</span></summary>
        <div style="margin-top:12px">${resolvedList.map((f) => `<div class="fx-row"><span></span><span class="pri ${f.priority}">${f.priority}</span>
          <div class="fx-main"><b>${esc(f.title)}</b><div class="small mut">${esc(f.resolution.label)}${f.resolution.note ? ": " + esc(f.resolution.note) : ""} · ${ago(f.resolution.time)}</div></div>
          <div class="row fx-acts"><button class="btn sm" data-reopen="${esc(f.id)}">Reopen</button></div></div>`).join("")}</div></details>` : ""}`;
  }

  function bindFixCenter(d) {
    const s = d.site;
    const sel = () => $$("[data-sel]:checked").map((c) => c.dataset.sel);
    const bar = document.createElement("div");
    bar.className = "selbar"; bar.innerHTML = `<span id="sbn"></span><button class="btn sm ghost" id="sbclear">Clear</button>
      <button class="btn sm" id="sbman">Mark as fixed manually</button><button class="btn sm primary" id="sbgo">Approve selected</button>`;
    view().appendChild(bar);
    const upd = () => { const n = sel().length; $("#selcount").textContent = n + " selected"; $("#apsel").disabled = !n; $("#apsel").textContent = n ? `Approve selected (${n})` : "Approve selected";
      bar.classList.toggle("on", n > 0); $("#sbn", bar).innerHTML = `<b>${n}</b> issue${n === 1 ? "" : "s"} selected`;
      const all = $$("[data-sel]:not(:disabled)"); if ($("#selall")) $("#selall").textContent = all.length && all.every((c) => c.checked) ? "Clear selection" : "Select all"; };
    const clearSel = () => { $$("[data-sel]:checked").forEach((c) => (c.checked = false)); upd(); };
    $("#sbclear", bar).onclick = clearSel;
    $("#sbgo", bar).onclick = () => $("#apsel").click();
    $$("[data-sel]").forEach((c) => (c.onchange = upd));
    const tickIn = (g) => { $$("[data-sel]:not(:disabled)", g).forEach((c) => (c.checked = true)); upd(); };
    $$("[data-selcat]").forEach((b) => (b.onclick = () => tickIn(b.closest(".fx-group"))));
    $$("[data-selman]").forEach((b) => (b.onclick = () => tickIn(b.closest("details"))));
    if ($("#selall")) $("#selall").onclick = () => { const all = $$("[data-sel]:not(:disabled)"); if (all.every((c) => c.checked)) clearSel(); else tickIn(view()); };
    const findingsAll = Object.fromEntries((d.scan ? d.scan.findings : []).map((f) => [f.id, f]));
    const markManual = async (ids, btn) => {
      const items = ids.map((i) => findingsAll[i]).filter(Boolean);
      if (!items.length) return;
      const names = items.slice(0, 8).map((f) => `<li>${esc(f.title)}</li>`).join("") + (items.length > 8 ? `<li class="mut">and ${items.length - 8} more</li>` : "");
      if (!(await confirmBox(items.length === 1 ? "Mark as fixed manually?" : `Mark ${items.length} issues as fixed manually?`,
        `Only do this after the change was made on the site (by you, your developer or your host). They move to “Resolved by you” and count as fixed manually.
         The next health check confirms it, or opens the issue again if it is still there.</p><ul class="bulk-names">${names}</ul><p>`, "Mark as fixed manually"))) return;
      act(btn, async () => {
        const r = await api(`/sites/${s.id}/findings/resolve-many`, { body: { finding_ids: items.map((f) => f.id), status: "fixed_manually" } });
        toast(`${r.done.length} marked as fixed manually${r.skipped.length ? ` · ${r.skipped.length} skipped: ${r.skipped[0].reason}` : ""}`, 5000);
        viewSite(s.id, "approvals");
      });
    };
    $$("[data-manual]").forEach((b) => (b.onclick = () => markManual([b.dataset.manual], b)));
    $("#sbman", bar).onclick = (e) => markManual(sel(), e.target);
    // Waiting for approval: tick boxes, select all per area, approve or decline the selection.
    const wsel = () => $$("[data-wsel]:checked").map((c) => c.dataset.wsel);
    const wupd = () => { const n = wsel().length; if (!$("#wcount")) return; $("#wcount").textContent = n + " selected";
      $("#wapsel").disabled = $("#wdecl").disabled = !n; $("#wapsel").textContent = n ? `Approve selected (${n})` : "Approve selected"; };
    $$("[data-wsel]").forEach((c) => (c.onchange = wupd));
    $$("[data-wselcat]").forEach((b) => (b.onclick = () => { const g = b.closest("[data-wgroup]"); const cs = $$("[data-wsel]", g); const on = !cs.every((c) => c.checked);
      cs.forEach((c) => (c.checked = on)); b.textContent = (on ? "Clear " : "Select all in ") + b.textContent.replace(/^(Clear |Select all in )/, ""); wupd(); }));
    if ($("#wapsel")) $("#wapsel").onclick = () => { const ids = wsel(); const list = d.approvals.filter((x) => ids.includes(x.id));
      approveFlow(s.id, { title: `Approve ${list.length} fix${list.length === 1 ? "" : "es"}?`, items: list.map((x) => ({ change: x.change || x.title, note: x.tier === "L2" ? "(higher risk)" : "" })),
        ok: `Approve ${list.length} and fix`, run: async () => { const r = await api(`/sites/${s.id}/approvals/approve-all`, { body: { fix_ids: ids } });
          if (r.skipped) toast(`${r.skipped} could not be approved`, 5000, "warn"); return r.ids || []; } }); };
    if ($("#wdecl")) $("#wdecl").onclick = async (e) => { const ids = wsel();
      if (!(await confirmBox(`Decline ${ids.length} fix${ids.length === 1 ? "" : "es"}?`, "The agent will not apply them and nothing changes on the site. The issues stay in the Fix center, so you can approve them later.", "Decline"))) return;
      act(e.target, async () => { const r = await api(`/sites/${s.id}/approvals/decline`, { body: { fix_ids: ids } }); toast(`${r.declined} declined`); viewSite(s.id, "approvals"); }); };
    const batch = async (body, btn) => act(btn, async () => {
      const r = await api(`/sites/${s.id}/fixes/batch`, { body });
      const ids = r.started.map((x) => x.fix_id).filter(Boolean);
      if (ids.length) progressModal(`${ids.length} fix${ids.length > 1 ? "es" : ""} approved: running one by one`, ids, s.id);
      if (r.skipped.length) toast(`${r.skipped.length} skipped: ${r.skipped[0].reason || "not allowed"}`, 5000);
      if (!ids.length) viewSite(s.id, "approvals");
    });
    const findingsById = Object.fromEntries((d.scan ? d.scan.findings : []).map((f) => [f.id, f]));
    const confirmBatch = (ids, body, btn) => {
      const seenFix = new Set();  // several issues can share one fix (e.g. one "SEO basics" setting): list it once
      const items = ids.map((i) => findingsById[i]).filter((f) => {
        if (!f || !fixable(f)) return false;
        const k = JSON.stringify([f.fix.playbook, f.fix.params]);
        if (seenFix.has(k)) return false;
        seenFix.add(k);
        return true;
      });
      if (!items.length) return toast("Nothing selected can be fixed right now", 4000, "warn");
      approveFlow(s.id, { title: `Approve ${items.length} fix${items.length === 1 ? "" : "es"}?`, ok: `Approve ${items.length} and fix`,
        items: items.map((f) => ({ change: f.change || f.title, note: `(${CAT[f.category]}${f.decision.tier === "L2" ? ", higher risk" : ""})` })),
        run: async () => {
          const r = await api(`/sites/${s.id}/fixes/batch`, { body });
          if (r.skipped.length) toast(`${r.skipped.length} skipped: ${r.skipped[0].reason || "not allowed"}`, 6000, "warn");
          return r.started.map((x) => x.fix_id).filter(Boolean);
        } });
    };
    if ($("#apsel")) $("#apsel").onclick = (e) => confirmBatch(sel(), { finding_ids: sel() }, e.target);
    if ($("#apall")) $("#apall").onclick = (e) => confirmBatch(Object.values(findingsById).filter(fixable).map((f) => f.id), { all: true }, e.target);
    if ($("#apwait")) $("#apwait").onclick = () => approveFlow(s.id, { title: `Approve all ${d.approvals.length} waiting fixes?`, items: d.approvals.map((x) => ({ change: x.change || x.title })),
      ok: `Approve ${d.approvals.length} and fix`, run: async () => { const r = await api(`/sites/${s.id}/approvals/approve-all`, { body: {} }); return r.ids || []; } });
    $$("[data-preview]").forEach((b) => (b.onclick = () => openPreview(s, b.dataset.preview)));
    bindFixButtons(view(), s);
  }

  async function openPreview(site, fid, custom) {
    const pvPath = custom ? `/sites/${site.id}/database/preview` : `/sites/${site.id}/findings/${encodeURIComponent(fid)}/preview`;
    const fixPath = custom ? `/sites/${site.id}/database/fix` : `/sites/${site.id}/findings/${encodeURIComponent(fid)}/fix`;
    const m = document.createElement("div");
    m.className = "modal-bg";
    m.innerHTML = `<div class="modal" role="dialog" aria-label="Fix preview"><div class="empty"><span class="spin"></span><p>Preparing the preview… loading your key pages with and without the change (up to a minute).</p></div></div>`;
    document.body.appendChild(m);
    m.onclick = (e) => { if (e.target === m) m.remove(); };
    try {
      const p = await api(pvPath, { body: custom || {} });
      const shot = (o, k) => (o && o[k] ? `<div class="shot"><img src="${esc(o[k])}" alt=""></div>` : "");
      const modeTxt = { "live-preview": ["green", "Live preview (only you can see it)"], staging: ["blue", "Tested on the staging copy"], "dry-run": ["", "Dry run (what will happen)"] }[p.mode];
      $(".modal", m).innerHTML = `<div class="row between"><h2>${esc(p.change)}</h2><button class="btn sm" data-close>✕</button></div>
        <div class="row" style="margin:10px 0">${pill(modeTxt[0], modeTxt[1])}${p.tier === "L2" ? pill("amber", "Higher risk · approval") : pill("green", "Low risk")}
          ${p.passed === true ? pill("green", "All checks passed") : p.passed === false ? pill("red", "A check failed: do not approve") : ""}</div>
        <div class="hs-line" id="pvhs"><span class="spin"></span> Checking the WordPress connection…</div>
        ${p.explanation ? `<div class="notice" style="margin:8px 0"><b>${H.ai && H.ai.enabled ? "Agent (Claude)" : "Agent"}:</b> ${esc(p.explanation)}</div>` : ""}
        ${p.note ? `<p class="mut small">${esc(p.note)}</p>` : ""}
        ${(p.details || []).some((x) => x.startsWith("Where it is written: ")) ? `<h3 style="margin-top:12px">Where the fix is written in WordPress</h3><div class="where">${p.details.filter((x) => x.startsWith("Where it is written: ")).map((x) => `<div>${esc(x.replace("Where it is written: ", ""))}</div>`).join("")}</div>` : ""}
        ${p.before ? `<div class="grid g2" style="margin:12px 0"><div><div class="label">Now</div>${shot(p.before, "desktop")}</div><div><div class="label">With the fix</div>${shot(p.after, "desktop")}</div>
          <div>${shot(p.before, "mobile")}</div><div>${shot(p.after, "mobile")}</div></div>` : ""}
        ${p.checks ? `<h3 style="margin-top:12px">Checks</h3>${p.checks.map((c) => `<div class="checkrow"><span>${esc(c.name)}</span>${pill(c.ok ? "green" : "red", c.result)}</div>`).join("")}` : ""}
        <h3 style="margin-top:14px">What will change</h3><ul class="small">${p.details.filter((x) => !x.startsWith("Where it is written: ")).map((x) => `<li style="white-space:pre-wrap">${esc(x)}</li>`).join("")}</ul>
        <h3>How it is applied safely</h3><ol class="small">${p.plan.map((x) => `<li>${esc(x)}</li>`).join("")}</ol>
        <div class="row" style="margin-top:16px">${["auto", "approval"].includes(p.decision) ? `<button class="btn primary" data-go>Apply fix (restore point first)</button>` : `<span class="small mut">Blocked: ${esc(p.reason)}</span>`}
          ${p.preview_url ? `<a class="btn" target="_blank" rel="noopener" href="${esc(p.preview_url)}">Open live preview ↗</a>` : ""}<button class="btn" data-close>Close</button></div>`;
      $$("[data-close]", m).forEach((b) => (b.onclick = () => closeModal(m)));
      api(`/sites/${site.id}/handshake`, { body: {} }).then((h) => {
        const el = $("#pvhs", m); if (!el) return;
        el.className = "hs-line " + (h.ok ? "ok" : "bad");
        el.innerHTML = h.ok ? `${svg("link")} Connected live to WordPress ${esc(h.wp_version || "")} · Connector ${esc(h.plugin_version)} · fixes allowed${h.native && h.native.elementor ? " · Elementor " + esc(h.native.elementor_ver || "") : ""} · ${h.latency_ms} ms`
          : `${svg("link")} ${esc(h.problem || "Not connected")}`;
        if (!h.ok && $("[data-go]", m)) $("[data-go]", m).disabled = true;
      }).catch(() => { const el = $("#pvhs", m); if (el) el.remove(); });
      if ($("[data-go]", m)) $("[data-go]", m).onclick = (e) => act(e.target, async () => {
        const r = await api(fixPath, { body: custom || {} });
        if (!r.id) { toast((r.decision && r.decision.reason) || "This fix is not allowed right now"); return; }
        m.remove();
        if (r.status === "awaiting_approval") { toast("Sent for approval"); route(); return; }
        progressModal("Applying the fix", [r.id], site.id); });
    } catch (e) { $(".modal", m).innerHTML = `<div class="notice bad">${esc(e.message)}</div><button class="btn" style="margin-top:12px" data-close>Close</button>`; $$("[data-close]", m).forEach((b) => (b.onclick = () => m.remove())); }
  }

  // ---------------------------------------------------------------- security center
  async function securityTab(d) {
    const s = d.site, el = $("#sec");
    const r = await api(`/sites/${s.id}/security`);
    const sc = d.scan || {};
    const mal = sc.malware || {};
    const bl = mal.blacklists || {};
    const ms = s.malware_scan || {};
    const st = r.stats || {};
    const malF = (sc.findings || []).filter((f) => f.category === "malware");
    const g = sc.grades ? sc.grades.categories.malware : null;
    const blRow = (name, v, how) => `<div class="checkrow"><span><b>${name}</b><br><span class="mut small">${how}</span></span>${
      v == null ? pill("", "not checked") : v.listed ? pill("red", "LISTED") : pill("green", "Clean")}</div>`;
    const tog = (k, label, on) => `<div class="checkrow"><span><b>${label}</b></span>${on ? pill("green", "On") : pill("", "Off")}
      ${r.connected ? `<button class="btn sm ${on ? "" : "primary"}" data-toggle="${k}" data-val="${on ? 0 : 1}">${on ? "Turn off" : "Turn on"}</button>` : ""}</div>`;
    el.innerHTML = `
      ${!r.connected ? `<div class="notice warn" style="margin-bottom:16px">The outside malware and blacklist check runs for every site. <b>Connect WordPress</b> for the inside scan (core and plugin file integrity, web shells, database), the firewall and login protection. <a href="#/site/${s.id}/connect">Connect →</a></div>` : ""}
      <div class="grid g4">
        <div class="card stat"><div class="row between"><div class="label">Malware</div>${g ? gbadge(g.grade.letter, "sm") : ""}</div><div class="big">${malF.filter((f) => f.severity !== "info").length}</div><div class="small mut">findings in the last check</div></div>
        <div class="card stat"><div class="label">Files scanned</div><div class="big">${(mal.inside || {}).files_scanned ?? ((ms.info || {}).inside || {}).files_scanned ?? "–"}</div><div class="small mut">${(mal.inside || {}).core_checked ? (mal.inside.core_checked + " core files verified") : "needs the Connector"}</div></div>
        <div class="card stat"><div class="label">Attacks blocked (7 days)</div><div class="big">${st.blocked_7d ?? "–"}</div><div class="small mut">${st.firewall ? "firewall on" : "firewall off"}</div></div>
        <div class="card stat"><div class="label">Login lockouts (7 days)</div><div class="big">${st.lockouts_7d ?? "–"}</div><div class="small mut">${st.limit_login ? "protection on" : "protection off"}</div></div>
      </div>
      <div class="grid g-main" style="margin-top:16px">
        <div class="card"><div class="row between"><h2>Malware scan</h2><button class="btn primary" id="mscan" ${ms.status === "running" ? "disabled" : ""}>${ms.status === "running" ? '<span class="spin"></span> Scanning…' : "Scan for malware now"}</button></div>
          <p class="mut small">Outside: injected scripts, crypto miners, hidden spam links and iframes, cloaking for Google, redirects, blacklists.
          ${r.connected ? "Inside: WordPress core and plugin files vs official checksums; wp-config.php, .htaccess and .user.ini; web shells, @include and image-include backdoors, droppers and goto obfuscation (minified JS and large files included); PHP in uploads; hijacked site address; injected scripts in posts, Elementor / ACF data and settings; hidden or new administrators; suspicious scheduled tasks." : ""}</p>
          ${ms.status === "done" ? `<div class="notice ${ms.clean ? "" : "bad"}" style="margin:10px 0">${ms.clean ? "✓ Last on-demand scan: clean" : `Last on-demand scan found ${ms.findings.length} problems`} · ${ago(ms.finished)}</div>` : ms.status === "error" ? `<div class="notice bad">${esc(ms.error)}</div>` : ""}
          ${(ms.findings || malF).length ? (ms.findings || malF).map((f) => `<div class="fx-row"><span></span><span class="pri ${f.priority}">${f.priority}</span>
              <div class="fx-main"><b>${esc(f.title)}</b><div class="small mut">${esc(f.detail || f.action)}</div></div>
              <div class="row fx-acts">${f.fix && r.connected && sc.findings && sc.findings.some((x) => x.id === f.id) ? `<button class="btn sm" data-preview="${esc(f.id)}">Preview</button><button class="btn sm primary" data-fix="${esc(f.id)}">Clean up</button>` : `<span class="small mut">${esc(f.owner === "expert" ? "Expert task" : "")}</span>`}</div></div>`).join("")
            : '<div class="empty">No malware found in the last check. ✓</div>'}</div>
        <div class="stack">
          <div class="card"><h2>Blacklists</h2>
            ${blRow("Spamhaus domain blocklist", bl.spamhaus, "Used by email providers and security tools")}
            ${blRow("Google Safe Browsing", bl.safe_browsing, bl.safe_browsing == null ? "Add GOOGLE_SAFE_BROWSING_KEY in .env to check" : "Used by Chrome, Firefox, Safari")}</div>
          <div class="card"><h2>Protection</h2>
            ${tog("firewall", "Web application firewall (blocks SQL injection, XSS, code injection, attack tools)", st.firewall)}
            ${tog("limit_login", "Login protection (lock an IP after 5 failed logins)", st.limit_login)}
            ${tog("security_headers", "Browser security headers", (st.toggles || []).includes("security_headers"))}
            ${tog("disable_xmlrpc", "XML-RPC off (blocks mass password guessing)", (st.toggles || []).includes("disable_xmlrpc"))}
            ${tog("block_user_enumeration", "Hide usernames", (st.toggles || []).includes("block_user_enumeration"))}
            ${tog("block_php_uploads", "Stop PHP from running in uploads (backdoors cannot run)", (st.toggles || []).includes("block_php_uploads"))}
            ${st.firewall ? `<div class="hs-line ${st.firewall_early ? "ok" : ""}">${st.firewall_early ? "Firewall runs before every other plugin (early loader installed)" : "Firewall runs when the Connector loads (early loader could not be written)"}</div>` : ""}
            ${st.trusted_proxy !== undefined ? `<div class="hs-line ${st.proxy_hint ? "bad" : ""}">Visitor IP for lockouts: ${st.trusted_proxy === "none" ? "direct connection (REMOTE_ADDR)" : esc(String(st.trusted_proxy).replace(/_/g, " ")) + " header"}${st.proxy_hint ? ` · a ${esc(st.proxy_hint.replace(/_/g, " "))} header is present: if the site is behind that proxy, choose it in WP Admin → Settings → iSigma Connector` : ""}${st.ip_allowlist ? ` · iSigma allowlist: ${st.ip_allowlist} entr${st.ip_allowlist > 1 ? "ies" : "y"}` : ""}</div>` : ""}
            <p class="mut small" style="margin:8px 0 0">Each switch runs as a fix: restore point, live checks, automatic rollback.</p></div>
          ${integrationsCard(sc.integrations, r.connected, s)}</div></div>
      ${st.recent && st.recent.length ? `<div class="card" style="margin-top:16px"><h2>Recent blocked requests</h2><table class="t"><thead><tr><th>When</th><th>Type</th><th>IP</th><th>Request</th></tr></thead><tbody>
        ${st.recent.map((x) => `<tr><td>${date(x.time)} ${time(x.time)}</td><td>${esc(x.type === "lockout" ? "login lockout" : (x.rule || "").replace("_", " "))}</td><td class="mono">${esc(x.ip)}</td><td class="mono small">${esc(x.uri)}</td></tr>`).join("")}</tbody></table></div>` : ""}
      <div class="grid g-main" style="margin-top:16px">
        <div class="card"><h2>Security events (30 days)</h2><p class="mut small">Every update (yours, the host's automatic ones, the agent's) and every new administrator.</p>
          ${r.changes.length ? `<table class="t"><tbody>${r.changes.map((c) => `<tr><td class="small">${date(c.time)} ${time(c.time)}</td><td>${c.type === "security" ? pill("red", "security") : pill("", c.type)} ${esc(c.label)}</td><td class="small mut">${esc(c.by)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">${r.connected ? "No changes recorded." : "Needs the Connector."}</div>`}</div>
        <div class="card"><h2>Restore points</h2><p class="mut small">Taken before every change. Restore any of them here, or in WordPress → Settings → iSigma Connector.</p>
          ${r.restore_points.length ? `<table class="t"><tbody>${r.restore_points.map((p) => `<tr><td class="small">${p.time ? date(p.time) + " " + time(p.time) : ""}</td><td>${esc(p.label || p.id)}<div class="tiny mut">${esc((p.type || "").replace("_", " "))}</div></td>
            <td style="text-align:right">${p.type !== "core" ? `<button class="btn sm" data-restore="${esc(p.id)}">Restore</button>` : ""}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">${r.connected ? "None yet." : "Needs the Connector."}</div>`}</div></div>`;
    $("#mscan").onclick = (e) => act(e.target, async () => { await api(`/sites/${s.id}/malware-scan`, { body: {} }); toast("Malware scan started"); setTimeout(() => viewSite(s.id, "security"), 1500); });
    $$("[data-toggle]", el).forEach((b) => (b.onclick = () => act(b, async () => {
      const x = await api(`/sites/${s.id}/settings-fix`, { body: { setting: b.dataset.toggle, value: b.dataset.val === "1" } });
      toast(x.status === "awaiting_approval" ? "Sent for approval" : "Applying with a restore point…"); location.hash = "#/fix/" + x.id; })));
    $$("[data-restore]", el).forEach((b) => (b.onclick = () => act(b, async () => {
      if (!(await confirmBox("Restore this point?", "The files or settings go back to how they were before that change.", "Restore", true))) return;
      const x = await api(`/sites/${s.id}/restore-points/${encodeURIComponent(b.dataset.restore)}/restore`, { body: {} }); toast(x.message || "Restored"); securityTab(d); })));
    $$("[data-preview]", el).forEach((b) => (b.onclick = () => openPreview(s, b.dataset.preview)));
    bindFixButtons(el, s);
    if (ms.status === "running") POLL = setTimeout(() => { if (location.hash.endsWith("/security")) viewSite(s.id, "security"); }, 4000);
  }

  // Security, image and cache plugins already on the site: iSigma works with them, not against them.
  function integrationsCard(ig, connected, s) {
    const K = { security: ["red", "🛡"], images: ["green", "🖼"], cache: ["blue", "⚡"], host: ["violet", "🏠"] };
    if (!ig) return `<div class="card"><h2>Works with your plugins</h2><p class="mut small">${connected
      ? "Update the iSigma Connector to 1.4 to see Wordfence's findings and your security, image and cache plugins here."
      : "Connect WordPress to see Wordfence's findings and your security, image and cache plugins here."}</p></div>`;
    const wf = ig.wordfence, im = ig.images || {}, nat = ig.native || {};
    const has = (k) => (ig.plugins || []).some((p) => p.kind === k && p.active);
    return `<div class="card"><h2>Works with your plugins</h2><p class="mut small">iSigma reads what your plugins know and fixes inside WordPress itself.</p>
      ${(ig.plugins || []).map((p) => `<div class="integ"><span class="ib ico ${K[p.kind][0]}">${K[p.kind][1]}</span><div style="flex:1"><b>${esc(p.name)}</b> <span class="tiny mut">${esc(p.version)}</span>
        <div class="tiny mut">${p.kind === "security" ? (p.name === "Wordfence" && wf ? `${wf.open} open scan issue${wf.open === 1 ? "" : "s"} · shown in the Fix center` : "second layer next to iSigma's firewall")
          : p.kind === "images" ? "optimizes new uploads · iSigma handles oversized originals" : p.kind === "cache" ? "purged after every fix" : "detected"}</div></div>${p.active ? pill("green", "active") : pill("", "inactive")}</div>`).join("")}
      ${!has("security") ? `<div class="integ"><span class="ib ico red">🛡</span><div style="flex:1"><b>No security plugin</b><div class="tiny mut">iSigma's firewall and malware scan protect the site; Wordfence or Sucuri can add a second layer</div></div></div>` : ""}
      ${!has("images") ? `<div class="integ"><span class="ib ico green">🖼</span><div style="flex:1"><b>No image optimizer</b><div class="tiny mut">${im.oversized ? im.oversized + " oversized images: the agent can optimize them (Fix center)" : "images look fine"}${im.webp_supported ? " · server supports WebP" : ""}</div></div></div>` : ""}
      <div class="integ"><span class="ib ico blue">✎</span><div style="flex:1"><b>Where design fixes are written</b><div class="tiny mut">${nat.elementor ? "Elementor element settings (" + esc(nat.elementor_ver || "") + ") and " : ""}WordPress Additional CSS${nat.child_theme ? " · child theme active" : ""}</div></div></div>
      ${wf && wf.issues && wf.issues.length ? `<details style="margin-top:8px"><summary class="small" style="cursor:pointer"><b>Wordfence issues (${wf.open})</b></summary>
        ${wf.issues.map((i) => `<div class="checkrow small"><span>${esc(i.message)}</span>${pill(i.level === "critical" ? "red" : i.level === "high" ? "amber" : "", i.level)}</div>`).join("")}</details>` : ""}</div>`;
  }

  // ---------------------------------------------------------------- database optimization
  async function databaseTab(d) {
    const s = d.site, el = $("#dbt");
    const r = await api(`/sites/${s.id}/database`);
    const a = r.inside || {}, ok = a.ok, wp = a.mode === "wordpress", sum = r.summary || {}, out = r.outside || {};
    const mb = (x) => (x == null ? "–" : x >= 1024 ? (x / 1024).toFixed(1) + " GB" : (+x).toFixed(x < 10 ? 1 : 0) + " MB");
    const num = (x) => (x == null ? "–" : (+x).toLocaleString());
    const OWN = { core: ["", "WordPress core"], plugin: ["green", "in use"], inactive: ["amber", "plugin inactive"], leftover: ["red", "leftover"], unknown: ["", "unknown owner"], archived: ["blue", "archived"] };
    const old = s.connector.connected && s.connector.plugin_version && vkey(s.connector.plugin_version) < vkey("1.3.0");
    const fixable = (f) => f.fix && f.decision && ["auto", "approval"].includes(f.decision.decision);
    const findRow = (f) => `<div class="fx-row"><span></span><span class="pri ${f.priority}">${f.priority}</span>
        <div class="fx-main"><b>${esc(f.title)}</b><div class="small mut">${esc(f.impact)}</div><div class="small">${esc(f.action)}</div>
          ${f.detail ? `<div class="tiny mut mono" style="margin-top:4px">${esc(f.detail)}</div>` : ""}</div>
        <div class="row fx-acts">${fixable(f) ? `${f.decision.tier === "L2" ? pill("amber", "approval") : pill("green", "low risk")}<button class="btn sm primary" data-dbfix="${esc(f.id)}">Preview &amp; approve</button>`
          : `<span class="small mut">${esc(f.fix ? (f.decision || {}).reason || "" : f.owner === "expert" ? "Developer / expert task" : "Needs you or your host")}</span>`}</div></div>`;
    const fById = Object.fromEntries((r.findings || []).map((f) => [f.id, f]));

    let notice = "";
    if (!ok) {
      if (old) notice = `<div class="notice warn">The iSigma Connector on this site is ${esc(s.connector.plugin_version)}. <b>Version 1.3.0 adds database optimization.</b> <a href="/api/download/connector.zip">Download it</a> and upload it in WordPress with “Replace current with uploaded”, then press <b>Analyze now</b>.</div>`;
      else if (a.error) notice = `<div class="notice bad">Could not read the database: ${esc(a.error)}</div>`;
      else if (r.is_wp && !r.connected) notice = `<div class="notice warn">This is a WordPress site. <a href="#/site/${s.id}/connect">Connect WordPress</a> so the agent can analyze and clean the database (with a backup of every removed row).</div>`;
      else notice = `<div class="notice">For WordPress, connect the iSigma Connector. For any other site (Joomla, Drupal, Magento, PrestaShop, Laravel, custom PHP…) add a <b>read-only</b> MySQL/MariaDB connection below. Until then iSigma measures the database from the outside (how fast uncached pages are built).</div>`;
    }

    const items = wp ? Object.entries(r.items).map(([k, it]) => {
      const n = (a.cleanup || {})[k];
      if (n === null || n === undefined) return "";
      return `<tr><td><input type="checkbox" data-item="${k}" ${it.default && n > 0 ? "checked" : ""} ${n > 0 ? "" : "disabled"}></td>
        <td><b>${esc(it.label)}</b><div class="tiny mut">${esc(it.why)}</div></td><td style="text-align:right">${n > 0 ? `<b>${num(n)}</b>` : pill("green", "clean")}</td></tr>`;
    }).join("") : "";

    const tables = (a.tables || []).slice(0, 80);
    const tRow = (t) => {
      const st = OWN[t.status] || ["", t.status || ""];
      const can = wp && (t.status === "leftover" || t.overhead_mb >= 1 || t.engine === "MyISAM");
      return `<tr><td>${can ? `<input type="checkbox" data-table="${esc(t.name)}">` : ""}</td><td class="mono small">${esc(t.name)}${t.pk === false ? ` ${pill("amber", "no primary key")}` : ""}</td>
        <td class="small">${wp ? `${esc(t.owner || "")} ${st[1] ? pill(st[0], st[1]) : ""}` : esc(t.collation || "")}</td><td class="small">${t.engine === "MyISAM" ? pill("amber", "MyISAM") : esc(t.engine)}</td>
        <td class="small" style="text-align:right">${num(t.rows)}</td><td class="small" style="text-align:right">${mb(t.data_mb + t.index_mb)}</td>
        <td class="small" style="text-align:right">${t.overhead_mb >= 1 ? `<b>${mb(t.overhead_mb)}</b>` : "–"}</td></tr>`;
    };

    const al = a.autoload || {};
    const srv = a.server || {};
    const dc = r.db_conn || {};
    const srvOld = (r.findings || []).some((f) => f.id.endsWith("server_old"));
    const keepCtl = wp ? ` · keep the newest <input id="keep" type="number" min="0" max="50" value="${a.keep_revisions ?? 3}" style="width:54px"> revisions of each page` : "";
    el.innerHTML = `
      ${notice ? `<div style="margin-bottom:16px">${notice}</div>` : ""}
      <div class="grid g4">
        <div class="card stat"><div class="row between"><div class="label">Database health</div>${sum.grade ? gbadge(sum.grade, "sm") : ""}</div><div class="big">${sum.score ?? "–"}</div><div class="small mut">${ok ? (wp ? "WordPress · via the Connector" : esc(a.platform || "") + " · read-only connection") : "not analyzed yet"}</div></div>
        <div class="card stat"><div class="label">Database size</div><div class="big">${mb(a.size_mb)}</div><div class="small mut">${ok ? num((a.tables || []).length) + " tables · " + mb(a.overhead_mb) + " reclaimable" : ""}</div></div>
        <div class="card stat"><div class="label">${wp ? "Removable rows" : "Platform"}</div><div class="big">${wp ? num(sum.clutter_rows) : esc(a.platform || "–")}</div><div class="small mut">${wp ? "revisions, spam, orphaned data…" : ""}</div></div>
        <div class="card stat"><div class="label">Uncached page build</div><div class="big">${out.ttfb_uncached_ms ? (out.ttfb_uncached_ms / 1000).toFixed(2) + " s" : "–"}</div><div class="small mut">cached ${out.ttfb_cached_ms ? (out.ttfb_cached_ms / 1000).toFixed(2) + " s" : "–"} · ${out.page_cache ? "page cache on" : "no page-cache header"}</div></div>
      </div>
      <div class="row between" style="margin:16px 0 4px"><span class="small mut">${r.analyzed ? "Analyzed " + ago(r.analyzed) : ""}${keepCtl}</span>
        <button class="btn primary" id="dban" ${r.connected || dc.configured ? "" : "disabled"}>Analyze now</button></div>

      ${bloatReport(r)}
      ${(r.findings || []).length ? `<div class="card" style="margin-top:12px"><h2>Recommended</h2><p class="mut small">Every agent fix opens a preview first, takes a restore point, and is verified on your key pages afterwards. It is rolled back automatically if anything breaks.</p>
        ${r.findings.map(findRow).join("")}</div>` : ok ? `<div class="notice" style="margin-top:12px">✓ The database is in good shape. Nothing to fix right now.</div>` : ""}

      ${wp ? `<div class="grid g-main" style="margin-top:16px">
        <div class="card"><div class="row between"><h2>Clean up</h2><button class="btn primary" id="dbclean">Preview &amp; clean selected</button></div>
          <p class="mut small">Every removed row is first saved to a compressed backup file on your server: <b>Undo</b> on the receipt puts every row back.</p>
          <table class="t"><tbody>${items}</tbody></table></div>
        <div class="stack">
          <div class="card"><h2>Autoloaded settings</h2><p class="mut small">${num(al.total_kb)} KB in ${num(al.count)} settings load on every page view (aim for under 800 KB). Switching autoload off keeps the value: the plugin still reads it when it needs it.</p>
            <table class="t"><tbody>${(al.top || []).map((o) => `<tr><td>${o.safe ? `<input type="checkbox" data-opt="${esc(o.name)}" ${["leftover", "inactive"].includes(o.status) || o.kb >= 100 ? "checked" : ""}>` : ""}</td>
              <td class="mono small">${esc(o.name)}<div class="tiny mut">${esc(o.owner || "unknown owner")} ${o.status && OWN[o.status] && o.status !== "core" ? pill(OWN[o.status][0], OWN[o.status][1]) : ""}</div></td><td class="small" style="text-align:right">${o.kb} KB</td></tr>`).join("")}</tbody></table>
            <button class="btn" id="dbauto" style="margin-top:10px">Preview: stop autoloading selected</button></div>
          <div class="card"><h2>Database server</h2>
            <div class="checkrow"><span>${esc(srv.type || "")} ${esc(srv.version || "")}</span>${pill(srvOld ? "amber" : "green", srvOld ? "update recommended" : "current")}</div>
            <div class="checkrow"><span>Memory for data (buffer pool)</span><span class="small">${srv.buffer_pool_mb ? srv.buffer_pool_mb + " MB for " + Math.round(srv.innodb_data_mb) + " MB of data" : "not visible"}</span></div>
            <div class="checkrow"><span>Slow-query log</span>${srv.slow_query_log == null ? pill("", "not visible") : pill(srv.slow_query_log ? "green" : "", srv.slow_query_log ? "on" : "off")}</div></div>
        </div></div>` : ""}

      ${ok && tables.length ? `<div class="card" style="margin-top:16px"><div class="row between"><h2>Tables</h2>
          ${wp ? `<div class="row"><button class="btn sm" data-tact="db_optimize_tables">Optimize selected</button><button class="btn sm" data-tact="db_archive_tables">Archive selected leftovers</button><button class="btn sm" data-tact="db_convert_innodb">Convert selected to InnoDB</button></div>` : ""}</div>
        <p class="mut small">${wp ? "Owner is detected from the table name. Only <b>leftover</b> tables (plugin not installed, nothing written for 30 days) can be archived: they are renamed, never deleted." : "Read-only view: iSigma never changes this database. Each finding above gives the platform's own way to clean it."}</p>
        <table class="t"><thead><tr><th></th><th>Table</th><th>${wp ? "Owner" : "Collation"}</th><th>Engine</th><th style="text-align:right">Rows</th><th style="text-align:right">Size</th><th style="text-align:right">Reclaimable</th></tr></thead><tbody>${tables.map(tRow).join("")}</tbody></table></div>` : ""}

      ${(a.slow_queries || []).length ? `<div class="card" style="margin-top:16px"><h2>Slowest queries</h2><table class="t"><thead><tr><th>Query</th><th style="text-align:right">Runs</th><th style="text-align:right">Avg</th><th style="text-align:right">Total</th></tr></thead><tbody>
        ${a.slow_queries.map((q) => `<tr><td class="mono tiny">${esc(q.q)}</td><td class="small" style="text-align:right">${num(q.n)}</td><td class="small" style="text-align:right">${q.avg_ms} ms</td><td class="small" style="text-align:right">${q.total_s} s</td></tr>`).join("")}</tbody></table></div>` : ""}

      ${!wp && !(r.is_wp && r.connected) ? `<div class="card" style="margin-top:16px"><h2>Read-only database connection ${dc.configured ? pill("green", "connected") : ""}</h2>
        <p class="mut small">For sites that are not WordPress (or WordPress without the Connector). iSigma only runs SELECT and SHOW statements in a read-only session, and the password never leaves the iSigma server. Create a separate read-only user:</p>
        <pre class="mono tiny" style="white-space:pre-wrap;background:var(--gray-l);padding:10px;border-radius:8px">CREATE USER 'isigma_ro'@'%' IDENTIFIED BY 'a-long-random-password';
GRANT SELECT, SHOW VIEW ON your_database.* TO 'isigma_ro'@'%';
GRANT SELECT ON performance_schema.* TO 'isigma_ro'@'%';   -- optional: slowest queries</pre>
        <form id="dbf" class="grid g3" style="margin-top:10px">
          <label>Host<input name="host" value="${esc(dc.host || "")}" placeholder="db.example.com" required></label>
          <label>Port<input name="port" type="number" value="3306"></label>
          <label>Database<input name="database" value="${esc(dc.database || "")}" required></label>
          <label>User<input name="user" value="${esc(dc.user || "")}" required></label>
          <label>Password<input name="password" type="password" placeholder="${dc.configured ? "(unchanged)" : ""}" autocomplete="new-password"></label>
          <label class="row" style="align-items:center;gap:6px;margin-top:22px"><input name="ssl" type="checkbox"> Use SSL</label>
          <div class="row"><button class="btn primary">${dc.configured ? "Save and re-test" : "Test and save"}</button>${dc.configured ? `<button type="button" class="btn" id="dbdisc">Remove</button>` : ""}</div>
        </form>
        <p class="tiny mut" style="margin-top:8px">Many hosts block remote database access: allow the iSigma server's IP in the hosting panel (cPanel → Remote MySQL), or run iSigma on the same server.</p></div>` : ""}`;

    $("#dban").onclick = (e) => act(e.target, async () => { await api(`/sites/${s.id}/database/analyze`, { body: { keep_revisions: $("#keep") ? +$("#keep").value : 3 } }); toast("Database analyzed"); databaseTab(d); });
    $$("[data-dbfix]", el).forEach((b) => (b.onclick = () => { const f = fById[b.dataset.dbfix]; openPreview(s, f.id, { playbook: f.fix.playbook, params: f.fix.params }); }));
    if ($("#dbclean")) $("#dbclean").onclick = () => {
      const sel = $$("[data-item]:checked", el).map((x) => x.dataset.item);
      if (!sel.length) return toast("Tick at least one item");
      openPreview(s, null, { playbook: "db_cleanup", params: { items: sel, keep_revisions: $("#keep") ? +$("#keep").value : 3, counts: Object.fromEntries(sel.map((k) => [k, (a.cleanup || {})[k] || 0])) } });
    };
    if ($("#dbauto")) $("#dbauto").onclick = () => {
      const sel = $$("[data-opt]:checked", el).map((x) => x.dataset.opt);
      if (!sel.length) return toast("Tick at least one setting");
      openPreview(s, null, { playbook: "db_autoload_off", params: { options: sel } });
    };
    $$("[data-tact]", el).forEach((b) => (b.onclick = () => {
      const sel = $$("[data-table]:checked", el).map((x) => x.dataset.table);
      if (!sel.length) return toast("Tick the tables first");
      openPreview(s, null, { playbook: b.dataset.tact, params: { tables: sel } });
    }));
    if ($("#dbf")) $("#dbf").onsubmit = (e) => { e.preventDefault(); const f = e.target; act(f.querySelector("button"), async () => {
      await api(`/sites/${s.id}/database-connection`, { method: "PUT", body: { host: f.host.value.trim(), port: +f.port.value, database: f.database.value.trim(), user: f.user.value.trim(), password: f.password.value, ssl: f.ssl.checked } });
      toast("Connected (read-only). Database analyzed."); databaseTab(d); }); };
    if ($("#dbdisc")) $("#dbdisc").onclick = (e) => act(e.target, async () => { if (!(await confirmBox("Remove the database connection?", "iSigma forgets the read-only database login. Nothing on the database changes.", "Remove", true))) return; await api(`/sites/${s.id}/database-connection`, { method: "DELETE" }); databaseTab(d); });
  }

  function fixesTab(d) {
    return `<div class="card"><h2>Fixes and receipts</h2><p class="mut">Every change the agent made, with proof: what changed, the checks it passed and the restore point.</p>
      ${d.fixes.length ? `<table class="t"><thead><tr><th>When</th><th>Change</th><th>Trigger</th><th>Result</th><th></th></tr></thead><tbody>
        ${d.fixes.map((f) => `<tr><td>${date(f.created)} ${time(f.created)}</td><td>${esc(f.change)}<div class="mut tiny">${esc(f.title)}</div></td><td>${esc(f.trigger)}</td><td>${statusPill(f.status)}</td><td><a href="#/fix/${f.id}">Receipt →</a></td></tr>`).join("")}</tbody></table>`
        : '<div class="empty">No fixes yet. Open the health report and press Fix, or let Autopilot run.</div>'}</div>`;
  }

  function monitorTab(d) {
    const cells = d.checks_24h;
    const s = d.site, sc = d.scan || {};
    const ms = cells.map((c) => c.ms || 0), mx = Math.max(500, ...ms);
    const pts = ms.map((v, i) => `${(i / Math.max(1, ms.length - 1)) * 100},${40 - (v / mx) * 38}`).join(" ");
    const tls = (sc.security_info || {}).tls || {}, dom = (sc.email || {}).domain_expiry || {};
    const settings = `<div class="card" style="margin-top:16px"><h2>Monitoring and alerts</h2>
      <p class="mut small">Like UptimeRobot: checks your key pages on a schedule and alerts you when something breaks or comes back.</p>
      <form id="monf" class="grid g2" style="margin-top:12px">
        <div class="field"><label>Check every</label><select name="monitor_minutes">${[1, 5, 15, 30, 60].map((m) => `<option value="${m}" ${s.monitor_minutes === m ? "selected" : ""}>${m} minute${m > 1 ? "s" : ""}</option>`).join("")}</select></div>
        <div class="field"><label>Keyword that must appear on the home page</label><input type="text" name="keyword" value="${esc(s.keyword || "")}" placeholder="e.g. your business name (detects defacement)"></div>
        <div class="field"><label>Alert email</label><input type="text" name="alert_email" value="${esc(s.alert_email || "")}" placeholder="you@business.com (set up email in Scheduled reports)"></div>
        <div class="field"><label>Slack / Discord / Google Chat webhook</label><input type="text" name="alert_webhook" value="${esc(s.alert_webhook || "")}" placeholder="https://hooks.slack.com/services/…"></div>
        <label class="row small"><input type="checkbox" name="status_page" ${s.status_page ? "checked" : ""}> Public status page ${s.status_page ? `<a target="_blank" rel="noopener" href="/status/${s.id}">/status/${s.id} ↗</a>` : ""}</label>
        <div style="text-align:right"><button class="btn primary">Save monitoring settings</button></div></form></div>`;
    const expiry = `<div class="grid g3" style="margin-bottom:16px">
      <div class="card stat"><div class="label">Uptime (30 days)</div><div class="big">${d.uptime ?? "–"}${d.uptime != null ? "%" : ""}</div><div class="small mut">${d.checks_passed} of ${d.checks_total} checks</div></div>
      <div class="card stat"><div class="label">SSL certificate</div><div class="big">${tls.days_left ?? "–"}<small> days</small></div><div class="small mut">${tls.issuer ? esc(tls.issuer) : "expiry checked at each health check"}</div></div>
      <div class="card stat"><div class="label">Domain registration</div><div class="big">${dom.days_left ?? "–"}<small> days</small></div><div class="small mut">${dom.expires ? "expires " + esc(dom.expires) : "via RDAP"}</div></div></div>`;
    const rt = ms.length > 1 ? `<div class="card" style="margin-top:16px"><div class="row between"><h2>Response time, last 24 hours</h2><span class="mut small">max ${mx} ms</span></div>
      <svg viewBox="0 0 100 42" preserveAspectRatio="none" style="width:100%;height:120px;margin-top:10px"><polyline points="${pts}" fill="none" stroke="var(--blue)" stroke-width="0.8" vector-effect="non-scaling-stroke"/></svg></div>` : "";
    return expiry + monitorBody(d, cells) + rt + settings;
  }

  function bindMonitor(d) {
    const f = $("#monf"); if (!f) return;
    f.onsubmit = (e) => { e.preventDefault(); act(f.querySelector("button"), async () => {
      await api(`/sites/${d.site.id}`, { method: "PATCH", body: { monitor_minutes: +f.monitor_minutes.value, keyword: f.keyword.value.trim(),
        alert_email: f.alert_email.value.trim(), alert_webhook: f.alert_webhook.value.trim(), status_page: f.status_page.checked } });
      toast("Monitoring settings saved"); viewSite(d.site.id, "monitor"); }); };
  }

  function monitorBody(d, cells) {
    return `<div class="grid g-main"><div class="card"><div class="row between"><h2>Key-page monitor</h2><button class="btn sm" id="checknow">Check now</button></div>
        <p class="mut small">Every ${d.site.monitor_minutes} minutes iSigma loads ${["/", ...(d.site.key_pages || [])].map(esc).join(", ")} and checks the status, PHP errors and that every CSS/JS file loads. Two failures in a row open an incident.</p>
        <div class="cells" style="margin-top:12px">${cells.map((c) => `<div class="${c.ok ? "ok" : "bad"}" title="${esc(new Date(c.t * 1000).toLocaleString())} · ${c.ms} ms ${esc(c.detail || "")}"></div>`).join("")}</div>
        <div class="legend"><span><i style="background:var(--green)"></i>OK</span><span><i style="background:var(--orange)"></i>Failed</span></div>
        <p class="small mut">Uptime 30 days: <b>${d.uptime ?? "–"}%</b> (${d.checks_passed} of ${d.checks_total} checks).</p></div>
      <div class="card"><h2>Incidents</h2><p class="mut small">When a page breaks after a plugin, theme or core change (by us, your host's auto-updates or a person), Autopilot restores the previous version and verifies the site.</p>
        ${d.incidents.length ? `<table class="t"><tbody>${d.incidents.map((i) => `<tr><td>${date(i.opened)} ${time(i.opened)}</td><td>${esc(i.detail)}<div class="mut tiny">${esc(i.diagnosis || "")}</div></td><td>${i.status === "resolved" ? pill("green", "Resolved") : pill("red", "Open")}</td><td>${i.fix_id ? `<a href="#/fix/${i.fix_id}">Receipt</a>` : ""}</td></tr>`).join("")}</tbody></table>` : '<div class="empty">No incidents.</div>'}</div></div>`;
  }

  function connectTab(d) {
    const s = d.site, c = s.connector;
    if (!usesConnector(s)) {
      const P = (META.platforms || {})[platOf(s)] || { label: "website" };
      return `<div class="grid g-main"><div class="card"><h2>Checked by its link</h2>
        <p>This site is a <b>${esc(P.label)}</b>. iSigma checks it from the outside, like a visitor, a search engine and an attacker would, so nothing has to be installed.
        The iSigma Connector plugin only exists for WordPress.</p>
        <h3 style="margin-top:14px">Every health check covers</h3>
        <ul class="small"><li>Security: HTTPS and certificate, security headers, exposed files (.env, .git, backups), cookies, secret keys published in the code</li>
          <li>Speed: real-phone load time, server response, cached vs uncached page build, images, scripts, caching and compression</li>
          <li>SEO: indexing, titles, descriptions, sitemap, canonical, broken links, missing pages answering 404</li>
          <li>Accessibility (WCAG), broken parts and JavaScript errors in a real browser, domain and email (SPF, DMARC, DKIM, expiry)</li>
          <li>Malware and blacklists: injected scripts, spam links, cloaking for Google, Spamhaus and Google Safe Browsing</li></ul>
        <h3 style="margin-top:10px">Plus, for a ${esc(P.label.toLowerCase())}</h3><p class="small">${esc(PLAT_TEXT[platOf(s)] || PLAT_TEXT.other)}</p>
        <p class="small mut">Monitoring runs every ${s.monitor_minutes || 15} minutes on your key pages. Wrong platform? <a href="#/site/${s.id}/settings">Change it in Settings</a>.</p></div>
        <div class="card"><h2>Want a deeper look?</h2><p class="small">For the database (Joomla, Drupal, Magento, PrestaShop, Laravel, custom PHP…) add a <b>read-only</b> MySQL / MariaDB connection in the
          <a href="#/site/${s.id}/database">Database</a> section: table sizes, bloat, the slowest queries and platform-specific clean-up steps. iSigma never writes to it.</p>
          <p class="small mut">Fixes on non-WordPress sites are made by your developer: every finding says exactly what to change.</p></div></div>`;
    }
    return `<div class="grid g-main"><div class="card"><h2>Connect WordPress</h2><p class="mut">The free iSigma Connector plugin lets the agent see inactive plugins and internal settings, and apply fixes with restore points. Every request is signed with your site's key; nothing changes until you allow fixes.</p>
        <div class="connect-steps" style="margin-top:18px">
          <div><div><b>Download the plugin</b><p class="mut small" style="margin:4px 0 8px">A small zip file you upload to WordPress.</p><a class="btn sm primary" href="/api/download/connector.zip">Download isigma-connector.zip</a></div></div>
          <div><div><b>Upload and activate it in WordPress</b>
            <ol class="small" style="margin:6px 0 4px;padding-left:18px;line-height:1.6">
              <li>Sign in to your WordPress dashboard the way you normally do. Many sites use their own sign-in address (for example <code>/login</code> or <code>/my-admin</code> set by a security plugin, or a separate admin domain), so use the address you already know; iSigma does not guess it.</li>
              <li>In the left menu choose <b>Plugins</b> → <b>Add New Plugin</b>, then press <b>Upload Plugin</b> at the top of the page.</li>
              <li>Press <b>Choose File</b>, pick <b>isigma-connector.zip</b> from your Downloads folder (do not unzip it), then press <b>Install Now</b>.</li>
              <li>When it finishes, press <b>Activate Plugin</b>. Already installed? WordPress asks to <b>Replace current with uploaded</b>: accept it; your Site Key and settings are kept.</li>
            </ol>
            <p class="mut tiny" style="margin:0">No “Upload Plugin” button? Your host or a setting (DISALLOW_FILE_MODS) blocks uploads: upload the unzipped <code>isigma-connector</code> folder to <code>wp-content/plugins/</code> with your host's file manager or FTP, then activate it under Plugins.</p></div></div>
          <div><div><b>Copy the Site Key and allow fixes</b>
            <ol class="small" style="margin:6px 0 4px;padding-left:18px;line-height:1.6">
              <li>Still in WordPress, open <b>Settings</b> → <b>iSigma Connector</b> in the left menu.</li>
              <li>Copy the 64-character <b>Site Key</b>. It is created by your own site and is never sent anywhere until you paste it below.</li>
              <li>To let the agent apply approved fixes, tick <b>Allow iSigma to apply fixes</b> and save. Without it iSigma can only read (you can switch it off at any time).</li>
            </ol></div></div>
          <div><form id="cnf" class="stack"><b>Paste the key here</b><input type="password" name="key" placeholder="64-character Site Key" autocomplete="off" required>
            <details><summary class="small" style="cursor:pointer">Optional: staging copy (changes are tested there first)</summary><div class="stack" style="margin-top:10px">
              <input type="text" name="staging_url" placeholder="https://staging.yoursite.com"><input type="password" name="staging_key" placeholder="Staging Site Key"></div></details>
            <div><button class="btn primary">Connect</button></div></form></div>
        </div></div>
      <div class="card"><h2>Status</h2>${c.connected ? `<div class="stack" style="margin-top:12px">
          <div class="row">${pill("green", "Connected")}${c.writes_allowed ? pill("green", "Fixes allowed") : pill("amber", "Read-only: fixes switched off in WordPress")}</div>
          <div class="small">Plugin ${esc(c.plugin_version)} · WordPress ${esc(c.wp_version)} · last contact ${ago(c.last_seen)}</div>
          ${d.site.staging?.connected ? `<div class="small">Staging: ${esc(d.site.staging.url)}</div>` : ""}
          <div><button class="btn sm danger" id="disc">Disconnect</button></div></div>`
        : `<p class="mut">Not connected yet.</p>`}
        <hr class="sep"><h3>Security model</h3><ul class="small mut"><li>HMAC-SHA256 signed requests, 5-minute window, replay protection.</li><li>Only allowlisted playbooks: no arbitrary code, SQL or shell.</li><li>Restore point before every change, including your host's auto-updates; restore any of them from WordPress.</li><li>Inactive plugins only are removed; active ones are never deleted.</li><li>Switch fixes off in WordPress any time to make iSigma read-only.</li></ul></div></div>`;
  }

  function settingsTab(d) {
    const s = d.site;
    return `<form class="card stack" id="sf" style="max-width:820px"><h2>Settings</h2>
      <div class="field"><label>Name</label><input type="text" name="name" value="${esc(s.name)}"></div>
      <div class="field"><label>Client email for monthly reports</label><input type="text" name="contact_email" value="${esc(s.contact_email || "")}" placeholder="owner@business.com">
        <span class="mut small">The monthly report PDF is emailed here on the 1st. For weekly or daily reports use <a href="#/site/${s.id}/schedule">Scheduled reports</a>.</span></div>
      <div class="field"><label>What the site is built with</label>${platformPicker(platOf(s) || "auto", null)}
        <span class="mut small">${platOf(s) ? "" : "Not chosen yet: iSigma detects it on every check. "}The health check adds the checks for this platform.</span></div>
      ${platOf(s) === "wordpress" ? `<div class="field"><label>How iSigma checks it</label><select name="check_mode"><option value="link" ${s.check_mode !== "connector" ? "selected" : ""}>Website link only</option><option value="connector" ${s.check_mode === "connector" ? "selected" : ""}>Link + iSigma Connector plugin</option></select></div>` : ""}
      <div class="field"><label>Autonomy</label>${autonomyPicker(s.autonomy)}</div>
      <div class="field"><label>Key pages to verify after every change (one per line)</label><textarea name="key_pages" rows="4" placeholder="/contact&#10;/shop&#10;/checkout">${esc((s.key_pages || []).join("\n"))}</textarea>
        <span class="mut small">The home page is always checked. Add the pages that earn money: contact or booking form, shop, cart, checkout.</span></div>
      <div class="grid g2"><div class="field"><label>Monitor every (minutes)</label><input type="number" name="monitor_minutes" min="5" value="${s.monitor_minutes}"></div>
        <div class="field"><label>Full health check every (hours)</label><input type="number" name="scan_hours" min="1" value="${s.scan_hours}"></div></div>
      <label class="row" style="gap:8px;align-items:center"><input type="checkbox" name="paused" ${s.paused ? "checked" : ""} style="width:auto"> <span><b>Pause monitoring</b> <span class="mut small">no key-page checks, automatic health checks or monthly report until you untick it (history is kept)</span></span></label>
      <div class="row between"><button class="btn primary">Save settings</button><button type="button" class="btn danger" id="del">Delete site</button></div></form>`;
  }

  function bindSiteTab(d, tab) {
    const id = d.site.id;
    $$("[data-approve]").forEach((b) => (b.onclick = () => {
      const f = d.approvals.find((x) => x.id === b.dataset.approve) || {};
      approveFlow(id, { title: "Approve this fix?", items: [{ change: f.change || f.title, note: f.tier === "L2" ? "(higher risk)" : "" }],
        run: async () => [(await api(`/fixes/${b.dataset.approve}/approve`, { body: {} })).id] });
    }));
    $$("[data-reject]").forEach((b) => (b.onclick = async () => {
      if (!(await confirmBox("Decline this fix?", "The agent will not apply it. The issue stays in the Fix center, so you can approve it again later.", "Decline"))) return;
      act(b, async () => { await api(`/fixes/${b.dataset.reject}/reject`, { body: {} }); toast("Declined"); viewSite(id, tab); });
    }));
    if ($("#autopilot2")) $("#autopilot2").onclick = (e) => act(e.target, async () => { const r = await api(`/sites/${id}/autopilot`, { body: {} }); toast(r.count ? `${r.count} fixes started or sent for approval` : "Nothing to fix automatically right now"); viewSite(id, tab); });
    if ($("#checknow")) $("#checknow").onclick = (e) => act(e.target, async () => { const c = await api(`/sites/${id}/check-now`, { body: {} }); toast(c.ok ? "All key pages OK" : "Problem: " + c.detail); viewSite(id, tab); });
    if ($("#cnf")) $("#cnf").onsubmit = (e) => { e.preventDefault(); const f = e.target; act(f.querySelector("button"), async () => {
      await api(`/sites/${id}/connect`, { body: { key: f.key.value.trim(), staging_url: f.staging_url.value.trim(), staging_key: f.staging_key.value.trim() } });
      toast("Connected. Running a full health check with the inside view…"); location.hash = "#/site/" + id; }); };
    if ($("#disc")) $("#disc").onclick = (e) => act(e.target, async () => { if (!(await confirmBox("Disconnect WordPress?", "The agent can no longer fix this site until you connect it again. The plugin stays installed on the site.", "Disconnect", true))) return; await api(`/sites/${id}/disconnect`, { body: {} }); viewSite(id, tab); });
    if ($("#sf")) {
      bindAutonomy();
      $$("#sf input[name=platform]").forEach((i) => (i.onchange = () => $$("#sf .plat").forEach((o) => o.classList.toggle("on", o.contains(i) && i.checked))));
      $("#sf").onsubmit = (e) => { e.preventDefault(); const f = e.target; act(f.querySelector("button"), async () => {
        await api(`/sites/${id}`, { method: "PATCH", body: { name: f.name.value, contact_email: f.contact_email.value.trim(), autonomy: f.autonomy.value, key_pages: f.key_pages.value.split("\n"),
          monitor_minutes: +f.monitor_minutes.value, scan_hours: +f.scan_hours.value, paused: f.paused.checked,
          ...(f.querySelector("input[name=platform]:checked") && f.querySelector("input[name=platform]:checked").value !== "auto" ? { platform: f.querySelector("input[name=platform]:checked").value } : {}),
          ...(f.check_mode ? { check_mode: f.check_mode.value } : {}) } }); toast("Saved"); route(); }); };
      $("#del").onclick = (e) => act(e.target, async () => { if (!(await confirmBox("Delete this site?", "This removes the site and all its health checks, fixes, receipts and reports from iSigma. Nothing on the website itself changes. This cannot be undone.", "Delete the site", true))) return; await api(`/sites/${id}`, { method: "DELETE" }); location.hash = "#/"; });
    }
  }

  // ---------------------------------------------------------------- reports
  async function reportsTab(d) {
    const s = d.site, el = $("#reps");
    const r = await api(`/sites/${s.id}/reports`);
    const sc = d.scan;
    el.innerHTML = `<div class="grid g-main">
      <div class="card"><h2>Latest health report <span class="pill blue" id="lastver"></span></h2>
        ${sc ? `<div class="row" style="margin:14px 0">${gbadge(sc.grades ? sc.grades.grade.letter : gradeOf(sc.score.overall), "lg")}<div><b style="font-size:20px">${sc.score.overall}/100</b>
          <div class="mut small">${new Date((sc.started || sc.created) * 1000).toLocaleString()} · ${sc.findings.filter((f) => f.severity !== "info").length} issues in 7 areas</div></div></div>
          <p class="mut small">A client-ready document with the iSigma logo: executive summary (issues by priority, who fixes what), grade per area, the issues to fix first,
          Core Web Vitals, the parameter checklist, every issue by area, the plugin list and the agent's recent work with receipts.</p>
          <div class="row"><a class="btn primary" href="${link(`/api/scans/${sc.id}/report.pdf?download=1`)}">⬇ Download PDF</a>
            <a class="btn" target="_blank" rel="noopener" href="${link(`/api/scans/${sc.id}/report.html`)}">Open in browser</a>
            <a class="btn" href="${link(`/api/scans/${sc.id}/report.html?download=1`)}">HTML file</a>
            <a class="btn" href="${link(`/api/scans/${sc.id}/report.csv`)}">Issues as CSV (Excel)</a></div>` : '<div class="empty">Run a health check first.</div>'}</div>
      <div class="card" id="verscard"><h2>Health report versions</h2><p class="mut small">Every health check creates the next version of the report (v1, v2, v3…). Download any version to compare progress.</p><div id="verslist"><span class="spin"></span></div></div>
      <div class="card"><h2>Monthly care report</h2><p class="mut small">What changed this month: grade trend, every fix with proof, updates and removals, uptime, incidents,
        speed trend and next steps. Created automatically on the 1st of each month${r.email_enabled ? " and emailed to the client" : ""}.</p>
        <form class="row" id="mf" style="margin:14px 0"><input type="month" name="month" value="${esc(r.current_month)}" style="max-width:190px">
          <button class="btn primary">Generate report</button></form>
        ${r.monthly.length ? `<table class="t"><thead><tr><th>Month</th><th>Grade</th><th>Fixes</th><th></th></tr></thead><tbody>
          ${r.monthly.map((m) => `<tr><td><b>${esc(m.month_label)}</b><div class="mut tiny">generated ${ago(m.generated)}${m.emailed_to ? " · emailed to " + esc(m.emailed_to) : ""}</div></td>
            <td>${m.grade ? gbadge(m.grade.letter, "sm") + " " + m.score : "–"}</td><td>${m.fixes}</td>
            <td style="text-align:right;white-space:nowrap"><a class="btn sm" href="${link(`/api/reports/${m.id}.pdf?download=1`)}">PDF</a>
              <a class="btn sm" target="_blank" rel="noopener" href="${link(`/api/reports/${m.id}.html`)}">View</a>
              ${r.email_enabled ? `<button class="btn sm" data-mail="${esc(m.id)}">Email</button>` : ""}</td></tr>`).join("")}</tbody></table>`
          : '<div class="empty">No monthly reports yet. Generate one for this month to see it.</div>'}</div></div>
      ${s.contact_email ? "" : `<p class="mut small" style="margin-top:14px">Add the client's email in <a href="#/site/${s.id}/settings">Settings</a> to email reports.</p>`}`;
    api(`/sites/${s.id}/report-versions`).then((v) => {
      const L = $("#verslist"); if (!L) return;
      if (v.versions.length && $("#lastver")) $("#lastver").textContent = "v" + v.versions[0].version;
      L.innerHTML = v.versions.length ? `<table class="t"><thead><tr><th>Version</th><th>Date</th><th>Grade</th><th>Issues</th><th></th></tr></thead><tbody>${v.versions.map((x, i) => {
        const prev = v.versions[i + 1], dl = prev && x.score != null && prev.score != null ? x.score - prev.score : null;
        return `<tr><td><b>v${x.version}</b>${i === 0 ? ' <span class="pill blue">latest</span>' : ""}</td><td class="small">${date(x.time)} ${time(x.time)}</td>
          <td>${gbadge(x.grade, "sm")} ${x.score ?? "–"} ${dl ? `<span class="small ${dl > 0 ? "c-good" : "c-bad"}">${dl > 0 ? "+" : ""}${dl}</span>` : ""}</td><td>${x.issues}</td>
          <td style="text-align:right;white-space:nowrap"><a class="btn sm" href="${link(`/api/scans/${x.id}/report.pdf?download=1`)}">PDF</a> <a class="btn sm" target="_blank" rel="noopener" href="${link(`/api/scans/${x.id}/report.html`)}">View</a></td></tr>`; }).join("")}</tbody></table>`
        : '<div class="empty">No finished health check yet.</div>';
    }).catch((e) => { const L = $("#verslist"); if (L) L.innerHTML = `<div class="notice bad">${esc(e.message)}</div>`; });
    $("#mf").onsubmit = (e) => { e.preventDefault(); act(e.target.querySelector("button"), async () => {
      await api(`/sites/${s.id}/reports/monthly`, { body: { month: e.target.month.value } }); toast("Monthly report ready"); reportsTab(d); }); };
    $$("[data-mail]").forEach((b) => (b.onclick = () => act(b, async () => { const x = await api(`/reports/${b.dataset.mail}/email`, { body: {} }); toast("Sent to " + x.to); reportsTab(d); })));
  }

  // ---------------------------------------------------------------- receipt
  async function viewFix(id) {
    const f = await api("/fixes/" + id);
    if (CUR_FIX_SITE !== f.site_id) { CUR_FIX_SITE = f.site_id; renderSide((location.hash || "#/").split("/")); }
    const done = !["running", "queued"].includes(f.status);
    const shot = (side) => f[side]?.browser?.screenshot_desktop;
    const t0 = f.timeline[0]?.t || f.created;
    const title = f.status === "verified" ? f.change + " — verified" : f.status === "rolled_back" ? f.change + " — blocked and rolled back" : f.status === "awaiting_approval" ? "Waiting for your approval: " + f.change : f.change;
    view().innerHTML = `<div class="row between no-print" style="margin-bottom:16px"><a href="#/site/${f.site_id}">← Back to dashboard</a><div class="row"><button class="btn sm" onclick="window.print()">Download PDF</button></div></div>
      <div class="card"><div class="row"><span class="mut">Fix receipt ${esc(f.receipt_no)} · ${esc(f.site?.name)}</span>${statusPill(f.status)}${!done ? '<span class="spin"></span>' : ""}</div>
        <h1 style="margin-top:12px">${esc(title)}</h1>
        <div class="facts"><div><div class="label">Problem</div><b>${esc(f.title)}</b></div><div><div class="label">Started</div><b>${f.started ? date(f.started) + ", " + time(f.started) : "–"}</b></div>
          <div><div class="label">Took</div><b>${f.duration ? (f.duration < 90 ? f.duration + " s" : Math.round(f.duration / 60) + " min") : "–"}</b></div>
          <div><div class="label">Action needed from you</div><b class="${f.status === "awaiting_approval" ? "c-mid" : f.status === "failed" ? "c-bad" : "c-good"}">${f.status === "awaiting_approval" ? "Approve or decline" : f.status === "failed" ? "Review" : "None"}</b></div></div>
        <div class="card" style="margin-top:18px;background:var(--blue-ll);box-shadow:none">${fixProgress(f)}</div>
        ${f.status === "awaiting_approval" ? `<div class="row" style="margin-top:18px"><button class="btn primary" data-approve="${f.id}">Approve and run</button><button class="btn" data-reject="${f.id}">Decline</button><span class="mut small">${esc(f.reason)}</span></div>` : ""}</div>
      <div class="grid g-main" style="margin-top:16px">
        <div class="card"><h2>What happened</h2><div class="timeline" style="margin-top:18px">${f.timeline.map((s) => `<div class="tl ${esc(s.kind)}"><div class="tm">${time(s.t)} <span class="tiny">+${Math.round(s.t - t0)}s</span></div><b>${esc(s.title)}</b><p>${esc(s.detail)}</p></div>`).join("") || '<p class="mut">Not started yet.</p>'}</div>
          ${f.diagnosis ? `<div class="notice warn"><b>Diagnosis${f.diagnosis.source === "claude" ? " (Claude)" : ""}:</b> ${esc(f.diagnosis.text)}</div>` : ""}</div>
        <div class="stack">
          ${shot("before") || shot("after") ? `<div class="card"><h2>Before and after</h2><div class="grid g2" style="margin-top:14px">
            ${shot("before") ? `<div class="shot"><img src="${esc(shot("before"))}" alt="Before"><div class="cap"><b>Before</b></div></div>` : "<div></div>"}
            ${shot("after") ? `<div class="shot"><img src="${esc(shot("after"))}" alt="After"><div class="cap"><b>After</b></div></div>` : ""}</div></div>` : ""}
          <div class="card"><h2>Checks before keeping the change</h2><div style="margin-top:8px">${(f.checks || []).map((c) => `<div class="checkrow"><span>${esc(c.name)}</span>${pill(c.ok ? "green" : "red", c.result)}</div>`).join("") || '<p class="mut">Checks appear once the change is applied.</p>'}</div></div>
        </div></div>
      <div class="card" style="margin-top:16px"><div class="grid g3"><div><div class="label">What changed</div><p>${esc(f.result?.message || f.change)}</p></div>
        <div><div class="label">Undo point</div><p>${f.restore_point ? `Restore point <code>${esc(f.restore_point)}</code> is kept on the site. Restore it here or in WordPress → Settings → iSigma Connector.` : "No restore point (nothing was changed, or the change needs none)."}</p>
          ${f.restore_point && f.status === "verified" ? `<button class="btn sm" id="undo">Undo this change</button>` : ""}</div>
        <div><div class="label">Policy</div><p>Risk tier ${esc(f.tier)} · triggered by ${esc(f.trigger)}${f.approved_by ? " · approved by " + esc(f.approved_by) : ""}. ${esc(f.reason || "")}</p></div></div></div>
      <div class="row between small mut" style="margin-top:14px"><span>Fixed by the iSigma agent</span><span>Every step is logged</span></div>`;
    $$("[data-approve]").forEach((b) => (b.onclick = () => approveFlow(f.site_id, { title: "Approve this fix?", items: [{ change: f.change }],
      run: async () => [(await api(`/fixes/${b.dataset.approve}/approve`, { body: {} })).id], after: () => viewFix(id) })));
    $$("[data-reject]").forEach((b) => (b.onclick = () => act(b, async () => { await api(`/fixes/${b.dataset.reject}/reject`, { body: {} }); viewFix(id); })));
    if ($("#undo")) $("#undo").onclick = (e) => act(e.target, async () => { if (!(await confirmBox("Undo this change?", "The site goes back to the restore point taken just before this fix. Your key pages are checked again afterwards.", "Undo the change", true))) return; await api(`/fixes/${id}/undo`, { body: {} }); toast("Restored"); viewFix(id); });
    if (!done) POLL = setTimeout(() => { if (location.hash === "#/fix/" + id) viewFix(id); }, 1200);
  }

  // ---------------------------------------------------------------- chat
  function renderChatFab(siteId) {
    const root = $("#chat-root");
    if (!siteId) { root.innerHTML = ""; return; }
    if (CHAT.siteId !== siteId) { CHAT = { open: CHAT.open, msgs: [], siteId, busy: false }; }
    if (!CHAT.open) { root.innerHTML = `<button class="btn primary chat-fab">✦ Ask the agent</button>`; $(".chat-fab").onclick = () => { CHAT.open = true; renderChatFab(siteId); }; return; }
    const sugg = ["What's wrong with my site?", "Why is it slow on phones?", "Is anything broken in the design?", "Fix all safe issues"];
    root.innerHTML = `<div class="chat" role="dialog" aria-label="Agent chat"><header><div><b>iSigma agent</b><div class="tiny mut">${H.ai?.enabled ? "Claude · tools and policy-checked fixes" : "Built-in engine · add ANTHROPIC_API_KEY for Claude"}</div></div><button class="btn sm" id="cx" aria-label="Close">✕</button></header>
      <div class="msgs" id="msgs">${CHAT.msgs.length ? "" : `<div class="msg a">Hi! I watch this site and fix what your policy allows. Ask me anything about its health, or tell me what to fix.</div>`}
        ${CHAT.msgs.map((m) => `<div class="msg ${m.role === "user" ? "u" : "a"}">${esc(m.content)}${m.actions?.length ? `<span class="act">${m.actions.map((a) => "⚙ " + esc(a.tool)).join(" · ")}</span>` : ""}</div>`).join("")}
        ${CHAT.busy ? '<div class="msg a"><span class="spin"></span></div>' : ""}</div>
      ${CHAT.msgs.length ? "" : `<div class="sugg">${sugg.map((s) => `<button>${esc(s)}</button>`).join("")}</div>`}
      <form id="chf"><input type="text" name="q" placeholder="Ask or give an instruction…" autocomplete="off" ${CHAT.busy ? "disabled" : ""}><button class="btn primary" ${CHAT.busy ? "disabled" : ""}>Send</button></form></div>`;
    $("#msgs").scrollTop = 1e6;
    $("#cx").onclick = () => { CHAT.open = false; renderChatFab(siteId); };
    $$(".sugg button").forEach((b) => (b.onclick = () => send(b.textContent)));
    $("#chf").onsubmit = (e) => { e.preventDefault(); const q = e.target.q.value.trim(); if (q) send(q); };
    if (!CHAT.busy) $("#chf input").focus();
    async function send(q) {
      CHAT.msgs.push({ role: "user", content: q }); CHAT.busy = true; renderChatFab(siteId);
      try {
        const r = await api(`/sites/${siteId}/chat`, { body: { question: q, history: CHAT.msgs.slice(0, -1).map(({ role, content }) => ({ role, content })) } });
        CHAT.msgs.push({ role: "assistant", content: r.answer, actions: r.actions });
        if (r.actions?.some((a) => ["request_fix", "fix_all_safe", "start_scan"].includes(a.tool))) setTimeout(route, 800);
      } catch (e) { CHAT.msgs.push({ role: "assistant", content: "Sorry: " + e.message }); }
      CHAT.busy = false; renderChatFab(siteId);
    }
  }

  route();
})();
