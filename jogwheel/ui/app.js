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
    await sleep(400);
  }
}
let toastTimer;
function toast(msg, ok = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = ok ? "ok" : "";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.textContent = ""), 4500);
}
const fmtBytes = (b) => (b > 2 ** 30 ? (b / 2 ** 30).toFixed(1) + " GB" : Math.round(b / 2 ** 20) + " MB");

/* ------------------------------------------------------------ state */
let state = null;
const ss = { phase: "pick", folder: "", view: null, progress: null, drives: null, job: null, ready: false,
  exp: { format: "m3u8", destPick: "", dest: "", copy: true, name: "", busy: false, progress: null, result: null } };
const find = { q: "", data: null };
let updateChecked = false;

/* ------------------------------------------------------------ pieces */
const wheel = (cls = "") => `<svg class="wheel ${cls}" viewBox="0 0 200 200" role="img" aria-label="Jog wheel"><g class="platter">
<circle cx="100" cy="100" r="97" fill="#0A1A25" stroke="#2B5166" stroke-width="2"/>
${[89, 81, 73, 65, 57, 49].map((r) => `<circle cx="100" cy="100" r="${r}" fill="none" stroke="#1D4155" stroke-width="1.3"/>`).join("")}
<circle cx="100" cy="100" r="38" fill="#F5B63A"/><circle cx="100" cy="100" r="30" fill="none" stroke="#C98F1E" stroke-width="1.2"/>
<circle cx="100" cy="100" r="5" fill="#0D2230"/><circle cx="100" cy="16" r="5.5" fill="#F5B63A"/></g></svg>`;
const brandMark = `<svg viewBox="0 0 200 200" aria-hidden="true"><circle cx="100" cy="100" r="96" fill="#0A1A25" stroke="#2B5166" stroke-width="6"/><circle cx="100" cy="100" r="46" fill="#F5B63A"/><circle cx="100" cy="100" r="9" fill="#0D2230"/><circle cx="100" cy="22" r="11" fill="#F5B63A"/></svg>`;

const NAV = [["home", "Home"], ["setsorter", "SetSorter"], ["musiclog", "Music log", "Soon"], ["find", "Find music"], ["settings", "Settings"]];
function shell(active, inner) {
  const dj = state.profile.dj_name;
  return `<div class="shell"><nav class="rail" aria-label="Main">
    <div class="brand">${brandMark}<span>JogWheel</span></div>
    ${NAV.map(([id, label, tag]) => `<a class="nav ${id === active ? "on" : ""}" href="#/${id}">${label}${tag ? `<span class="tag">${tag}</span>` : ""}</a>`).join("")}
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
  const h = new Date().getHours();
  const greet = h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  const p = state.profile, where = [p.city, p.country].filter(Boolean).join(", ");
  return `<header><h1>${greet}${p.dj_name ? ", " + esc(p.dj_name) : ""}</h1>${where ? `<p class="muted" style="margin-top:8px">${esc(where)}</p>` : ""}</header>
    <section class="hero"><div><h2>SetSorter</h2>
      <p class="muted">Pick a folder of tracks. SetSorter orders them so keys, tempos and energy flow, sets aside anything that clashes, and exports the set to your USB.</p>
      <a class="btn" href="#/setsorter">Build a set</a></div>${wheel()}</section>
    <section class="rows">
      <a class="row" href="#/find"><div><h3>Find music</h3><p>Legal stores, free downloads, DJ pools, and how to get exclusives.</p></div></a>
      <a class="row soon" href="#/musiclog"><div><h3>Music log</h3><p>Turn what you played into a gig report from your USB history.</p></div><span class="tag">Coming soon</span></a>
      <a class="row" href="#/settings"><div><h3>Settings and updates</h3><p>Version ${esc(state.version)}</p></div>${state.update?.newer ? `<span class="tag amber">Update ${esc(state.update.latest)}</span>` : ""}</a>
    </section>`;
}

async function pageMusicLog() {
  return `<header><h1>Music log</h1><p class="muted" style="margin-top:8px">Coming soon</p></header>
    <p style="max-width:62ch">Plug in the USB you played from and JogWheel will read your play history from rekordbox and Engine DJ, let you confirm which tracks you played at each gig, and build a report you can keep or hand to a licensing body.</p>
    <p class="fine">SetSorter is ready now. The music log is next.</p>
    <a class="btn ghost" href="#/setsorter" style="justify-self:start">Go to SetSorter</a>`;
}

/* ---- SetSorter */
async function pageSetsorter() {
  if (ss.phase === "pick") {
    try { const v = await api("setsorter/view"); if (v.rows.length) { ss.view = v; ss.phase = "result"; await loadDrives(); } } catch (e) { /* nothing yet */ }
  }
  if (ss.phase === "working") {
    return `<h1>SetSorter</h1><div class="working">${wheel("working")}<div id="workinfo">${workInfoHtml(ss.job)}</div></div>`;
  }
  if (ss.phase === "result") return resultHtml();
  const folder = ss.folder || state.profile.last_folder || "";
  return `<header><h1>SetSorter</h1><p class="muted" style="margin-top:8px">Choose the folder with the tracks you want to play.</p></header>
    <div class="steps"><div class="pathrow"><input type="text" id="folder" data-bind="ss.folder" value="${esc(folder)}" placeholder="/home/you/Music/Friday" aria-label="Track folder">
      <button class="btn ghost" data-act="browse">Browse</button></div>
      <div><button class="btn" data-act="analyse">Build my set</button></div>
      <p class="fine">Key and BPM come from your file tags when they exist. Anything missing is worked out from the audio, which takes a while on older laptops the first time.</p></div>`;
}

const ARCS = [["up", "Low to high"], ["down", "High to low"], ["mountain", "Peak in the middle"]];
function rowHtml(r) {
  const est = (src, v, what) => (src === "detected" ? `<span class="est" title="${what} estimated from the audio, so it may be off">${v}</span>` : v);
  const key = r.key ? est(r.key_src, esc(r.key), "Key") : "?";
  const bpm = r.bpm ? est(r.bpm_src, Math.round(r.bpm), "BPM") : "?";
  return `<tr draggable="true" data-pos="${r.pos}"><td class="pos num">${r.pos}</td>
    <td class="title"><b>${esc(r.name)}</b>${r.artist ? `<small>${esc(r.artist)}</small>` : ""}</td>
    <td class="num">${key}</td><td class="num">${bpm}</td>
    <td class="num"><span class="ebar"><i style="width:${Math.round(r.energy * 100)}%"></i></span>${Math.round(1 + 9 * r.energy)}</td>
    <td class="${r.bad ? "flag" : "muted"}">${esc(r.note)}${r.bad && r.reasons.length ? `<small>${esc(r.reasons.join("; "))}</small>` : ""}</td>
    <td class="acts"><button data-act="up" data-pos="${r.pos}" aria-label="Move ${esc(r.name)} up">▲</button><button data-act="down" data-pos="${r.pos}" aria-label="Move ${esc(r.name)} down">▼</button><button data-act="remove" data-pos="${r.pos}" aria-label="Remove ${esc(r.name)}">✕</button></td></tr>`;
}
function resultHtml() {
  const v = ss.view;
  return `<header><h1>Your set</h1></header>
    <div class="summary"><div class="seg" role="group" aria-label="Energy">${ARCS.map(([id, l]) => `<button class="${v.arc === id ? "on" : ""}" data-act="arc" data-arc="${id}">${l}</button>`).join("")}</div>
      <div><button class="btn ghost small" data-act="auto">Re-order automatically</button> <button class="btn ghost small" data-act="newset">New set</button></div></div>
    <div class="notes">${v.notes.map((n) => `<p>${esc(n)}</p>`).join("")}
      <p>${v.flagged ? `<b style="color:var(--coral)">${v.flagged} transition${v.flagged === 1 ? "" : "s"} to check by ear.</b>` : "No flagged transitions."}
      Drag rows or use the arrows to change the order. Dotted underline means estimated from audio.</p></div>
    <div class="tablewrap"><table><thead><tr><th></th><th>Track</th><th>Key</th><th>BPM</th><th>Energy</th><th>Transition from previous</th><th></th></tr></thead>
      <tbody>${v.rows.map(rowHtml).join("")}</tbody></table></div>
    ${v.aside.length ? `<section class="aside"><h3>Set aside (${v.aside.length})</h3><p class="fine">These didn't mix cleanly, so they were left out rather than forced in.</p>
      ${v.aside.map((a) => `<div class="item"><div><b>${esc(a.name)}</b> <span class="muted">${esc(a.key || "?")}, ${a.bpm ? Math.round(a.bpm) : "?"} BPM</span><small>${esc(a.reason)}</small></div>
      <button class="btn ghost small" data-act="add" data-n="${a.n}">Add back</button></div>`).join("")}</section>` : ""}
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

/* ---- Find music */
function searchHref(src, q) { return q && src.search ? src.search.replace("{q}", encodeURIComponent(q)) : src.url; }
async function pageFind() {
  if (!find.data) find.data = await api("sources");
  const d = find.data;
  return `<header><h1>Find music</h1><p class="muted" style="margin-top:8px">Buy it, get it free from the artist, or join a pool. All legal, all in one place.</p></header>
    <label class="field" style="max-width:520px"><span>Track or artist</span><input type="text" data-bind="find.q" value="${esc(find.q)}" placeholder="Search the stores below" autocomplete="off"></label>
    ${d.groups.map((g) => `<section class="group"><h2>${esc(g.title)}</h2><p class="muted">${esc(g.blurb)}</p>
      ${g.sources.map((s) => `<div class="src"><div><h3>${esc(s.name)}</h3><p>${esc(s.blurb)}</p></div>
        <div class="links">${s.search ? `<a class="btn small" data-search="${esc(s.search)}" data-url="${esc(s.url)}" href="${esc(searchHref(s, find.q))}" target="_blank" rel="noopener">Search</a>` : ""}
        <a class="btn ghost small" href="${esc(s.url)}" target="_blank" rel="noopener">Open site</a></div></div>`).join("")}</section>`).join("")}
    <section class="group"><h2>Getting exclusives</h2><p class="muted">Exclusives come from relationships, not a download button.</p>
      ${d.exclusives.map((x) => `<div class="src"><div><h3>${esc(x.title)}</h3><p>${esc(x.text)}</p></div>${x.status === "planned" ? '<span class="tag">Planned</span>' : ""}</div>`).join("")}</section>
    <p class="fine">${esc(d.licence_note)} JogWheel isn't affiliated with these services.</p>`;
}

/* ---- Settings */
async function pageSettings() {
  const p = state.profile;
  return `<header><h1>Settings</h1></header>
    <section class="cols2"><form class="formgrid" data-form="profile"><h2>Your profile</h2>
      <label class="field"><span>DJ name</span><input type="text" id="dj" value="${esc(p.dj_name)}" required></label>
      <label class="field"><span>City</span><input type="text" id="city" value="${esc(p.city)}"></label>
      <label class="field"><span>Country</span><input type="text" id="country" list="countries" value="${esc(p.country)}"></label>
      <datalist id="countries">${COUNTRIES.map((c) => `<option value="${c}">`).join("")}</datalist>
      <div><button class="btn" type="submit">Save profile</button></div></form>
    <div class="formgrid"><h2>Updates</h2><p>You have version <b>${esc(state.version)}</b>.</p>
      <div><button class="btn" data-act="check-update">Check for updates</button></div><div id="upd"></div></div></section>
    <p class="fine">Running on ${esc(state.os)}. Your settings are kept in ${esc(state.config_dir)}, so updating never touches them.</p>`;
}

/* ------------------------------------------------------------ router */
async function render() {
  const route = (location.hash || "#/home").replace(/^#\//, "").split("?")[0] || "home";
  if (!state.profile.onboarded && route !== "welcome") { location.hash = "#/welcome"; return; }
  const pages = { welcome: pageWelcome, home: pageHome, setsorter: pageSetsorter, musiclog: pageMusicLog, find: pageFind, settings: pageSettings };
  const y = window.scrollY;
  const html = await (pages[route] || pageHome)();
  $("#app").innerHTML = route === "welcome" ? html : shell(route, html);
  window.scrollTo(0, y);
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

function updateHtml(i) {
  const out = [`<p>${esc(i.message)}</p>`];
  if (i.previous_failure) out.push(`<p class="fine" style="color:var(--coral)">Version ${esc(i.previous_failure.version)} didn't start on this computer (${esc(i.previous_failure.reason)}), so JogWheel went back to the version you had.</p>`);
  if (i.newer) {
    if (i.size || i.signed) out.push(`<p class="fine">${i.size ? "Download size " + fmtBytes(i.size) + ". " : ""}${i.signed ? "This release is signed, and JogWheel checks the signature before installing anything." : ""}</p>`);
    if (i.notes) out.push(`<p class="fine" style="white-space:pre-wrap">${esc(i.notes)}</p>`);
    if (i.can_install) out.push('<button class="btn" data-act="apply-update">Update now</button>');
    else {
      if (i.blocked_message) out.push(`<p class="fine">${esc(i.blocked_message)}</p>`);
      if (i.blocked === "failed_before") out.push('<button class="btn ghost" data-act="apply-update" data-force="1">Try again anyway</button>');
      if (i.page && i.blocked !== "git") out.push(`<a class="btn ghost" href="${esc(i.page)}" target="_blank" rel="noopener">Open release page</a>`);
    }
  }
  return out.join(" ");
}

const actions = {
  browse: () => folderPicker($("#folder").value, (p) => { ss.folder = p; $("#folder").value = p; }),
  "browse-dest": () => folderPicker(ss.exp.dest, (p) => { ss.exp.dest = p; refreshExport(); }),
  async analyse() {
    const folder = ($("#folder").value || "").trim();
    if (!folder) return toast("Choose a folder first.");
    ss.folder = folder;
    try {
      const { job } = await api("setsorter/start", { path: folder });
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
  up: (el) => { const n = +el.dataset.pos; if (n > 1) edit("move", [n, n - 1]); },
  down: (el) => { const n = +el.dataset.pos; if (n < ss.view.rows.length) edit("move", [n, n + 1]); },
  remove: (el) => edit("remove", [+el.dataset.pos]),
  add: (el) => edit("add", [+el.dataset.n]),
  arc: (el) => edit("arc", [el.dataset.arc]),
  auto: () => edit("auto", []),
  newset: () => { ss.phase = "pick"; ss.view = null; ss.exp.result = null; render(); },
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

document.addEventListener("click", (ev) => {
  const el = ev.target.closest("[data-act]");
  if (el && actions[el.dataset.act]) { ev.preventDefault(); actions[el.dataset.act](el); }
});

function bindValue(el) {
  const [root, key] = el.dataset.bind.split(".");
  const val = el.type === "checkbox" ? el.checked : el.value;
  if (root === "exp") {
    ss.exp[key] = val;
    if (key === "destPick" && val !== "other") ss.exp.dest = val;
    if (key === "destPick" && val === "other") ss.exp.dest = "";
  } else if (root === "ss") ss[key] = val;
  else if (root === "find") {
    find.q = val;
    document.querySelectorAll("a[data-search]").forEach((a) => {
      a.href = searchHref({ search: a.dataset.search, url: a.dataset.url }, val);
    });
  }
  if (el.hasAttribute("data-rerender")) refreshExport();
}
document.addEventListener("input", (ev) => { const el = ev.target.closest("[data-bind]"); if (el && !el.hasAttribute("data-rerender") && el.type !== "checkbox") bindValue(el); });
document.addEventListener("change", (ev) => { const el = ev.target.closest("[data-bind]"); if (el && (el.hasAttribute("data-rerender") || el.type === "checkbox")) bindValue(el); });

document.addEventListener("submit", async (ev) => {
  const form = ev.target.closest("[data-form]");
  if (!form) return;
  ev.preventDefault();
  try {
    state.profile = await api("profile", { dj_name: $("#dj").value, city: $("#city").value, country: $("#country").value });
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

/* folder picker */
async function folderPicker(start, onPick) {
  let d, drives = [];
  try { drives = (await api("drives")).drives; } catch (e) { /* none */ }
  const close = () => { $("#modal").innerHTML = ""; $("#modal").onclick = null; document.removeEventListener("keydown", esc_); };
  const esc_ = (e) => e.key === "Escape" && close();
  async function load(p) {
    try { d = await api("fs?path=" + encodeURIComponent(p || "")); } catch (e) { return toast(e.message); }
    draw();
  }
  function draw() {
    $("#modal").innerHTML = `<div class="dialog" role="dialog" aria-modal="true" aria-label="Choose a folder"><header><h3>Choose a folder</h3></header>
      <div class="path">${esc(d.path)}</div>
      <div class="quick"><button class="btn ghost small" data-go="${esc(d.music)}">Music</button><button class="btn ghost small" data-go="${esc(d.home)}">Home</button>
        ${drives.map((x) => `<button class="btn ghost small" data-go="${esc(x.path)}">${esc(x.label)}</button>`).join("")}</div>
      <ul>${d.parent ? `<li><button data-go="${esc(d.parent)}">.. up one level</button></li>` : ""}${d.dirs.map((x) => `<li><button data-go="${esc(x.path)}">${esc(x.name)}</button></li>`).join("")}</ul>
      <footer><span class="muted">${d.audio} track${d.audio === 1 ? "" : "s"} here</span><div><button class="btn ghost" data-close>Cancel</button> <button class="btn" data-use>Use this folder</button></div></footer></div>`;
  }
  $("#modal").onclick = (ev) => {
    const t = ev.target;
    if (t.id === "modal" || t.closest("[data-close]")) return close();
    const go = t.closest("[data-go]");
    if (go) return load(go.dataset.go);
    if (t.closest("[data-use]")) { onPick(d.path); close(); }
  };
  document.addEventListener("keydown", esc_);
  load(start);
}

/* ------------------------------------------------------------ start */
(async function boot() {
  try { state = await api("state"); } catch (e) { $("#app").innerHTML = `<p style="padding:30px">Couldn't reach JogWheel (${esc(e.message)}). Reload the page.</p>`; return; }
  window.addEventListener("hashchange", render);
  try {  // a page reload mid-analysis picks the running job back up
    const active = (await api("jobs/active")).jobs.find((j) => j.kind === "setsorter");
    if (active) { ss.job = active; ss.phase = "working"; trackAnalysis(active.id); }
  } catch (e) { /* nothing running */ }
  if (!location.hash) location.hash = state.profile.onboarded ? "#/home" : "#/welcome";
  else render();
})();
