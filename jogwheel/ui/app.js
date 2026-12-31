"use strict";
/* JogWheel UI: plain JavaScript, no build step, no libraries. */

const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const TOKEN = $("meta[name=token]").content;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function api(path, body) {
  const res = await fetch("/api/" + path, {
    method: body ? "POST" : "GET",
    headers: { "X-JW-Token": TOKEN, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}
async function poll(id, onTick) {
  for (;;) {
    const j = await api("jobs/" + id);
    onTick && onTick(j);
    if (j.status === "done") return j.result;
    if (j.status === "error") throw new Error(j.error);
    if (j.status === "cancelled") throw new Error("Cancelled.");
    await sleep(400);
  }
}
let toastTimer;
function toast(msg, ok = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = ok ? "ok" : "";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.textContent = ""; t.className = ""; }, 4500);
}
const fmtBytes = (b) => (b > 2 ** 30 ? (b / 2 ** 30).toFixed(1) + " GB" : Math.round(b / 2 ** 20) + " MB");

/* ------------------------------------------------------------ state */
let state = null;
const ss = { phase: "pick", folder: "", view: null, progress: null, drives: null, job: null, ready: false,
  exp: { format: "m3u8", destPick: "", dest: "", copy: true, name: "", busy: false, progress: null, result: null } };
const find = { q: "", data: null };
const drops = { registry: null, activeId: null, catalog: null, catalogs: {}, loading: false, filter: "", dest: "", jobs: {}, downloaded: new Set(), files: {} };
let updateChecked = false;
let pendingScrollPlayKey = "";
const navHistory = [];

/* ------------------------------------------------------------ pieces */
const wheel = (cls = "") => `<svg class="wheel ${cls}" viewBox="0 0 200 200" role="img" aria-label="Jog wheel"><g class="platter">
<circle cx="100" cy="100" r="97" fill="#0A1A25" stroke="#2B5166" stroke-width="2"/>
${[89, 81, 73, 65, 57, 49].map((r) => `<circle cx="100" cy="100" r="${r}" fill="none" stroke="#1D4155" stroke-width="1.3"/>`).join("")}
<circle cx="100" cy="100" r="38" fill="#F5B63A"/><circle cx="100" cy="100" r="30" fill="none" stroke="#C98F1E" stroke-width="1.2"/>
<circle cx="100" cy="100" r="5" fill="#0D2230"/><circle cx="100" cy="16" r="5.5" fill="#F5B63A"/></g></svg>`;
const brandMark = `<svg viewBox="0 0 200 200" aria-hidden="true"><circle cx="100" cy="100" r="96" fill="#0A1A25" stroke="#2B5166" stroke-width="6"/><circle cx="100" cy="100" r="46" fill="#F5B63A"/><circle cx="100" cy="100" r="9" fill="#0D2230"/><circle cx="100" cy="22" r="11" fill="#F5B63A"/></svg>`;

const ICONS = {
  home: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20h14V9.5"/><path d="M9.5 20v-6h5v6"/></svg>`,
  setsorter: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="4" y1="6" x2="14" y2="6"/><line x1="4" y1="12" x2="11" y2="12"/><line x1="4" y1="18" x2="14" y2="18"/><polyline points="16 9 19 6 22 9"/><line x1="19" y1="6" x2="19" y2="18"/></svg>`,
  library: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/><path d="M12 3a9 9 0 0 1 6.36 2.64"/></svg>`,
  musiclog: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="3" width="16" height="18" rx="2"/><line x1="8" y1="8" x2="16" y2="8"/><line x1="8" y1="12" x2="16" y2="12"/><line x1="8" y1="16" x2="12" y2="16"/></svg>`,
  find: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><line x1="20" y1="20" x2="16.2" y2="16.2"/><path d="M9 12V8.5l4-1V11"/></svg>`,
  settings: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="4" y1="7" x2="20" y2="7"/><circle cx="9" cy="7" r="2.5" fill="var(--deep)"/><line x1="4" y1="17" x2="20" y2="17"/><circle cx="15" cy="17" r="2.5" fill="var(--deep)"/></svg>`,
  pin: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><line x1="9" y1="4" x2="9" y2="20"/></svg>`,
  folder: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>`,
  play: `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>`,
  download: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v11"/><polyline points="7 11 12 16 17 11"/><path d="M5 20h14"/></svg>`
};
const ico = (name, size = 18) => `<span class="jw-ico" style="width:${size}px;height:${size}px">${ICONS[name] || ""}</span>`;
let railPinned = localStorage.getItem("jw_rail_pinned") === "1";

const NAV = [["home", "Home"], ["setsorter", "SetSorter"], ["library", "Library"], ["musiclog", "Music log", "Soon"], ["find", "Find music"], ["settings", "Settings"]];
const lib = { tab: "sets", sets: null, tracks: null, q: "", picked: new Set() };
const player = { path: "", url: "", key: "", badge: "", title: "", origin: "", originChannel: "" };
const SHARED_CSS = `<style>
  .jw-ico{display:inline-flex;align-items:center;justify-content:center;color:var(--amber);flex-shrink:0}
  .jw-ico svg{width:100%;height:100%}
  .jw-title-ico{display:inline-flex;align-items:center;gap:10px}
  .jw-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:14px;margin-top:14px}
  .jw-card{background:#0D2230;border:1px solid #1D4155;border-radius:14px;padding:18px 20px;display:flex;flex-direction:column;justify-content:space-between;gap:12px;transition:border-color .15s,transform .15s;text-decoration:none;color:inherit}
  .jw-card:hover{border-color:#2B5166;transform:translateY(-1px)}
  .jw-card.accent{border-color:rgba(245,182,58,.35);background:linear-gradient(160deg,#10293A 0%,#0B1D29 100%)}
  .jw-card.accent:hover{border-color:var(--amber)}
  .jw-head{display:flex;align-items:center;justify-content:space-between;gap:8px}
  .jw-head h2,.jw-head h3{margin:0}
  .jw-bar{background:#0D2230;border:1px solid #1D4155;border-radius:14px;padding:14px 16px;margin-top:12px}
  .jw-deck{background:linear-gradient(160deg,#112B3D 0%,#091822 100%);border:1px solid rgba(245,182,58,.45);border-radius:16px;padding:14px 18px;display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:16px;margin:14px 0;box-shadow:0 12px 28px rgba(4,12,18,.4)}
  .jw-platter{width:52px;height:52px;position:relative;flex-shrink:0}
  .jw-platter svg{width:52px;height:52px;display:block}
  .jw-platter.spin svg{animation:jwSpin 2.6s linear infinite}
  @keyframes jwSpin{to{transform:rotate(360deg)}}
  .jw-eq{display:inline-flex;align-items:flex-end;gap:2.5px;height:14px;margin-left:8px;vertical-align:middle}
  .jw-eq i{display:block;width:3px;height:4px;background:var(--amber);border-radius:2px;transition:height .15s}
  .jw-deck.playing .jw-eq i:nth-child(1){animation:jwEq .55s ease-in-out infinite alternate}
  .jw-deck.playing .jw-eq i:nth-child(2){animation:jwEq .42s ease-in-out .15s infinite alternate}
  .jw-deck.playing .jw-eq i:nth-child(3){animation:jwEq .62s ease-in-out .05s infinite alternate}
  .jw-deck.playing .jw-eq i:nth-child(4){animation:jwEq .48s ease-in-out .22s infinite alternate}
  @keyframes jwEq{from{height:3px}to{height:14px}}
  .jw-scrub{width:100%;height:7px;background:#08141D;border:1px solid #1D4155;border-radius:99px;cursor:pointer;position:relative;overflow:hidden;margin-top:8px}
  .jw-scrub-fill{height:100%;width:0%;background:linear-gradient(90deg,#D99824,#F5B63A);border-radius:99px;pointer-events:none}
  .jw-deck-meta{display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:12px;color:var(--mist);margin-top:5px}
  .jw-deck-btns{display:flex;align-items:center;gap:8px}
  @media(max-width:640px){.jw-deck{grid-template-columns:1fr;gap:12px}}
  .jw-float-stack{position:fixed;right:18px;bottom:18px;z-index:45;display:flex;flex-direction:column;gap:10px;width:min(380px,calc(100vw - 32px));pointer-events:none}
  .jw-float-card{pointer-events:auto;box-sizing:border-box;overflow:hidden;background:linear-gradient(160deg,#112B3D 0%,#091822 100%);border:1px solid rgba(245,182,58,.48);border-radius:14px;padding:12px 14px;box-shadow:0 14px 32px rgba(4,12,18,.55)}
  .jw-float-card .bar{width:100%;max-width:100%}
  .jw-float-deck{display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:12px}
  .jw-float-deck .jw-platter,.jw-float-deck .jw-platter svg{width:40px;height:40px}
  tr.jw-row-playing td{background:rgba(245,182,58,.11)}
  tr.jw-row-playing td:first-child{box-shadow:inset 3px 0 0 var(--amber)}
  .jw-top-back{position:fixed;top:14px;left:76px;z-index:44;display:inline-flex;align-items:center;gap:6px;background:rgba(13,34,48,.94);backdrop-filter:blur(6px);border:1px solid #2B5166;border-radius:999px;padding:6px 13px;box-shadow:0 8px 22px rgba(4,12,18,.45);transition:opacity .15s,transform .15s}
  .shell.pinned ~ .jw-top-back,.jw-top-back.rail-pinned{left:226px}
  @media(max-width:640px){.jw-top-back,.jw-top-back.rail-pinned{left:14px;top:auto;bottom:18px}}
</style>`;
const fmtTime = (sec) => {
  if (!Number.isFinite(sec) || sec < 0) return "00:00";
  const m = Math.floor(sec / 60), s = Math.floor(sec % 60);
  return String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
};
function currentRoute() {
  return (location.hash || "#/home").replace(/^#\//, "").split("?")[0] || "home";
}
function currentScreen() {
  const r = currentRoute();
  return r === "find" && drops.activeId ? "find:" + drops.activeId : r;
}
function playerSrc() {
  return player.url || (player.path ? `/api/audio?t=${encodeURIComponent(TOKEN)}&path=${encodeURIComponent(player.path)}` : "");
}
function deckInnerHtml(floating = false) {
  const au = document.getElementById("jw-audio");
  const playing = au ? (!au.paused && !au.ended) : true;
  const pct = au && au.duration > 0 ? Math.min(100, (au.currentTime / au.duration) * 100) : 0;
  const curTxt = au ? fmtTime(au.currentTime) : "00:00";
  const durTxt = au && Number.isFinite(au.duration) ? fmtTime(au.duration) : "--:--";
  return `<div class="jw-platter ${playing ? "spin" : ""}" id="jw-platter">${brandMark}</div>
    <div style="min-width:0">
      <div style="display:flex;align-items:center;gap:6px;min-width:0">
        <b style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:${floating ? "13px" : "inherit"}">${esc(player.title)}</b>
        ${player.badge && !floating ? `<span class="tag" style="flex-shrink:0">${esc(player.badge)}</span>` : ""}
        <span class="jw-eq" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
      </div>
      <div class="jw-scrub" id="jw-scrub" role="slider" aria-label="Seek" tabindex="0"><div class="jw-scrub-fill" id="jw-scrub-fill" style="width:${pct}%"></div></div>
      <div class="jw-deck-meta"><span class="num" id="jw-cur">${curTxt}</span><span class="num" id="jw-dur">${durTxt}</span></div>
    </div>
    <div class="jw-deck-btns">
      ${floating && player.origin ? `<button class="btn ghost small" type="button" data-act="jump-player-origin" title="Back to track list" style="padding:5px 8px">Back</button>` : ""}
      <button class="btn small" type="button" data-act="toggle-audio" id="jw-playbtn" style="${floating ? "padding:5px 10px" : ""}">${playing ? "Pause" : "Play"}</button>
      <button class="btn ghost small" type="button" data-act="stop-preview" style="${floating ? "padding:5px 8px" : ""}">Close</button>
    </div>`;
}
function playerHtml() {
  if (!playerSrc() || currentScreen() !== player.origin) return "";
  const au = document.getElementById("jw-audio");
  const playing = au ? (!au.paused && !au.ended) : true;
  return `<div class="jw-deck ${playing ? "playing" : ""}" id="jw-deck">${deckInnerHtml(false)}</div>`;
}
function ensureAudioEl() {
  let au = document.getElementById("jw-audio");
  if (au) return au;
  au = document.createElement("audio");
  au.id = "jw-audio";
  au.preload = "metadata";
  au.style.display = "none";
  const syncState = () => {
    const on = !au.paused && !au.ended;
    const deck = document.getElementById("jw-deck");
    const plat = document.getElementById("jw-platter");
    const btn = document.getElementById("jw-playbtn");
    if (deck) deck.classList.toggle("playing", on);
    if (plat) plat.classList.toggle("spin", on);
    if (btn) btn.textContent = on ? "Pause" : "Play";
  };
  au.addEventListener("loadedmetadata", () => {
    const dur = document.getElementById("jw-dur");
    if (dur) dur.textContent = fmtTime(au.duration);
  });
  au.addEventListener("timeupdate", () => {
    const cur = document.getElementById("jw-cur");
    const dur = document.getElementById("jw-dur");
    const fill = document.getElementById("jw-scrub-fill");
    if (cur) cur.textContent = fmtTime(au.currentTime);
    if (dur && Number.isFinite(au.duration)) dur.textContent = fmtTime(au.duration);
    if (fill && au.duration > 0) fill.style.width = Math.min(100, (au.currentTime / au.duration) * 100) + "%";
  });
  au.addEventListener("play", syncState);
  au.addEventListener("pause", syncState);
  au.addEventListener("ended", syncState);
  au.addEventListener("error", () => {
    if (au.dataset.activeSrc) toast("Could not play this audio file.");
    syncState();
  });
  document.body.appendChild(au);
  return au;
}
function renderFloatingHost() {
  let host = document.getElementById("jw-float-host");
  if (!host) {
    host = document.createElement("div");
    host.id = "jw-float-host";
    host.className = "jw-float-stack";
    document.body.appendChild(host);
  }
  const route = currentRoute();
  const src = playerSrc();
  const showFloatPlayer = Boolean(src) && route !== "welcome" && currentScreen() !== player.origin;
  const au = document.getElementById("jw-audio");
  const playing = au ? (!au.paused && !au.ended) : true;
  const deckHtml = showFloatPlayer
    ? `<div class="jw-float-card jw-float-deck jw-deck ${playing ? "playing" : ""}" id="jw-deck" style="margin:0">${deckInnerHtml(true)}</div>`
    : "";
  const active = Object.values(drops.jobs).filter((j) => j.status === "running");
  const activeCid = active[0]?.channelId || "";
  const showFloatDl = active.length > 0 && route !== "welcome" && currentScreen() !== "find:" + activeCid;
  let dlHtml = "";
  if (showFloatDl) {
    const avg = Math.round(active.reduce((s, j) => s + j.pct, 0) / active.length);
    const label = active.length === 1
      ? `${dropStageLabel(active[0])} · ${esc(active[0].title || "Track")} (${avg}%)`
      : `Downloading ${active.length} tracks (${avg}% overall)`;
    dlHtml = `<div class="jw-float-card" id="dl-float">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px">
        <span class="fine" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--ice)">${label}</span>
        ${activeCid ? `<button class="btn ghost small" type="button" data-act="jump-dl-channel" data-cid="${esc(activeCid)}" style="padding:3px 8px;flex-shrink:0">Open</button>` : ""}
      </div>
      <div class="bar" style="margin:0"><i style="width:${Math.max(8, avg)}%"></i></div>
    </div>`;
  }
  host.innerHTML = deckHtml + dlHtml;
  updateTopBackButton();
}
function updateTopBackButton() {
  let btnWrap = document.getElementById("jw-top-back");
  const route = currentRoute();
  if (route === "welcome") {
    if (btnWrap) btnWrap.remove();
    return;
  }
  const hdr = document.querySelector("main.page > header");
  const scrolledPast = hdr ? hdr.getBoundingClientRect().bottom < 0 : window.scrollY > 140;
  const inChannel = route === "find" && Boolean(drops.activeId);
  if (!scrolledPast) {
    if (btnWrap) btnWrap.remove();
    return;
  }
  if (!btnWrap) {
    btnWrap = document.createElement("div");
    btnWrap.id = "jw-top-back";
    document.body.appendChild(btnWrap);
  }
  btnWrap.className = "jw-top-back" + (railPinned ? " rail-pinned" : "");
  const backAct = inChannel ? "drop-back" : "nav-back";
  const backLabel = inChannel ? "← Back to Find music" : "← Back";
  btnWrap.innerHTML = `<button class="btn ghost small" type="button" data-act="${backAct}" style="border:0;padding:2px 4px">${backLabel}</button><span style="color:#2B5166">|</span><button class="btn ghost small" type="button" data-act="scroll-top" title="Scroll to top" style="border:0;padding:2px 4px">Top</button>`;
}
function wireAudioDeck() {
  const au = ensureAudioEl();
  const nextSrc = playerSrc();
  if (!nextSrc) {
    if (au.dataset.activeSrc) {
      au.pause();
      au.removeAttribute("src");
      au.load();
      delete au.dataset.activeSrc;
    }
  } else if (au.dataset.activeSrc !== nextSrc) {
    au.dataset.activeSrc = nextSrc;
    au.src = nextSrc;
    au.play().catch(() => {});
  }
  renderFloatingHost();
  const scrub = document.getElementById("jw-scrub");
  if (scrub && !scrub.dataset.wired) {
    scrub.dataset.wired = "1";
    scrub.addEventListener("click", (e) => {
      if (!au.duration) return;
      const r = scrub.getBoundingClientRect();
      au.currentTime = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * au.duration;
    });
  }
}
function shell(active, inner) {
  const dj = state.profile.dj_name;
  return `${SHARED_CSS}<div class="shell ${railPinned ? "pinned" : ""}"><nav class="rail" aria-label="Main">
    <div class="rail-top"><div class="brand">${brandMark}<span>JogWheel</span></div><button class="rail-pin" type="button" data-act="toggle-rail" title="${railPinned ? "Auto-hide sidebar" : "Pin sidebar open"}" aria-label="${railPinned ? "Auto-hide sidebar" : "Pin sidebar open"}">${ICONS.pin}</button></div>
    ${NAV.map(([id, label, tag]) => `<a class="nav ${id === active ? "on" : ""}" href="#/${id}" title="${esc(label)}"><span class="nav-ico">${ICONS[id] || ""}</span><span class="nav-lbl">${label}</span>${tag ? `<span class="tag">${tag}</span>` : ""}</a>`).join("")}
    <div class="foot">${dj ? esc(dj) + "<br>" : ""}v${esc(state.version)}</div></nav>
    <main class="page">${inner}</main></div>`;
}

/* ------------------------------------------------------------ pages */
const COUNTRIES = ["South Africa", "Lesotho", "Botswana", "Eswatini", "Namibia", "Zimbabwe", "Mozambique", "Zambia", "Nigeria", "Kenya", "Ghana", "Tanzania", "United Kingdom", "United States"];

async function pageWelcome() {
  const p = state.profile;
  return `<div class="welcome">${wheel()}
    <form data-form="welcome">
      <div><h1>JogWheel</h1><p class="muted" style="margin-top:10px">Build sets that flow, keep honest play logs, and find music the right way.</p></div>
      <label class="field"><span>Your DJ name</span><input type="text" id="dj" value="${esc(p.dj_name)}" autocomplete="off" required></label>
      <label class="field"><span>City</span><input type="text" id="city" value="${esc(p.city)}" placeholder="Maseru"></label>
      <label class="field"><span>Country</span><input type="text" id="country" list="countries" value="${esc(p.country)}" placeholder="Lesotho"></label>
      <datalist id="countries">${COUNTRIES.map((c) => `<option value="${c}">`).join("")}</datalist>
      <button class="btn" type="submit">Start mixing</button>
    </form></div>`;
}

async function pageHome() {
  if (!updateChecked) {
    updateChecked = true;
    api("update/check").then((i) => { state.update = i; if (i.newer && location.hash === "#/home") render(); }).catch(() => {});
  }
  const now = new Date(), h = now.getHours(), mo = now.getMonth() + 1, dy = now.getDate();
  const festive = (mo === 12 && (dy === 24 || dy === 25))
    ? { g: "Happy holidays", sub: "Keeping the decks warm this festive season." }
    : (mo === 12 && dy === 31)
      ? { g: "Happy New Year's Eve", sub: `One last set for ${now.getFullYear()}.` }
      : (mo === 1 && dy === 1)
        ? { g: "Happy New Year", sub: `First set of ${now.getFullYear()} — let's make it count.` }
        : null;
  const greet = festive ? festive.g : (h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening");
  const p = state.profile, where = [p.city, p.country].filter(Boolean).join(", ");
  return `<header><h1>${greet}${p.dj_name ? ", " + esc(p.dj_name) : ""}</h1>${festive ? `<p class="muted" style="margin-top:6px">${esc(festive.sub)}</p>` : ""}${where ? `<p class="muted" style="margin-top:${festive ? 4 : 8}px">${esc(where)}</p>` : ""}</header>
    ${(() => {
      try {
        if (!state.donate_url) return "";
        if (localStorage.getItem("jw_donate_hide") === "1") return "";
        const snooze = Number(localStorage.getItem("jw_donate_later") || 0);
        if (snooze && Date.now() < snooze) return "";
        const opens = Number(localStorage.getItem("jw_opens") || 0) + 1;
        localStorage.setItem("jw_opens", String(opens));
        if (opens < 10) return "";
        return `<div class="jw-card" style="margin:14px 0 0;padding:12px 16px;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
          <div style="min-width:200px;flex:1"><b style="font-size:14px">Enjoying JogWheel?</b><div class="fine" style="margin-top:2px">JogWheel is free for working DJs. A coffee helps keep updates and bug fixes coming.</div></div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
            <a class="btn small" href="${esc(state.donate_url)}" target="_blank" rel="noopener noreferrer">Buy me a coffee</a>
            <button class="btn ghost small" data-act="donate-later">Later</button>
            <button class="btn ghost small" data-act="donate-hide">Hide</button>
          </div>
        </div>`;
      } catch (e) { return ""; }
    })()}
    <section class="hero"><div><h2 class="jw-title-ico">${ico("setsorter", 22)}<span>SetSorter</span></h2>
      <p class="muted">Pick a folder of tracks. SetSorter orders them so keys, tempos and energy flow, sets aside anything that clashes, and exports the set to your USB.</p>
      <a class="btn" href="#/setsorter">Build a set</a></div>${wheel()}</section>
    <div class="jw-grid">
      <a class="jw-card accent" href="#/find">
        <div><div class="jw-head"><h3 class="jw-title-ico">${ico("find", 17)}<span>Find music</span></h3><span class="tag" style="color:var(--amber);border-color:rgba(245,182,58,.4)">Channels & Stores</span></div>
        <p class="muted" style="margin-top:8px">Download exclusives from approved channels, or search Bandcamp, Beatport, Traxsource, and DJ pools.</p></div>
        <span class="fine" style="color:var(--amber)">Browse music →</span>
      </a>
      <a class="jw-card" href="#/library">
        <div><div class="jw-head"><h3 class="jw-title-ico">${ico("library", 17)}<span>Library</span></h3><span class="tag">Sets & Tracks</span></div>
        <p class="muted" style="margin-top:8px">Reload saved sets, audition tracks in the browser, or build a new set from previously analysed music.</p></div>
        <span class="fine">Open library →</span>
      </a>
      <a class="jw-card" href="#/musiclog">
        <div><div class="jw-head"><h3 class="jw-title-ico">${ico("musiclog", 17)}<span>Music log</span></h3><span class="tag">Coming soon</span></div>
        <p class="muted" style="margin-top:8px">Turn what you played into a gig report from your USB history.</p></div>
        <span class="fine">Learn more →</span>
      </a>
      <a class="jw-card" href="#/settings">
        <div><div class="jw-head"><h3 class="jw-title-ico">${ico("settings", 17)}<span>Settings & updates</span></h3>${state.update?.newer ? `<span class="tag amber">Update ${esc(state.update.latest)}</span>` : `<span class="tag">v${esc(state.version)}</span>`}</div>
        <p class="muted" style="margin-top:8px">Manage your DJ profile, default folders, mixing preferences, and debug logs.</p></div>
        <span class="fine">Configure →</span>
      </a>
    </div>`;
}

async function pageMusicLog() {
  return `<header><h1>Music log</h1><p class="muted" style="margin-top:8px">USB play history and gig reports</p></header>
    <div class="jw-card accent" style="margin-top:16px">
      <div class="jw-head"><h2>Planned for an upcoming release</h2><span class="tag" style="color:var(--amber);border-color:rgba(245,182,58,.4)">Coming soon</span></div>
      <p class="muted" style="margin:0;max-width:64ch">Plug in the USB you played from and JogWheel will read your play history from rekordbox and Engine DJ, let you confirm which tracks you played at each gig, and build a report you can keep or hand to a licensing body.</p>
      <div><a class="btn" href="#/setsorter">Go to SetSorter</a></div>
    </div>`;
}

/* ---- SetSorter */
async function pageSetsorter() {
  if (ss.phase === "pick" && !ss.fresh) {
    try { const v = await api("setsorter/view"); if (v.rows.length) { ss.view = v; ss.phase = "result"; await loadDrives(); } } catch (e) { /* nothing yet */ }
  }
  if (ss.phase === "working") {
    return `<h1>SetSorter</h1><div class="working">${wheel("working")}<div id="workinfo">${workInfoHtml(ss.job)}</div></div>`;
  }
  if (ss.phase === "result") return resultHtml();
  const folder = ss.folder || state.profile.last_folder || "";
  const queue = Array.isArray(ss.queue) ? ss.queue : [];
  const splitPath = (fp) => {
    const parts = String(fp).split(/[\\/]/).filter(Boolean);
    return { name: parts.length ? parts[parts.length - 1] : String(fp), dir: parts.length > 1 ? parts[parts.length - 2] : "" };
  };
  const queueHtml = queue.length
    ? `<div class="ss-queue">
        <div class="ss-queue-head">
          <b>Selected tracks (${queue.length})</b>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            <button class="btn ghost small" data-act="browse-tracks">Add more</button>
            <button class="btn ghost small" data-act="ss-clear-queue">Clear all</button>
          </div>
        </div>
        <div class="ss-qlist">${queue.map((fp, i) => {
          const info = splitPath(fp);
          return `<div class="ss-qrow" title="${esc(fp)}"><span class="ss-qname">${esc(info.name)}</span>${info.dir ? `<span class="ss-qdir">${esc(info.dir)}</span>` : ""}<button type="button" data-act="ss-rm-queue" data-idx="${i}" aria-label="Remove ${esc(info.name)}">x</button></div>`;
        }).join("")}</div>
      </div>`
    : "";
  return `<header><h1>SetSorter</h1><p class="muted" style="margin-top:8px">Add tracks from any folder. Order does not matter—JogWheel analyses key, BPM, and energy and builds a smooth harmonic flow.</p></header>
    <div class="jw-card accent" style="margin-top:16px">
      <div class="jw-head"><h2>Pick your tracks</h2><span class="tag" style="color:var(--amber);border-color:rgba(245,182,58,.4)">Harmonic & BPM Engine</span></div>
      <div class="ss-steps">
        <div class="ss-step"><b>1. Add tracks or folders</b><span>Pick individual songs or whole folders across as many directories as you like.</span></div>
        <div class="ss-step"><b>2. Order does not matter</b><span>Drop them in any order. You can still pin or drag tracks afterwards.</span></div>
        <div class="ss-step"><b>3. Build your set</b><span>Missing key and BPM tags are estimated from the audio automatically.</span></div>
      </div>
      <div class="ss-drop" id="ss-drop">
        <p>Drag audio files here (in desktop mode), or browse folders and pick individual tracks.</p>
        <div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap">
          <button class="btn" data-act="browse-tracks">Add tracks</button>
        </div>
      </div>
      ${queueHtml}
      <div style="margin-top:14px">
        <label class="fine" for="folder" style="display:block;margin-bottom:6px">Or enter a single folder path</label>
        <div class="pathrow"><input type="text" id="folder" data-bind="ss.folder" value="${esc(folder)}" placeholder="/home/you/Music/Friday" aria-label="Track folder"></div>
      </div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:12px">
        <button class="btn" data-act="analyse">${queue.length ? `Build my set (${queue.length})` : "Build my set"}</button>
        <a class="btn ghost" href="#/library">Open saved set</a>
      </div>
      <p class="fine" style="margin:0">Key and BPM come from your file tags when they exist. Anything missing is worked out from the audio, which takes a while on older laptops the first time.</p>
    </div>`;
}

const ARCS = [["up", "Low to high"], ["down", "High to low"], ["mountain", "Peak in the middle"]];

const HARM_GROUPS = [
  ["Close", [["perfect", "Perfect Mix"], ["minus1", "-1 Mix"], ["plus1", "+1 Mix"]]],
  ["Direction", [["energy_boost", "Energy Boost"], ["scale_change", "Scale Change"], ["diagonal", "Diagonal Mix"]]],
  ["Special", [["jaws_mix", "Jaw's Mix"], ["mood_shifter", "Mood Shifter"]]]
];
const HARM_LABELS = {
  perfect: "Perfect Mix", minus1: "-1 Mix", plus1: "+1 Mix",
  energy_boost: "Energy Boost", scale_change: "Scale Change",
  diagonal: "Diagonal Mix", jaws_mix: "Jaw's Mix", mood_shifter: "Mood Shifter"
};
function _camShift(n, d) { return ((n - 1 + d + 12) % 12) + 1; }
function _harmTargets(key) {
  if (typeof key !== "string" || key.length < 2) return null;
  const letter = key.slice(-1);
  if (letter !== "A" && letter !== "B") return null;
  const n = Number(key.slice(0, -1));
  if (!Number.isInteger(n) || n < 1 || n > 12) return null;
  const other = letter === "A" ? "B" : "A";
  const diag = letter === "A" ? -1 : 1;
  const mood = letter === "A" ? 3 : -3;
  return {
    perfect: `${n}${letter}`,
    minus1: `${_camShift(n, -1)}${letter}`,
    plus1: `${_camShift(n, 1)}${letter}`,
    energy_boost: `${_camShift(n, 2)}${letter}`,
    scale_change: `${n}${other}`,
    diagonal: `${_camShift(n, diag)}${other}`,
    jaws_mix: `${_camShift(n, 7)}${letter}`,
    mood_shifter: `${_camShift(n, mood)}${other}`
  };
}
function _ssHarmState() {
  const rows = (ss.view && ss.view.rows) || [];
  const ref = ss.harmRefPath ? rows.find((x) => x.path === ss.harmRefPath) : null;
  const targets = ref ? _harmTargets(ref.key) : null;
  const type = ss.harmType && HARM_LABELS[ss.harmType] ? ss.harmType : "";
  const targetKey = targets && type ? targets[type] : "";
  const kc = ref && ref.key_src === "detected" && ref.key_conf != null ? ref.key_conf : null;
  const unsure = kc !== null && kc < 0.55;
  const matchCount = targetKey ? rows.filter((x) => x.key === targetKey).length : 0;
  return { ref, targets, type, targetKey, unsure, matchCount };
}
function ssHarmPanelHtml() {
  const st = _ssHarmState();
  const css = `<style>
    .ss-harm{background:#0D2230;border:1px solid #1D4155;border-radius:12px;padding:12px 14px;margin:12px 0}
    .ss-harm-top{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
    .ss-harm-ref{font-size:13px;color:#D8E4EC}
    .ss-harm-active{font-size:12.5px;color:var(--amber);font-weight:600}
    .ss-harm-warn{font-size:12px;color:#F0A500;margin-top:6px}
    .ss-harm-groups{display:flex;gap:12px;flex-wrap:wrap;margin-top:10px;align-items:center}
    .ss-harm-grp{display:flex;gap:5px;flex-wrap:wrap;align-items:center}
    .ss-harm-glbl{font-size:11px;color:#7C98AA;text-transform:uppercase;letter-spacing:.04em;margin-right:2px}
    .ss-harm-btn{border:1px solid #264B61;background:#081620;color:#B8C9D4;border-radius:8px;padding:4px 9px;font-size:12px;cursor:pointer}
    .ss-harm-btn:hover{border-color:#3D6F8C;color:#F3F7FA}
    .ss-harm-btn.on{background:rgba(240,165,0,.16);border-color:var(--amber);color:var(--amber);font-weight:600}
    tr.ss-hm-ref td:first-child{box-shadow:inset 3px 0 0 #5CC8FF}
    tr.ss-hm-match td:first-child{box-shadow:inset 3px 0 0 var(--amber)}
    tr.ss-hm-match{background:rgba(240,165,0,.09)}
    tr.ss-hm-dim{opacity:.42}
    td.ss-key-cell{cursor:pointer}
    td.ss-key-cell:hover{color:var(--amber)}
  </style>`;
  if (!st.ref) {
    return `${css}<div class="ss-harm"><div class="ss-harm-top"><span class="ss-harm-ref muted">Tap any track key below to explore harmonic next-track options.</span></div></div>`;
  }
  if (!st.targets) {
    return `${css}<div class="ss-harm"><div class="ss-harm-top"><span class="ss-harm-ref">Reference: <b>${esc(st.ref.name)}</b> (key unavailable)</span><button class="btn ghost small" data-act="ss-harm-clear">Clear</button></div><div class="ss-harm-warn">A reliable Camelot key is not available for this track.</div></div>`;
  }
  const activeHtml = st.targetKey
    ? `<span class="ss-harm-active">${esc(HARM_LABELS[st.type])} &middot; Target: ${esc(st.targetKey)}${st.matchCount ? ` (${st.matchCount} match${st.matchCount === 1 ? "" : "es"})` : " (no matches in this set)"}</span>`
    : `<span class="muted" style="font-size:12.5px">Choose a transition direction:</span>`;
  const warnHtml = st.unsure
    ? `<div class="ss-harm-warn">Low-confidence key (${Math.round(st.ref.key_conf * 100)}%). Treat these suggestions as a rough hint and check by ear.</div>`
    : "";
  const groupsHtml = HARM_GROUPS.map(([glabel, items]) =>
    `<div class="ss-harm-grp"><span class="ss-harm-glbl">${glabel}</span>${items.map(([k, lbl]) =>
      `<button type="button" class="ss-harm-btn${st.type === k ? " on" : ""}" data-act="ss-harm-type" data-type="${k}">${lbl} <span style="opacity:.7">${st.targets[k]}</span></button>`
    ).join("")}</div>`
  ).join("");
  return `${css}<div class="ss-harm">
    <div class="ss-harm-top">
      <div class="ss-harm-ref">Reference: <b>${esc(st.ref.name)}</b> (${esc(st.ref.key)}) &mdash; ${activeHtml}</div>
      <button class="btn ghost small" data-act="ss-harm-clear">Clear</button>
    </div>
    ${warnHtml}
    <div class="ss-harm-groups">${groupsHtml}</div>
  </div>`;
}
function rowHtml(r) {
  const est = (src, v, what) => (src === "detected" ? `<span class="est" title="${what} estimated from the audio (~70–80% accuracy), so it may be off">${v}</span>` : src === "saved" ? `<span class="est" style="border-bottom-color:var(--amber)" title="${what} estimated from audio and written to file">${v}</span>` : v);
  const KEY_UNSURE = 0.55, KEY_SAVE_MIN = 0.7;  // same limits as the server and the ordering
  const kc = r.key_src === "detected" && r.key_conf != null ? r.key_conf : null;
  const alts = (r.key_alts || []).slice(1).map((a) => a[0]).join(", ");
  const key = !r.key ? "?" : kc !== null && kc < KEY_UNSURE
    ? `<span class="est unsure" title="Low-confidence key guess (${Math.round(kc * 100)}%). ${alts ? "Other candidates: " + esc(alts) + ". " : ""}Check it by ear before trusting the order here.">${esc(r.key)}?</span>`
    : kc !== null
      ? `<span class="est" title="Key estimated from the audio. Confidence ${Math.round(kc * 100)}%: how sure we are this key, or one that mixes with it, is right.">${esc(r.key)}</span>`
      : est(r.key_src, esc(r.key), "Key");
  const canSaveKey = r.key_src === "detected" && (kc === null || kc >= KEY_SAVE_MIN);
  const bpm = r.bpm ? est(r.bpm_src, Math.round(r.bpm), "BPM") : "?";
  const _hs = _ssHarmState();
  const _hmCls = _hs.ref && _hs.ref.path === r.path ? " ss-hm-ref" : _hs.targetKey ? (r.key === _hs.targetKey ? " ss-hm-match" : " ss-hm-dim") : "";
  return `<tr draggable="true" data-pos="${r.pos}" data-play-key="${esc(r.path)}" class="${player.key === r.path ? "jw-row-playing" : ""}${_hmCls}"><td class="pos num">${r.pos}</td>
    <td class="title"><b>${esc(r.name)}</b>${r.artist ? `<small>${esc(r.artist)}</small>` : ""}</td>
    <td class="num ss-key-cell" data-act="ss-harm-ref" data-path="${esc(r.path)}" title="Use as harmonic reference">${key}</td><td class="num">${bpm}</td>
    <td class="num"><span class="ebar"><i style="width:${Math.round(r.energy * 100)}%"></i></span>${Math.round(1 + 9 * r.energy)}</td>
    <td class="${r.bad ? "flag" : "muted"}">${esc(r.note)}${r.bad && r.reasons.length ? `<small>${esc(r.reasons.join("; "))}</small>` : ""}</td>
    <td class="acts"><button data-act="preview" data-path="${esc(r.path)}" data-title="${esc(r.name)}">${player.path === r.path ? "Stop" : "Play"}</button><button data-act="pin" data-pos="${r.pos}" style="${r.pinned ? "color:var(--amber);border-color:var(--amber)" : ""}">${r.pinned ? "Pinned" : "Pin"}</button>${(canSaveKey || r.bpm_src === "detected") ? (tagConfirmPos === r.pos ? `<button data-act="wtags-confirm" data-pos="${r.pos}" style="color:var(--amber);border-color:var(--amber)">Write to file?</button><button data-act="wtags-cancel">Cancel</button>` : `<button data-act="wtags-ask" data-pos="${r.pos}">Save tags</button>`) : (r.key_src === "saved" || r.bpm_src === "saved") ? `<button data-act="utags" data-pos="${r.pos}" style="color:var(--mist)">Undo tags</button>` : ""}<button data-act="up" data-pos="${r.pos}">▲</button><button data-act="down" data-pos="${r.pos}">▼</button><button data-act="remove" data-pos="${r.pos}">✕</button></td></tr>`;
}
function resultHtml() {
  const v = ss.view;
  return `<header><h1>Your set</h1></header>
    <div class="jw-bar" style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
      <div class="seg" role="group" aria-label="Energy">${ARCS.map(([id, l]) => `<button class="${v.arc === id ? "on" : ""}" data-act="arc" data-arc="${id}">${l}</button>`).join("")}</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn small" data-act="save-set">Save set</button> <button class="btn ghost small" data-act="auto">Re-order</button> <button class="btn ghost small" data-act="newset">New set</button></div>
    </div>
    ${playerHtml()}
    <div class="notes">${v.notes.map((n) => `<p>${esc(n)}</p>`).join("")}
      <p>${v.flagged ? `<b style="color:var(--coral)">${v.flagged} transition${v.flagged === 1 ? "" : "s"} to check by ear.</b>` : "No flagged transitions."}
      Drag rows or use the arrows to change the order. Dotted underline means estimated from audio.</p></div>
    ${ssHarmPanelHtml()}
    <div class="tablewrap"><table><thead><tr><th></th><th>Track</th><th>Key</th><th>BPM</th><th>Energy</th><th>Transition from previous</th><th></th></tr></thead>
      <tbody>${v.rows.map(rowHtml).join("")}</tbody></table></div>
    ${v.aside.length ? `<section class="aside" style="margin-top:22px"><h3>Set aside (${v.aside.length})</h3><p class="fine">These didn't mix cleanly, so they were left out rather than forced in.</p>
      <div class="jw-grid">${v.aside.map((a) => `<article class="jw-card">
        <div><div class="jw-head"><b>${esc(a.name)}</b><span class="tag">${esc(a.key || "?")} · ${a.bpm ? Math.round(a.bpm) : "?"} BPM</span></div>
        <p class="fine" style="margin-top:6px">${esc(a.reason)}</p></div>
        <div class="links"><button class="btn ghost small" data-act="preview" data-path="${esc(a.path)}" data-title="${esc(a.name)}">${player.path === a.path ? "Stop" : "Play"}</button> <button class="btn small" data-act="add" data-n="${a.n}">Add back</button></div>
      </article>`).join("")}</div></section>` : ""}
    ${v.skipped.length ? `<p class="fine">${v.skipped.length} file${v.skipped.length === 1 ? "" : "s"} couldn't be read: ${esc(v.skipped.map((s) => s.name).join(", "))}</p>` : ""}
    <section class="export" id="exportpanel">${exportHtml()}</section>`;
}

/* ---- export panel */
function exportHtml() {
  const e = ss.exp, drives = ss.drives || [];
  const fmts = state.formats.map((f) => {
    const off = f.status !== "ready";
    return `<label class="choice ${f.id === e.format ? "on" : ""} ${off ? "off" : ""}"><input type="radio" name="fmt" value="${f.id}" data-bind="exp.format" data-rerender ${f.id === e.format ? "checked" : ""} ${off ? "disabled" : ""}>
      <span><b>${esc(f.label)}</b> ${off ? '<span class="tag">Planned</span>' : ""}<small>${esc(f.works_with)}</small></span></label>`;
  }).join("");
  const dest = drives.map((d) => `<label class="choice ${e.destPick === d.path ? "on" : ""}"><input type="radio" name="dest" value="${esc(d.path)}" data-bind="exp.destPick" data-rerender ${e.destPick === d.path ? "checked" : ""}>
      <span><b>${esc(d.label)}</b><small>${esc(d.path)} · ${fmtBytes(d.free)} free</small></span></label>`).join("");
  const other = `<label class="choice ${e.destPick === "other" ? "on" : ""}"><input type="radio" name="dest" value="other" data-bind="exp.destPick" data-rerender ${e.destPick === "other" ? "checked" : ""}><span><b>Another folder</b><small>Save the set anywhere on this computer</small></span></label>`;
  const r = e.result;
  return `<h2>Export</h2>
    <div class="choices"><b>Format</b>${fmts}</div>
    <div class="choices"><b>Where to</b>${dest || '<p class="fine">No USB drive found. Plug one in and press Refresh.</p>'}${other}
      ${e.destPick === "other" ? `<div class="pathrow"><input type="text" data-bind="exp.dest" value="${esc(e.dest)}" placeholder="/home/you/Sets" aria-label="Destination folder"><button class="btn ghost" data-act="browse-dest">Browse</button></div>` : ""}
      <div><button class="btn ghost small" data-act="refresh-drives">Refresh drives</button></div></div>
    <label class="checkrow"><input type="checkbox" data-bind="exp.copy" ${e.copy ? "checked" : ""}><span><b>Copy the tracks too</b><br><small class="muted">Numbers the files in play order and makes the drive work on its own.</small></span></label>
    <label class="field"><span>Set name</span><input type="text" data-bind="exp.name" value="${esc(e.name)}"></label>
    <div><button class="btn" data-act="export" ${e.busy ? "disabled" : ""}>${e.busy ? "Exporting" : "Export set"}</button></div>
    ${e.busy ? `<div class="bar"><i id="ebar" style="width:${e.progress && e.progress.total ? (100 * e.progress.done) / e.progress.total : 5}%"></i></div><p class="fine" id="emsg">${esc(e.progress?.message || "")}</p>` : ""}
    ${r ? `<div class="result"><b style="color:var(--lagoon)">Exported ${r.copied ? r.copied + " tracks and " : ""}${r.files.length} file${r.files.length === 1 ? "" : "s"}</b>
      <code>${esc(r.folder)}</code><p>${esc(r.note)}</p><p class="fine">Eject the drive from your file manager before unplugging it.</p></div>` : ""}`;
}
function refreshExport() { const el = $("#exportpanel"); if (el) el.innerHTML = exportHtml(); }
async function loadDrives() {
  try { ss.drives = (await api("drives")).drives; } catch (e) { ss.drives = []; }
  if (!ss.exp.destPick) { ss.exp.destPick = ss.drives[0]?.path || "other"; ss.exp.dest = ss.drives[0]?.path || ss.exp.dest; }
  if (!ss.exp.name) ss.exp.name = `${state.profile.dj_name || "My"} set ${state.today}`;
}

/* ---- Find music & Artist drops */
function searchHref(src, q) { return q && src.search ? src.search.replace("{q}", encodeURIComponent(q)) : src.url; }

function dropStageLabel(j) {
  const m = (j.msg || "").toLowerCase();
  if (m.startsWith("waiting")) return "Queued";
  if (m.startsWith("converting")) return "Converting";
  if (m.startsWith("starting")) return "Starting";
  return "Downloading";
}
function dropActHtml(vid) {
  const j = drops.jobs[vid];
  if (j && j.status === "running") {
    const stage = dropStageLabel(j);
    const tone = stage === "Converting" ? "color:var(--amber)" : "";
    return `<div style="display:inline-flex;align-items:center;gap:8px;justify-content:flex-end;flex-wrap:wrap">
      <span class="fine" style="${tone}">${stage} · ${j.pct}%</span>
      <div class="bar" style="width:74px;margin:0"><i style="width:${j.pct}%"></i></div>
      ${j.jobId ? `<button class="btn ghost small" data-act="drop-cancel" data-vid="${esc(vid)}" title="Cancel download" style="padding:2px 7px">×</button>` : ""}
    </div>`;
  }
  const activeKey = "drop:" + vid;
  const isPlaying = player.key === activeKey;
  if (drops.downloaded.has(vid)) {
    const fpath = drops.files[vid] || "";
    const playBtn = fpath
      ? `<button class="btn ghost small" data-act="drop-play" data-vid="${esc(vid)}">${isPlaying ? "Stop" : "Play"}</button> `
      : "";
    return `${playBtn}<span class="tag" style="color:var(--lagoon);border-color:var(--lagoon)">Downloaded</span> <button class="btn ghost small" data-act="drop-dl" data-vid="${esc(vid)}" title="Download again">↻</button>`;
  }
  return `<button class="btn ghost small" data-act="drop-preview" data-vid="${esc(vid)}">${isPlaying ? "Stop" : "Preview"}</button> <button class="btn small" data-act="drop-dl" data-vid="${esc(vid)}">Download MP3</button>`;
}
function dropRowsHtml(shown) {
  return shown.map((t) => {
    const pk = "drop:" + t.id;
    return `<tr data-play-key="${esc(pk)}" class="${player.key === pk ? "jw-row-playing" : ""}">
      <td class="title"><b>${esc(t.title)}</b></td>
      <td class="num muted">${fmtDur(t.duration)}</td>
      <td class="acts" id="dact-${esc(t.id)}">${dropActHtml(t.id)}</td>
    </tr>`;
  }).join("");
}
function updateDropProgressUI(vid) {
  if (vid) {
    const cell = document.getElementById("dact-" + vid);
    if (cell) cell.innerHTML = dropActHtml(vid);
  }
  const active = Object.values(drops.jobs).filter((j) => j.status === "running");
  renderFloatingHost();
  const wrap = $("#dl-overall");
  if (!wrap) return;
  if (!active.length) {
    wrap.style.display = "none";
    return;
  }
  const avg = Math.round(active.reduce((s, j) => s + j.pct, 0) / active.length);
  wrap.style.display = "grid";
  const bar = $("#dlbar"), msg = $("#dlmsg");
  if (bar) bar.style.width = Math.max(8, avg) + "%";
  if (msg) msg.textContent = active.length === 1
    ? `${active[0].msg} (${avg}%)`
    : `Downloading ${active.length} tracks (${avg}% overall)`;
  renderFloatingHost();
}
async function pageFind() {
  if (!find.data) find.data = await api("sources");
  if (!drops.registry) drops.registry = await api("drops").catch(() => ({ note: "", channels: [] }));

  if (drops.activeId) {
    const ch = drops.registry.channels.find((c) => c.id === drops.activeId);
    if (!ch) { drops.activeId = null; return pageFind(); }
    if (!drops.catalog && drops.catalogs[ch.id]) {
      drops.catalog = drops.catalogs[ch.id];
    }
    if (!drops.catalog && !drops.loading) {
      drops.loading = true;
      Promise.all([
        api("drops/channel?id=" + encodeURIComponent(ch.id)),
        api("drops/downloaded?id=" + encodeURIComponent(ch.id) + "&dest=" + encodeURIComponent(drops.dest)).catch(() => ({ downloaded: [], files: {} })),
      ]).then(([cat, dlInfo]) => {
        drops.catalog = cat;
        drops.catalogs[ch.id] = cat;
        drops.downloaded = new Set(dlInfo.downloaded || []);
        drops.files = dlInfo.files || {};
      }).catch((e) => toast(e.message)).finally(() => {
        drops.loading = false;
        if (currentRoute() === "find") render();
      });
    }
    const cat = drops.catalog;
    const q = drops.filter.trim().toLowerCase();
    const list = cat ? cat.tracks.filter((t) => !q || t.title.toLowerCase().includes(q)) : [];
    const activeVid = player.key.startsWith("drop:") ? player.key.slice(5) : "";
    const activeIdx = activeVid ? list.findIndex((t) => t.id === activeVid) : -1;
    const limit = activeIdx >= 150 ? activeIdx + 20 : 150;
    const shown = list.slice(0, limit);

    return `<header><button class="btn ghost small" data-act="drop-back">← Back to Find music</button></header>
      <section class="hero" style="align-items:center">
        <div style="display:flex;gap:16px;align-items:center">
          ${cat?.avatar ? `<img src="${esc(cat.avatar)}" alt="${esc(ch.name)}" style="width:72px;height:72px;border-radius:50%;object-fit:cover;border:2px solid var(--amber)">` : ""}
          <div>
            <h1>${esc(ch.name)}</h1>
            ${ch.handle ? `<p class="fine">${esc(ch.handle)}</p>` : ""}
            <p class="muted" style="margin-top:6px">${esc(ch.blurb || "")}</p>
          </div>
        </div>
        <div><button class="btn ghost small" data-act="drop-refresh" ${drops.loading ? "disabled" : ""}>${drops.loading ? "Loading…" : "Refresh catalog"}</button></div>
      </section>
      <div id="dl-overall" class="working" style="display:none;padding:12px 0"><div class="bar"><i id="dlbar" style="width:10%"></i></div><p id="dlmsg" class="fine"></p></div>
      ${playerHtml()}
      ${drops.loading && !cat ? loaderSection(`Loading uploads from ${ch.name}...`, "First load can take ~20s for big catalogs.") : `
      <div class="summary">
        <label class="field" style="flex:1;max-width:420px"><span>Filter ${cat ? cat.count : 0} uploads</span>
          <input type="text" data-bind="drops.filter" value="${esc(drops.filter)}" placeholder="Type track title or remix…" autocomplete="off"></label>
        <div class="pathrow"><input type="text" data-bind="drops.dest" value="${esc(drops.dest)}" placeholder="Default: ~/Music/JogWheel Drops/${esc(ch.name)}" aria-label="Save folder">
          <button class="btn ghost small" data-act="drop-browse">Save folder</button></div>
      </div>
      <div class="tablewrap"><table><thead><tr><th>Track</th><th>Length</th><th></th></tr></thead>
        <tbody id="drop-rows">${dropRowsHtml(shown)}</tbody></table></div>
      <p class="fine" id="drop-more">${list.length > 150 ? `Showing first 150 of ${list.length} matching tracks. Use the filter above to narrow down.` : ""}</p>`}`;
  }

  const d = find.data;
  const channels = drops.registry.channels || [];
  const findCss = `<style>
    .fm-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:14px;margin-top:14px}
    .fm-card{background:#0D2230;border:1px solid #1D4155;border-radius:14px;padding:16px 18px;display:flex;flex-direction:column;justify-content:space-between;gap:14px;transition:border-color .15s,transform .15s}
    .fm-card:hover{border-color:#2B5166;transform:translateY(-1px)}
    .fm-card.drop{border-color:rgba(245,182,58,.35);background:linear-gradient(160deg,#10293A 0%,#0B1D29 100%)}
    .fm-card.drop:hover{border-color:var(--amber)}
    .fm-ch-head{display:flex;align-items:center;gap:12px}
    .fm-av{width:48px;height:48px;border-radius:50%;object-fit:cover;border:2px solid var(--amber);flex-shrink:0}
    .fm-av-fb{width:48px;height:48px;border-radius:50%;background:#132E3E;border:2px solid var(--amber);display:grid;place-items:center;font-weight:700;color:var(--amber);flex-shrink:0}
    .fm-meta{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-top:2px}
    .fm-card h3{margin:0;font-size:1.05rem}
    .fm-card p{margin:0;color:var(--muted,#9BB3C1);font-size:.9rem;line-height:1.45}
    .fm-foot{display:flex;align-items:center;justify-content:space-between;gap:10px;padding-top:4px}
    .fm-searchbar{background:#0D2230;border:1px solid #1D4155;border-radius:14px;padding:14px 16px;margin-top:8px}
  </style>`;

  return `${findCss}<header><h1>Find music</h1><p class="muted" style="margin-top:8px">Buy it, get it free from the artist, or join a pool. All legal, all in one place.</p></header>
    ${channels.length ? `<section class="group">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
        <div><h2 style="margin:0">Channels</h2><p class="muted" style="margin-top:4px">${esc(drops.registry.note || "Curated platforms and creators sharing exclusives directly with DJs.")}</p></div>
        <span class="tag" style="color:var(--amber);border-color:rgba(245,182,58,.4)">Direct MP3 drops</span>
      </div>
      <div class="fm-grid">${channels.map((ch) => `<article class="fm-card drop">
        <div>
          <div class="fm-ch-head">
            ${ch.avatar
              ? `<img class="fm-av" src="${esc(ch.avatar)}" alt="${esc(ch.name)}">`
              : `<div class="fm-av-fb">${esc(ch.name.slice(0, 2).toUpperCase())}</div>`}
            <div>
              <h3>${esc(ch.name)}</h3>
              <div class="fm-meta">
                ${ch.handle ? `<span class="fine">${esc(ch.handle)}</span>` : ""}
                ${ch.count ? `<span class="tag">${ch.count} tracks</span>` : ""}
              </div>
            </div>
          </div>
          <p style="margin-top:10px">${esc(ch.blurb || "")}</p>
        </div>
        <div class="fm-foot">
          <span class="fine">Best VBR MP3 (~245 kbps)</span>
          <button class="btn small" data-act="drop-open" data-cid="${esc(ch.id)}">Open catalog →</button>
        </div>
      </article>`).join("")}</div>
    </section>` : ""}

    <div class="fm-searchbar">
      <label class="field" style="max-width:100%"><span>Search across stores</span>
        <input type="text" data-bind="find.q" value="${esc(find.q)}" placeholder="Type a track title or artist name to search Bandcamp, Beatport, Traxsource…" autocomplete="off"></label>
    </div>

    ${d.groups.map((g) => `<section class="group">
      <h2>${esc(g.title)}</h2><p class="muted">${esc(g.blurb)}</p>
      <div class="fm-grid">${g.sources.map((s) => `<article class="fm-card">
        <div><h3>${esc(s.name)}</h3><p style="margin-top:6px">${esc(s.blurb)}</p></div>
        <div class="links" style="margin-top:2px">
          ${s.search ? `<a class="btn small" data-search="${esc(s.search)}" data-url="${esc(s.url)}" href="${esc(searchHref(s, find.q))}" target="_blank" rel="noopener">Search</a>` : ""}
          <a class="btn ghost small" href="${esc(s.url)}" target="_blank" rel="noopener">Open site</a>
        </div>
      </article>`).join("")}</div>
    </section>`).join("")}

    <section class="group"><h2>Getting exclusives</h2><p class="muted">Exclusives come from relationships, not a download button.</p>
      <div class="fm-grid">${d.exclusives.map((x) => `<article class="fm-card">
        <div>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px">
            <h3>${esc(x.title)}</h3>
            ${x.status === "planned" ? '<span class="tag">Planned</span>' : ""}
          </div>
          <p style="margin-top:6px">${esc(x.text)}</p>
        </div>
      </article>`).join("")}</div>
    </section>
    <p class="fine">${esc(d.licence_note)} JogWheel isn't affiliated with these services.</p>`;
}

async function pageLibrary() {
  if (lib.tab === "sets" && !lib.sets) lib.sets = (await api("library/sets").catch(() => ({ sets: [] }))).sets;
  if (lib.tab === "tracks" && !lib.tracks) lib.tracks = (await api("library/tracks").catch(() => ({ tracks: [] }))).tracks;
  const q = lib.q.trim().toLowerCase();
  const tracks = (lib.tracks || []).filter((t) => !q || t.name.toLowerCase().includes(q) || (t.artist || "").toLowerCase().includes(q));
  const setsHtml = (lib.sets || []).length ? `<div class="jw-grid">${(lib.sets || []).map((s) => `<article class="jw-card accent">
    <div><div class="jw-head"><h3>${esc(s.name)}</h3><span class="tag">${s.count} tracks</span></div>
    <p class="muted" style="margin-top:6px">${esc(s.arc)} energy arc${s.aside_count ? ` · ${s.aside_count} set aside` : ""}</p>
    <p class="fine" style="margin-top:8px">${esc((s.preview || []).join(" · "))}</p></div>
    <div class="links"><button class="btn small" data-act="lib-load" data-id="${esc(s.id)}">Open in SetSorter</button><button class="btn ghost small" data-act="lib-del" data-id="${esc(s.id)}">Delete</button></div>
  </article>`).join("")}</div>` : `<div class="jw-card" style="margin-top:16px"><h3>No saved sets yet</h3><p class="muted">Build a set in SetSorter and click <b>Save set</b> to keep it here.</p><div><a class="btn" href="#/setsorter">Go to SetSorter</a></div></div>`;
  const tracksHtml = `<div class="jw-bar" style="display:flex;justify-content:space-between;align-items:end;gap:12px;flex-wrap:wrap"><label class="field" style="flex:1;max-width:440px"><span>Filter ${tracks.length} analysed tracks</span><input type="text" data-bind="lib.q" value="${esc(lib.q)}" placeholder="Search title or artist…"></label><button class="btn small" data-act="lib-build" ${lib.picked.size < 2 ? "disabled" : ""}>Build set (${lib.picked.size})</button></div>
    <div class="tablewrap" style="margin-top:14px"><table><thead><tr><th></th><th>Track</th><th>Key</th><th>BPM</th><th></th></tr></thead><tbody>${tracks.slice(0, 150).map((t) => `<tr data-play-key="${esc(t.path)}" class="${player.key === t.path ? "jw-row-playing" : ""}"><td><input type="checkbox" data-act="lib-pick" data-path="${esc(t.path)}" ${lib.picked.has(t.path) ? "checked" : ""}></td><td class="title"><b>${esc(t.name)}</b></td><td class="num">${esc(t.key || "?")}</td><td class="num">${t.bpm ? Math.round(t.bpm) : "?"}</td><td class="acts"><button class="btn ghost small" data-act="preview" data-path="${esc(t.path)}" data-title="${esc(t.name)}">${player.path === t.path ? "Stop" : "Play"}</button></td></tr>`).join("")}</tbody></table></div>`;
  return `<header style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap"><div><h1>Library</h1><p class="muted" style="margin-top:4px">Saved sets and every track JogWheel has analysed.</p></div><div class="seg"><button class="${lib.tab === "sets" ? "on" : ""}" data-act="lib-tab" data-tab="sets">Saved sets</button><button class="${lib.tab === "tracks" ? "on" : ""}" data-act="lib-tab" data-tab="tracks">My tracks</button></div></header>
    ${playerHtml()}
    ${lib.tab === "sets" ? setsHtml : tracksHtml}`;
}

/* ---- Settings */
const cfgUi = { tab: "simple", diag: null, resetConfirm: false, cacheConfirm: false };
let tagConfirmPos = null;

async function pageSettings() {
  const p = state.profile;
  if (cfgUi.tab === "advanced" && p.debug_mode && !cfgUi.diag) {
    cfgUi.diag = await api("debug").catch(() => null);
  }
  const d = cfgUi.diag;
  const setCss = `<style>
    .st-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:16px;margin-top:16px}
    .st-card{background:#0D2230;border:1px solid #1D4155;border-radius:14px;padding:18px 20px;display:flex;flex-direction:column;gap:14px}
    .st-card.warn{border-color:rgba(242,107,91,.35);background:linear-gradient(160deg,#162330 0%,#0B1D29 100%)}
    .st-head{display:flex;align-items:center;justify-content:space-between;gap:8px}
    .st-head h2{margin:0;font-size:1.08rem}
    .st-sel{background:#081620;color:inherit;border:1px solid #2B5166;border-radius:10px;padding:10px 12px;width:100%}
  </style>`;

  const simpleHtml = `<div class="st-grid">
      <form class="st-card" data-form="profile">
        <div class="st-head"><h2>Your profile</h2><span class="tag">Identity</span></div>
        <label class="field"><span>DJ name</span><input type="text" id="dj" value="${esc(p.dj_name)}" required></label>
        <label class="field"><span>City</span><input type="text" id="city" value="${esc(p.city)}"></label>
        <label class="field"><span>Country</span><input type="text" id="country" list="countries" value="${esc(p.country)}"></label>
        <datalist id="countries">${COUNTRIES.map((c) => `<option value="${c}">`).join("")}</datalist>
        <div style="margin-top:4px"><button class="btn" type="submit">Save profile</button></div>
      </form>
      <div class="st-card">
        <div class="st-head"><h2>Default folders</h2><span class="tag">Storage</span></div>
        <label class="field"><span>SetSorter music folder</span>
          <div class="pathrow">
            <input type="text" id="set-last-folder" value="${esc(p.last_folder || "")}" placeholder="/home/you/Music">
            <button class="btn ghost small" data-act="pick-last-folder">Browse</button>
          </div>
        </label>
        <label class="field"><span>Channels MP3 save folder</span>
          <div class="pathrow">
            <input type="text" id="set-drops-folder" value="${esc(p.drops_folder || "")}" placeholder="Default: ~/Music/JogWheel Drops">
            <button class="btn ghost small" data-act="pick-drops-folder">Browse</button>
          </div>
        </label>
        <div style="margin-top:4px"><button class="btn" data-act="save-folders">Save folders</button></div>
      </div>
    </div>
    <div class="st-grid" style="margin-top:16px">
      <div class="st-card">
        <div class="st-head"><h2>Updates</h2><span class="tag" style="color:var(--amber);border-color:rgba(245,182,58,.4)">v${esc(state.version)}</span></div>
        <p class="muted" style="margin:0">Signed releases are verified automatically before anything is installed.</p>
        <label class="checkrow" style="margin:6px 0 4px">
          <input type="checkbox" id="set-auto-upd" data-act="toggle-auto-update" ${p.auto_check_updates !== false ? "checked" : ""}>
          <span><b>Automatically check for updates on launch</b><br><small class="muted">Notifies you with a popup when a newer release is ready for your channel.</small></span>
        </label>
        <label class="field" style="margin:4px 0 8px"><span>Release channel</span>
          <select id="set-upd-ch" class="st-sel" data-act="change-update-channel">
            <option value="stable" ${(p.update_channel || "stable") !== "beta" ? "selected" : ""}>Stable (recommended)</option>
            <option value="beta" ${p.update_channel === "beta" ? "selected" : ""}>Beta (early access)</option>
          </select>
        </label>
        <div><button class="btn" data-act="check-update">Check for updates</button></div>
        <div id="upd"></div>
      </div>
      <form class="st-card" data-form="feedback">
        <div class="st-head"><h2>Feedback &amp; bug reports</h2><span class="tag">No account needed</span></div>
        <p class="muted" style="margin:0">Found a bug or have an idea? Send a report straight from JogWheel.</p>
        <label class="field"><span>Type</span>
          <select id="fb-cat" class="st-sel">
            <option value="bug">Bug report</option>
            <option value="suggestion">Feature suggestion</option>
          </select>
        </label>
        <label class="field"><span>Summary</span>
          <input type="text" id="fb-title" maxlength="120" placeholder="Short description of the bug or idea" required>
        </label>
        <label class="field"><span>Details</span>
          <textarea id="fb-details" rows="3" maxlength="4000" placeholder="What happened, what you expected, or how it would help your sets" style="background:#081620;color:inherit;border:1px solid #2B5166;border-radius:10px;padding:10px 12px;width:100%;font:inherit;resize:vertical" required></textarea>
        </label>
        <label class="field"><span>Reply email or handle (optional)</span>
          <input type="text" id="fb-contact" maxlength="120" placeholder="So we can follow up if needed">
        </label>
        <label class="checkrow">
          <input type="checkbox" id="fb-diag" checked>
          <span><b>Include system diagnostics</b><br><small class="muted">Attaches OS, JogWheel version, and recent errors with your username masked.</small></span>
        </label>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn" type="submit" id="fb-send-btn">Send report</button>
          <button class="btn ghost" type="button" data-act="copy-feedback">Copy report</button>
        </div>
        <div id="fb-msg"></div>
      </form>
    </div>`;

  const advHtml = `<div class="st-grid">
      <div class="st-card">
        <div class="st-head"><h2>SetSorter & audio</h2><span class="tag">Engine</span></div>
        <label class="field"><span>Default energy arc</span>
          <select id="set-arc" class="st-sel">
            <option value="up" ${p.default_arc === "up" ? "selected" : ""}>Low to high (warm-up to peak)</option>
            <option value="mountain" ${p.default_arc === "mountain" ? "selected" : ""}>Peak in the middle</option>
            <option value="down" ${p.default_arc === "down" ? "selected" : ""}>High to low (closing set)</option>
          </select>
        </label>
        <label class="field"><span>Harmonic & tempo strictness</span>
          <select id="set-style" class="st-sel">
            <option value="auto" ${p.mixing_style === "auto" ? "selected" : ""}>Auto (adapts to genre BPM)</option>
            <option value="strict" ${p.mixing_style === "strict" ? "selected" : ""}>Strict harmonic (±3.5% BPM, tight key match)</option>
            <option value="flexible" ${p.mixing_style === "flexible" ? "selected" : ""}>Flexible BPM (±8% BPM, looser key weight)</option>
          </select>
        </label>
        <label class="field"><span>Channel download MP3 quality</span>
          <select id="set-mp3q" class="st-sel">
            <option value="0" ${String(p.mp3_quality || "0") === "0" ? "selected" : ""}>Best available (~245 kbps VBR)</option>
            <option value="2" ${String(p.mp3_quality) === "2" ? "selected" : ""}>Standard (~190 kbps, smaller files)</option>
          </select>
        </label>
        <label class="field"><span>Max simultaneous downloads</span>
          <select id="set-maxdl" class="st-sel">
            ${[1, 2, 3, 4, 5, 6, 7, 8].map(n => `<option value="${n}" ${Number(p.max_concurrent_downloads || 3) === n ? "selected" : ""}>${n}${n === 3 ? " (default)" : ""}</option>`).join("")}
          </select>
        </label>
        <div style="margin-top:4px"><button class="btn" data-act="save-advanced">Save preferences</button></div>
      </div>
      <div class="st-card">
        <div class="st-head"><h2>Detailed debug mode</h2><span class="tag" style="${p.debug_mode ? "color:var(--lagoon);border-color:var(--lagoon)" : ""}">${p.debug_mode ? "Active" : "Off"}</span></div>
        <label class="checkrow">
          <input type="checkbox" id="set-debug" data-act="toggle-debug" ${p.debug_mode ? "checked" : ""}>
          <span><b>Enable detailed debug logging</b><br><small class="muted">Records tracebacks, yt-dlp/ffmpeg errors, and API timings to debug.log.</small></span>
        </label>
        ${p.debug_mode ? `<div style="background:#081620;border:1px solid #1D4155;border-radius:10px;padding:12px;font-size:.86rem">
          ${d ? `<p class="fine"><b>OS:</b> ${esc(d.os)} · <b>Python:</b> ${esc(d.python)}</p>
            <p class="fine"><b>ffmpeg:</b> ${d.ffmpeg ? esc(d.ffmpeg) : '<span style="color:var(--coral)">Not found</span>'} · <b>yt-dlp:</b> ${d.yt_dlp ? esc(d.yt_dlp) : '<span style="color:var(--coral)">Not found</span>'}</p>
            <p class="fine"><b>Cache:</b> ${fmtBytes(d.cache_bytes || 0)} (${(d.cache_files || []).length} files)</p>
            <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
              <button class="btn ghost small" data-act="refresh-diag">Refresh</button>
              <button class="btn ghost small" data-act="copy-log">Copy log</button>
              <button class="btn ghost small" data-act="clear-log">Clear log</button>
            </div>
            <pre style="margin-top:10px;max-height:160px;overflow:auto;background:#050E15;padding:10px;border-radius:8px;font-size:.78rem;white-space:pre-wrap;color:#9BB3C1">${esc(d.log_tail || "No debug log entries yet.")}</pre>`
          : `<p class="fine">Loading diagnostics…</p>`}
        </div>` : `<p class="fine">Turn this on if something fails and you want to inspect or copy diagnostic logs.</p>`}
      </div>
    </div>
    <div class="st-card warn" style="margin-top:16px">
      <div class="st-head"><h2>Cache & reset</h2><span class="tag" style="color:var(--coral);border-color:rgba(242,107,91,.4)">Maintenance</span></div>
      <p class="muted" style="margin:0">Clear cached track analysis and channel catalogs, or reset JogWheel back to factory settings. Your music files and downloaded MP3s are never deleted.</p>
      <div style="display:flex;gap:10px;flex-wrap:wrap">
        ${cfgUi.cacheConfirm
          ? `<button class="btn" style="background:var(--amber);color:#0A1A25" data-act="confirm-clear-cache">Yes, clear analysis cache</button><button class="btn ghost" data-act="cancel-clear-cache">Cancel</button>`
          : `<button class="btn ghost" data-act="ask-clear-cache">Clear cache only</button>`}
        ${cfgUi.resetConfirm
          ? `<button class="btn" style="background:var(--coral);color:#0A1A25" data-act="confirm-reset">Yes, reset app to defaults</button><button class="btn ghost" data-act="cancel-reset">Cancel</button>`
          : `<button class="btn ghost" style="border-color:var(--coral);color:var(--coral)" data-act="ask-reset">Reset app</button>`}
      </div>
    </div>`;

  return `${setCss}<header style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
      <div><h1>Settings</h1><p class="muted" style="margin-top:4px">Keep it simple or fine-tune how JogWheel builds sets, downloads tracks, and logs errors.</p></div>
      <div class="seg" role="group" aria-label="Settings mode">
        <button class="${cfgUi.tab === "simple" ? "on" : ""}" data-act="set-tab" data-tab="simple">Simple</button>
        <button class="${cfgUi.tab === "advanced" ? "on" : ""}" data-act="set-tab" data-tab="advanced">Advanced</button>
      </div>
    </header>
    ${cfgUi.tab === "simple" ? simpleHtml : advHtml}
    <p class="fine" style="margin-top:14px">Running on ${esc(state.os)}. Your settings are kept in ${esc(state.config_dir)}, so updating never touches them.</p>`;
}

/* ------------------------------------------------------------ router */
const _splashStart = performance.now();
function hideSplash(minMs = 650) {
  const el = $("#jw-splash");
  if (!el || el.classList.contains("hide")) return;
  const wait = Math.max(0, minMs - (performance.now() - _splashStart));
  setTimeout(() => el.classList.add("hide"), wait);
}
function showLoader() {}
function hideLoader() {}
const loaderSection = (title = "Loading...", subtitle = "") => {
  const widths = ["62%", "48%", "71%", "54%", "66%", "43%"];
  const rows = widths.map((w) => `<div class="jw-skel-row"><div class="jw-skel-bar" style="width:${w}"></div><div class="jw-skel-bar" style="width:72px"></div></div>`).join("");
  return `<div class="jw-sec-wrap" role="status" aria-live="polite">
    <div class="jw-skel-rows" aria-hidden="true">${rows}</div>
    <div class="jw-sec-overlay">
      <div class="jw-sec-card">
        <div class="jw-loader-disc" aria-hidden="true">
          <svg viewBox="0 0 80 80">
            <circle cx="40" cy="40" r="36" fill="#081620" stroke="#1D4155" stroke-width="2"/>
            <circle cx="40" cy="40" r="28" fill="none" stroke="rgba(245,182,58,0.28)" stroke-width="2" stroke-dasharray="18 10"/>
            <circle cx="40" cy="40" r="20" fill="none" stroke="#F5B63A" stroke-width="2.5" stroke-dasharray="32 94" stroke-linecap="round"/>
            <circle cx="40" cy="40" r="8" fill="#F5B63A"/>
            <circle cx="40" cy="40" r="3.2" fill="#081620"/>
            <line x1="40" y1="12" x2="40" y2="21" stroke="#F5B63A" stroke-width="2.5" stroke-linecap="round"/>
          </svg>
        </div>
        <div class="jw-loader-eq" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
        <span class="jw-loader-label">${esc(title)}</span>
        ${subtitle ? `<p class="jw-sec-sub">${esc(subtitle)}</p>` : ""}
      </div>
    </div>
  </div>`;
};
const loaderInline = (label = "Loading...") => `<div class="jw-sec-load" role="status"><span class="jw-mini-disc" aria-hidden="true"></span><span>${esc(label)}</span></div>`;

async function render() {
  const hash = location.hash || "#/home";
  const route = hash.replace(/^#\//, "").split("?")[0] || "home";
  if (!state.profile.onboarded && route !== "welcome") { location.hash = "#/welcome"; return; }
  if (route !== "welcome" && navHistory[navHistory.length - 1] !== hash) {
    navHistory.push(hash);
    if (navHistory.length > 25) navHistory.shift();
  }
  const pages = { welcome: pageWelcome, home: pageHome, setsorter: pageSetsorter, library: pageLibrary, musiclog: pageMusicLog, find: pageFind, settings: pageSettings };
  const y = window.scrollY;
  const labels = { home: "Loading Home...", setsorter: "Loading SetSorter...", library: "Loading Library...", musiclog: "Loading Music log...", find: "Loading Find music...", settings: "Loading Settings..." };
  const isEmpty = !$("#app") || !$("#app").innerHTML.trim();
  showLoader(labels[route] || "Loading...", isEmpty ? 0 : 140);
  let html = "";
  try {
    html = await (pages[route] || pageHome)();
  } finally {
    hideLoader();
  }
  $("#app").innerHTML = route === "welcome" ? html : shell(route, html);
  wireAudioDeck();
  if (pendingScrollPlayKey) {
    const row = Array.from(document.querySelectorAll("tr[data-play-key]")).find((el) => el.dataset.playKey === pendingScrollPlayKey);
    if (row) {
      pendingScrollPlayKey = "";
      requestAnimationFrame(() => row.scrollIntoView({ behavior: "smooth", block: "center" }));
    } else {
      window.scrollTo(0, y);
    }
  } else {
    window.scrollTo(0, y);
  }
  if (route === "setsorter") ss.ready = false;
  paintJob();
  if (route === "welcome") requestAnimationFrame(() => $(".wheel")?.classList.add("once"));
}

/* ------------------------------------------------------------ actions */
async function edit(cmd, args) {
  try { ss.view = await api("setsorter/edit", { cmd, args }); render(); } catch (e) { toast(e.message); }
}
const fmtClock = (sec) => { sec = Math.round(sec || 0); return Math.floor(sec / 60) + ":" + String(sec % 60).padStart(2, "0"); };
const fmtDur = (sec) => {
  if (sec == null) return "";
  if (sec < 60) return "under a minute";
  const m = Math.round(sec / 60);
  return m < 60 ? m + " min" : Math.floor(m / 60) + " h " + String(m % 60).padStart(2, "0") + " min";
};
const onRoute = (name) => (location.hash || "").startsWith("#/" + name);

/* ---- long-running SetSorter job: full progress screen, plus a small badge when you leave the page */
function workInfoHtml(j) {
  const d = (j && j.detail) || {};
  const pct = j && j.total ? Math.min(100, Math.round((100 * j.done) / j.total)) : 3;
  let title = "Looking at your files", sub = j && j.total ? `${j.done} of ${j.total} checked` : "", stats = [];
  if (d.stage === "analysing") {
    title = `Track ${d.index} of ${d.found}`;
    sub = d.current ? `Now: ${d.current}${d.phase === "remembered" ? " (remembered from last time)" : ""}` : "";
    stats.push(`${d.known} remembered, ${d.new} to analyse`);
    stats.push(`Elapsed ${fmtClock(j.elapsed)}`);
    if (d.eta != null) stats.push(d.eta ? `About ${fmtDur(d.eta)} left` : "Nearly done");
    else if (d.new) stats.push("Working out the time left");
    if (d.phase === "audio" && d.analysed === 0) sub += ". The first track takes longer while the audio engine loads";
  } else if (d.stage === "ordering") {
    title = `Finding the best order for ${d.count} tracks`;
    sub = "Almost there.";
  }
  const stopping = j && j.cancel_requested;
  return `<p class="worktitle">${esc(title)}</p><p class="muted worksub">${esc(sub)}</p>
    <div class="bar"><i style="width:${pct}%"></i></div>
    <p class="fine">${stats.map(esc).join(" · ")}</p>
    <button class="btn ghost" data-act="cancel-job" ${stopping ? "disabled" : ""}>${stopping ? "Stopping after this track" : "Cancel"}</button>
    <p class="fine">Cancelling keeps every track analysed so far, so next time it picks up where it left off.</p>`;
}

function paintJob() {
  const j = ss.job, running = j && j.status === "running";
  const info = $("#workinfo");
  if (info) info.innerHTML = workInfoHtml(j);
  const d = (j && j.detail) || {};
  document.title = running && d.stage === "analysing" ? `${d.index}/${d.found} · JogWheel` : "JogWheel";
  const dock = $("#dock");
  if (!dock) return;
  const show = (running || ss.ready) && !onRoute("setsorter");
  dock.hidden = !show;
  if (!show) return;
  if (running) {
    const pct = j.total ? Math.min(100, Math.round((100 * j.done) / j.total)) : 3;
    const line = d.stage === "analysing" ? `Track ${d.index} of ${d.found}${d.eta ? ", about " + fmtDur(d.eta) + " left" : ""}`
      : d.stage === "ordering" ? "Finding the best order" : "Looking at your files";
    dock.innerHTML = `<div><b>SetSorter is working</b><span>${esc(line)}</span></div><div class="bar small"><i style="width:${pct}%"></i></div>
      <div class="dockbtns"><a class="btn small" href="#/setsorter">Open</a><button class="btn ghost small" data-act="cancel-job">Cancel</button></div>`;
  } else {
    dock.innerHTML = `<div><b>Your set is ready</b></div><div class="dockbtns"><a class="btn small" href="#/setsorter">View set</a><button class="btn ghost small" data-act="dismiss-ready">Dismiss</button></div>`;
  }
}

async function trackAnalysis(id) {
  ss.phase = "working"; ss.ready = false;
  let fails = 0;
  for (;;) {
    let j;
    try { j = await api("jobs/" + id); fails = 0; } catch (e) {
      if (++fails > 5) { ss.phase = "pick"; ss.job = null; paintJob(); toast("Lost contact with JogWheel. Reload the page."); if (onRoute("setsorter")) render(); return; }
      await sleep(1000); continue;
    }
    ss.job = j; paintJob();
    if (j.status === "running") { await sleep(700); continue; }
    ss.job = null;
    if (j.status === "done") {
      ss.view = j.result; ss.phase = "result"; ss.exp.result = null;
      await loadDrives();
      ss.ready = !onRoute("setsorter");
      paintJob();
      if (onRoute("setsorter")) render(); else toast("Your set is ready.", true);
      return;
    }
    ss.phase = "pick"; paintJob();
    if (j.status === "cancelled") toast("Cancelled. Tracks analysed so far are remembered.", true); else toast(j.error || "Something went wrong.");
    if (onRoute("setsorter")) render();
    return;
  }
}

function formatReleaseNotes(notes) {
  return String(notes || "")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      let safe = esc(line);
      safe = safe.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
      safe = safe.replace(/(https:\/\/[^\s<]+)/g, (url) => {
        const label = url.includes("/compare/") ? "View full changelog" : url;
        return `<a href="${url}" target="_blank" rel="noopener" style="color:var(--lagoon);text-decoration:underline">${label}</a>`;
      });
      return `<div style="margin:4px 0">${safe}</div>`;
    })
    .join("");
}

function updateHtml(i) {
  const betaBadge = i.prerelease ? ' <span class="tag" style="margin-left:6px;color:var(--amber);border-color:rgba(245,182,58,.45)">Beta</span>' : "";
  const parts = [`<p style="margin:0 0 8px"><b>${esc(i.message)}</b>${betaBadge}</p>`];
  if (i.previous_failure) {
    parts.push(`<p class="fine" style="color:var(--coral);margin:0 0 10px">Version ${esc(i.previous_failure.version)} didn't start on this computer (${esc(i.previous_failure.reason)}), so JogWheel went back to the version you had.</p>`);
  }
  if (i.newer) {
    const meta = [];
    if (i.size) meta.push(`Size: ${fmtBytes(i.size)}`);
    if (i.signed) meta.push("Signed and verified");
    if (meta.length) parts.push(`<p class="fine" style="margin:0 0 10px">${esc(meta.join(" · "))}</p>`);
    if (i.notes) {
      parts.push(`<div class="fine" style="background:#081620;border:1px solid #1D4155;border-radius:10px;padding:10px 12px;margin:0 0 14px;line-height:1.5;word-break:break-word">${formatReleaseNotes(i.notes)}</div>`);
    }
    const btns = [];
    if (i.can_install) btns.push('<button class="btn" data-act="apply-update">Update now</button>');
    else {
      if (i.blocked_message) parts.push(`<p class="fine" style="margin:0 0 10px">${esc(i.blocked_message)}</p>`);
      if (i.blocked === "failed_before") btns.push('<button class="btn ghost" data-act="apply-update" data-force="1">Try again anyway</button>');
      if (i.page && i.blocked !== "git") btns.push(`<a class="btn ghost" href="${esc(i.page)}" target="_blank" rel="noopener">Open release page</a>`);
    }
    if (btns.length) parts.push(`<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:4px">${btns.join("")}</div>`);
  }
  return `<div style="margin-top:12px;padding-top:12px;border-top:1px solid rgba(255,255,255,.08)">${parts.join("")}</div>`;
}

const actions = {
  browse: () => folderPicker(($("#folder") && $("#folder").value) || ss.folder || state.profile.last_folder || "", async (p) => {
    ss.folder = p;
    if ($("#folder")) $("#folder").value = p;
    try {
      const listing = await api("fs?path=" + encodeURIComponent(p));
      const files = Array.isArray(listing.files) ? listing.files.map((f) => f.path) : [];
      if (files.length) {
        const cur = new Set(Array.isArray(ss.queue) ? ss.queue : []);
        for (const fp of files) cur.add(fp);
        ss.queue = Array.from(cur);
        ss.fresh = true;
        render();
        toast(`Added ${files.length} track${files.length === 1 ? "" : "s"} from folder.`, true);
      } else {
        toast("No audio files directly in that folder.");
      }
    } catch (e) { toast(e.message); }
  }),
  "browse-tracks": () => folderPicker(ss.folder || state.profile.last_folder || "", (paths) => {
    ss.queue = paths;
    ss.fresh = true;
    render();
  }, { mode: "tracks", initial: Array.isArray(ss.queue) ? ss.queue : [] }),
  "ss-rm-queue"(el) {
    const i = +el.dataset.idx;
    if (Array.isArray(ss.queue)) ss.queue.splice(i, 1);
    render();
  },
  "ss-clear-queue"() {
    ss.queue = [];
    render();
  },
  "browse-dest": () => folderPicker(ss.exp.dest, (p) => { ss.exp.dest = p; refreshExport(); }),
  async analyse() {
    const queue = Array.isArray(ss.queue) ? ss.queue.filter(Boolean) : [];
    const folderEl = $("#folder");
    const folder = folderEl ? (folderEl.value || "").trim() : (ss.folder || "").trim();
    if (!queue.length && !folder) return toast("Add tracks or choose a folder first.");
    if (folder) ss.folder = folder;
    const payload = queue.length ? { paths: queue } : { path: folder };
    try {
      const { job } = await api("setsorter/start", payload);
      ss.phase = "working"; ss.job = { id: job, status: "running", detail: {}, done: 0, total: 0, elapsed: 0 };
      await render();
      trackAnalysis(job);
    } catch (e) { toast(e.message); }
  },
  async "cancel-job"() {
    if (!ss.job || !ss.job.id) return;
    try { ss.job = await api("jobs/" + ss.job.id + "/cancel", {}); paintJob(); toast("Stopping after the current track.", true); } catch (e) { toast(e.message); }
  },
  "dismiss-ready": () => { ss.ready = false; paintJob(); },
  preview(el) { const p = el.dataset.path; const same = player.path === p && !player.url; player.path = same ? "" : p; player.url = ""; player.key = same ? "" : p; player.badge = ""; player.title = el.dataset.title || "Track"; player.origin = same ? "" : currentScreen(); player.originChannel = ""; render(); },
  "toggle-audio"() { const au = document.getElementById("jw-audio"); if (au) { if (au.paused) au.play(); else au.pause(); } },
  "stop-preview"() { player.path = ""; player.url = ""; player.key = ""; player.badge = ""; player.title = ""; player.origin = ""; player.originChannel = ""; render(); },
  "scroll-top"() {
    window.scrollTo({ top: 0, behavior: "smooth" });
  },
  "ss-harm-ref"(el) { ss.harmRefPath = el.dataset.path; render(); },
  "ss-harm-type"(el) { ss.harmType = ss.harmType === el.dataset.type ? "" : el.dataset.type; render(); },
  "ss-harm-clear"() { ss.harmRefPath = ""; ss.harmType = ""; render(); },
  "nav-back"() {
    if ($("#modal") && $("#modal").innerHTML.trim()) {
      const btn = $("#modal").querySelector("[data-close]");
      if (btn) btn.click();
      return;
    }
    if (currentRoute() === "find" && drops.activeId) {
      drops.activeId = null;
      drops.catalog = null;
      render();
      return;
    }
    if (navHistory.length > 1) {
      navHistory.pop();
      const prev = navHistory.pop();
      if (prev && prev !== location.hash) {
        location.hash = prev;
        return;
      }
    }
    location.hash = "#/home";
  },
  async "jump-player-origin"() {
    if (!player.origin) return;
    pendingScrollPlayKey = player.key || "";
    if (player.origin.startsWith("find:")) {
      const cid = player.origin.slice(5);
      drops.activeId = cid;
      drops.filter = "";
      drops.catalog = drops.catalogs[cid] || null;
      if (location.hash !== "#/find") {
        location.hash = "#/find";
      } else {
        await render();
      }
      return;
    }
    const targetHash = "#/" + player.origin;
    if (location.hash !== targetHash) {
      location.hash = targetHash;
    } else {
      await render();
    }
  },
  async "jump-dl-channel"(el) {
    const cid = el.dataset.cid;
    if (!cid) return;
    if (drops.activeId !== cid) {
      drops.activeId = cid;
      drops.catalog = null;
      drops.filter = "";
      drops.loading = true;
      location.hash = "#/find";
      render();
      try {
        const [cat, dlInfo] = await Promise.all([
          api("drops/channel?id=" + encodeURIComponent(cid)),
          api("drops/downloaded?id=" + encodeURIComponent(cid) + "&dest=" + encodeURIComponent(drops.dest)).catch(() => ({ downloaded: [], files: {} })),
        ]);
        drops.catalogs[cid] = cat;
        if (drops.activeId !== cid) return;
        drops.catalog = cat;
        drops.downloaded = new Set(dlInfo.downloaded || []);
        drops.files = dlInfo.files || {};
      } catch (e) {
        if (drops.activeId === cid) toast(e.message);
      }
      if (drops.activeId !== cid) return;
      drops.loading = false;
      render();
      return;
    }
    location.hash = "#/find";
    render();
  },
  pin: (el) => edit("pin", [+el.dataset.pos]),
  "wtags-ask"(el) { tagConfirmPos = +el.dataset.pos; render(); },
  "wtags-cancel"() { tagConfirmPos = null; render(); },
  async "wtags-confirm"(el) { try { tagConfirmPos = null; ss.view = await api("setsorter/edit", { cmd: "write_tags", args: [+el.dataset.pos] }); toast("Estimated tags written to file (Undo available).", true); render(); } catch (e) { toast(e.message); } },
  async utags(el) { try { ss.view = await api("setsorter/edit", { cmd: "undo_tags", args: [+el.dataset.pos] }); toast("Restored original tags.", true); render(); } catch (e) { toast(e.message); } },
  async "save-set"() {
    const name = prompt("Name this set:", ss.exp.name || `${state.profile.dj_name || "My"} set ${state.today}`);
    if (!name) return;
    try { await api("library/sets/save", { name }); lib.sets = null; toast("Set saved to Library.", true); } catch (e) { toast(e.message); }
  },
  "lib-tab"(el) { lib.tab = el.dataset.tab; render(); },
  "lib-pick"(el) { const p = el.dataset.path; if (lib.picked.has(p)) lib.picked.delete(p); else lib.picked.add(p); render(); },
  async "lib-load"(el) { try { ss.view = await api("library/sets/load", { id: el.dataset.id }); ss.phase = "result"; await loadDrives(); location.hash = "#/setsorter"; } catch (e) { toast(e.message); } },
  async "lib-del"(el) { try { await api("library/sets/delete", { id: el.dataset.id }); lib.sets = null; render(); } catch (e) { toast(e.message); } },
  async "lib-build"() { try { ss.view = await api("setsorter/build_paths", { paths: Array.from(lib.picked) }); ss.phase = "result"; await loadDrives(); location.hash = "#/setsorter"; } catch (e) { toast(e.message); } },

  "set-tab"(el) { cfgUi.tab = el.dataset.tab; cfgUi.resetConfirm = false; render(); },
  "pick-last-folder"() { folderPicker($("#set-last-folder").value, (p) => { $("#set-last-folder").value = p; }); },
  "pick-drops-folder"() { folderPicker($("#set-drops-folder").value, (p) => { $("#set-drops-folder").value = p; }); },
  async "save-folders"() {
    try {
      state.profile = await api("profile", {
        last_folder: ($("#set-last-folder").value || "").trim(),
        drops_folder: ($("#set-drops-folder").value || "").trim(),
      });
      drops.dest = state.profile.drops_folder || "";
      toast("Default folders saved.", true);
    } catch (e) { toast(e.message); }
  },
  async "save-advanced"() {
    try {
      state.profile = await api("profile", {
        default_arc: $("#set-arc").value,
        mixing_style: $("#set-style").value,
        mp3_quality: $("#set-mp3q").value,
        max_concurrent_downloads: Number($("#set-maxdl").value) || 3,
      });
      toast("Preferences saved.", true);
    } catch (e) { toast(e.message); }
  },
  async "toggle-debug"(el) {
    try {
      state.profile = await api("profile", { debug_mode: !!el.checked });
      cfgUi.diag = state.profile.debug_mode ? await api("debug").catch(() => null) : null;
      toast(state.profile.debug_mode ? "Detailed debug mode enabled." : "Debug mode off.", true);
      render();
    } catch (e) { toast(e.message); }
  },
  async "refresh-diag"() { cfgUi.diag = await api("debug").catch(() => null); render(); },
  async "copy-log"() {
    const txt = cfgUi.diag?.log_tail || "";
    if (!txt) return toast("Debug log is empty.");
    try { await navigator.clipboard.writeText(txt); toast("Debug log copied.", true); }
    catch (e) { toast("Select and copy the log text manually."); }
  },
  async "clear-log"() {
    await api("debug/clear-log", {});
    cfgUi.diag = await api("debug").catch(() => null);
    toast("Debug log cleared.", true);
    render();
  },
  "ask-clear-cache"() { cfgUi.cacheConfirm = true; render(); },
  "cancel-clear-cache"() { cfgUi.cacheConfirm = false; render(); },
  async "confirm-clear-cache"() { cfgUi.cacheConfirm = false;
    try {
      const r = await api("cache/clear", {});
      drops.catalog = null;
      cfgUi.diag = state.profile.debug_mode ? await api("debug").catch(() => null) : null;
      toast(`Cleared ${r.removed} cached file${r.removed === 1 ? "" : "s"}.`, true);
      render();
    } catch (e) { toast(e.message); }
  },
  "ask-reset"() { cfgUi.resetConfirm = true; render(); },
  "cancel-reset"() { cfgUi.resetConfirm = false; render(); },
  async "confirm-reset"() {
    try {
      const r = await api("app/reset", {});
      state.profile = r.profile;
      ss.phase = "pick"; ss.view = null; ss.folder = "";
      drops.catalog = null; drops.activeId = null; drops.dest = "";
      cfgUi.resetConfirm = false; cfgUi.diag = null; cfgUi.tab = "simple";
      toast("App reset to defaults.", true);
      location.hash = "#/welcome";
    } catch (e) { toast(e.message); }
  },

  up: (el) => { const n = +el.dataset.pos; if (n > 1) edit("move", [n, n - 1]); },
  down: (el) => { const n = +el.dataset.pos; if (n < ss.view.rows.length) edit("move", [n, n + 1]); },
  remove: (el) => edit("remove", [+el.dataset.pos]),
  add: (el) => edit("add", [+el.dataset.n]),
  arc: (el) => edit("arc", [el.dataset.arc]),
  auto: () => edit("auto", []),
  newset: () => { ss.fresh = true; ss.phase = "pick"; ss.view = null; ss.exp.result = null; render(); },
  async "drop-open"(el) {
    const cid = el.dataset.cid;
    drops.activeId = cid;
    drops.catalog = null;
    drops.filter = "";
    drops.loading = true;
    render();
    try {
      const [cat, dlInfo] = await Promise.all([
        api("drops/channel?id=" + encodeURIComponent(cid)),
        api("drops/downloaded?id=" + encodeURIComponent(cid) + "&dest=" + encodeURIComponent(drops.dest)).catch(() => ({ downloaded: [] })),
      ]);
      drops.catalogs[cid] = cat;
      if (drops.activeId !== cid) return;
      drops.catalog = cat;
      drops.downloaded = new Set(dlInfo.downloaded || []);
      drops.files = dlInfo.files || {};
    } catch (e) {
      if (drops.activeId === cid) toast(e.message);
    }
    if (drops.activeId !== cid) return;
    drops.loading = false;
    render();
  },
  "drop-back"() { drops.activeId = null; drops.catalog = null; render(); },
  async "drop-refresh"() {
    const cid = drops.activeId;
    if (!cid) return;
    drops.loading = true; render();
    try {
      const cat = await api("drops/channel?id=" + encodeURIComponent(cid) + "&refresh=1");
      drops.catalogs[cid] = cat;
      if (drops.activeId !== cid) return;
      drops.catalog = cat;
      toast("Catalog updated.");
    } catch (e) {
      if (drops.activeId === cid) toast(e.message);
    }
    if (drops.activeId !== cid) return;
    drops.loading = false; render();
  },
  "drop-browse"() {
    folderPicker(drops.dest, async (p) => {
      drops.dest = p;
      const dlInfo = await api("drops/downloaded?id=" + encodeURIComponent(drops.activeId) + "&dest=" + encodeURIComponent(drops.dest)).catch(() => ({ downloaded: [], files: {} }));
      drops.downloaded = new Set(dlInfo.downloaded || []);
      drops.files = dlInfo.files || {};
      render();
    });
  },
  "drop-preview"(el) {
    const vid = el.dataset.vid;
    const key = "drop:" + vid;
    if (player.key === key) {
      player.path = ""; player.url = ""; player.key = ""; player.badge = ""; player.title = ""; player.origin = ""; player.originChannel = "";
      render();
      return;
    }
    const trk = (drops.catalog?.tracks || []).find((t) => t.id === vid);
    player.path = "";
    player.url = `/api/drops/preview?t=${encodeURIComponent(TOKEN)}&channel_id=${encodeURIComponent(drops.activeId)}&video_id=${encodeURIComponent(vid)}`;
    player.key = key;
    player.badge = "Stream preview";
    player.title = trk ? trk.title : "Preview";
    player.origin = currentScreen();
    player.originChannel = drops.activeId || "";
    render();
  },
  "drop-play"(el) {
    const vid = el.dataset.vid;
    const key = "drop:" + vid;
    const fpath = drops.files[vid] || "";
    if (!fpath) return;
    if (player.key === key) {
      player.path = ""; player.url = ""; player.key = ""; player.badge = ""; player.title = ""; player.origin = ""; player.originChannel = "";
      render();
      return;
    }
    const trk = (drops.catalog?.tracks || []).find((t) => t.id === vid);
    player.url = "";
    player.path = fpath;
    player.key = key;
    player.badge = "Local MP3";
    player.title = trk ? trk.title : "Track";
    player.origin = currentScreen();
    player.originChannel = drops.activeId || "";
    render();
  },
  async "drop-cancel"(el) {
    const vid = el.dataset.vid;
    const jid = drops.jobs[vid]?.jobId;
    delete drops.jobs[vid];
    updateDropProgressUI(vid);
    if (jid) api("jobs/" + encodeURIComponent(jid) + "/cancel", {}).catch(() => {});
  },
  async "drop-dl"(el) {
    const vid = el.dataset.vid;
    if (drops.jobs[vid]?.status === "running") return;
    const cid = drops.activeId || "";
    const trk = (drops.catalog?.tracks || []).find((t) => t.id === vid);
    const title = trk ? trk.title : "Track";
    drops.jobs[vid] = { status: "running", pct: 5, msg: "Starting…", jobId: null, channelId: cid, title };
    updateDropProgressUI(vid);
    try {
      const { job } = await api("drops/download", { channel_id: cid, video_id: vid, dest: drops.dest });
      if (!drops.jobs[vid]) return;
      drops.jobs[vid].jobId = job;
      updateDropProgressUI(vid);
      let lastPct = -1, lastTick = Date.now();
      const res = await poll(job, (j) => {
        if (!drops.jobs[vid]) throw new Error("Download cancelled.");
        const pct = j.total ? Math.round((100 * j.done) / j.total) : 10;
        if (pct !== lastPct) { lastPct = pct; lastTick = Date.now(); }
        else if (pct <= 10 && Date.now() - lastTick > 45000) {
          api("jobs/" + encodeURIComponent(job) + "/cancel", {}).catch(() => {});
          throw new Error("Download timed out while connecting. Please try again.");
        }
        drops.jobs[vid] = { status: "running", pct, msg: j.message || "Downloading…", jobId: job, channelId: cid, title };
        updateDropProgressUI(vid);
      });
      drops.jobs[vid] = { status: "done", pct: 100, msg: "Saved" };
      drops.downloaded.add(vid);
      if (res.path) drops.files[vid] = res.path;
      toast(`Saved "${res.title}" to ${res.folder}`, true);
    } catch (e) {
      delete drops.jobs[vid];
      toast(e.message);
    }
    updateDropProgressUI(vid);
  },
  async "refresh-drives"() { await loadDrives(); refreshExport(); },
  async export() {
    const e = ss.exp;
    if (e.destPick !== "other") e.dest = e.destPick;
    if (!e.dest) return toast("Choose where to save the set.");
    e.busy = true; e.result = null; e.progress = null; refreshExport();
    try {
      const { job } = await api("export", { format: e.format, dest: e.dest, copy: e.copy, name: e.name });
      e.result = await poll(job, (j) => {
        e.progress = j;
        const b = $("#ebar"), m = $("#emsg");
        if (b && j.total) b.style.width = (100 * j.done) / j.total + "%";
        if (m) m.textContent = j.message;
      });
    } catch (err) { toast(err.message); }
    e.busy = false; refreshExport();
  },
  async "copy-feedback"() {
    const cat = ($("#fb-cat") && $("#fb-cat").value === "suggestion") ? "Feature suggestion" : "Bug report";
    const title = ($("#fb-title") ? $("#fb-title").value.trim() : "") || "JogWheel report";
    const details = $("#fb-details") ? $("#fb-details").value.trim() : "";
    const contact = $("#fb-contact") ? $("#fb-contact").value.trim() : "";
    const incDiag = $("#fb-diag") ? $("#fb-diag").checked : true;
    let diag = "";
    if (incDiag) {
      const st = await api("feedback").catch(() => ({ diagnostics: "" }));
      diag = st.diagnostics || "";
    }
    const text = `[${cat}] ${title}\n\n${details}${contact ? "\n\nContact: " + contact : ""}${diag ? "\n\n--- Diagnostics ---\n" + diag : ""}`;
    try {
      await navigator.clipboard.writeText(text);
      toast("Report copied to clipboard.");
    } catch (_) {
      toast("Could not copy automatically. Select and copy the text manually.");
    }
  },
  async "toggle-auto-update"(el) {
    try {
      state.profile = await api("profile", { auto_check_updates: !!el.checked });
      toast(el.checked ? "Auto-update checks turned on." : "Auto-update checks turned off.", true);
    } catch (e) { toast(e.message); }
  },
  async "change-update-channel"(el) {
    try {
      const prev = (state.profile.update_channel || "stable") === "beta" ? "beta" : "stable";
      const ch = el.value === "beta" ? "beta" : "stable";
      if (ch === prev) return;
      state.profile = await api("profile", { update_channel: ch });
      toast(ch === "beta" ? "Switched to Beta channel (early access)." : "Switched to Stable channel.", true);
    } catch (e) { toast(e.message); }
  },
  async "check-update"() {
    const box = $("#upd"); box.innerHTML = '<p class="muted">Checking</p>';
    try { state.update = await api("update/check"); box.innerHTML = updateHtml(state.update); }
    catch (e) { box.innerHTML = `<p style="color:var(--coral)">${esc(e.message)}</p>`; }
  },
  async "apply-update"(el) {
    const box = $("#upd");
    box.innerHTML = '<div class="bar"><i id="ubar" style="width:3%"></i></div><p class="fine" id="umsg">Starting</p>';
    try {
      const { job } = await api("update/apply", { force: !!(el && el.dataset.force) });
      const r = await poll(job, (j) => {
        const b = $("#ubar"), m = $("#umsg");
        if (b) b.style.width = (j.total ? (100 * j.done) / j.total : 3) + "%";
        if (m) m.textContent = j.message;
      });
      box.innerHTML = `<p style="color:var(--lagoon)"><b>Updated to ${esc(r.to)}.</b></p>
        ${r.deps_changed ? '<p class="fine">This update needs new libraries. Run <code>./install.sh</code> in the JogWheel folder before analysing tracks.</p>' : ""}
        <p class="fine">Your old version is kept as a safety net, and JogWheel goes back to it by itself if the new one doesn't start.</p>
        ${r.restart_supported ? '<button class="btn" data-act="restart-app">Restart now</button>' : '<p class="fine">Close JogWheel and start it again to use the new version.</p>'}`;
    } catch (e) { box.innerHTML = `<p style="color:var(--coral)">${esc(e.message)}</p>`; }
  },
  async "restart-app"() {
    const box = $("#upd");
    try { await api("restart", {}); } catch (e) { return toast(e.message); }
    box.innerHTML = '<p class="muted">Restarting JogWheel</p>';
    await sleep(1500);
    for (let n = 0; n < 40; n++) {
      try { const r = await fetch("/"); if (r.ok) { location.reload(); return; } } catch (e) { /* still restarting */ }
      await sleep(750);
    }
    box.innerHTML = '<p style="color:var(--coral)">JogWheel did not come back. Start it again from your app menu.</p>';
  },
};

actions["toggle-rail"] = () => {
  railPinned = !railPinned;
  localStorage.setItem("jw_rail_pinned", railPinned ? "1" : "0");
  render();
  setTimeout(maybeAutoCheckUpdate, 1500);
};

document.addEventListener("click", (ev) => {
  const el = ev.target.closest("[data-act]");
  if (!el || el.tagName === "SELECT") return;
  if (actions[el.dataset.act]) { ev.preventDefault(); actions[el.dataset.act](el); }
});

function bindValue(el) {
  const [root, key] = el.dataset.bind.split(".");
  const val = el.type === "checkbox" ? el.checked : el.value;
  if (root === "exp") {
    ss.exp[key] = val;
    if (key === "destPick" && val !== "other") ss.exp.dest = val;
    if (key === "destPick" && val === "other") ss.exp.dest = "";
  } else if (root === "ss") ss[key] = val;
  else if (root === "lib") { lib[key] = val; render(); }
  else if (root === "drops") {
    drops[key] = val;
    if (key === "filter" && drops.catalog) {
      const q = val.trim().toLowerCase();
      const list = drops.catalog.tracks.filter((t) => !q || t.title.toLowerCase().includes(q));
      const tbody = $("#drop-rows"), more = $("#drop-more");
      if (tbody) tbody.innerHTML = dropRowsHtml(list.slice(0, 150));
      if (more) more.textContent = list.length > 150 ? `Showing first 150 of ${list.length} matching tracks. Use the filter above to narrow down.` : "";
    }
  }
  else if (root === "find") {
    find.q = val;
    document.querySelectorAll("a[data-search]").forEach((a) => {
      a.href = searchHref({ search: a.dataset.search, url: a.dataset.url }, val);
    });
  }
  if (el.hasAttribute("data-rerender")) refreshExport();
}
document.addEventListener("input", (ev) => { const el = ev.target.closest("[data-bind]"); if (el && !el.hasAttribute("data-rerender") && el.type !== "checkbox") bindValue(el); });
document.addEventListener("change", (ev) => {
  const actEl = ev.target.closest("select[data-act]");
  if (actEl && actions[actEl.dataset.act]) { actions[actEl.dataset.act](actEl); return; }
  const el = ev.target.closest("[data-bind]");
  if (el && (el.hasAttribute("data-rerender") || el.type === "checkbox")) bindValue(el);
});

document.addEventListener("submit", async (ev) => {
  const form = ev.target.closest("[data-form]");
  if (!form) return;
  ev.preventDefault();
  try {
    state.profile = await api("profile", { dj_name: $("#dj").value, city: $("#city").value, country: $("#country").value });
    if (form.dataset.form === "feedback") {
      const btn = $("#fb-send-btn"), box = $("#fb-msg");
      const payload = {
        category: $("#fb-cat").value,
        title: $("#fb-title").value.trim(),
        details: $("#fb-details").value.trim(),
        contact: $("#fb-contact").value.trim(),
        include_diagnostics: $("#fb-diag").checked,
      };
      if (btn) btn.disabled = true;
      if (box) box.innerHTML = '<p class="muted">Sending report...</p>';
      try {
        await api("feedback", payload);
        $("#fb-title").value = "";
        $("#fb-details").value = "";
        if (box) box.innerHTML = '<p style="color:var(--lagoon)"><b>Report sent. Thank you for helping improve JogWheel.</b></p>';
      } catch (err) {
        if (box) box.innerHTML = `<p style="color:var(--coral)">${esc(err.message)}</p>`;
      } finally {
        if (btn) btn.disabled = false;
      }
      return;
    }
    if (form.dataset.form === "welcome") location.hash = "#/home"; else toast("Saved.");
    if (form.dataset.form === "profile") render();
  } catch (e) { toast(e.message); }
});

/* drag to reorder */
let dragFrom = null;
document.addEventListener("dragstart", (ev) => { const tr = ev.target.closest("tr[data-pos]"); if (tr) { dragFrom = +tr.dataset.pos; tr.classList.add("drag"); ev.dataTransfer.effectAllowed = "move"; ev.dataTransfer.setData("text/plain", String(dragFrom)); } });
document.addEventListener("dragover", (ev) => { const tr = ev.target.closest("tr[data-pos]"); if (tr && dragFrom) { ev.preventDefault(); document.querySelectorAll("tr.over").forEach((x) => x.classList.remove("over")); tr.classList.add("over"); } });
document.addEventListener("dragend", () => { dragFrom = null; document.querySelectorAll("tr.drag, tr.over").forEach((x) => x.classList.remove("drag", "over")); });
document.addEventListener("drop", (ev) => { const tr = ev.target.closest("tr[data-pos]"); if (tr && dragFrom) { ev.preventDefault(); const to = +tr.dataset.pos; const from = dragFrom; dragFrom = null; if (to !== from) edit("move", [from, to]); } });

/* folder & track picker */
async function folderPicker(start, onPick, opts) {
  const mode = (opts && opts.mode) || "folder";
  const isTracks = mode === "tracks";
  const picked = new Set(Array.isArray(opts && opts.initial) ? opts.initial : []);
  let d, drives = [];
  try { drives = (await api("drives")).drives; } catch (e) { /* none */ }
  let active = true;
  let closedViaPop = false;
  const close = () => {
    if (!active) return;
    active = false;
    $("#modal").innerHTML = "";
    $("#modal").onclick = null;
    $("#modal").onchange = null;
    document.removeEventListener("keydown", esc_);
    window.removeEventListener("popstate", onPop);
    window.removeEventListener("hashchange", close);
    if (!closedViaPop && history.state && history.state.jwModal) {
      history.back();
    }
  };
  const onPop = () => {
    closedViaPop = true;
    close();
  };
  const esc_ = (e) => e.key === "Escape" && close();
  const fmtSize = (n) => (typeof fmtBytes === "function" && n ? fmtBytes(n) : "");
  async function load(p) {
    try { d = await api("fs?path=" + encodeURIComponent(p || "")); } catch (e) { return toast(e.message); }
    draw();
  }
  function draw() {
    const files = Array.isArray(d.files) ? d.files : [];
    const folderChecked = files.length > 0 ? files.every((f) => picked.has(f.path)) : picked.has(d.path);
    const allFilesSelected = files.length > 0 && files.every((f) => picked.has(f.path));
    const dirsHtml = `${d.parent ? (() => { const pp = String(d.parent).split(/[\\/]/).filter(Boolean); const pname = pp.length ? pp[pp.length - 1] : ""; return `<li><button data-go="${esc(d.parent)}">&larr; ${pname ? `Back to ${esc(pname)}` : "Back"}</button></li>`; })() : ""}${d.dirs.map((x) => `<li><button data-go="${esc(x.path)}">${esc(x.name)}${picked.has(x.path) ? ' <span class="muted">(added)</span>' : ""}</button></li>`).join("")}`;
    const filesHeader = files.length
      ? `<div class="fp-sec"><span>Audio files (${files.length})</span>${isTracks ? `<button class="btn ghost small" data-sel-all>${allFilesSelected ? "Clear folder" : "Select all in folder"}</button>` : ""}</div>`
      : "";
    const filesHtml = files.map((f) => {
      const sel = picked.has(f.path);
      if (isTracks) {
        return `<label class="fp-file${sel ? " sel" : ""}"><input type="checkbox" data-file="${esc(f.path)}" ${sel ? "checked" : ""}><span class="fp-name" title="${esc(f.name)}">${esc(f.name)}</span><span class="fp-meta">${fmtSize(f.size)}</span></label>`;
      }
      return `<div class="fp-file readonly"><span class="fp-name" title="${esc(f.name)}">${esc(f.name)}</span><span class="fp-meta">${fmtSize(f.size)}</span></div>`;
    }).join("");
    const title = isTracks ? "Add tracks or folders" : "Choose a folder";
    const footLeft = isTracks
      ? `<span class="muted">${picked.size} item${picked.size === 1 ? "" : "s"} selected · ${d.audio} track${d.audio === 1 ? "" : "s"} here</span>`
      : `<span class="muted">${d.audio} track${d.audio === 1 ? "" : "s"} here</span>`;
    const footRight = isTracks
      ? `<button class="btn ghost" data-add-folder>${folderChecked ? "Remove folder" : "Add this folder"}</button> <button class="btn ghost" data-close>Cancel</button> <button class="btn" data-use-tracks>Done (${picked.size})</button>`
      : `<button class="btn ghost" data-close>Cancel</button> <button class="btn" data-use>Use this folder</button>`;
    $("#modal").innerHTML = `<div class="dialog${isTracks ? " wide" : ""}" role="dialog" aria-modal="true" aria-label="${title}"><header><h3>${title}</h3><button type="button" class="fp-close" data-close aria-label="Close">x</button></header>
      <div class="path">${esc(d.path)}</div>
      <div class="quick"><button class="btn ghost small" data-go="${esc(d.music)}">Music</button><button class="btn ghost small" data-go="${esc(d.home)}">Home</button>
        ${drives.map((x) => `<button class="btn ghost small" data-go="${esc(x.path)}">${esc(x.label)}</button>`).join("")}</div>
      <ul>${dirsHtml}${filesHeader}${filesHtml}</ul>
      <footer>${footLeft}<div>${footRight}</div></footer></div>`;
  }
  $("#modal").onclick = (ev) => {
    const t = ev.target;
    if (t.id === "modal" || t.closest("[data-close]")) return close();
    const go = t.closest("[data-go]");
    if (go) return load(go.dataset.go);
    if (t.closest("[data-sel-all]")) {
      const files = Array.isArray(d.files) ? d.files : [];
      const allSel = files.length > 0 && files.every((f) => picked.has(f.path));
      for (const f of files) {
        if (allSel) picked.delete(f.path);
        else picked.add(f.path);
      }
      return draw();
    }
    if (t.closest("[data-add-folder]")) {
      const files = Array.isArray(d.files) ? d.files : [];
      if (files.length) {
        const allSel = files.every((f) => picked.has(f.path));
        for (const f of files) {
          if (allSel) picked.delete(f.path);
          else picked.add(f.path);
        }
      } else {
        if (picked.has(d.path)) picked.delete(d.path);
        else picked.add(d.path);
      }
      return draw();
    }
    if (t.closest("[data-use-tracks]")) {
      onPick(Array.from(picked));
      return close();
    }
    if (t.closest("[data-use]")) { onPick(d.path); close(); }
  };
  $("#modal").onchange = (ev) => {
    const cb = ev.target.closest("input[data-file]");
    if (!cb) return;
    if (cb.checked) picked.add(cb.dataset.file);
    else picked.delete(cb.dataset.file);
    draw();
  };
  if (!(history.state && history.state.jwModal)) {
    try { history.pushState({ jwModal: true }, "", location.href); } catch (e) {}
  }
  document.addEventListener("keydown", esc_);
  window.addEventListener("popstate", onPop);
  window.addEventListener("hashchange", close);
  load(start);
}

/* drag-and-drop support for SetSorter picker */
document.addEventListener("dragover", (ev) => {
  const dz = ev.target.closest && ev.target.closest("#ss-drop");
  if (!dz) return;
  ev.preventDefault();
  dz.classList.add("over");
});
document.addEventListener("dragleave", (ev) => {
  const dz = ev.target.closest && ev.target.closest("#ss-drop");
  if (!dz) return;
  dz.classList.remove("over");
});
document.addEventListener("drop", (ev) => {
  const dz = ev.target.closest && ev.target.closest("#ss-drop");
  if (!dz) return;
  ev.preventDefault();
  dz.classList.remove("over");
  const dropped = Array.from((ev.dataTransfer && ev.dataTransfer.files) || []);
  const paths = dropped.map((f) => f && f.path).filter(Boolean);
  if (paths.length) {
    ss.queue = Array.isArray(ss.queue) ? ss.queue : [];
    for (const fp of paths) if (!ss.queue.includes(fp)) ss.queue.push(fp);
    ss.fresh = true;
    render();
    toast(`Added ${paths.length} item${paths.length === 1 ? "" : "s"}.`, true);
  } else if (dropped.length) {
    toast("Browser security hides full file paths on drag-and-drop. Use Add tracks to pick files from any folder.");
  }
});


function showUpdatePopup(info) {
  if (!info || !info.newer) return;
  const ver = String(info.latest || info.message || "");
  try {
    if (sessionStorage.getItem("jw_upd_dismissed") === ver) return;
  } catch {}
  if (document.getElementById("jw-upd-modal")) return;

  const modal = document.createElement("div");
  modal.id = "jw-upd-modal";
  modal.style.cssText = "position:fixed;inset:0;z-index:9998;display:flex;align-items:center;justify-content:center;padding:20px;background:rgba(4,12,18,.72);backdrop-filter:blur(6px)";
  const badge = info.prerelease
    ? '<span class="tag" style="color:var(--amber);border-color:rgba(245,182,58,.45)">Beta</span>'
    : '<span class="tag" style="color:var(--lagoon);border-color:rgba(45,212,191,.45)">Stable</span>';
  modal.innerHTML = `<div class="st-card" style="width:min(460px,100%);margin:0;box-shadow:0 24px 60px rgba(0,0,0,.55)">
    <div class="st-head"><h2>Update available</h2>${badge}</div>
    <p style="margin:0 0 8px">${esc(info.message)}</p>
    ${info.size ? `<p class="fine" style="margin:0 0 10px">Download size: ${fmtBytes(info.size)}${info.signed ? " · Signed and verified" : ""}</p>` : ""}
    ${info.notes ? `<div class="fine" style="background:#081620;border:1px solid #1D4155;border-radius:10px;padding:10px 12px;margin:0 0 14px;max-height:180px;overflow:auto;line-height:1.5;word-break:break-word">${formatReleaseNotes(info.notes)}</div>` : ""}
    <div style="display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap;margin-top:4px">
      <button class="btn ghost" id="jw-upd-later">Later</button>
      <button class="btn" id="jw-upd-go">${info.can_install ? "Update now" : "View update"}</button>
    </div>
  </div>`;
  document.body.appendChild(modal);

  const close = (dismiss) => {
    if (dismiss) {
      try { sessionStorage.setItem("jw_upd_dismissed", ver); } catch {}
    }
    modal.remove();
  };
  modal.querySelector("#jw-upd-later").onclick = () => close(true);
  modal.querySelector("#jw-upd-go").onclick = () => {
    state.update = info;
    close(false);
    location.hash = "#/settings";
    setTimeout(() => {
      const box = $("#upd");
      if (box) box.innerHTML = updateHtml(info);
    }, 120);
  };
  modal.onclick = (e) => { if (e.target === modal) close(true); };
}

async function maybeAutoCheckUpdate() {
  if (state.profile && state.profile.auto_check_updates === false) return;
  try {
    const info = await api("update/check");
    state.update = info;
    if (info && info.newer) showUpdatePopup(info);
  } catch {}
}

/* ------------------------------------------------------------ start */
(async function boot() {
  try { state = await api("state"); } catch (e) { hideSplash(0); $("#app").innerHTML = `<p style="padding:30px">Couldn't reach JogWheel (${esc(e.message)}). Reload the page.</p>`; return; }
  window.addEventListener("hashchange", render);
  window.addEventListener("scroll", updateTopBackButton, { passive: true });
  document.addEventListener("mouseover", (ev) => { const r = ev.target.closest(".rail"); if (r) r.classList.add("open"); });
  document.addEventListener("mouseout", (ev) => { const r = ev.target.closest(".rail"); if (r && (!ev.relatedTarget || !r.contains(ev.relatedTarget))) r.classList.remove("open"); });
  try {  // a page reload mid-analysis picks the running job back up
    const active = (await api("jobs/active")).jobs.find((j) => j.kind === "setsorter");
    if (active) { ss.job = active; ss.phase = "working"; trackAnalysis(active.id); }
  } catch (e) { /* nothing running */ }
  if (!location.hash) location.hash = state.profile.onboarded ? "#/home" : "#/welcome";
  else await render();
  hideSplash(650);
})();
