// Panel de cocina: bloqueo con avatares y, al entrar, las vistas del marco original con su barra lateral:
// Hoy, Calendario, Tiempo, Casa y Tareas. Sin dependencias ni compilación.
"use strict";

const $ = (id) => document.getElementById(id);
const REFRESH_MS = 60_000;
const ES = "es-ES";
const CAL_NAME = "Rim y Pablo";

const state = {
  tv: { channels: null, current: null, playing: false, hls: null, error: null,
        hasList: false, myList: null, tab: null, q: "", group: "", hasPod: false },
  pod: { lib: null, feed: null, ep: null, playing: false, busy: false, synced: 0, error: null },
  users: [], user: null, view: "hoy", home: null, house: null, power: null, trips: {}, list: null, weatherDay: null,
  pending: {}, busy: null, houseError: null, priceTip: {},
  notes: { list: null, colors: [], max: 300, color: null, draft: "", confirm: null, confirmTimer: null, busy: false, error: null,
           seen: {}, notified: new Set(), fresh: new Set(), toastTimer: null },  // seen: hasta qué nota ha visto cada uno
  maint: { list: null, max: 80, editing: null, every: null, touched: false, busy: false },  // mantenimiento de la casa
  tickets: { data: null, month: null, market: null, error: false },  // tickets del súper; month null: el actual
  menu: [], menuWeek: 0, menuBusy: null,  // menú de esta semana y de la siguiente
  idleMs: 120_000, idleTimer: null,
  importaHidden: new Set(),  // chips de «Ahora importa» quitados al tocarlos, hasta que el servidor los olvide
  wifi: null, wifiAt: 0,     // wifi de invitados (null: sin configurar)
  music: { data: null, lastPlaying: 0, busy: false },
  // Wifi de invitados con UniFi: on (null sin saber, false sin consola), quién espera y los «Ahora no» de esta tablet
  guests: { on: null, checkedAt: 0, list: [], hidden: new Set(), busy: null, error: null, seen: new Set() },  // «Sonando ahora»: el Echo de la cocina
  // Reloj nocturno (docs/TABLET.md): cfg {desde, hasta} en minutos desde las 00:00, o null sin noche
  night: { cfg: null, brightness: 10, offMin: 10, inWindow: false, shown: false, off: false, last: Date.now(), saved: null },
};

// ---------- Iconos (trazos de Lucide, licencia ISC) ----------

const ICONS = {
  hoy: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/><rect x="7" y="13" width="4" height="4" rx="1"/>',
  calendario: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18M8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01M16 18h.01"/>',
  tiempo: '<path d="M14 4v10.54a4 4 0 1 1-4 0V4a2 2 0 0 1 4 0Z"/>',
  casa: '<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  energia: '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>',
  consumo: '<path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
  tareas: '<path d="m3 17 2 2 4-4M3 7l2 2 4-4M13 6h8M13 12h8M13 18h8"/>',
  tickets: '<path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1Z"/><path d="M8 8h8M8 12h8M8 16h5"/>',
  refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
  sleep: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
  tv: '<rect x="2" y="7" width="20" height="14" rx="2"/><path d="m17 2-5 5-5-5"/>',
};
const LABELS = { hoy: "Hoy", calendario: "Calendario", tiempo: "Tiempo", casa: "Casa", energia: "Energía", consumo: "Consumo", tickets: "Tickets", tareas: "Tareas", tv: "TV", refresh: "Actualizar", sleep: "Dormir" };
const icon = (name) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`;

// ---------- Utilidades ----------

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const hm = (d) => d.toLocaleTimeString(ES, { hour: "2-digit", minute: "2-digit" });
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const euros = (v) => v == null ? "–" : v.toLocaleString(ES, { minimumFractionDigits: 3, maximumFractionDigits: 3 });
const dayKey = (d) => d.toLocaleDateString("sv-SE"); // AAAA-MM-DD en hora local
const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const localTime = (iso) => new Date(iso); // las horas de la luz vienen sin zona: el navegador las toma como locales
const wdShort = (d) => cap(d.toLocaleDateString(ES, { weekday: "short" }).replace(".", ""));

function dateLine(now) {
  return `<b>${cap(now.toLocaleDateString(ES, { weekday: "long" }))}</b> ${now.toLocaleDateString(ES, { day: "numeric", month: "long" })}`;
}

function dayLabel(d, today) {
  const diff = Math.round((startOfDay(d) - startOfDay(today)) / 86_400_000);
  if (diff === 0) return "Hoy";
  if (diff === 1) return "Mañana";
  return cap(d.toLocaleDateString(ES, { weekday: "long", day: "numeric", month: "short" }));
}
const relDay = (d, now) => { const l = dayLabel(d, now); return l === "Hoy" || l === "Mañana" ? l.toLowerCase() : l; };

// WMO (Open-Meteo) → emoji y descripción
function wmo(code, isDay = true) {
  if (code === 0) return isDay ? "☀️" : "🌙";
  if (code <= 2) return isDay ? "🌤️" : "☁️";
  if (code === 3) return "☁️";
  if (code <= 48) return "🌫️";
  if (code <= 57) return "🌦️";
  if (code <= 67) return "🌧️";
  if (code <= 77) return "🌨️";
  if (code <= 82) return "🌧️";
  if (code <= 86) return "🌨️";
  return "⛈️";
}
function wmoText(code) {
  if (code === 0) return "Despejado";
  if (code <= 2) return "Parcialmente nuboso";
  if (code === 3) return "Nublado";
  if (code <= 48) return "Niebla";
  if (code <= 57) return "Llovizna";
  if (code <= 67) return "Lluvia";
  if (code <= 77) return "Nieve";
  if (code <= 82) return "Chubascos";
  if (code <= 86) return "Chubascos de nieve";
  return "Tormenta";
}

// Verde → ámbar → rojo según el precio entre el mínimo y el máximo del día (priceColor del original)
function mix(a, b, t) {
  const p = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const [x, y] = [p(a), p(b)];
  return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * t)).join(",")})`;
}
function priceColor(v, min, max) {
  const t = max > min ? Math.min(1, Math.max(0, (v - min) / (max - min))) : 0;
  return t < 0.5 ? mix("#3BA55C", "#F5A623", t * 2) : mix("#F5A623", "#D9483B", (t - 0.5) * 2);
}

function head(ic, title, tint, extra = "") {
  return `<div class="head" style="--tint:${tint}"><span class="ic">${ic}</span><h2>${esc(title)}</h2>${extra}</div>`;
}
function staleNote(block) {
  if (!block || !block.stale || !block.updated) return "";
  return `<p class="stale">Sin actualizar desde las ${hm(new Date(block.updated * 1000))}</p>`;
}

// ---------- Datos derivados ----------

const weather = () => state.home?.tiempo?.data;
const energy = () => state.home?.luz?.data;
const car = () => state.home?.coche?.data;
const lists = () => state.home?.recordatorios?.data || [];

function dailyFor(d) {
  const w = weather();
  if (!w) return null;
  const i = w.daily.time.indexOf(dayKey(d));
  if (i < 0) return null;
  return { code: w.daily.weather_code[i], max: w.daily.temperature_2m_max[i], min: w.daily.temperature_2m_min[i],
    rain: w.daily.precipitation_probability_max[i], sunrise: w.daily.sunrise[i], sunset: w.daily.sunset[i] };
}

// El calendario de los dos y los extra que solo enseña el panel (festivos, F1 y fútbol), cada uno con su color
function events() {
  const own = (state.home?.calendario?.data || []).map((ev) => ({ ...ev, calendario: CAL_NAME, propio: true }));
  return own.concat(state.home?.calendarios_extra?.data || []).map((ev) => {
    const start = ev.all_day ? new Date(ev.start + "T00:00") : new Date(ev.start);
    const end = ev.end ? (ev.all_day ? new Date(ev.end + "T00:00") : new Date(ev.end)) : start;
    return { ...ev, startD: start, endD: end };
  }).sort((a, b) => a.startD - b.startD || (b.all_day - a.all_day));
}

// Los de un día: los de todo el día que lo cubren y los que empiezan ese día
function eventsOn(day, all) {
  const from = startOfDay(day), to = addDays(from, 1);
  return all.filter((e) => e.all_day ? e.startD < to && e.endD > from : e.startD >= from && e.startD < to);
}

// ---------- Cielo y reloj ----------

function skyFor(now) {
  const d = dailyFor(now);
  const base = startOfDay(now);
  const rise = d ? new Date(d.sunrise) : new Date(+base + 8 * 3600e3);
  const set = d ? new Date(d.sunset) : new Date(+base + 19 * 3600e3);
  const m = 60_000;
  if (now < rise - 45 * m || now > +set + 60 * m) return "night";
  if (now < +rise + 60 * m) return "dawn";
  if (now < set - 60 * m) return "day";
  return "dusk";
}

// Modo oscuro: «auto» (del atardecer al amanecer), «siempre» o «nunca», según pantalla.modo_oscuro
function applyTheme(now) {
  const mode = state.darkMode || "auto";
  const sky = skyFor(now);
  const dark = mode === "siempre" || (mode !== "nunca" && (sky === "night" || (sky === "dusk" && now > sunsetOf(now))));
  const root = document.documentElement;
  if ((root.dataset.theme === "dark") === dark) return;
  if (dark) root.dataset.theme = "dark"; else delete root.dataset.theme;
  document.querySelector('meta[name="theme-color"]').content = dark ? "#171411" : "#F7EEE2";
  if (state.user) render();  // los colores que se calculan al pintar
}
function sunsetOf(now) {
  const d = dailyFor(now);
  return d ? new Date(d.sunset) : new Date(+startOfDay(now) + 19 * 3600e3);
}

function tick() {
  const now = new Date();
  applyTheme(now);
  const sky = skyFor(now);
  $("lock").dataset.sky = sky;
  $("band").dataset.sky = sky;
  $("lock-clock").textContent = hm(now);
  $("clock").textContent = hm(now);
  $("lock-date").innerHTML = dateLine(now);
  $("date").innerHTML = dateLine(now);
  const [h, m] = hm(now).split(":");
  $("rail-clock").innerHTML = `<span>${h}</span><span>${m}</span>`;
  if (state.user && state.view === "hoy") renderNext();
  renderNight(now);
  nightCheck(now);
  photoCheck(now);
}

// ---------- Bloqueo, personas y navegación ----------

const initial = (u) => esc(u.nombre.charAt(0).toUpperCase());
const faceStyle = (u) => `--c:${esc(u.color)}${u.foto ? `;background-image:url('${esc(u.foto)}')` : ""}`;

function renderAvatars() {
  $("avatars").innerHTML = state.users.map((u) => `
    <button class="avatar" data-id="${esc(u.id)}" aria-label="Entrar como ${esc(u.nombre)}">
      <span class="face" style="${faceStyle(u)}">${u.foto ? "" : initial(u)}</span>
      <span class="name">${esc(u.nombre)}</span>
    </button>`).join("");
  $("avatars").querySelectorAll(".avatar").forEach((b) => b.addEventListener("click", () => enter(b.dataset.id)));
}

// Las fotos de los avatares se ponen en /casa: si alguien cambia la suya, la tablet la enseña sin recargar
async function refreshUsers() {
  try {
    const { usuarios } = await getJSON("/api/usuarios");
    if (JSON.stringify(usuarios) === JSON.stringify(state.users)) return;
    state.users = usuarios;
    renderAvatars();
    renderLockNotes();
    if (state.user) {
      state.user = usuarios.find((u) => u.id === state.user.id) || state.user;
      renderMe();
    }
  } catch (e) { console.warn(e); }
}

function renderMe() {
  $("me").setAttribute("style", faceStyle(state.user));
  $("me").textContent = state.user.foto ? "" : state.user.nombre.charAt(0).toUpperCase();
}

// ---------- Fotos en el bloqueo (docs/FOTOS.md) ----------
// Un álbum de Immich, una foto cada pocos minutos con un fundido. Sin álbum, o si Immich falla, el cielo de siempre;
// de noche no hay fotos (sale el reloj nocturno). Solo se piden con el bloqueo a la vista.

state.photos = { queue: [], every: 300_000, next: 0, busy: false };

function photoCheck(now) {
  const p = state.photos, box = $("lock-photos");
  const off = inNight(now) || !box.querySelector(".on");
  box.hidden = off;
  $("lock").classList.toggle("with-photo", !off);
  if (state.users?.length && !state.user && !inNight(now) && !document.hidden && !p.busy && Date.now() >= p.next) nextPhoto();
}

async function nextPhoto() {
  const p = state.photos;
  p.busy = true;
  p.next = Date.now() + 60_000;  // si falla, no se insiste hasta dentro de un minuto
  try {
    if (!p.queue.length) {
      const d = await getJSON("/api/fotos");
      p.queue = d.fotos;
      p.every = d.cada_s * 1000;
    }
    const key = p.queue.pop();
    if (key) {
      const img = new Image(), src = `/api/fotos/${encodeURIComponent(key)}`;
      img.src = src;
      img.alt = "";
      await img.decode();
      const [a, b] = $("lock-photos").children, back = a.classList.contains("on") ? b : a;
      const blur = document.createElement("i");
      blur.style.backgroundImage = `url("${src}")`;
      back.replaceChildren(blur, img);
      back.classList.toggle("tall", img.naturalHeight > img.naturalWidth);
      back.classList.add("on");
      (back === a ? b : a).classList.remove("on");
      p.next = Date.now() + p.every;
    } else p.next = Date.now() + 10 * 60_000;  // sin álbum: se vuelve a mirar por si se configura
  } catch (e) { console.warn(e); }
  p.busy = false;
  photoCheck(new Date());
}

function enter(id) {
  state.user = state.users.find((u) => u.id === id) || null;
  if (!state.user) return;
  renderMe();
  $("lock").hidden = true;
  $("main").hidden = false;
  go("hoy");
  loadTrips();
  renderNotesBadge();
  loadNotes();  // y si la otra persona ha dejado notas que no ha visto, el aviso
  resetIdle();
}

function lock() {
  stopTV();
  state.user = null;
  state.list = null;
  closeModal();
  closeNoteForm();
  closeMaintForm();
  hideNoteToast();
  Object.assign(state.notes, { draft: "", notified: new Set(), fresh: new Set() });  // al volver a entrar, se avisa otra vez
  renderLockNotes();
  $("main").hidden = true;
  $("lock").hidden = false;
}

function go(view) {
  state.view = view;
  if (view === "casa") { loadHouse(); loadWifi(); }
  if (view === "consumo") loadConsumption();
  if (view === "tickets") { Object.assign(state.tickets, { month: null, market: null }); loadTickets(); }
  if (view === "tareas") { loadMenu(); loadNotes(); markNotesSeen(); loadMaint(); }
  else state.notes.fresh.clear();  // el resaltado de las nuevas dura lo que se está en Tareas
  if (view === "tv") loadTV();  // al salir de TV la tele no se para: se queda en pequeño (placePlayer)
  document.querySelectorAll(".view").forEach((v) => { v.hidden = v.dataset.view !== view; });
  placePlayer();
  document.querySelectorAll(".nav[data-go]").forEach((b) => {
    const on = b.dataset.go === view;
    b.classList.toggle("on", on);
    b.setAttribute("aria-current", on ? "page" : "false");
  });
  render();
}

function setupRail() {
  document.querySelectorAll(".nav[data-go], .nav[data-action]").forEach((b) => {
    const name = b.dataset.go || b.dataset.action;
    b.innerHTML = `${icon(name)}<span>${LABELS[name]}</span>`;
    b.addEventListener("click", () => {
      if (b.dataset.go) go(b.dataset.go);
      else if (name === "refresh") { loadHome(); loadTrips(); loadHouse(); loadConsumption(); }
      else if (name === "sleep") { lock(); if (inNight(new Date())) showNight(); }
    });
  });
  $("me").addEventListener("click", lock);
  $("alerts").addEventListener("click", openAlerts);
  $("timer-fab").addEventListener("click", openTimers);
  $("wifi").addEventListener("click", openWifi);
  // La tele en pequeño: ⤢ vuelve a TV, ✕ la quita. Y que siga al recuadro al girar, cambiar de tamaño o desplazarse.
  $("tv-player").querySelector('[data-mini="open"]').addEventListener("click", () => go("tv"));
  $("tv-player").querySelector('[data-mini="close"]').addEventListener("click", stopTV);
  setupMiniDrag();
  addEventListener("resize", () => requestAnimationFrame(placePlayer));
  document.addEventListener("scroll", () => requestAnimationFrame(placePlayer), { capture: true, passive: true });
  if (window.ResizeObserver) new ResizeObserver(() => placePlayer()).observe($("tv-screen"));
  setupPodcasts();
}

// ---------- Avisos de mantenimiento ----------

const BELL = '<path d="M10.268 21a2 2 0 0 0 3.464 0"/><path d="M3.262 15.326A1 1 0 0 0 4 17h16a1 1 0 0 0 .74-1.673C19.41 13.956 18 12.499 18 8A6 6 0 0 0 6 8c0 4.499-1.411 5.956-2.738 7.326"/>';

// La campana: lo de «Ahora importa» y los avisos de mantenimiento, en una sola lista que se abre desde cualquier vista
function renderAlerts() {
  const imp = importaList().length, av = (state.home?.avisos || []).length;
  const b = $("alerts");
  b.hidden = !(imp + av) || !state.user;
  b.classList.toggle("calm", !av);  // solo «Ahora importa»: el número no va en rojo
  b.innerHTML = `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${BELL}</svg><span>Avisos</span><em>${imp + av}</em>`;
  if (!$("modal").hidden && $("modal").dataset.kind === "avisos") fillAlerts();  // abierta: al día
}

function openAlerts(focus) {
  state.alertsFocus = typeof focus === "string" ? focus : null;
  $("modal").dataset.kind = "avisos";
  fillAlerts();
  $("modal").hidden = false;
  const row = state.alertsFocus && $("modal-extra").querySelector(".imp-row.focus");
  if (row) row.scrollIntoView({ block: "nearest" });
  $("modal-close").focus();
}

function fillAlerts() {
  const imp = importaList(), av = state.home?.avisos || [];
  if (!imp.length && !av.length) { closeModal(); return; }
  const n = imp.length + av.length;
  $("modal").querySelector(".modal-card").setAttribute("style", `--event:${av.length ? "#D9483B" : "#E08A00"}`);
  $("modal-cal").textContent = imp.length && av.length ? "AHORA IMPORTA · AVISOS" : imp.length ? "AHORA IMPORTA" : "AVISOS";
  $("modal-title").textContent = n === 1 ? "Una cosa que mirar" : `${n} cosas que mirar`;
  $("modal-when").textContent = "";
  const extra = $("modal-extra");
  extra.classList.add("rich");
  extra.innerHTML = (imp.length ? `<div class="imp-list">${imp.map((c) => {
    const go = c.vista && state.user && IMPORTA_VISTA[c.vista]
      ? `<button class="k-btn" data-vista="${esc(c.vista)}">${IMPORTA_VISTA[c.vista]}</button>` : "";
    const seen = c.quitable ? `<button class="k-btn" data-seen="${esc(c.id)}">Ya lo he visto</button>` : "";
    return `<div class="imp-row${c.id === state.alertsFocus ? " focus" : ""}" style="--tint:${IMPORTA_TINT[c.tipo] || "#6E6358"}">` +
      `<span class="e">${esc(c.emoji)}</span><div class="grow"><p>${esc(c.texto)}</p>` +
      `${go || seen ? `<div class="imp-acts">${go}${seen}</div>` : ""}</div></div>`;
  }).join("")}</div>` : "") +
    (av.length ? `${imp.length ? '<p class="imp-h">Para revisar</p>' : ""}<ul class="av-list">${av.map((a) =>
      `<li>${esc(a.texto)}</li>`).join("")}</ul>` : "");
  extra.querySelectorAll("[data-vista]").forEach((b) => b.addEventListener("click", () => { closeModal(); go(b.dataset.vista); }));
  extra.querySelectorAll("[data-seen]").forEach((b) => b.addEventListener("click", () => seenImporta(b.dataset.seen)));
}

function resetIdle() {
  clearTimeout(state.idleTimer);
  // Con la tele puesta no se vuelve a la pantalla de bloqueo
  if (state.user) state.idleTimer = setTimeout(() => (state.tv.playing || state.pod.playing ? resetIdle() : lock()), state.idleMs);
}

// ---------- «Sonando ahora» (el Echo de la cocina) ----------
// Sale en Hoy (cuarta tarjeta abajo) y en el bloqueo mientras suena; en pausa se queda 3 min para poder reanudar.

const MUSIC_GRACE_MS = 3 * 60_000;

async function loadMusic() {
  try {
    const d = (await getJSON("/api/musica")).data;
    if (!state.music.busy) state.music.data = d;
    if (d?.estado === "playing") state.music.lastPlaying = Date.now();
  } catch (e) { console.warn(e); }
  renderNowPlaying();
}

// La carátula la baja el servidor (la tablet no habla con Home Assistant); sin ella, o si falla, la nota
function coverHTML(m) {
  return m?.caratula
    ? `<img src="/api/musica/caratula?v=${encodeURIComponent(m.caratula)}" alt="" onerror="this.replaceWith('🎵')">`
    : "🎵";
}

function nowPlayingVisible() {
  const m = state.music.data;
  if (!m || !m.titulo) return false;
  return m.estado === "playing" || (m.estado === "paused" && Date.now() - state.music.lastPlaying < MUSIC_GRACE_MS);
}

function nowPlayingHTML(m, inHoy) {
  const playing = m.estado === "playing";
  const dis = state.music.busy ? "disabled" : "";
  return `<div class="np-art">${coverHTML(m)}</div>
    <div class="np-meta"><span class="np-lbl">${playing ? "🎵 SONANDO AHORA" : "⏸ EN PAUSA"}</span>
      <b>${esc(m.titulo)}</b><span>${esc([m.artista, inHoy ? null : m.album].filter(Boolean).join(" · "))}</span></div>
    <div class="np-ctl">
      <button class="rb play" data-np="play_pause" aria-label="${playing ? "Pausar" : "Reproducir"}" ${dis}>${playing ? "⏸" : "▶"}</button>
      <button class="rb" data-np="next" aria-label="Siguiente" ${dis}>⏭</button>
    </div>`;
}

function renderNowPlaying() {
  const m = state.music.data, show = nowPlayingVisible();
  // Lo que ya está pintado no se repinta si no cambia: así la carátula no parpadea cada pocos segundos
  const paint = (el, html) => { if (el.dataset.html !== html) { el.innerHTML = html; el.dataset.html = html; } };
  for (const [id, inHoy] of [["lock-music", false], ["music-mini", true]]) {
    const el = $(id);
    el.hidden = !show;
    if (!show) continue;
    paint(el, nowPlayingHTML(m, inHoy));
    el.querySelectorAll("[data-np]").forEach((b) => { b.onclick = (e) => { e.stopPropagation(); musicCommand(b.dataset.np); }; });
  }
}

async function musicCommand(accion) {
  if (state.music.busy) return;
  const m = state.music.data;
  if (accion === "play_pause" && m) {  // al momento en la pantalla; lo de verdad llega con la respuesta
    m.estado = m.estado === "playing" ? "paused" : "playing";
    if (m.estado === "paused") state.music.lastPlaying = Date.now();
  }
  state.music.busy = true;
  renderNowPlaying();
  try {
    const r = await fetch("/api/casa/musica", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ accion }) });
    if (r.ok) state.house = await r.json();
  } catch (e) { console.warn(e); }
  state.music.busy = false;
  loadMusic();
}

// ---------- Reloj nocturno y despertar por movimiento (docs/TABLET.md) ----------
// De noche, tras un rato en el bloqueo sin tocar, un reloj grande y tenue con el brillo bajo; sin movimiento ni
// toques, la pantalla se apaga. El brillo, el apagado y el movimiento usan la API JavaScript de Fully Kiosk (objeto
// «fully», que solo existe dentro de Fully); en otro navegador solo sale el reloj oscuro.

function fullyCall(name, ...args) {
  const f = window.fully;
  if (!f || typeof f[name] !== "function") return undefined;
  try { return f[name](...args); } catch (e) { console.warn(e); return undefined; }
}

function inNight(now) {
  const n = state.night.cfg;
  if (!n) return false;
  const m = now.getHours() * 60 + now.getMinutes();
  return n.desde < n.hasta ? m >= n.desde && m < n.hasta : m >= n.desde || m < n.hasta;
}

// Con algo en marcha no se duerme: la tele, un podcast, un temporizador o una alarma de cocina
function screenBusy() {
  return state.tv.playing || state.pod.playing || !!state.kitchen.data?.temporizadores?.length || !$("k-alert").hidden;
}

function showNight() {
  const n = state.night;
  if (n.shown) return;
  n.shown = true;
  const b = fullyCall("getScreenBrightness");
  if (typeof b === "number" && b > n.brightness) n.saved = b;
  fullyCall("setScreenBrightness", n.brightness);
  closeModal();
  renderNight(new Date());
  $("night").hidden = false;
}

// Un toque, movimiento, una alarma o el final de la noche: pantalla encendida, brillo de antes y fuera el reloj
function wakeScreen() {
  const n = state.night;
  n.last = Date.now();
  if (n.off) { fullyCall("turnScreenOn"); n.off = false; }
  if (!n.shown) return;
  n.shown = false;
  $("night").hidden = true;
  if (n.saved != null) { fullyCall("setScreenBrightness", n.saved); n.saved = null; }
}

function nightCheck(now) {
  const n = state.night;
  if (!inNight(now)) {
    if (n.inWindow) wakeScreen();  // se acaba la noche: la tablet se enciende sola por la mañana
    n.inWindow = false;
    return;
  }
  n.inWindow = true;
  if (screenBusy()) { if (n.shown || n.off) wakeScreen(); return; }
  const idle = Date.now() - n.last;
  if (!n.shown && !state.user && idle >= state.idleMs) showNight();
  if (n.shown && !n.off && n.offMin && idle >= n.offMin * 60_000 && window.fully) {
    fullyCall("turnScreenOff");
    n.off = true;
  }
}

function renderNight(now) {
  if (!state.night.shown) return;
  $("night-clock").textContent = hm(now);
  $("night-date").innerHTML = dateLine(now);
  const w = weather();
  $("night-extra").textContent = w ? `${wmo(w.current.weather_code, w.current.is_day)} ${Math.round(w.current.temperature_2m)}°` : "";
}

function setupNight() {
  // Lo que se toca cuenta como actividad; el toque que quita el reloj no llega a lo de debajo (avatares)
  document.addEventListener("pointerdown", () => { state.night.last = Date.now(); }, { capture: true, passive: true });
  $("night").addEventListener("click", (e) => { e.stopPropagation(); wakeScreen(); });
  // Movimiento ante la cámara (Fully Kiosk → Motion Detection): despierta; el reloj vuelve tras un rato sin nadie.
  // Fully ejecuta el texto que se le pasa, así que llama a una función global.
  window.panelMotion = () => wakeScreen();
  fullyCall("bind", "onMotion", "window.panelMotion && window.panelMotion()");
  // Si alguien enciende o apaga la pantalla con el botón, que el panel lo sepa
  window.panelScreen = (on) => { state.night.off = !on; if (on) state.night.last = Date.now(); };
  fullyCall("bind", "screenOn", "window.panelScreen && window.panelScreen(true)");
  fullyCall("bind", "screenOff", "window.panelScreen && window.panelScreen(false)");
}

// ---------- Cocina: temporizadores y fogón olvidado ----------

const TIMER_PRESETS = [1, 3, 5, 8, 10, 12, 15, 20, 30, 45, 60, 90];
const TIMER_NAMES = ["Pasta", "Arroz", "Huevos", "Horno", "Legumbres", "Verduras"];
state.kitchen = { data: null, offset: 0, name: "", busy: false };

const nowS = () => Date.now() / 1000 + state.kitchen.offset;
const mmss = (s) => {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}` : `${m}:${String(r).padStart(2, "0")}`;
};

async function loadKitchen() {
  try {
    const d = await getJSON("/api/cocina");
    state.kitchen.offset = d.ahora - Date.now() / 1000;
    state.kitchen.data = d;
  } catch (e) { console.warn(e); }
  renderKitchen();
}

async function kitchenCall(url, method = "POST", body = null) {
  if (state.kitchen.busy) return;
  state.kitchen.busy = true;
  try {
    const r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : null });
    if (r.ok) {
      const d = await r.json();
      state.kitchen.offset = d.ahora - Date.now() / 1000;
      state.kitchen.data = d;
    }
  } catch (e) { console.warn(e); }
  state.kitchen.busy = false;
  renderKitchen();
}

const startTimer = (minutos, nombre) => kitchenCall("/api/cocina/temporizadores", "POST", { minutos, nombre: nombre || null });
const addTime = (id, minutos) => kitchenCall(`/api/cocina/temporizadores/${id}/sumar`, "POST", { minutos });
const stopTimer = (id) => kitchenCall(`/api/cocina/temporizadores/${id}`, "DELETE");

// Alarmas con WebAudio: ondas cuadradas por un compresor, que suenan mucho más que un pitido suave. El navegador solo
// deja sonar tras un primer toque, que siempre hay (el avatar). El volumen máximo es el multimedia de la tablet.
let audio, out;
function audioOut() {
  audio = audio || new (window.AudioContext || window.webkitAudioContext)();
  if (audio.state === "suspended") audio.resume();
  if (!out) {
    const comp = audio.createDynamicsCompressor();
    comp.threshold.value = -12; comp.knee.value = 6; comp.ratio.value = 12; comp.attack.value = 0.002; comp.release.value = 0.1;
    out = audio.createGain();
    out.gain.value = 1.6;
    out.connect(comp).connect(audio.destination);
  }
  return out;
}
function tone(start, freq, dur, endFreq = freq) {
  const o = audio.createOscillator(), g = audio.createGain();
  o.type = "square";
  o.frequency.setValueAtTime(freq, start);
  if (endFreq !== freq) o.frequency.linearRampToValueAtTime(endFreq, start + dur);
  g.gain.setValueAtTime(0.0001, start);
  g.gain.exponentialRampToValueAtTime(0.9, start + 0.01);
  g.gain.setValueAtTime(0.9, start + dur - 0.02);
  g.gain.exponentialRampToValueAtTime(0.0001, start + dur);
  o.connect(g).connect(audioOut());
  o.start(start);
  o.stop(start + dur + 0.02);
}
// «timer»: tres ráfagas de cuatro pitidos a dos tonos; «fire»: sirena; «soft»: dos pitidos
function beep(kind = "timer") {
  try {
    audioOut();
    const t0 = audio.currentTime + 0.05;
    if (kind === "fire") {
      for (let i = 0; i < 4; i++) { tone(t0 + i * 0.9, 650, 0.45, 1500); tone(t0 + i * 0.9 + 0.45, 1500, 0.45, 650); }
    } else if (kind === "soft") {
      tone(t0, 1046, 0.18); tone(t0 + 0.3, 1318, 0.25);
    } else {
      for (let r = 0; r < 3; r++) for (let i = 0; i < 4; i++) tone(t0 + r * 1.1 + i * 0.17, i % 2 ? 1318 : 1046, 0.12);
    }
  } catch { /* sin audio */ }
}
document.addEventListener("pointerdown", () => { try { audioOut(); } catch { /* sin audio */ } }, { passive: true });

function renderKitchen() {
  const d = state.kitchen.data;
  const timers = d?.temporizadores || [];
  $("timers").innerHTML = timers.map((t) => {
    const left = t.acabado ? 0 : t.fin - nowS();
    return `<button class="timer-pill${t.acabado || left <= 0 ? " done" : ""}" data-timer="${t.id}">
      <b>${t.acabado || left <= 0 ? "¡Listo!" : mmss(left)}</b><span>${esc(t.nombre)}</span></button>`;
  }).join("");
  $("timers").querySelectorAll("[data-timer]").forEach((b) => b.addEventListener("click", () => openTimer(b.dataset.timer)));
  renderKitchenAlert();
}

// Lo que tiene que sonar: un temporizador acabado o el aviso fuerte del fogón sin ver; el primer aviso, una franja
function renderKitchenAlert() {
  const d = state.kitchen.data;
  const done = (d?.temporizadores || []).filter((t) => t.acabado);
  const f = d?.fogon || {};
  const strong = f.nivel === "fuerte" && !f.visto, soft = f.nivel === "aviso" && !f.visto;
  const el = $("k-alert");
  // Con el horno en Home Connect se sabe cuál es (docs/BOSCH.md); si no, «la placa o el horno»
  const what = { horno: ["Horno encendido", "El horno", "encendido"], placa: ["Placa encendida", "La placa", "encendida"] }[f.que]
    || ["Placa u horno encendido", "La placa o el horno", "encendido"];
  const hours = (m) => m >= 60 ? `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`;
  if (done.length || strong) {
    el.innerHTML = `<div class="k-card${strong && !done.length ? " fire" : ""}">${done.map((t) => `
        <div class="k-row"><span class="k-ic">⏰</span><div class="grow"><b>${esc(t.nombre)}</b><small>¡Listo!</small></div>
          <button class="k-btn" data-plus="${t.id}">+1 min</button><button class="k-btn main" data-stop="${t.id}">Parar</button></div>`).join("")}
        ${strong ? `<div class="k-row"><span class="k-ic">🔥</span><div class="grow"><b>${what[0]}</b>
          <small>Lleva ${hours(f.minutos)} ${what[2]}${f.media_w ? ` · ${f.media_w} W de media` : ""}</small></div>
          <button class="k-btn main" data-seen>Ya lo miro</button></div>` : ""}</div>`;
    el.hidden = false;
    el.querySelectorAll("[data-plus]").forEach((b) => b.addEventListener("click", () => addTime(b.dataset.plus, 1)));
    el.querySelectorAll("[data-stop]").forEach((b) => b.addEventListener("click", () => stopTimer(b.dataset.stop)));
    el.querySelector("[data-seen]")?.addEventListener("click", () => kitchenCall("/api/cocina/fogon/visto"));
  } else {
    el.hidden = true;
  }
  const banner = $("k-banner");
  banner.hidden = !soft || strong;
  if (soft) {
    banner.innerHTML = `<span>🔥 ${what[1]} lleva <b>${hours(f.minutos)}</b> ${what[2]}</span><button class="k-btn" data-seen>Vale</button>`;
    banner.querySelector("[data-seen]").addEventListener("click", () => kitchenCall("/api/cocina/fogon/visto"));
  }
  const key = `${done.map((t) => t.id).join(",")}|${strong}|${soft}`;
  if ((done.length || strong || soft) && key !== state.kitchen.ringing) wakeScreen();  // de noche, con la pantalla apagada
  if ((done.length || strong) && key !== state.kitchen.ringing) beep(done.length ? "timer" : "fire");
  else if (soft && key !== state.kitchen.ringing) beep("soft");
  state.kitchen.ringing = key;
}

// Mientras suene, se repite el pitido cada pocos segundos
setInterval(() => {
  const d = state.kitchen.data;
  if (!d) return;
  if (d.temporizadores.some((t) => t.acabado)) beep("timer");
  else if (d.fogon.nivel === "fuerte" && !d.fogon.visto) beep("fire");
}, 4000);

function openTimers() {
  closeModal();  // por si estaba abierta otra cosa (la lista de avisos se refresca sola)
  $("modal").querySelector(".modal-card").setAttribute("style", "--event:#E8604C");
  $("modal-cal").textContent = "TEMPORIZADOR";
  $("modal-title").textContent = "¿Cuánto tiempo?";
  $("modal-when").textContent = "Suena aquí y lo anuncia el Echo de la cocina";
  const name = state.kitchen.name;
  $("modal-extra").innerHTML = `<div class="t-names">${TIMER_NAMES.map((n) =>
      `<button class="t-name${n === name ? " on" : ""}" data-name="${n}">${n}</button>`).join("")}</div>
    <div class="t-presets">${TIMER_PRESETS.map((m) => `<button class="t-preset" data-min="${m}">${m < 60 ? m : m / 60 + " h"}<small>${m < 60 ? "min" : ""}</small></button>`).join("")}</div>
    <form class="t-custom" id="t-custom"><input type="number" id="t-min" min="1" max="720" placeholder="Otro" inputmode="numeric">
      <span>min</span><button class="k-btn main" type="submit">Empezar</button></form>`;
  $("modal-extra").querySelectorAll("[data-name]").forEach((b) => b.addEventListener("click", () => {
    state.kitchen.name = state.kitchen.name === b.dataset.name ? "" : b.dataset.name;
    openTimers();
  }));
  $("modal-extra").querySelectorAll("[data-min]").forEach((b) => b.addEventListener("click", () => {
    startTimer(+b.dataset.min, state.kitchen.name);
    state.kitchen.name = "";
    closeModal();
  }));
  $("t-custom").addEventListener("submit", (e) => {
    e.preventDefault();
    const m = +$("t-min").value;
    if (m > 0) { startTimer(m, state.kitchen.name); state.kitchen.name = ""; closeModal(); }
  });
  $("modal").hidden = false;
}

function openTimer(id) {
  closeModal();  // por si estaba abierta otra cosa (la lista de avisos se refresca sola)
  const t = (state.kitchen.data?.temporizadores || []).find((x) => x.id === id);
  if (!t) return;
  $("modal").querySelector(".modal-card").setAttribute("style", "--event:#E8604C");
  $("modal-cal").textContent = "TEMPORIZADOR";
  $("modal-title").textContent = t.nombre;
  $("modal-when").textContent = t.acabado ? "¡Listo!" : `Quedan ${mmss(t.fin - nowS())} · acaba a las ${new Date((t.fin - state.kitchen.offset) * 1000).toLocaleTimeString(ES, { hour: "2-digit", minute: "2-digit" })}`;
  $("modal-extra").innerHTML = `<div class="t-actions">${[1, 5, 10].map((m) => `<button class="k-btn" data-plus="${m}">+${m} min</button>`).join("")}
    <button class="k-btn main" data-stop>${t.acabado ? "Parar" : "Quitar"}</button></div>`;
  $("modal-extra").querySelectorAll("[data-plus]").forEach((b) => b.addEventListener("click", () => { addTime(id, +b.dataset.plus); closeModal(); }));
  $("modal-extra").querySelector("[data-stop]").addEventListener("click", () => { stopTimer(id); closeModal(); });
  $("modal").hidden = false;
}

// ---------- TV ----------

function tvPref(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key);
    localStorage.setItem(key, value);
  } catch { /* sin almacenamiento */ }
  return null;
}
function tvSaved() { return tvPref("tv-canal"); }
const TV_MAX_RESULTS = 150;  // las listas IPTV traen miles: se enseñan los primeros y se afina buscando
const tvNorm = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

async function loadTV() {
  if (!state.tv.channels) {
    try {
      const r = await getJSON("/api/tv");
      state.tv.channels = r.canales;
      state.tv.error = r.error;
      state.tv.hasList = !!r.mi_lista;
      state.tv.hasPod = !!r.podcasts;
    } catch (e) { console.warn(e); state.tv.error = "No se pudo cargar la lista de canales."; }
  }
  if (state.tv.tab === null) {
    const saved = tvPref("tv-tab");
    state.tv.tab = ["lista", "podcasts"].includes(saved) ? saved : "abiertos";
    state.tv.group = tvPref("tv-grupo") || "";
  }
  renderTV();
  if (state.tv.hasList && !state.tv.myList) loadMyList();
}

// Vuelve a pedir los canales (y «Mi lista»): tras un redespliegue o si una cadena ha cambiado de dirección
async function refreshTV() {
  try {
    const r = await getJSON("/api/tv");
    state.tv.channels = r.canales;
    state.tv.error = r.error;
    state.tv.hasList = !!r.mi_lista;
  } catch (e) { console.warn(e); }
  if (state.tv.hasList) {
    try { state.tv.myList = await getJSON("/api/tv/iptv"); } catch (e) { console.warn(e); }
  }
  if (state.view === "tv") renderTV();
}

async function loadMyList() {
  try {
    state.tv.myList = await getJSON("/api/tv/iptv");
  } catch (e) {
    console.warn(e);
    state.tv.myList = { grupos: [], canales: [], error: "No se pudo cargar «Mi lista»." };
  }
  if (state.view === "tv") renderTV();
}

// Un canal por su id: los abiertos de /api/tv o, con «iptv:<n>», uno de «Mi lista»
function tvChannel(id) {
  if (String(id).startsWith("iptv:")) {
    const sid = Number(String(id).slice(5));
    const s = (state.tv.myList?.canales || []).find((c) => c.id === sid);
    return s && { id, nombre: s.n, tipo: "hls", fuentes: [`/api/tv/iptv/${sid}`] };
  }
  return (state.tv.channels || []).find((c) => c.id === id);
}

function renderTV() {
  const chans = state.tv.channels || [];
  const tabList = [["abiertos", "Abiertos"], ...(state.tv.hasList ? [["lista", "Mi lista"]] : []),
    ...(state.tv.hasPod ? [["podcasts", "Podcasts"]] : [])];
  const tab = tabList.some(([k]) => k === state.tv.tab) ? state.tv.tab : "abiertos";
  const kind = { hls: "", atres: "Atresplayer", youtube: "YouTube", web: "Solo en su web" };
  const tabs = tabList.length > 1 ? `<div class="tv-tabs">${tabList.map(([k, l]) =>
    `<button data-tvtab="${k}" class="${tab === k ? "on" : ""}">${l}</button>`).join("")}</div>` : "";
  let body;
  if (tab === "podcasts") {
    body = podListHTML();
  } else if (tab === "lista") {
    const list = state.tv.myList;
    const groups = (list?.grupos || []).filter((g) => list.canales.some((c) => c.g === g.id));
    body = list && list.canales.length
      ? `<div class="tv-find"><input type="search" id="tv-q" placeholder="Buscar canal" value="${esc(state.tv.q)}" autocomplete="off">
          <select id="tv-group"><option value="">Todos los grupos</option>${groups.map((g) =>
            `<option value="${esc(g.id)}"${state.tv.group === g.id ? " selected" : ""}>${esc(g.nombre)}</option>`).join("")}</select></div>
         <div class="scroll tv-chans" id="tv-results"></div>`
      : `<p class="empty">${esc(list?.error || (list ? "La lista no trae canales en directo." : "Cargando «Mi lista»…"))}</p>`;
  } else {
    body = chans.length
      ? `<div class="scroll tv-chans">${chans.map((c) => `<button class="tv-chan${state.tv.current === c.id ? " on" : ""}${c.tipo === "web" || c.bloqueado ? " ext" : ""}" data-tv="${esc(c.id)}">
          <b>${esc(c.nombre)}</b>${(c.bloqueado ? kind.web : kind[c.tipo]) ? `<small>${c.bloqueado ? kind.web : kind[c.tipo]}</small>` : ""}</button>`).join("")}</div>`
      : `<p class="empty">${esc(state.tv.error || "Cargando…")}</p>`;
  }
  $("tv-list").innerHTML = head("📺", "Canales", "#3F7FD9") + tabs + body;
  $("tv-list").querySelectorAll("[data-tvtab]").forEach((b) => b.addEventListener("click", () => {
    state.tv.tab = b.dataset.tvtab;
    tvPref("tv-tab", state.tv.tab);
    if (state.tv.tab === "podcasts") stopTV();  // la tele se para; el podcast que suene, sigue
    renderTV();
  }));
  if (tab === "podcasts") {
    bindPodList();
    renderPodPlayer();
    if (!state.pod.lib) loadPodcasts();
    return;
  }
  $("tv-list").querySelectorAll(".tv-chans:not(#tv-results) [data-tv]").forEach((b) => b.addEventListener("click", () => playTV(b.dataset.tv)));
  if ($("tv-results")) {
    $("tv-q").addEventListener("input", (e) => { state.tv.q = e.target.value; renderTVResults(); });
    $("tv-group").addEventListener("change", (e) => { state.tv.group = e.target.value; tvPref("tv-grupo", state.tv.group); renderTVResults(); });
    renderTVResults();
  }
  if (!state.tv.current) {
    const saved = tvSaved() && tvChannel(tvSaved());
    if (saved && saved.tipo !== "web") return playTV(saved.id);
    $("tv-screen").innerHTML = `<div class="tv-idle"><span>📺</span><p>Elige un canal</p></div>`;
  }
}

// ---------- Podcasts (Overcast) ----------

const POD_SPEEDS = [1, 1.25, 1.5, 2];
const podTime = (s) => mmss(s || 0);

async function loadPodcasts(force = false) {
  try {
    state.pod.lib = await getJSON("/api/podcasts" + (force ? "?r=" + Date.now() : ""));
    state.pod.error = state.pod.lib.error;
  } catch (e) { console.warn(e); state.pod.error = "No se pudo cargar Overcast."; }
  if (state.view === "tv" && state.tv.tab === "podcasts") renderTV();
}

function podListHTML() {
  const lib = state.pod.lib, f = state.pod.feed;
  const epBtn = (e, sub) => `<button class="tv-chan pod-ep${state.pod.ep?.id === e.id ? " on" : ""}" data-ep="${esc(e.id)}">
      ${e.arte ? `<img class="tv-logo" src="${esc(e.arte)}" alt="" loading="lazy" onerror="this.remove()">` : ""}
      <b>${e.nuevo ? "● " : ""}${esc(e.titulo)}</b>${sub ? `<small>${esc(sub)}</small>` : ""}</button>`;
  const pins = lib?.fijados || [];
  if (f) {
    const on = pins.includes(f.ruta);
    return `<div class="pod-head"><button class="pod-back" data-back>‹ Mis podcasts</button>
        <button class="pod-pin-txt${on ? " on" : ""}" data-pin="${esc(f.ruta)}">📌 ${on ? "Quitar de arriba" : "Fijar arriba"}</button></div>
      <p class="sub-h">${esc(f.titulo)}</p>
      <div class="scroll tv-chans">${f.capitulos ? f.capitulos.map((e) => epBtn(e, e.info)).join("") || `<p class="empty">Sin capítulos.</p>`
        : `<p class="empty">Cargando…</p>`}</div>`;
  }
  if (!lib) return `<p class="empty">${esc(state.pod.error || "Cargando tus podcasts…")}</p>`;
  // Un podcast con su botón 📌 (fijar arriba o quitar)
  const feedRow = (p) => `<div class="pod-row"><button class="tv-chan pod-ep" data-feed="${esc(p.ruta)}">
      ${p.arte ? `<img class="tv-logo" src="${esc(p.arte)}" alt="" loading="lazy" onerror="this.remove()">` : ""}<b>${esc(p.titulo)}</b></button>
      <button class="pod-pin${pins.includes(p.ruta) ? " on" : ""}" data-pin="${esc(p.ruta)}"
        aria-label="${pins.includes(p.ruta) ? "Quitar de arriba" : "Fijar arriba"}">📌</button></div>`;
  const pinned = pins.map((r) => lib.podcasts.find((p) => p.ruta === r)).filter(Boolean);
  const rest = lib.podcasts.filter((p) => !pins.includes(p.ruta));
  return `<div class="scroll tv-chans">${lib.error ? `<p class="empty">${esc(lib.error)}</p>` : ""}
    ${pinned.length ? `<p class="sub-h">📌 Fijados</p>${pinned.map(feedRow).join("")}` : ""}
    ${lib.en_curso.length ? `<p class="sub-h">Para seguir</p>${lib.en_curso.map((e) => epBtn(e, [e.podcast, e.info].filter(Boolean).join(" · "))).join("")}` : ""}
    ${rest.length ? `<p class="sub-h">Mis podcasts</p>${rest.map(feedRow).join("")}` : ""}</div>`;
}

function bindPodList() {
  const root = $("tv-list");
  root.querySelectorAll("[data-ep]").forEach((b) => b.addEventListener("click", () => openEpisode(b.dataset.ep)));
  root.querySelectorAll("[data-feed]").forEach((b) => b.addEventListener("click", () => openFeed(b.dataset.feed, b.innerText.trim())));
  root.querySelector("[data-back]")?.addEventListener("click", () => { state.pod.feed = null; renderTV(); });
  root.querySelectorAll("[data-pin]").forEach((b) => b.addEventListener("click", () => pinPodcast(b.dataset.pin)));
}

// Fija un podcast arriba de la lista o lo quita (se guarda en el servidor: igual en la tablet y en el móvil)
async function pinPodcast(ruta) {
  const lib = state.pod.lib;
  if (!lib) return;
  const pinned = !(lib.fijados || []).includes(ruta);
  lib.fijados = (lib.fijados || []).filter((r) => r !== ruta).concat(pinned ? [ruta] : []);
  renderTV();
  try {
    const r = await fetch("/api/podcasts/fijar", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ruta, fijado: pinned }) });
    if (r.ok) lib.fijados = (await r.json()).fijados;
  } catch (e) { console.warn(e); }
  renderTV();
}

async function openFeed(ruta, titulo) {
  state.pod.feed = { ruta, titulo, capitulos: null };
  renderTV();
  try {
    const r = await getJSON("/api/podcasts/podcast?ruta=" + encodeURIComponent(ruta));
    if (state.pod.feed?.ruta === ruta) state.pod.feed.capitulos = r.capitulos;
  } catch (e) { console.warn(e); if (state.pod.feed?.ruta === ruta) state.pod.feed.capitulos = []; }
  renderTV();
}

async function openEpisode(id) {
  if (state.pod.busy) return;
  state.pod.busy = true;
  await podSync();  // lo que sonaba, guardado antes de cambiar
  try {
    const r = await fetch(`/api/podcasts/episodio/${encodeURIComponent(id)}`);
    const ep = await r.json();
    if (!r.ok) throw new Error(ep.detail || r.status);
    stopTV();
    const a = $("pod-audio");
    state.pod.ep = ep;
    a.src = ep.audio;
    a.playbackRate = (ep.velocidad_id || 0) / 1000 || 1;
    a.currentTime = 0;
    a.addEventListener("loadedmetadata", () => { if (ep.inicio && ep.inicio < (a.duration || Infinity)) a.currentTime = ep.inicio; }, { once: true });
    a.play().catch(() => { /* sin sonido automático: el botón de play */ });
    state.pod.synced = ep.inicio || 0;
    state.pod.error = null;
    try { localStorage.setItem("pod-ep", id); } catch { /* sin almacenamiento */ }
  } catch (e) {
    console.warn(e);
    state.pod.error = `No se pudo abrir el capítulo: ${e.message}`;
  }
  state.pod.busy = false;
  renderTV();
}

// Guarda en Overcast por dónde vas (cada 15 s sonando, al pausar y al acabar); con «beacon», al cerrar la página
async function podSync(finished = false, beacon = false) {
  const ep = state.pod.ep, a = $("pod-audio");
  if (!ep || (!finished && !a.currentTime)) return;
  const body = JSON.stringify({ id: ep.id, segundos: Math.floor(a.currentTime), terminado: finished });
  state.pod.synced = a.currentTime;
  if (beacon && navigator.sendBeacon) return navigator.sendBeacon("/api/podcasts/progreso", new Blob([body], { type: "application/json" }));
  try { await fetch("/api/podcasts/progreso", { method: "POST", headers: { "Content-Type": "application/json" }, body, keepalive: true }); }
  catch (e) { console.warn(e); }
}

function renderPodPlayer() {
  const box = $("tv-screen"), ep = state.pod.ep;
  if (!box || state.view !== "tv" || state.tv.tab !== "podcasts") return;
  if (!ep) {
    box.innerHTML = `<div class="tv-idle"><span>🎧</span><p>${esc(state.pod.error || "Elige un capítulo: sigue donde lo dejaste en Overcast")}</p></div>`;
    return;
  }
  const a = $("pod-audio");
  box.innerHTML = `<div class="pod-player">
      ${ep.arte ? `<img class="pod-art" src="${esc(ep.arte)}" alt="">` : `<div class="pod-art">🎧</div>`}
      <div class="pod-info"><small>${esc(ep.podcast || "")}</small><b>${esc(ep.titulo || "")}</b>
        <input type="range" class="pod-seek" id="pod-seek" min="0" max="${Math.floor(a.duration || 0)}" value="${Math.floor(a.currentTime)}" step="1">
        <div class="pod-times"><span id="pod-cur">${podTime(a.currentTime)}</span><span id="pod-left">-${podTime((a.duration || 0) - a.currentTime)}</span></div>
        <div class="pod-ctrls"><button class="pod-btn" data-skip="-15">↺ 15</button>
          <button class="pod-btn main" id="pod-play">${a.paused ? "▶" : "❚❚"}</button>
          <button class="pod-btn" data-skip="30">30 ↻</button></div>
        <div class="pod-speeds">${POD_SPEEDS.map((s) => `<button class="t-name${Math.abs(a.playbackRate - s) < .01 ? " on" : ""}" data-speed="${s}">${String(s).replace(".", ",")}×</button>`).join("")}</div>
        ${state.pod.error ? `<p class="tv-msg">${esc(state.pod.error)}</p>` : ""}</div></div>`;
  $("pod-play").addEventListener("click", () => (a.paused ? a.play() : a.pause()));
  box.querySelectorAll("[data-skip]").forEach((b) => b.addEventListener("click", () => { a.currentTime = Math.max(0, a.currentTime + +b.dataset.skip); }));
  box.querySelectorAll("[data-speed]").forEach((b) => b.addEventListener("click", () => { a.playbackRate = +b.dataset.speed; renderPodPlayer(); }));
  $("pod-seek").addEventListener("change", (e) => { a.currentTime = +e.target.value; podSync(); });
}

function podTick() {
  const a = $("pod-audio");
  if ($("pod-seek") && document.activeElement !== $("pod-seek")) {
    $("pod-seek").max = Math.floor(a.duration || 0);
    $("pod-seek").value = Math.floor(a.currentTime);
  }
  if ($("pod-cur")) $("pod-cur").textContent = podTime(a.currentTime);
  if ($("pod-left")) $("pod-left").textContent = "-" + podTime((a.duration || 0) - a.currentTime);
  if (state.pod.playing && Math.abs(a.currentTime - state.pod.synced) >= 15) podSync();
}

function renderPodPill() {
  const pill = $("pod-pill"), a = $("pod-audio");
  pill.hidden = !state.pod.ep || (a.paused && !state.pod.playing && a.currentTime === 0);
  pill.innerHTML = `<b>${a.paused ? "▶" : "❚❚"}</b><span>${esc(state.pod.ep?.titulo || "")}</span>`;
}

function setupPodcasts() {
  const a = $("pod-audio");
  a.addEventListener("play", () => { state.pod.playing = true; renderPodPlayer(); renderPodPill(); resetIdle(); });
  a.addEventListener("pause", () => { state.pod.playing = false; podSync(); renderPodPlayer(); renderPodPill(); });
  a.addEventListener("ended", () => { state.pod.playing = false; podSync(true); state.pod.lib = null; renderPodPlayer(); renderPodPill(); });
  a.addEventListener("timeupdate", podTick);
  a.addEventListener("loadedmetadata", podTick);
  a.addEventListener("error", () => { state.pod.error = "No se puede reproducir el audio de este capítulo."; state.pod.playing = false; renderPodPlayer(); });
  $("pod-pill").addEventListener("click", () => (a.paused ? a.play() : a.pause()));
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden" && state.pod.playing) podSync(false, true); });
  addEventListener("pagehide", () => { if (state.pod.playing) podSync(false, true); });
}

// Solo la lista de resultados: así el buscador no pierde el foco mientras se escribe
function renderTVResults() {
  const list = state.tv.myList;
  if (!list || !$("tv-results")) return;
  const words = tvNorm(state.tv.q).split(/\s+/).filter(Boolean);
  const found = list.canales.filter((c) => (!state.tv.group || c.g === state.tv.group)
    && words.every((w) => tvNorm(c.n).includes(w)));
  const shown = found.slice(0, TV_MAX_RESULTS);
  $("tv-results").innerHTML = shown.map((c) => {
    const id = `iptv:${c.id}`;
    return `<button class="tv-chan${state.tv.current === id ? " on" : ""}" data-tv="${id}">
      ${c.logo ? `<img class="tv-logo" src="${esc(c.logo)}" alt="" loading="lazy" onerror="this.remove()">` : ""}<b>${esc(c.n)}</b></button>`;
  }).join("") + (found.length > shown.length
    ? `<p class="empty tv-more">y ${found.length - shown.length} más: busca para afinar</p>`
    : found.length ? "" : `<p class="empty">Ningún canal con ese nombre.</p>`);
  $("tv-results").querySelectorAll("[data-tv]").forEach((b) => b.addEventListener("click", () => playTV(b.dataset.tv)));
}

function stopTV() {
  if (state.tv.hls) { state.tv.hls.destroy(); state.tv.hls = null; }
  const v = $("tv-media")?.querySelector("video");
  if (v) { v.pause(); v.removeAttribute("src"); v.load(); }
  if ($("tv-media")) $("tv-media").innerHTML = "";
  if ($("tv-screen") && state.tv.current) $("tv-screen").innerHTML = "";
  state.tv.current = null;
  state.tv.playing = false;
  placePlayer();
}

// El reproductor, encima del recuadro de la imagen en TV o en pequeño en una esquina en las demás pestañas. Solo cambia
// su posición: si se moviera de sitio en la página, un reproductor incrustado se recargaría y se cortaría.
function placePlayer() {
  const p = $("tv-player");
  if (!p) return;
  const has = !!$("tv-media").firstElementChild;
  p.hidden = !has || !state.user;
  if (p.hidden) return;
  // Mientras se arrastra no se recoloca: Safari del iPhone dispara scroll y resize (la barra de direcciones) a mitad
  if (p.classList.contains("moving")) return;
  const slot = $("tv-slot");
  const r = slot && state.view === "tv" ? slot.getBoundingClientRect() : null;
  if (r && r.width > 0) {
    p.classList.remove("mini");
    Object.assign(p.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height}px` });
  } else {
    p.classList.add("mini");
    applyMini(p);
  }
}

// ---------- La tele en pequeño: se mueve y cambia de tamaño ----------
// Se guarda en el navegador como fracción del hueco libre (x, y de 0 a 1) y ancho en px: al girar el móvil o cambiar
// de tamaño la ventana sigue en la misma zona y dentro de la pantalla. Cada pestaña recuerda la suya («vistas»); donde
// aún no se ha movido, la última que se puso en cualquiera. Sin nada guardado, la esquina de siempre (CSS).
const MINI_KEY = "tvMini";
const MARGIN = 6;
const miniLimits = () => {
  const small = Math.min(innerWidth, innerHeight) < 500;
  const a = miniArea(), min = small ? 150 : 220;
  // Como mucho 640 px, tres cuartos del ancho libre y lo que quepa de alto
  const fitH = (a.bottom - a.top - 36) * 16 / 9;
  return { min, max: Math.max(min, Math.min(640, (a.right - a.left) * 0.75, fitH)) };
};
const miniBar = (p) => p.querySelector(".tv-mini-bar").offsetHeight || 36;
const miniSize = (p, w) => { const { min, max } = miniLimits(); w = Math.min(max, Math.max(min, w)); return { w, h: w * 9 / 16 + miniBar(p) }; };
const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), Math.max(lo, hi));
// Hueco donde puede ir: la pantalla sin la barra de navegación (a la derecha en horizontal, abajo en vertical)
function miniArea() {
  const a = { left: MARGIN, top: MARGIN, right: innerWidth - MARGIN, bottom: innerHeight - MARGIN };
  const rail = document.querySelector(".rail")?.getBoundingClientRect();
  if (rail && rail.width && rail.height) {
    if (rail.height >= rail.width && rail.left > innerWidth / 2) a.right = Math.min(a.right, rail.left - MARGIN);
    else if (rail.width > rail.height && rail.top > innerHeight / 2) a.bottom = Math.min(a.bottom, rail.top - MARGIN);
  }
  return a;
}

function savedMini() {
  try { return JSON.parse(localStorage.getItem(MINI_KEY) || "null"); } catch { return null; }
}

function applyMini(p) {
  const saved = savedMini(), m = saved?.vistas?.[state.view] || saved;
  if (!m) { Object.assign(p.style, { left: "", top: "", right: "", bottom: "", width: "", height: "" }); return; }
  const { w, h } = miniSize(p, m.w), a = miniArea();
  const left = a.left + m.x * Math.max(0, a.right - a.left - w), top = a.top + m.y * Math.max(0, a.bottom - a.top - h);
  Object.assign(p.style, { left: `${left}px`, top: `${top}px`, right: "auto", bottom: "auto", width: `${w}px`, height: `${h}px` });
}

function storeMini(p) {
  const r = p.getBoundingClientRect(), a = miniArea();
  const m = {
    x: clamp((r.left - a.left) / Math.max(1, a.right - a.left - r.width), 0, 1),
    y: clamp((r.top - a.top) / Math.max(1, a.bottom - a.top - r.height), 0, 1), w: Math.round(r.width) };
  localStorage.setItem(MINI_KEY, JSON.stringify({ ...m, vistas: { ...savedMini()?.vistas, [state.view]: m } }));
}

// Arrastre con el dedo o el ratón: la barra mueve la ventana; la esquina, su tamaño (16:9, entre unos límites)
function setupMiniDrag() {
  const p = $("tv-player");
  // Con el ratón, eventos «pointer». Con el dedo, eventos táctiles con preventDefault: Safari del iPhone no siempre
  // respeta touch-action y, si no, cancela el gesto para desplazar la página en cuanto se mueve el dedo.
  const drag = (handle, onMove) => {
    const ok = (target) => p.classList.contains("mini") && !target.closest("button")
      && !(handle !== target.closest(".tv-resize") && target.closest(".tv-resize"));
    const begin = (x, y) => {
      p.classList.add("moving");
      return { x, y, r: p.getBoundingClientRect() };
    };
    const finish = () => { p.classList.remove("moving"); storeMini(p); };
    handle.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "touch" || !ok(e.target)) return;
      e.preventDefault();
      const start = begin(e.clientX, e.clientY);
      handle.setPointerCapture(e.pointerId);
      const move = (ev) => onMove(ev.clientX - start.x, ev.clientY - start.y, start.r);
      const end = () => { handle.removeEventListener("pointermove", move); finish(); };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", end, { once: true });
      handle.addEventListener("pointercancel", end, { once: true });
    });
    let touch = null;
    handle.addEventListener("touchstart", (e) => {
      if (e.touches.length !== 1 || !ok(e.target)) return;
      e.preventDefault();
      e.stopPropagation();  // que la barra no empiece también un arrastre cuando se toca ⇲
      const t = e.touches[0];
      touch = { id: t.identifier, ...begin(t.clientX, t.clientY) };
    }, { passive: false });
    handle.addEventListener("touchmove", (e) => {
      const t = touch && [...e.changedTouches].find((x) => x.identifier === touch.id);
      if (!t) return;
      e.preventDefault();
      e.stopPropagation();
      onMove(t.clientX - touch.x, t.clientY - touch.y, touch.r);
    }, { passive: false });
    const touchEnd = (e) => {
      if (!touch || ![...e.changedTouches].some((x) => x.identifier === touch.id)) return;
      e.stopPropagation();
      touch = null;
      finish();
    };
    handle.addEventListener("touchend", touchEnd);
    handle.addEventListener("touchcancel", touchEnd);
  };
  drag(p.querySelector(".tv-mini-bar"), (dx, dy, r) => {
    const a = miniArea();
    Object.assign(p.style, { left: `${clamp(r.left + dx, a.left, a.right - r.width)}px`,
      top: `${clamp(r.top + dy, a.top, a.bottom - r.height)}px`, right: "auto", bottom: "auto",
      width: `${r.width}px`, height: `${r.height}px` });
  });
  drag($("tv-resize"), (dx, dy, r) => {
    // Crece hacia abajo a la derecha; si no cabe, se desplaza hacia arriba o la izquierda para seguir en el hueco
    const { w, h } = miniSize(p, r.width + (Math.abs(dx) > Math.abs(dy * 16 / 9) ? dx : dy * 16 / 9)), a = miniArea();
    Object.assign(p.style, { left: `${clamp(r.left, a.left, a.right - w)}px`, top: `${clamp(r.top, a.top, a.bottom - h)}px`,
      right: "auto", bottom: "auto", width: `${w}px`, height: `${h}px` });
  });
}

function playTV(id, sourceIndex = 0, retried = false) {
  if (state.pod.playing) $("pod-audio").pause();  // no dos sonidos a la vez
  const c = tvChannel(id);
  if (!c) return;
  stopTV();
  state.tv.current = id;
  try { if (c.tipo !== "web" && !c.bloqueado) localStorage.setItem("tv-canal", id); } catch { /* sin almacenamiento */ }
  document.querySelectorAll(".tv-chan").forEach((b) => b.classList.toggle("on", b.dataset.tv === id));
  const box = $("tv-screen"), media = $("tv-media");
  const bar = (extra = "") => `<div class="tv-bar"><b>${esc(c.nombre)}</b><span class="tv-msg" id="tv-msg">${extra}</span></div>`;
  $("tv-mini-name").textContent = c.nombre;
  if (c.tipo === "web" || c.bloqueado) {
    // Telecinco y Cuatro siempre; Antena 3 y laSexta si el servidor ha visto que Atresplayer ya no deja incrustar
    box.innerHTML = `<div class="tv-idle"><span>🔒</span><p><b>${esc(c.nombre)}</b> no se puede ver dentro del panel:
      ${c.bloqueado ? `${esc(c.bloqueado)}.` : "su cadena no deja incrustar su reproductor."}</p>
      <a class="tv-open" href="${esc(c.web)}" target="_blank" rel="noopener">Abrir en ${c.tipo === "atres" ? "Atresplayer" : "su web"}</a></div>`;
    return;
  }
  if (c.embed) {
    media.innerHTML = `<iframe src="${esc(c.embed)}" allow="autoplay; fullscreen; encrypted-media; picture-in-picture"
      allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe>`;
    box.innerHTML = `<div class="tv-frame" id="tv-slot"></div>${bar(c.tipo === "atres" && c.web
      ? `Si dice «sin emisión», <a class="tv-link" href="${esc(c.web)}" target="_blank" rel="noopener">ábrelo en Atresplayer</a>` : "")}`;
    state.tv.playing = true;
    placePlayer();
  } else {
    media.innerHTML = `<video playsinline autoplay controls></video>`;
    box.innerHTML = `<div class="tv-frame" id="tv-slot"></div>${bar("Cargando…")}`;
    placePlayer();
    const video = media.querySelector("video");
    const src = c.fuentes[sourceIndex];
    const failed = () => {
      if (state.tv.current !== id) return;
      if (sourceIndex + 1 < c.fuentes.length) return playTV(id, sourceIndex + 1, retried);  // la siguiente emisión
      if (!retried) {  // una vez: con la lista de canales recién pedida
        if ($("tv-msg")) $("tv-msg").textContent = "Reintentando…";
        return refreshTV().then(() => { if (state.tv.current === id) playTV(id, 0, true); });
      }
      if ($("tv-msg")) $("tv-msg").textContent = "No se puede ver ahora mismo: la cadena no responde.";
      state.tv.playing = false;
    };
    video.addEventListener("playing", () => { if ($("tv-msg")) $("tv-msg").textContent = ""; state.tv.playing = true; });
    if (window.Hls && Hls.isSupported()) {
      const hls = new Hls({ lowLatencyMode: false, backBufferLength: 30 });
      state.tv.hls = hls;
      hls.on(Hls.Events.ERROR, (_, d) => { if (d.fatal) failed(); });
      hls.loadSource(src);
      hls.attachMedia(video);
    } else if (video.canPlayType("application/vnd.apple.mpegurl")) {
      video.src = src;  // Safari y el iPhone reproducen HLS sin hls.js
      video.addEventListener("error", failed);
    } else { failed(); return; }
    video.play().catch(() => { /* sin sonido automático: el botón de play de los controles */ });
  }
}

// ---------- Detalle de una cita ----------

function openEvent(ev) {
  closeModal();  // por si estaba abierta otra cosa (la lista de avisos se refresca sola)
  const d = ev.startD;
  let when = cap(d.toLocaleDateString(ES, { weekday: "long", day: "numeric", month: "long" }));
  if (ev.all_day) {
    const last = addDays(ev.endD, -1);
    when += last > d ? ` – ${last.toLocaleDateString(ES, { weekday: "long", day: "numeric", month: "long" })}` : " · Todo el día";
  } else {
    when += ` · ${hm(d)}${ev.endD > d ? "–" + hm(ev.endD) : ""}`;
  }
  const card = $("modal").querySelector(".modal-card");
  if (ev.color) card.setAttribute("style", `--event:${ev.color}`); else card.removeAttribute("style");
  $("modal-cal").textContent = (ev.calendario || CAL_NAME).toUpperCase();
  $("modal-title").textContent = ev.title;
  $("modal-when").textContent = when;
  $("modal-extra").textContent = [ev.location, ev.description].filter(Boolean).join("\n");
  $("modal").hidden = false;
  $("modal-close").focus();
}
function closeModal() {
  $("modal").hidden = true;
  delete $("modal").dataset.kind;
  $("modal-extra").classList.remove("rich");
}

// ---------- Menú semanal ----------

// Las cinco tomas, en orden; en los días (Hoy, Calendario) solo salen comida y cena, el resto en el detalle
const MEALS = [["desayuno", "☕", "Desayuno"], ["media_manana", "🍎", "Media mañana"], ["comida", "🍽️", "Comida"],
  ["merienda", "🥜", "Merienda"], ["cena", "🌙", "Cena"]];
const MAIN_MEALS = MEALS.filter(([k]) => k === "comida" || k === "cena");
const menuFor = (d) => state.menu.flatMap((w) => w?.dias || []).find((x) => x.fecha === dayKey(d));
const weekOf = (fecha) => state.menu.find((w) => w?.dias?.some((x) => x.fecha === fecha));

function mealLines(day, big = false) {
  const m = menuFor(day);
  if (!m) return "";
  // En Calendario (big) cada toma lleva su nombre encima y el plato, con más líneas
  return `<button class="meals${big ? " big" : ""}" data-meal="${m.fecha}" aria-label="Menú del día">${MAIN_MEALS.filter(([k]) => m[k])
    .map(([k, ic, label]) => big
      ? `<div class="meal"><em><i>${ic}</i>${label}</em><span${m[k].libre ? ' class="free"' : ""}>${esc(m[k].nombre)}</span></div>`
      : `<span${m[k].libre ? ' class="free"' : ""}><i>${ic}</i>${esc(m[k].nombre)}</span>`).join("")}</button>`;
}

function openMeal(fecha) {
  closeModal();  // por si estaba abierta otra cosa (la lista de avisos se refresca sola)
  const m = menuFor(new Date(fecha + "T12:00"));
  if (!m) return;
  const per = state.menu[0]?.personas || 2;
  $("modal").querySelector(".modal-card").setAttribute("style", "--event:#2E9E5B");
  $("modal-cal").textContent = "MENÚ DEL DÍA";
  $("modal-title").textContent = cap(new Date(fecha + "T12:00").toLocaleDateString(ES, { weekday: "long", day: "numeric", month: "long" }));
  const plan = weekOf(fecha)?.plan;
  $("modal-when").textContent = `${plan ? plan + " · " : ""}Para ${per} ${per === 1 ? "persona" : "personas"} · los ingredientes, en Tareas`;
  // Los días pasados no se cambian
  const canSwap = fecha >= dayKey(new Date());
  $("modal-extra").innerHTML = MEALS.filter(([k]) => m[k]).map(([k, ic, label]) => `<div class="meal-row">
      <div><b>${ic} ${label}: ${esc(m[k].nombre)}</b>${m[k].libre ? "Sin plato en el plan" : esc(m[k].ingredientes.map((i) => `${i.nombre} ${i.texto}`).join(" · "))}</div>
      ${canSwap && !m[k].libre ? `<button class="swap" data-swap="${k}" ${state.menuBusy ? "disabled" : ""}>Cambiar</button>` : ""}</div>`).join("");
  $("modal-extra").querySelectorAll("[data-swap]").forEach((b) => b.addEventListener("click", () => swapMeal(fecha, b.dataset.swap)));
  $("modal").hidden = false;
  $("modal-close").focus();
}

async function swapMeal(fecha, momento) {
  if (state.menuBusy) return;
  state.menuBusy = `${fecha}|${momento}`;
  try {
    const r = await fetch("/api/menu/cambiar", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fecha, momento }) });
    if (r.ok) {
      const week = await r.json();
      const i = state.menu.findIndex((w) => w?.semana === week.semana);
      if (i >= 0) state.menu[i] = week;
    }
  } catch (e) { console.warn(e); }
  state.menuBusy = null;
  render();
  openMeal(fecha);
}

function bindMeals(root) {
  root.querySelectorAll("[data-meal]").forEach((b) => b.addEventListener("click", () => openMeal(b.dataset.meal)));
}

function renderMenuList() {
  const w = state.menu[state.menuWeek];
  const tabs = `<div class="seg week-tabs">${["Esta semana", "La siguiente"].map((t, i) =>
    `<button class="sg${i === state.menuWeek ? " on" : ""}" data-week="${i}">${t}</button>`).join("")}</div>`;
  if (!w) {
    $("menu-list").innerHTML = head("🥗", "Ingredientes del menú", "#E8604C") + `<p class="empty">Cargando…</p>`;
    return;
  }
  const n = w.compra.reduce((a, s) => a + s.items.length, 0);
  const moved = w.compra.reduce((a, s) => a + s.items.filter((i) => i.pasado).length, 0);
  const sections = w.compra.map((s) => `<p class="sub-h">${esc(s.seccion)}</p><ul class="items">${s.items.map((i) => {
    const st = i.pasado ? `<span class="mi-st ok">✓ En la compra</span>` : i.en_lista ? `<span class="mi-st">ya en la lista</span>` : `<span class="mi-add">+</span>`;
    return `<li><button class="mi${i.pasado ? " moved" : ""}" data-k="${esc(i.clave)}" ${state.menuBusy === i.clave ? "disabled" : ""}
      title="${esc(i.platos.join(" · "))}"><span class="grow">${esc(i.nombre)} <small>${esc(i.texto)}</small></span>${st}</button></li>`;
  }).join("")}</ul>`).join("");
  $("menu-list").innerHTML = head("🥗", "Ingredientes del menú", "#E8604C", `<span class="pill" style="--tint:#E8604C">${moved}/${n}</span>`)
    + tabs + `<p class="note mi-hint">Para ${w.personas} personas, ${(w.tomas || []).length > 2 ? "todas las tomas" : "comida y cena"} de toda la semana${w.plan ? ` (${esc(w.plan)})` : ""}. Toca para pasarlo a «${esc(w.lista)}».</p>`
    + `<div class="scroll">${sections}<p class="note">No incluye lo de la despensa de siempre: ${esc(w.basicos.join(", ").toLowerCase())}.</p></div>`;
  $("menu-list").querySelectorAll("[data-week]").forEach((b) => b.addEventListener("click", () => { state.menuWeek = +b.dataset.week; renderMenuList(); }));
  $("menu-list").querySelectorAll("[data-k]").forEach((b) => b.addEventListener("click", () => toShopping(b.dataset.k)));
}

async function toShopping(clave) {
  if (state.menuBusy) return;
  const week = state.menuWeek;
  state.menuBusy = clave;
  renderMenuList();
  try {
    const r = await fetch("/api/menu/compra", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ semana: week, clave }) });
    if (r.ok) state.menu[week] = await r.json();
  } catch (e) { console.warn(e); }
  state.menuBusy = null;
  await loadHome();  // la Compra ya lo enseña
}

async function loadMenu() {
  await Promise.all([0, 1].map(async (i) => {
    try { state.menu[i] = await getJSON(`/api/menu?semana=${i}`); }
    catch (e) { console.warn(e); }
  }));
  render();
}

function evButtons(list) {
  const now = new Date();
  // Las de hoy que ya han terminado, atenuadas
  const tint = (e) => e.color ? ` style="--event:${esc(e.color)}"` : "";
  return list.map((e) => e.all_day
    ? `<button class="allday${e.festivo ? " festivo" : ""}" data-ev="${e.idx}"${tint(e)}>${esc(e.title)}</button>`
    : `<button class="ev${e.endD < now ? " done" : ""}" data-ev="${e.idx}"${tint(e)}><span class="t">${hm(e.startD)}</span><div class="s">${esc(e.title)}</div></button>`).join("");
}
function bindEvents(root, all) {
  root.querySelectorAll("[data-ev]").forEach((b) => b.addEventListener("click", () => openEvent(all[+b.dataset.ev])));
}

// ---------- Hoy ----------

function renderLockWeather() {
  const w = weather();
  const luz = energy();
  const today = dailyFor(new Date());
  if (w && today) {
    $("lock-weather").innerHTML = `<span class="big">${wmo(w.current.weather_code, w.current.is_day)} ${Math.round(w.current.temperature_2m)}°</span>
      <span>${Math.round(today.min)}° / ${Math.round(today.max)}°${today.rain >= 40 ? ` · lluvia ${today.rain} %` : ""}</span>`;
  }
  $("lock-power").textContent = luz?.now ? `Luz ahora: ${euros(luz.now.eur_kwh)} €/kWh` : "";
}

function renderBandWeather() {
  const w = weather();
  const now = new Date();
  const today = dailyFor(now);
  if (!w || !today) { $("weather").innerHTML = `<p class="note">Sin datos del tiempo</p>`; return; }
  const rain = (p) => `<span class="rain${p >= 40 ? " wet" : ""}">💧 ${p ?? 0} %</span>`;
  let html = `<div class="wnow"><span class="icon">${wmo(w.current.weather_code, w.current.is_day)}</span>
    <span class="t">${Math.round(w.current.temperature_2m)}°</span>
    <span class="mm">${Math.round(today.min)}° / ${Math.round(today.max)}°</span>${rain(today.rain)}</div>`;
  for (let i = 1; i <= 5; i++) {
    const day = addDays(now, i), d = dailyFor(day);
    if (!d) continue;
    html += `<div class="wday"><span class="d">${wdShort(day)}</span><span class="icon">${wmo(d.code)}</span>
      <span class="mx">${Math.round(d.max)}°</span><span class="mn">${Math.round(d.min)}°</span>${rain(d.rain)}</div>`;
  }
  $("weather").innerHTML = html;
}

function renderNext() {
  const now = new Date();
  const all = events();
  const next = all.find((e) => e.propio && !e.all_day && e.endD > now);  // lo de los dos, no la F1 ni el fútbol
  const el = $("next");
  if (!next) {
    el.className = "next none";
    el.innerHTML = `<div class="row"><span class="lbl">LO PRÓXIMO</span></div><h3>Nada en el calendario</h3><span class="when">${esc(CAL_NAME)}</span>`;
    el.onclick = null;
    return;
  }
  const mins = Math.round((next.startD - now) / 60_000);
  const cd = mins <= 0 ? "ahora" : mins < 60 ? `en ${mins} min` : mins < 48 * 60 ? `en ${Math.floor(mins / 60)} h ${mins % 60} min` : `en ${Math.round(mins / 1440)} días`;
  el.className = "next";
  el.innerHTML = `<div class="row"><span class="lbl">LO PRÓXIMO</span><span class="cd">${cd}</span></div>
    <h3>${esc(next.title)}</h3><span class="when">${dayLabel(next.startD, now)} · ${hm(next.startD)}${next.endD > next.startD ? "–" + hm(next.endD) : ""}</span>`;
  el.onclick = () => openEvent(next);
}

function dayColumn(day, all, now, { weatherLine = false, split = false } = {}) {
  const list = eventsOn(day, all);
  const isToday = dayKey(day) === dayKey(now);
  const past = startOfDay(day) < startOfDay(now);
  const d = weatherLine ? dailyFor(day) : null;
  const w = d ? `<div class="dw"><span>${wmo(d.code)} ${Math.round(d.max)}° ${Math.round(d.min)}°</span><span class="rain${d.rain >= 40 ? " wet" : ""}">💧${d.rain}%</span></div>` : "";
  const holiday = list.some((e) => e.festivo);
  return `<div class="dcol${isToday ? " today" : ""}${past ? " past" : ""}${holiday ? " festivo" : ""}">
    <div class="dhead"><span class="dn">${isToday ? "Hoy" : wdShort(day)}</span><span class="dd">${day.getDate()}</span></div>
    ${w}${split ? `<div class="evs">${evButtons(list)}</div>${mealLines(day, true)}` : evButtons(list) + mealLines(day)}</div>`;
}

function renderWeek() {
  const now = new Date();
  const all = events().map((e, idx) => ({ ...e, idx }));
  let html = "";
  for (let i = 0; i < 7; i++) html += dayColumn(addDays(now, i), all, now, { split: true });
  $("week").innerHTML = html;
  fitEvents($("week"));
  bindEvents($("week"), all);
  bindMeals($("week"));
}

function gauge(level, color, w = 150) {
  const pct = Math.max(0, Math.min(1, (level ?? 0) / 100));
  const r = 62, cx = 75, cy = 78, a = Math.PI * (1 - pct);
  const x = cx + r * Math.cos(a), y = cy - r * Math.sin(a);
  const bg = `M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${cx + r} ${cy}`;
  const fg = pct > 0 ? `M ${cx - r} ${cy} A ${r} ${r} 0 0 1 ${x.toFixed(1)} ${y.toFixed(1)}` : "";
  return `<svg viewBox="0 0 150 84" width="${w}" aria-hidden="true"><path d="${bg}" style="stroke:var(--track)" stroke-width="16" fill="none" stroke-linecap="round"/>
    ${fg ? `<path d="${fg}" stroke="${color}" stroke-width="16" fill="none" stroke-linecap="round"/>` : ""}</svg>`;
}
const carColor = (c) => c.cargando ? "#1E90E8" : c.bateria > 50 ? "#3BA55C" : c.bateria >= 20 ? "#F5A623" : "#D9483B";

function priceBars(day, e, now) {
  return day.map((p) => {
    const t = localTime(p.time);
    const h = e.max > 0 ? Math.max(3, (p.eur_kwh / e.max) * 100) : 3;
    const cls = dayKey(t) === dayKey(now) && t.getHours() === now.getHours() ? "now" : (t < now ? "past" : "");
    return `<div class="bar ${cls}" style="height:${h}%;background:${priceColor(p.eur_kwh, e.min, e.max)}"></div>`;
  }).join("");
}

// Gráficas de barras que se tocan: el dedo sobre la gráfica (en cualquier altura, las barras son finas) marca la
// barra más cercana y enseña su dato en un globo; se puede arrastrar para recorrerla. Otro toque en la misma barra o
// a los 8 s se quita. La barra elegida sobrevive a los repintados de la vista (state.priceTip, por gráfica, por su
// hora). items[i] es el dato de la barra i (con .time) o null si esa barra está vacía; tip(i) da el HTML del globo.
function tapBars(box, id, items, tip) {
  if (!box || !items.length) return;
  box.classList.add("tap");
  const bars = [...box.querySelectorAll(".bar")];
  const show = (i) => {
    box.querySelector(".bar-tip")?.remove();
    bars.forEach((b) => b.classList.remove("sel"));
    clearTimeout(state.priceTipTimer?.[id]);
    if (i == null || !items[i]) { delete state.priceTip[id]; return; }
    state.priceTip[id] = items[i].time;
    bars[i].classList.add("sel");
    const el = document.createElement("div");
    el.className = "bar-tip";
    el.innerHTML = tip(i);
    box.appendChild(el);
    // Centrado sobre su barra, sin salirse de la gráfica
    const x = bars[i].offsetLeft + bars[i].offsetWidth / 2;
    el.style.left = `${Math.min(Math.max(x - el.offsetWidth / 2, 0), box.clientWidth - el.offsetWidth)}px`;
    state.priceTipTimer = { ...state.priceTipTimer, [id]: setTimeout(() => show(null), 8000) };
  };
  const at = (ev) => {
    const r = box.getBoundingClientRect();
    return Math.min(bars.length - 1, Math.max(0, Math.floor(((ev.clientX - r.left) / r.width) * bars.length)));
  };
  const timeAt = (i) => items[i]?.time;
  let dragging = false, start = null;
  box.addEventListener("pointerdown", (ev) => {
    const i = at(ev);
    start = timeAt(i) != null && state.priceTip[id] === timeAt(i) ? i : null;  // tocar la elegida la quita (si no se arrastra)
    dragging = true;
    box.setPointerCapture?.(ev.pointerId);
    show(i);
  });
  box.addEventListener("pointermove", (ev) => {
    if (!dragging) return;
    const i = at(ev);
    if (state.priceTip[id] !== timeAt(i)) { start = null; show(i); }
  });
  const end = () => { if (dragging && start != null) show(null); dragging = false; start = null; };
  box.addEventListener("pointerup", end);
  box.addEventListener("pointercancel", () => { dragging = false; start = null; });
  box.addEventListener("click", (ev) => ev.stopPropagation());
  const kept = items.findIndex((p) => p && p.time === state.priceTip[id]);
  if (kept >= 0) show(kept);
}

// Hora de la barra i («14:00–15:00»), hasta la siguiente o una hora después (el día del cambio de hora tiene 25)
function barHours(items, i) {
  const s = localTime(items[i].time);
  const f = items[i + 1] ? localTime(items[i + 1].time) : new Date(s.getTime() + 3600e3);
  return `${hm(s)}–${hm(f)}`;
}

// Luz hoy y Luz mañana: la hora y su precio
function tapPriceBars(box, id, day) {
  tapBars(box, id, day, (i) => `<small>${barHours(day, i)}</small><b>${euros(day[i].eur_kwh)} €/kWh</b>`);
}

// Lo próximo que se come: la comida hasta las 16:00, la cena hasta las 23:00 y, después, la comida de mañana
function nextMeal(now) {
  const h = now.getHours(), tomorrow = h >= 23;
  const m = menuFor(tomorrow ? addDays(now, 1) : now);
  const k = tomorrow || h < 16 ? "comida" : "cena";
  if (!m?.[k]) return null;
  const [, ic, label] = MEALS.find((x) => x[0] === k);
  return { fecha: m.fecha, nombre: m[k].nombre, label: `${ic} ${label} de ${tomorrow ? "mañana" : "hoy"}` };
}

// La primera tarjeta de abajo: el trayecto en las mañanas laborables (lo dice el servidor, pantalla.trayecto) y, el
// resto del tiempo, lo próximo del menú, en grande para leerlo desde los fogones
function renderCommute(now) {
  const el = $("commute"), meal = state.home?.trayecto_hoy === false ? nextMeal(now) : null;
  el.hidden = state.home?.trayecto_hoy === false && !meal;
  el.onclick = meal ? () => openMeal(meal.fecha) : null;
  if (meal) {
    el.setAttribute("style", "--tint:#E8604C");
    el.innerHTML = `<span class="lbl">${esc(meal.label.toUpperCase())}</span><span class="dish">${esc(meal.nombre)}</span>`;
    return;
  }
  const t = state.trips[state.user.id]?.data;
  el.setAttribute("style", `--tint:${state.user.color}`);
  el.innerHTML = `<span class="lbl">🚙 AL TRABAJO</span>` + (t
    ? `<span class="big">${t.minutos != null ? Math.round(t.minutos) : "–"} <small>min</small></span><span class="sub">${t.ruta ? "Por " + esc(t.ruta) : ""}</span>`
    : `<span class="sub">${state.trips[state.user.id] ? "Sin trayecto configurado" : "Cargando…"}</span>`);
}

// Cuentas atrás (docs/CUENTAS-ATRAS.md): los eventos con ⏳. Los días se cuentan aquí, para que cambien a medianoche
const daysTo = (iso, now) => Math.round((new Date(iso + "T00:00") - startOfDay(now)) / 86_400_000);
const inDays = (n) => n === 0 ? "Hoy" : n === 1 ? "Mañana" : `${n} días`;

function renderCountdown(now) {
  const list = (state.home?.cuentas_atras || []).filter((c) => daysTo(c.fecha, now) >= 0);
  const el = $("countdown");
  el.hidden = !list.length;
  if (!list.length) return;
  const [first, second] = list, n = daysTo(first.fecha, now);
  el.setAttribute("style", "--tint:#2E8B7A");
  el.innerHTML = `<span class="lbl">⏳ CUENTA ATRÁS</span>
    <span class="big">${n > 1 ? `${n} <small>días</small>` : inDays(n)}</span>
    <span class="sub cd-first">${esc(first.titulo)}</span>
    ${second ? `<span class="sub">${esc(second.titulo)} · ${inDays(daysTo(second.fecha, now)).toLowerCase()}</span>` : ""}`;
  el.onclick = () => openCountdowns(list);
}

function openCountdowns(list) {
  closeModal();
  const now = new Date();
  $("modal").querySelector(".modal-card").setAttribute("style", "--event:#2E8B7A");
  $("modal-cal").textContent = "CUENTA ATRÁS";
  $("modal-title").textContent = "Lo que está por venir";
  $("modal-when").textContent = "Los eventos del calendario con ⏳ en el título";
  $("modal-extra").classList.add("rich");
  $("modal-extra").innerHTML = `<ul class="items cd-list">${list.map((c) => `<li><div class="grow">${esc(c.titulo)}
      <small>${esc(new Date(c.fecha + "T12:00").toLocaleDateString(ES, { weekday: "long", day: "numeric", month: "long", year: "numeric" }))}${c.hora ? " · " + esc(c.hora) : ""}</small></div>
      <b>${inDays(daysTo(c.fecha, now))}</b></li>`).join("")}</ul>`;
  $("modal").hidden = false;
  $("modal-close").focus();
}

function renderHoyBottom() {
  const now = new Date();
  renderCommute(now);
  renderCountdown(now);

  // Compra
  const [shop] = lists();
  const toBuy = pendingItems(shop), n = toBuy.length;
  $("shop-mini").setAttribute("style", "--tint:#2E9E5B");
  $("shop-mini").innerHTML = `<span class="lbl">🛒 ${esc((shop?.nombre || "Compra").toUpperCase())}</span>
    <span class="big">${n ? `${n} ${n === 1 ? "cosa" : "cosas"}` : "Nada pendiente"}</span>
    <span class="sub">${toBuy.slice(0, 5).map((i) => esc(i.titulo)).join(" · ")}</span>`;
  $("shop-mini").onclick = () => go("tareas");

  // Luz y coche
  const e = energy(), c = car();
  const day = e ? e.today : [];
  $("energy-mini").setAttribute("style", "--tint:#F5A623");
  $("energy-mini").innerHTML = `<span class="lbl">⚡ ${c ? "LUZ Y COCHE" : "LUZ"}${e?.now ? ` <span class="pill solid" style="--tint:${priceColor(e.now.eur_kwh, e.min, e.max)};margin-left:auto">${euros(e.now.eur_kwh)} €/kWh</span>` : ""}</span>
    <div class="energy-mini">
      ${c ? `<div class="gauge">${gauge(c.bateria, carColor(c), 104)}<div class="pct" style="text-align:center;font-weight:600">${Math.round(c.bateria ?? 0)} %</div></div>` : ""}
      <div class="bars">${e ? priceBars(day, e, now) : ""}</div>
    </div>`;
  $("energy-mini").onclick = () => go("energia");
}

// ---------- Ahora importa (docs/AHORA.md) ----------
// Lo que pide atención ahora: algo va mal (rojo), algo ha terminado (verde), algo está a punto (ámbar). Solo sale
// lo que aplica; sin nada, la franja no ocupa sitio. Mientras está vigente sale siempre, en Hoy y en el bloqueo, con
// el texto entero. Tocar un chip no lo quita: abre la lista (la misma que la campana de Avisos), con «Ver en…» y, en
// los «ha terminado», «Ya lo he visto».

const IMPORTA_TINT = { mal: "#D9483B", termino: "#2E9E5B", viene: "#E08A00" };
const IMPORTA_VISTA = { energia: "Ver en Energía", tiempo: "Ver el tiempo", casa: "Ver en Casa", hoy: "Ver en Hoy", tareas: "Ver en Tareas" };

// Lo vigente, menos lo que alguien acaba de dar por visto (hasta que el servidor deje de mandarlo)
function importaList() {
  const all = state.home?.importa || [];
  const ids = new Set(all.map((c) => c.id));
  state.importaHidden = new Set([...state.importaHidden].filter((id) => ids.has(id)));
  return all.filter((c) => !state.importaHidden.has(c.id));
}

function importaHTML(list) {
  return list.map((c) => `<button class="imp" data-imp="${esc(c.id)}" style="--tint:${IMPORTA_TINT[c.tipo] || "#6E6358"}">` +
    `<span class="e">${esc(c.emoji)}</span><span class="tx">${esc(c.texto)}</span></button>`).join("");
}

function renderImporta() {
  const list = importaList();
  for (const id of ["lock-importa", "importa"]) {
    const el = $(id);
    el.hidden = !list.length;
    el.innerHTML = importaHTML(list);
    el.querySelectorAll("[data-imp]").forEach((b) => b.addEventListener("click", () => openAlerts(b.dataset.imp)));
  }
  renderAlerts();
}

async function seenImporta(id) {
  state.importaHidden.add(id);  // fuera ya; si el servidor no lo encuentra (404), es que ya no estaba
  renderImporta();
  try {
    await fetch("/api/ahora/visto", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id }) });
  } catch (e) { console.warn(e); }
}

// ---------- Calendario ----------

function renderCalendar() {
  const now = new Date();
  const monday = addDays(now, -((now.getDay() + 6) % 7));
  const all = events().map((e, idx) => ({ ...e, idx }));
  let html = "";
  for (let i = 0; i < 14; i++) html += dayColumn(addDays(monday, i), all, now, { weatherLine: true, split: true });
  $("cal").innerHTML = html;
  fitEvents($("cal"));
  bindEvents($("cal"), all);
  bindMeals($("cal"));
}

// Con medio día para el menú, las citas que no caben se esconden y se avisa con «+N más»
function fitEvents(root) {
  root.querySelectorAll(".evs").forEach((box) => {
    const items = [...box.children];
    if (!items.length || !box.clientHeight || box.scrollHeight <= box.clientHeight + 1) return;
    const more = document.createElement("span");
    more.className = "more";
    box.append(more);
    let hidden = 0;
    while (hidden < items.length && box.scrollHeight > box.clientHeight + 1) {
      items[items.length - 1 - hidden].hidden = true;
      hidden++;
      more.textContent = `+${hidden} más`;
    }
  });
}

// ---------- Tiempo ----------

function smoothPath(pts) {
  // Catmull-Rom a Bézier: curva suave que pasa por todos los puntos
  let d = `M ${pts[0][0]} ${pts[0][1]}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const [p0, p1, p2, p3] = [pts[i - 1] || pts[i], pts[i], pts[i + 1], pts[i + 2] || pts[i + 1]];
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += ` C ${c1[0].toFixed(1)} ${c1[1].toFixed(1)}, ${c2[0].toFixed(1)} ${c2[1].toFixed(1)}, ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
  }
  return d;
}

function renderWeatherFull() {
  const w = weather();
  const now = new Date();
  if (!w) { $("weather-full").innerHTML = `<p class="empty">Sin datos del tiempo.</p>`; return; }
  const sel = state.weatherDay && state.weatherDay >= dayKey(now) ? state.weatherDay : dayKey(now);
  const isToday = sel === dayKey(now);
  const selDate = new Date(sel + "T12:00");
  const d = dailyFor(selDate);
  const idx = w.hourly.time.map((t, i) => [t, i]).filter(([t]) => t.startsWith(sel)).map(([, i]) => i);
  const temps = idx.map((i) => w.hourly.temperature_2m[i]);
  const big = isToday ? { code: w.current.weather_code, day: w.current.is_day, t: w.current.temperature_2m } : { code: d?.code, day: 1, t: d?.max };

  const hours = idx.map((i, h) => `<div><span>${wmo(w.hourly.weather_code[i], w.hourly.is_day?.[i] ?? 1)}</span><small>${String(h).padStart(2, "0")}</small></div>`).join("");
  let days = "";
  for (let i = 0; i < 7; i++) {
    const day = addDays(now, i), dd = dailyFor(day);
    if (!dd) continue;
    days += `<button class="wf-day${dayKey(day) === sel ? " on" : ""}" data-day="${dayKey(day)}">
      <span class="d">${day.toLocaleDateString(ES, { weekday: "short", day: "numeric" }).replace(".", "")}</span>
      <span class="icon">${wmo(dd.code)}</span><b>${Math.round(dd.max)}°</b> <b class="mn">${Math.round(dd.min)}°</b></button>`;
  }
  const humidity = isToday ? `${w.current.relative_humidity_2m ?? "–"}<small>%</small>` : "–";
  const wind = isToday ? `${Math.round(w.current.wind_speed_10m ?? 0)}<small> km/h</small>` : "–";

  $("weather-full").innerHTML = `
    <div class="wf-top">
      <span class="icon">${wmo(big.code, big.day)}</span><span class="temp">${Math.round(big.t ?? 0)}°</span>
      <div><div class="desc">${wmoText(big.code)}</div>
        <div class="mm">${isToday ? "Ahora" : cap(selDate.toLocaleDateString(ES, { weekday: "long", day: "numeric" }))} · Máx ${Math.round(d?.max ?? 0)}° · Mín ${Math.round(d?.min ?? 0)}°</div></div>
      <div class="wf-chips">
        <div class="wf-chip">Lluvia<b>${d?.rain ?? 0}<small>%</small></b></div>
        <div class="wf-chip">Humedad<b>${humidity}</b></div>
        <div class="wf-chip">Viento<b>${wind}</b></div>
      </div>
    </div>
    <div class="wf-scroll"><div class="wf-inner">
      <div class="curve" id="curve"></div>
      <div class="hours">${hours}</div>
    </div></div>
    <div class="wf-days">${days}</div>`;
  $("weather-full").querySelectorAll(".wf-day").forEach((b) => b.addEventListener("click", () => { state.weatherDay = b.dataset.day; renderWeatherFull(); }));
  drawCurve(temps, isToday ? now.getHours() : null);
  // En el móvil las 24 horas no caben: se abre con la hora de ahora a la vista
  const scroller = $("weather-full").querySelector(".wf-scroll");
  if (isToday && scroller.scrollWidth > scroller.clientWidth) {
    scroller.scrollLeft = (now.getHours() / 24) * scroller.scrollWidth - scroller.clientWidth / 3;
  }
}

// Curva de temperaturas del día (00 a 23), dibujada al tamaño real del hueco para que el texto no se deforme
function drawCurve(temps, nowHour) {
  const box = $("curve");
  const W = Math.max(300, box.clientWidth), H = Math.max(120, box.clientHeight);
  if (temps.length < 2) { box.innerHTML = ""; return; }
  const top = 30, bottom = 10;
  const min = Math.min(...temps), max = Math.max(...temps);
  const y = (v) => top + (max > min ? (max - v) / (max - min) : 0.5) * (H - top - bottom);
  const x = (i) => (i + 0.5) * (W / 24);
  const pts = temps.map((v, i) => [x(i), y(v)]);
  const line = smoothPath(pts);
  const area = `${line} L ${pts.at(-1)[0]} ${H} L ${pts[0][0]} ${H} Z`;
  const band = nowHour != null ? `<rect x="${x(nowHour) - 15}" y="0" width="30" height="${H}" rx="8" fill="#F5A623" opacity=".18"/>` : "";
  const labels = pts.map(([px, py], i) => `<text x="${px}" y="${py - 11}">${Math.round(temps[i])}</text>`).join("");
  const dots = pts.map(([px, py]) => `<circle cx="${px}" cy="${py}" r="4.5" fill="#F5A623" style="stroke:var(--card)" stroke-width="2"/>`).join("");
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-label="Temperatura por horas">
    <defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F5A623" stop-opacity=".28"/><stop offset="1" stop-color="#F5A623" stop-opacity="0"/></linearGradient></defs>
    ${band}<path d="${area}" fill="url(#g)"/><path d="${line}" fill="none" stroke="#F5A623" stroke-width="3"/>${dots}${labels}</svg>`;
}

// ---------- Casa: luz, coche y trayectos ----------

function renderEnergy() {
  const block = state.home?.luz;
  const e = block?.data;
  const now = new Date();
  if (!e) {
    $("energy").innerHTML = head("⚡", "Luz hoy", "#F5A623") + `<p class="empty">Sin precios todavía.</p>` + staleNote(block);
    $("best").innerHTML = head("🕑", "Mejores horas", "#3BA55C") + `<p class="empty">Sin precios todavía.</p>`;
    return;
  }
  const at = (p) => p ? hm(localTime(p.time)).slice(0, 2) + "h" : "";
  const minP = e.today.reduce((a, p) => (!a || p.eur_kwh < a.eur_kwh ? p : a), null);
  const maxP = e.today.reduce((a, p) => (!a || p.eur_kwh > a.eur_kwh ? p : a), null);
  const nowColor = e.now ? priceColor(e.now.eur_kwh, e.min, e.max) : "var(--ink-muted)";
  $("energy").innerHTML = head("⚡", "Luz hoy", "#F5A623") + `
    <div class="chips">
      <div class="chip now" style="background:${nowColor}"><small>Ahora</small><b>${euros(e.now?.eur_kwh)}</b></div>
      <div class="chip"><small>Media</small><b>${euros(e.avg)}</b></div>
      <div class="chip"><small>Mín ${at(minP)}</small><b>${euros(e.min)}</b></div>
      <div class="chip"><small>Máx ${at(maxP)}</small><b>${euros(e.max)}</b></div>
    </div>
    <div class="bars">${priceBars(e.today, e, now)}</div>
    <div class="axis"><span>0</span><span>3</span><span>6</span><span>9</span><span>12</span><span>15</span><span>18</span><span>21</span><span>23</span></div>` + staleNote(block);
  tapPriceBars($("energy").querySelector(".bars"), "hoy", e.today);

  const full = e.recommendations.filter((r) => r.carga?.completa).map((r) => `<div class="rec ok"><span class="e">${esc(r.emoji)}</span>
    <div class="t"><small>${esc(r.nombre)}</small><b>No hace falta cargar</b>
    <span class="cost">Batería al ${Math.round(r.carga.bateria)} %, límite ${Math.round(r.carga.limite)} %</span></div></div>`).join("");
  const recs = full + e.recommendations.filter((r) => r.tramo).map((r) => {
    const s = localTime(r.tramo.start), f = localTime(r.tramo.end);
    // Lo que costaría: el coche, con la potencia de cada periodo; los electrodomésticos, un ciclo
    const c = r.coste;
    const cost = c ? `<span class="cost">≈ ${c.kwh.toLocaleString(ES, { maximumFractionDigits: c.kwh < 10 ? 2 : 0 })} kWh · ${c.eur.toLocaleString(ES, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €${c.periodos && r.id === "coche" ? ` · ${c.periodos.join(" y ")}` : ""}</span>` : "";
    const range = r.carga ? ` · del ${Math.round(r.carga.bateria)} al ${Math.round(r.carga.limite)} %` : "";
    return `<div class="rec ok"><span class="e">${esc(r.emoji)}</span><div class="t"><small>${esc(r.nombre)}${range}</small>
      <b>${relDay(s, now)} ${hm(s)}–${hm(f)}</b>${cost}</div><span class="p">${euros(r.tramo.avg_eur_kwh)} €</span></div>`;
  }).join("");
  const wait = e.wait_for_tomorrow ? `<div class="rec"><span class="e">⏳</span><div class="t note">Lo que queda de hoy es caro: mejor esperar al precio de mañana (sale sobre las 20:30).</div></div>` : "";
  const avoid = e.avoid ? (() => {
    const s = localTime(e.avoid.start), f = localTime(e.avoid.end);
    return `<div class="rec bad"><span class="e">⛔</span><div class="t"><small>Mejor evitar</small><b>hoy ${hm(s)}–${hm(f)}</b></div><span class="p">${euros(e.avoid.avg_eur_kwh)} €</span></div>`;
  })() : "";
  const costNote = e.recommendations.some((r) => r.coste) ? `<p class="note rec-note">Coste con impuestos. El coche, lo que le falta hasta su límite, a la potencia de cada periodo.</p>` : "";
  $("best").innerHTML = head("🕑", "Mejores horas", "#3BA55C") + `<div class="recs">${recs}${chargerLine()}${wait}${avoid}</div>${costNote}`;
  $("best").querySelectorAll("[data-ev]").forEach((b) => b.addEventListener("click", () => chargerMode(b.dataset.ev)));
}

// Los próximos días: el precio de las horas más baratas de cada uno y si compensa esperar (app/prevision.py)
function renderNextDays() {
  const d = state.home?.luz_dias;
  $("next-days").hidden = !d;
  if (!d) return;
  const now = new Date();
  const cents = (v) => v.toLocaleString(ES, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const day = (f) => new Date(f + "T12:00");
  const vals = d.dias.map((x) => x.eur_kwh);
  const min = Math.min(...vals), max = Math.max(...vals);
  const bars = d.dias.map((x) => {
    const guess = x.tipo !== "publicado";
    return `<div class="nd${x.eur_kwh === min ? " best" : ""}"><span class="v">${guess ? "~" : ""}${cents(x.eur_kwh)}</span>
      <div class="b${guess ? " guess" : ""}" style="height:${Math.round(12 + 58 * (max > 0 ? x.eur_kwh / max : 0))}px;--c:${priceColor(x.eur_kwh, min, max)}"></div>
      <b>${dayKey(day(x.fecha)) === dayKey(now) ? "Hoy" : wdShort(day(x.fecha))}</b><small>${day(x.fecha).getDate()}</small></div>`;
  }).join("");
  const c = d.consejo;
  const when = (f) => f === dayKey(now) ? "hoy" : f === dayKey(addDays(now, 1)) ? "mañana" : `el ${day(f).toLocaleDateString(ES, { weekday: "long" })}`;
  const saving = c.ahorro_coche ? `El coche, unos ${cents(c.ahorro_coche)} € menos` : `Unos ${Math.round(c.ahorro * 100)} céntimos menos por kWh`;
  const forecast = d.dias.some((x) => x.tipo === "prevision");
  const text = c.esperar ? `<b>Mejor esperar: ${when(c.fecha)}</b><span class="cost">${saving} que ${when(c.frente)}</span>`
    : forecast ? `<b>No compensa esperar</b><span class="cost">Ningún día sale claramente más barato</span>`
      : `<b>Sin previsión todavía</b><span class="cost">Solo los días con precio</span>`;
  const error = d.error != null ? ` Suele fallar unos ${(d.error * 100).toLocaleString(ES, { maximumFractionDigits: 1 })} céntimos.` : "";
  $("next-days").innerHTML = head("🔮", "Próximos días", "#8E5BC8")
    + `<div class="rec nd-tip"><span class="e">${c.esperar ? "⏳" : "🚗"}</span><div class="t">${text}</div></div>
    <div class="nds">${bars}</div>
    <p class="note rec-note">€/kWh de las ${d.horas} horas más baratas de cada día. Rayado y con ~, previsión.${error}</p>`;
}

// El cargador V2C: el panel lo pausa fuera del tramo del coche y lo reanuda al empezar (app/cargador.py)
function chargerLine() {
  const c = state.home?.cargador;
  if (!c) return "";
  const now = new Date();
  const p = c.plan && !c.plan.completa ? { s: localTime(c.plan.inicio), f: localTime(c.plan.fin) } : null;
  const text = {
    desconectado: "El coche no está enchufado",
    sin_datos: "Sin datos del cargador",
    programado: p ? `En pausa · empieza ${relDay(p.s, now)} a las ${hm(p.s)}` : "En pausa",
    cargando: p ? `Cargando hasta las ${hm(p.f)}` : "Cargando",
    esperando: "En pausa · esperando un tramo barato",
    completa: "En pausa · batería en su límite",
    cargar_ya: "Cargando ya, sin esperar al tramo",
    manual: "Manual: el panel no lo toca",
    no_es_el_tesla: "No consta que sea el Tesla: no lo toca",
  }[c.estado] || c.estado;
  const locked = c.bloqueado ? " · bloqueado" : "";
  const busy = state.chargerBusy ? " disabled" : "";
  const btns = [];
  // «Cargar ya» vale para cualquier coche (p. ej. una visita con el Tesla fuera): se salta la comprobación del Tesla
  const now_label = c.estado === "no_es_el_tesla" ? "Cargar este coche" : "Cargar ya";
  if (!c.cargar_ya && c.enchufado && c.estado !== "cargando") btns.push(`<button class="ev-btn" data-ev="cargar_ya"${busy}>${now_label}</button>`);
  if (c.cargar_ya) btns.push(`<button class="ev-btn" data-ev="automatico"${busy}>Esperar al tramo</button>`);
  btns.push(c.automatico ? `<button class="ev-btn soft" data-ev="manual"${busy}>Manual</button>`
    : `<button class="ev-btn" data-ev="automatico"${busy}>Automático</button>`);
  const err = state.chargerError || c.error;
  return `<div class="rec charger"><span class="e">🔌</span><div class="t"><small>${esc(c.nombre)}</small><b>${esc(text + locked)}</b>
    ${err ? `<span class="cost err">${esc(err)}</span>` : ""}<div class="ev-btns">${btns.join("")}</div></div></div>`;
}

async function chargerMode(modo) {
  state.chargerBusy = true;
  state.chargerError = null;
  renderEnergy();
  try {
    const r = await fetch("/api/cargador", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ modo }) });
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail || "No se ha podido");
    if (state.home) state.home.cargador = data;
  } catch (e) { state.chargerError = e.message || "No se ha podido"; }
  state.chargerBusy = false;
  renderEnergy();
}

// ---------- Calefacción: ¿gas o aire? ----------

const AIR = "#1E90E8", GAS = "#F08A3C";

// Las horas en que conviene el gas, juntas: «19–22 h · mañana 8–10 h»
function hourRanges(times, now) {
  const out = [];
  for (const t of times.map(localTime)) {
    const last = out.at(-1);
    if (last && +t - +last.end === 3600e3) last.end = t; else out.push({ start: t, end: t });
  }
  return out.map((r) => `${dayKey(r.start) === dayKey(now) ? "" : relDay(r.start, now) + " "}${r.start.getHours()}–${r.end.getHours() + 1} h`).join(" · ");
}

// Lo que de verdad ha gastado el aire, según el circuito de climatización del Shelly
function realAir(r) {
  if (!r) return "";
  const money = (v) => v == null ? "" : ` · ${v.toLocaleString(ES, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
  const day = (label, d) => d && d.kwh >= 0.3 ? `${label} <b>${d.kwh.toLocaleString(ES, { maximumFractionDigits: 1 })} kWh${money(d.eur)}</b>` : `${label} sin usar`;
  const parts = [day("hoy", r.hoy), day("ayer", r.ayer)];
  if (r.semana) parts.push(`7 días <b>${r.semana.kwh.toLocaleString(ES, { maximumFractionDigits: 0 })} kWh${money(r.semana.eur)}</b>`);
  return `<p class="note hc-real">⚡ Gasto real del aire: ${parts.join(" · ")}.</p>`;
}

// De dónde sale la temperatura exterior: Internet y los sensores de casa, y cuál se ha descartado
function outdoorNote(ext) {
  if (!ext || !ext.fuentes || ext.fuentes.length < 2) return "";
  const deg = (t) => `${t.toLocaleString(ES, { maximumFractionDigits: 1 })}°`;
  const used = ext.fuentes.filter((f) => f.usada).map((f) => `${esc(f.nombre)} ${deg(f.temp)}`);
  const out = ext.fuentes.filter((f) => !f.usada && f.temp !== null && f.temp !== undefined)
    .map((f) => `${esc(f.nombre)} ${deg(f.temp)} (${esc(f.motivo || "descartada")})`);
  const off = ext.fuentes.filter((f) => f.temp === null || f.temp === undefined).map((f) => `${esc(f.nombre)}: ${esc(f.motivo || "sin lectura")}`);
  const list = (xs) => xs.length > 1 ? `${xs.slice(0, -1).join(", ")} y ${xs[xs.length - 1]}` : xs.join("");
  let txt = `🌡️ Fuera <b>${deg(ext.temp)}</b>${used.length > 1 ? `: media de ${list(used)}` : used.length ? ` (${used[0]})` : ""}.`;
  if (out.length) txt += ` Descartada: ${out.join(", ")}.`;
  if (ext.discrepan) txt += " Las dos fuentes discrepan mucho: revisa el sensor.";
  if (off.length) txt += ` <span class="hc-off">${off.join(" · ")}</span>`;
  return `<p class="note hc-ext">${txt}</p>`;
}

function renderHeatCost() {
  const h = state.home?.calefaccion?.data;
  const el = $("heating-cost");
  if (!h) {
    el.innerHTML = head("🔥", "Calefacción: ¿gas o aire?", GAS) + `<p class="empty">${state.home ? "Falta el precio de la luz o la previsión del tiempo." : "Cargando…"}</p>`;
    return;
  }
  const now = new Date(), n = h.ahora, air = n.mejor === "aire";
  const max = Math.max(h.gas.eur_kwh_calor, ...h.horas.map((x) => x.aire)) * 1.1;
  const bars = h.horas.map((x) => `<div class="bar" style="height:${Math.max(3, (x.aire / max) * 100)}%;background:${x.mejor === "aire" ? AIR : GAS}"></div>`).join("");
  // Unas seis marcas en el eje, también cuando solo quedan unas pocas horas con precio
  const step = Math.max(1, Math.ceil(h.horas.length / 6));
  const ticks = h.horas.filter((_, i) => i % step === 0).map((x) => `<span>${localTime(x.time).getHours()}</span>`).join("");
  const gasHours = h.horas_gas.length ? `Conviene el gas: <b>${hourRanges(h.horas_gas, now)}</b>.` : `En las próximas ${h.horas.length} horas, siempre el aire.`;
  el.innerHTML = head("🔥", "Calefacción: ¿gas o aire?", GAS, `<span class="pill solid" style="--tint:${air ? AIR : GAS}">${air ? "Aire" : "Gas"}</span>`) + `
    <div class="hc-now"><b>${air ? "Mejor el aire" : "Mejor la caldera"}</b>
      <span>${Math.round(n.ahorro * 100)} % más barato ahora · ${Math.round(n.temp)}° fuera</span></div>
    <div class="hc-cmp">
      <div style="--tint:${AIR}"><small>❄️ Aire · COP ${n.cop.toLocaleString(ES)}</small><b>${euros(n.aire)} €</b></div>
      <div style="--tint:${GAS}"><small>🔥 Caldera de gas</small><b>${euros(n.gas)} €</b></div>
    </div>
    <p class="note hc-unit">€ por kWh de calor, con impuestos. Barras, el aire; línea, el gas.</p>
    <div class="hc-chart"><div class="bars">${bars}</div><div class="hc-gas" style="bottom:${(h.gas.eur_kwh_calor / max) * 100}%"></div></div>
    <div class="axis">${ticks}</div>
    <p class="note hc-sum">${gasHours} Ahora la luz está a <b>${euros(n.pvpc)} €/kWh</b>; con ${Math.round(n.temp)}° fuera,
      el aire sale más barato mientras esté por debajo de <b>${euros(h.empate_pvpc)} €/kWh</b> (precio PVPC, como en «Luz hoy»).</p>${outdoorNote(h.exterior)}${realAir(h.real)}`;
  tapBars(el.querySelector(".bars"), "calefaccion", h.horas, (i) => {
    const x = h.horas[i];
    const pct = Math.round(x.ahorro * 100);  // el mismo «% más barato» que el de ahora, arriba en la tarjeta
    return `<small>${barHours(h.horas, i)} · ${Math.round(x.temp)}° fuera</small>
      <b>❄️ ${euros(x.aire)} € · 🔥 ${euros(h.gas.eur_kwh_calor)} €</b>
      <small class="tip-best">${pct ? `${x.mejor === "aire" ? "El aire" : "El gas"}, un ${pct} % más barato` : "Cuestan casi lo mismo"}</small>`;
  });
}

function renderCar() {
  const block = state.home?.coche;
  const c = block?.data;
  if (!c) { $("car").innerHTML = head("🚗", "Coche", "#3BA55C") + `<p class="empty">Sin datos del coche.</p>`; return; }
  const color = carColor(c);
  const status = c.cargando ? `⚡ cargando${c.potencia_kw ? ` a ${c.potencia_kw.toLocaleString(ES, { maximumFractionDigits: 1 })} kW` : ""}`
    : c.enchufado ? "Enchufado, sin cargar" : "Desenchufado";
  const names = { del_izq: "DI", del_der: "DD", tras_izq: "TI", tras_der: "TD" };
  const tires = c.ruedas ? `<div class="tires">${Object.entries(c.ruedas).map(([k, v]) =>
    `<div class="tire${v != null && v < 2.5 ? " low" : ""}"><b>${v != null ? v.toLocaleString(ES, { minimumFractionDigits: 1, maximumFractionDigits: 1 }) : "–"}</b><small>${names[k] || esc(k)}</small></div>`).join("")}</div>
    <p class="tires-unit">Presión de las ruedas en ${esc(c.ruedas_unidad || "bar")}</p>` : "";
  $("car").className = `card fill${c.cargando ? " charging" : ""}`;
  $("car").innerHTML = head("🚗", c.nombre, color) + `
    <div class="battery">
      <div class="cell"><div class="lvl" style="width:${Math.max(0, Math.min(100, c.bateria ?? 0))}%;background:${color}"></div>
        <span class="pct">${c.bateria != null ? Math.round(c.bateria) + " %" : "–"}</span></div>
      <div class="range"><b>${c.autonomia != null ? Math.round(c.autonomia) + " " + esc(c.autonomia_unidad) : "–"}</b><small>${status}</small></div>
    </div>
    <div class="facts">
      ${c.limite_carga ? `<div class="fact">Límite de carga<b>${Math.round(c.limite_carga)} %</b></div>` : ""}
      ${c.km ? `<div class="fact">Kilómetros<b>${Math.round(c.km).toLocaleString(ES)}</b></div>` : ""}
    </div>${tires}` + staleNote(block);
}

function renderTrips() {
  const rows = state.users.map((u) => {
    const t = state.trips[u.id]?.data;
    return `<div class="trip"><span class="face" style="${faceStyle(u)}">${u.foto ? "" : initial(u)}</span>
      <div class="who">${esc(u.nombre)}<small>${t?.ruta ? "Por " + esc(t.ruta) : "Al trabajo"}</small></div>
      <div class="mins">${t?.minutos != null ? `<b>${Math.round(t.minutos)}</b> <small>min</small>` : `<small>–</small>`}</div></div>`;
  }).join("");
  $("commutes").innerHTML = head("🚙", "Al trabajo", "#3F7FD9") + rows;

  // Precio de mañana, desde que REE lo publica
  const e = energy();
  const now = new Date();
  if (e?.tomorrow_known && e.tomorrow.length) {
    const vals = e.tomorrow.map((p) => p.eur_kwh);
    const tmin = Math.min(...vals), tmax = Math.max(...vals);
    const ref = { min: tmin, max: tmax };
    const bars = e.tomorrow.map((p) => `<div class="bar" style="height:${Math.max(3, (p.eur_kwh / tmax) * 100)}%;background:${priceColor(p.eur_kwh, ref.min, ref.max)}"></div>`).join("");
    $("tomorrow").innerHTML = head("📅", "Luz mañana", "#F5A623", `<span class="pill" style="--tint:var(--ink-soft)">mín ${euros(tmin)} · máx ${euros(tmax)}</span>`)
      + `<div class="bars">${bars}</div><div class="axis"><span>0</span><span>6</span><span>12</span><span>18</span><span>23</span></div>`;
    tapPriceBars($("tomorrow").querySelector(".bars"), "manana", e.tomorrow);
  } else {
    $("tomorrow").innerHTML = head("📅", "Luz mañana", "#F5A623") + `<p class="empty">Red Eléctrica publica el precio de mañana sobre las 20:30.</p>`;
  }
}

// ---------- Casa: calefacción, aire, temperaturas y música ----------

const deg = (v) => v == null ? "–" : v.toLocaleString(ES, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const houseData = () => state.house?.data;

async function houseCommand(action, body, busyKey) {
  state.busy = busyKey;
  state.houseError = null;
  renderHouse();
  try {
    const r = await fetch(`/api/casa/${action}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const data = await r.json();
    if (!r.ok) throw new Error(data.detail || "No se ha podido");
    state.house = data;
  } catch (e) {
    state.houseError = e.message || "No se ha podido";
  }
  state.busy = null;
  renderHouse();
}

// La consigna se cambia en la pantalla al momento y se envía 1 s después del último toque
function nudge(c, delta) {
  const cur = state.pending[c.entidad]?.value ?? c.consigna ?? c.actual ?? 20;
  const value = Math.min(c.max ?? 30, Math.max(c.min ?? 7, Math.round((cur + delta) / (c.paso || 0.5)) * (c.paso || 0.5)));
  clearTimeout(state.pending[c.entidad]?.timer);
  state.pending[c.entidad] = { value, timer: setTimeout(() => {
    delete state.pending[c.entidad];
    houseCommand("consigna", { entidad: c.entidad, grados: value }, c.entidad);
  }, 1000) };
  renderHouse();
}

function setpoint(c, big = false, pill = false) {
  const value = state.pending[c.entidad]?.value ?? c.consigna;
  const off = c.modo === "off";
  return `<div class="sp${big ? " big" : ""}${pill ? " pill" : ""}${off ? " off" : ""}">
    <button class="rb" data-nudge="${esc(c.entidad)}" data-d="-1" aria-label="Bajar consigna" ${off ? "disabled" : ""}>−</button>
    <span class="v">${off ? "–" : deg(value) + (pill ? " °C" : "°")}</span>
    <button class="rb" data-nudge="${esc(c.entidad)}" data-d="1" aria-label="Subir consigna" ${off ? "disabled" : ""}>+</button>
  </div>`;
}

function chipsFor(c, kind) {
  const items = kind === "preset" ? c.presets : c.modos;
  const current = kind === "preset" ? c.preset : c.modo;
  return `<div class="seg">${items.map((x) => `<button class="sg${x.id === current ? " on" : ""}" data-${kind}="${esc(x.id)}" data-entity="${esc(c.entidad)}"
    ${state.busy ? "disabled" : ""}>${esc(x.nombre)}</button>`).join("")}</div>`;
}

const heatingNow = (c) => c.accion === "heating";
const roomHist = (id) => state.houseHist?.data?.habitaciones?.[id];
const domId = (id) => "room-" + String(id).replace(/[^a-z0-9_]/gi, "_");
const COLD = 18;  // por debajo, la estancia sale en azul; por encima, en terracota

// Gráfica del día de una estancia: temperatura (línea), consigna (discontinua) y debajo cuándo ha calentado
function dayChart(id, hist) {
  const W = 380, H = 116, L = 30, R = 8, T = 10, B = 74, S0 = 82, S1 = 90;
  const pts = hist.serie, step = hist.paso, day = hist.minutos_dia, prev = hist.ayer || [];
  const x = (m) => L + Math.min(1, m / day) * (W - L - R);
  const temps = pts.flatMap((p) => [p[0], p[1]]).concat(prev).filter((v) => v != null);
  // Escala de 18° a 26° como mínimo, en números pares
  const lo = Math.min(18, 2 * Math.floor(Math.min(...temps) / 2)), hi = Math.max(26, 2 * Math.ceil(Math.max(...temps) / 2));
  const y = (v) => B - (v - lo) / (hi - lo) * (B - T);
  let line = "", area = "", sp = "", run = [];
  const flush = () => {
    if (run.length > 1) area += `M${run[0][0]},${B} ${run.map((q) => `L${q[0]},${q[1]}`).join(" ")} L${run.at(-1)[0]},${B}Z `;
    run = [];
  };
  pts.forEach((p, i) => {
    const xi = x(Math.min(i * step, hist.ahora));
    if (p[0] == null) { flush(); return; }
    const yi = y(p[0]).toFixed(1);
    line += `${run.length ? "L" : "M"}${xi.toFixed(1)},${yi} `;
    run.push([xi.toFixed(1), yi]);
  });
  flush();
  // Ayer entero, tenue, en la misma escala de 00:00 a 24:00: así a primera hora la gráfica no sale vacía
  let yline = "";
  prev.forEach((v, i) => {
    if (v == null) return;
    const xi = L + (i * step / (hist.minutos_ayer || day)) * (W - L - R);
    yline += `${yline && prev[i - 1] != null ? "L" : "M"}${xi.toFixed(1)},${y(v).toFixed(1)} `;
  });
  // Consigna: escalones, cortada donde no hay (habitación apagada)
  let last_sp = null;
  pts.forEach((p, i) => {
    const x0 = x(i * step).toFixed(1), x1 = x(Math.min((i + 1) * step, hist.ahora)).toFixed(1);
    if (p[1] == null || i * step >= hist.ahora) { last_sp = null; return; }
    const yi = y(p[1]).toFixed(1);
    sp += last_sp == null ? `M${x0},${yi} H${x1} ` : last_sp !== p[1] ? `V${yi} H${x1} ` : `H${x1} `;
    last_sp = p[1];
  });
  const heat = pts.map((p, i) => p[2] > 0 ? `<rect x="${x(i * step).toFixed(1)}" y="${S0}" width="${(x(step) - x(0) + 0.3).toFixed(1)}" height="${S1 - S0}" style="opacity:${(0.35 + 0.65 * p[2]).toFixed(2)}"/>` : "").join("");
  const nowX = x(hist.ahora).toFixed(1);
  const last = [...pts].reverse().find((p) => p[0] != null);
  const pid = domId(id) + "-f";
  return `<svg class="tchart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Temperatura de hoy">
    <defs>
      <linearGradient id="${pid}g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="g0"/><stop offset="1" class="g1"/></linearGradient>
      <pattern id="${pid}h" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="6" class="hatch"/></pattern>
    </defs>
    <line class="grid" x1="${L}" x2="${W - R}" y1="${y(hi)}" y2="${y(hi)}"/><line class="grid" x1="${L}" x2="${W - R}" y1="${y(lo)}" y2="${y(lo)}"/>
    <text class="ax" x="${L - 5}" y="${y(hi) + 4}" text-anchor="end">${hi}°</text><text class="ax" x="${L - 5}" y="${y(lo) + 4}" text-anchor="end">${lo}°</text>
    <path d="${area}" fill="url(#${pid}g)"/>
    <rect class="strip" x="${L}" y="${S0}" width="${W - L - R}" height="${S1 - S0}"/>
    <g class="heat">${heat}</g>
    <rect x="${nowX}" y="${S0}" width="${(W - R - nowX).toFixed(1)}" height="${S1 - S0}" fill="url(#${pid}h)"/>
    ${yline ? `<path class="yday" d="${yline}"/><g class="leg"><line x1="${W - R - 44}" x2="${W - R - 30}" y1="${T - 4}" y2="${T - 4}"/><text class="ax" x="${W - R}" y="${T}" text-anchor="end">ayer</text></g>` : ""}
    ${sp ? `<path class="spl" d="${sp}"/>` : ""}
    <path class="line" d="${line}"/>
    <line class="nowl" x1="${nowX}" x2="${nowX}" y1="${T - 6}" y2="${S1 + 2}"/>
    ${last ? `<circle class="dot" cx="${nowX}" cy="${y(last[0]).toFixed(1)}" r="4.5"/>` : ""}
    ${[0, 6, 12, 18].map((h) => `<text class="ax" x="${x(h * 60)}" y="${H - 4}">${String(h).padStart(2, "0")}:00</text>`).join("")}
  </svg>`;
}

function vsYesterday(vs) {
  if (!vs) return "";
  const row = (d, label) => {
    if (d == null) return "";
    const [arrow, cls] = d > 0 ? ["↑", "up"] : d < 0 ? ["↓", "down"] : ["→", "eq"];
    return `<span><i class="${cls}">${arrow}</i> <b>${d === 0 ? "0" : deg(Math.abs(d))}°</b> ${label}</span>`;
  };
  return `<div class="hr-vs"><small>Vs. ayer</small>${row(vs.hora, "a esta hora")}${row(vs.media, "de media")}</div>`;
}

const DROP = `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11z" fill="none" stroke="currentColor" stroke-width="2"/></svg>`;

function heatRoom(c) {
  const hist = roomHist(c.entidad);
  const paused = c.en_pausa ?? c.modo === "off", boost = c.preset === "boost";
  const canPause = c.pausable ?? (c.modos.some((m) => m.id === "off") && c.modos.some((m) => m.id === "auto"));
  const canBoost = c.presets.some((p) => p.id === "boost");
  const tag = !c.disponible ? "No disponible" : paused ? "En pausa" : boost ? "Boost" : c.preset && c.preset !== "schedule" ? (c.preset_nombre || c.preset) : "";
  const dis = state.busy || !c.disponible ? "disabled" : "";
  return `<section class="hroom" id="${domId(c.entidad)}">
    <div class="hr-top"><span class="hr-ic">${c.icono || "🌡️"}</span><b>${esc(c.nombre)}</b>
      ${heatingNow(c) ? `<span class="flame" title="Calentando">🔥</span>` : ""}${tag ? `<span class="pill" style="--tint:${paused ? "var(--frio)" : "var(--calor)"}">${esc(tag)}</span>` : ""}</div>
    <div class="hr-now"><span class="hr-t">${deg(c.actual)}°</span>${c.humedad != null ? `<span class="hr-h">${DROP} ${Math.round(c.humedad)} %</span>` : ""}
      ${vsYesterday(hist?.vs_ayer)}</div>
    ${hist ? dayChart(c.entidad, hist) : `<p class="note">${state.houseHist ? "Sin historial en Home Assistant." : "Cargando el historial…"}</p>`}
    ${c.disponible ? `<div class="hr-ctl">${setpoint(c, false, true)}
      ${canPause || canBoost ? `<div class="pb">
        ${canPause ? `<button class="${paused ? "on" : ""}" data-pause="${esc(c.entidad)}" ${dis}><i class="ic-p">${paused ? "▶" : "❚❚"}</i> ${paused ? "Reanudar" : "Pausa"}</button>` : ""}
        ${canBoost ? `<button class="${boost ? "on" : ""}" data-boost="${esc(c.entidad)}" ${dis || (paused ? "disabled" : "")}><i class="ic-b">⚡</i> Boost</button>` : ""}
      </div>` : ""}</div>` : ""}
  </section>`;
}

function renderHeating(h) {
  if (!h?.termostato) { $("heating").innerHTML = head("🔥", "Calefacción", "#D9483B") + `<p class="empty">Añade el termostato en config.yaml (casa → calefaccion).</p>`; return; }
  const t = h.termostato;
  const rooms = [t, ...(h.valvulas || [])];
  const n = rooms.filter(heatingNow).length;
  const status = !t.disponible ? "No disponible" : n ? `🔥 Calentando${rooms.length > 1 ? ` · ${n}` : ""}` : t.modo === "off" ? "Apagada" : "En espera";
  // El modo de toda la casa (programa, fuera, antihielo); el Boost va en cada habitación
  const home = { ...t, presets: t.presets.filter((p) => p.id !== "boost") };
  const scroll = $("heating").querySelector(".hrooms")?.scrollTop || 0;
  $("heating").innerHTML = head("🔥", h.nombre, "#D9483B", `<span class="pill" style="--tint:${n ? "#D9483B" : "var(--ink-soft)"}">${status}</span>`) + `
    ${home.presets.length > 1 ? chipsFor(home, "preset") : ""}
    ${state.houseError ? `<p class="err">${esc(state.houseError)}</p>` : ""}
    <div class="scroll hrooms">${rooms.map(heatRoom).join("")}</div>`;
  $("heating").querySelector(".hrooms").scrollTop = scroll;
}

function renderAircon(list) {
  if (!list?.length) { $("aircon").hidden = true; return; }
  $("aircon").hidden = false;
  $("aircon").innerHTML = head("❄️", "Aire acondicionado", "#1E90E8") + list.map((a) => {
    const p = a.corriente;
    // Sin corriente el Daikin no responde; al darle corriente tarda un poco en aparecer
    const status = a.disponible ? `ahora ${deg(a.actual)}°${a.accion === "cooling" ? " · enfriando" : a.accion === "heating" ? " · calentando" : ""}`
      : p && !p.encendida ? "sin corriente" : p ? "arrancando…" : "no disponible";
    const power = p ? `<button class="ac-power${p.encendida ? " on" : ""}" data-power="${esc(a.entidad)}" data-turn="${p.encendida ? "off" : "on"}"
        ${state.busy || !p.disponible ? "disabled" : ""}>⏻ ${p.encendida ? "Cortar corriente" : "Dar corriente"}</button>` : "";
    return `<div class="ac${a.disponible ? "" : " na"}">
      <div class="ac-top"><div class="who">${esc(a.nombre)}<small>${status}</small></div>
        ${a.disponible ? setpoint(a) : ""}</div>
      ${a.disponible ? chipsFor(a, "modo") : ""}
      ${power}
    </div>`;
  }).join("");
}

// Las estancias de dentro en una escala común, y las de fuera (terraza…) aparte con la suya, para que el frío de
// fuera no aplaste las de dentro. La barra clara va del mínimo al máximo de las últimas 24 h, la oscura es donde ha
// estado la mitad del tiempo y el punto, la temperatura de ahora
function renderRooms(h) {
  const list = [h.calefaccion?.termostato, ...(h.calefaccion?.valvulas || [])].filter(Boolean)
    .map((c) => ({ id: c.entidad, nombre: c.nombre, icono: c.icono, temp: c.actual, valve: true }))
    // los sensores de una estancia con válvula no se repiten (el servidor dice a qué válvula pertenecen)
    .concat((h.temperaturas || []).filter((t) => !t.valvula).map((t) => ({ id: t.entidad, nombre: t.nombre, icono: t.icono, temp: t.temp, out: !!t.exterior })));
  if (!list.length) {
    $("rooms").innerHTML = head("🌡️", "Temperaturas", "#F5A623") + `<p class="empty">Añade sensores en config.yaml (casa → temperaturas).</p>`;
    return;
  }
  const group = (rows, title) => {
    if (!rows.length) return "";
    const vals = rows.flatMap((r) => { const g = roomHist(r.id)?.rango; return [r.temp, g?.min, g?.max]; }).filter((v) => v != null);
    if (!vals.length) vals.push(18, 24);
    // Escala con, como mucho, 5 tramos de 1, 2, 5 o 10 grados (si no, los números no caben)
    const edges = (st) => [st * Math.floor((Math.min(...vals) - 0.5) / st), st * Math.ceil((Math.max(...vals) + 0.5) / st)];
    const stepT = [1, 2, 5, 10].find((st) => { const [a, b] = edges(st); return (b - a) / st <= 5; }) || 10;
    const [lo, hi] = edges(stepT);
    const pc = (v) => `${((Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo) * 100).toFixed(1)}%`;
    const span = (a, b) => `left:${pc(a)};width:calc(${pc(b)} - ${pc(a)})`;
    const ticks = [];
    for (let v = lo; v <= hi; v += stepT) ticks.push(v);
    // Las marcas de la escala, también como líneas finas detrás de cada barra
    const grid = ticks.slice(1, -1).map((v) => `<i class="tk" style="left:${pc(v)}"></i>`).join("");
    return `<div class="tr-scale">${title ? `<b>${title}</b>` : ""}<div>${ticks.map((v) => `<span style="left:${pc(v)}">${v}°</span>`).join("")}</div></div>
      ${rows.map((r) => {
      const g = roomHist(r.id)?.rango;
      const tone = (r.temp ?? g?.media ?? 20) < COLD ? "var(--frio)" : "var(--calor)";
      const open = state.roomOpen?.has(r.id);
      // la temperatura de ahora puede ser más nueva que el historial (se pide cada 5 min): la barra la incluye
      const mn = g ? Math.min(g.min, r.temp ?? g.min) : null, mx = g ? Math.max(g.max, r.temp ?? g.max) : null;
      return `<div class="trow" data-trow="${esc(r.id)}" style="--tone:${tone}">
        <span class="tr-ic">${r.icono || "🌡️"}</span>
        <div class="tr-who"><b>${esc(r.nombre)}</b><small>${r.temp == null ? "–" : `${deg(r.temp)} °C`}</small></div>
        <div class="tr-bar">${grid}
          ${g ? `<i class="b1" style="${span(mn, mx)}"></i><i class="b2" style="${span(g.p25, g.p75)}"></i>` : ""}
          ${r.temp != null ? `<i class="dot" style="left:${pc(r.temp)}"></i>` : ""}
        </div>
      </div>
      ${open ? `<div class="tr-more" style="--tone:${tone}">
        ${g ? `<span>Mín. <b>${deg(g.min)}°</b></span><span>Media <b>${deg(g.media)}°</b></span><span>Máx. <b>${deg(g.max)}°</b></span><small>últimas 24 h</small>`
            : `<small>Sin historial de las últimas 24 h</small>`}
        ${r.valve ? `<button class="tr-go" data-room="${esc(domId(r.id))}">Ver ›</button>` : ""}
      </div>` : ""}`;
    }).join("")}`;
  };
  const inside = list.filter((r) => !r.out), outside = list.filter((r) => r.out);
  $("rooms").innerHTML = head("🌡️", "Temperaturas", "#F5A623") + `
    <div class="scroll">${group(inside, outside.length && inside.length ? "Dentro" : "")}${group(outside, "Fuera")}</div>
    <p class="note tr-note">Barra: mínima y máxima de las últimas 24 h; la parte oscura, donde ha estado la mitad del tiempo. Toca una estancia para ver los valores.</p>`;
  const sc = $("rooms").querySelector(".scroll");
  sc.querySelectorAll("[data-trow]").forEach((r) => r.addEventListener("click", () => {
    state.roomOpen ??= new Set();
    const id = r.dataset.trow, top = sc.scrollTop;
    if (state.roomOpen.has(id)) state.roomOpen.delete(id); else state.roomOpen.add(id);
    renderRooms(h);
    $("rooms").querySelector(".scroll").scrollTop = top;
  }));
  // «Ver ›»: a la tarjeta de esa habitación en la columna de calefacción
  sc.querySelectorAll("[data-room]").forEach((b) => b.addEventListener("click", (e) => {
    e.stopPropagation();
    document.getElementById(b.dataset.room)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }));
}

// La luz de la cocina, la ventilación forzada… (casa → interruptores): se tocan para encender o apagar
function renderSwitches(list) {
  $("switches").hidden = !list?.length;
  if (!list?.length) return;
  // Sin cabecera: los botones ya dicen qué son, y a 1280×800 la música necesita el sitio
  $("switches").innerHTML = `${state.switchError ? `<p class="err">${esc(state.switchError)}</p>` : ""}
    <div class="sws">${list.map((x) => `<button class="sw${x.encendida ? " on" : ""}" data-switch="${esc(x.entidad)}" aria-pressed="${x.encendida}"
      ${state.busy || !x.disponible ? "disabled" : ""}><span class="sw-ic">${esc(x.icono)}</span>
      <span class="sw-t"><b>${esc(x.nombre)}</b><small>${state.busy === x.entidad ? "…" : !x.existe ? "no está en Home Assistant" : !x.disponible ? "no responde" : x.encendida ? "Encendida" : "Apagada"}</small></span></button>`).join("")}</div>`;
  $("switches").querySelectorAll("[data-switch]").forEach((b) => b.addEventListener("click", async () => {
    const x = list.find((i) => i.entidad === b.dataset.switch);
    state.switchError = null;
    await houseCommand("interruptor", { entidad: x.entidad, encendida: !x.encendida }, x.entidad);
    // El fallo se enseña aquí, no en la calefacción
    state.switchError = state.houseError;
    state.houseError = null;
    if (state.switchError) renderHouse();
  }));
}

function renderMusic(m) {
  if (!m) { $("music").innerHTML = head("🎵", "Música", "#8E5BC8") + `<p class="empty">Añade el altavoz en config.yaml (casa → musica).</p>`; return; }
  const playing = m.estado === "playing";
  const na = m.estado === "unavailable";
  const status = na ? "No disponible" : playing ? "▶ Sonando" : m.titulo ? "⏸ En pausa" : "Sin música";
  const vol = m.volumen ?? 0;
  const dis = na || state.busy ? "disabled" : "";
  $("music").innerHTML = head("🎵", "Música", "#8E5BC8") + `
    <div class="track">
      <div class="art">${coverHTML(m)}</div>
      <div class="meta"><b>${esc(m.titulo || "Nada sonando")}</b><span>${esc(m.artista || "")}</span>
        <small>${status} · ${esc(m.nombre)}</small></div>
    </div>
    <div class="player">
      <button class="rb" data-music="previous" aria-label="Anterior" ${dis}>⏮</button>
      <button class="rb play" data-music="play_pause" aria-label="${playing ? "Pausar" : "Reproducir"}" ${dis}>${playing ? "⏸" : "▶"}</button>
      <button class="rb" data-music="next" aria-label="Siguiente" ${dis}>⏭</button>
    </div>
    <div class="vol">
      <button class="rb sm" data-vol="-0.05" aria-label="Bajar volumen" ${dis}>🔉</button>
      <div class="vbar"><div style="width:${Math.round(vol * 100)}%"></div></div>
      <button class="rb sm" data-vol="0.05" aria-label="Subir volumen" ${dis}>🔊</button>
    </div>
    <p class="note" style="margin-top:auto">Para elegir qué suena: «Alexa, pon…» en la cocina.</p>`;
}

function renderHouse() {
  if (state.view !== "casa") return;
  const h = houseData();
  if (!h) {
    ["heating", "rooms", "music"].forEach((id) => { $(id).innerHTML = `<p class="empty">${state.house?.error ? "Home Assistant no responde." : "Cargando…"}</p>`; });
    $("aircon").hidden = $("switches").hidden = true;
    return;
  }
  renderHeating(h.calefaccion);
  renderAircon(h.aire);
  renderRooms(h);
  renderSwitches(h.interruptores);
  renderMusic(h.musica);
  const all = [h.calefaccion?.termostato, ...(h.calefaccion?.valvulas || []), ...(h.aire || [])].filter(Boolean);
  const find = (id) => all.find((c) => c.entidad === id);
  const root = $("v-casa");
  root.querySelectorAll("[data-nudge]").forEach((b) => b.addEventListener("click", () => nudge(find(b.dataset.nudge), +b.dataset.d * (find(b.dataset.nudge).paso || 0.5))));
  root.querySelectorAll("[data-preset]").forEach((b) => b.addEventListener("click", () => houseCommand("preset", { entidad: b.dataset.entity, preset: b.dataset.preset }, b.dataset.entity)));
  root.querySelectorAll("[data-modo]").forEach((b) => b.addEventListener("click", () => houseCommand("modo", { entidad: b.dataset.entity, modo: b.dataset.modo }, b.dataset.entity)));
  // Pausa: la habitación apagada (modo off, o al mínimo en las válvulas) hasta reanudar (vuelve al programa)
  root.querySelectorAll("[data-pause]").forEach((b) => b.addEventListener("click", () => {
    const c = find(b.dataset.pause);
    houseCommand("pausa", { entidad: c.entidad, pausar: !c.en_pausa }, c.entidad);
  }));
  // Boost: la habitación a tope un rato (lo que dure en Netatmo); tocarlo otra vez vuelve al programa
  root.querySelectorAll("[data-boost]").forEach((b) => b.addEventListener("click", () => {
    const c = find(b.dataset.boost);
    if (c.preset !== "boost") houseCommand("preset", { entidad: c.entidad, preset: "boost" }, c.entidad);
    else if (c.modos.some((m) => m.id === "auto")) houseCommand("modo", { entidad: c.entidad, modo: "auto" }, c.entidad);
    else houseCommand("preset", { entidad: c.entidad, preset: "schedule" }, c.entidad);
  }));
  root.querySelectorAll("[data-power]").forEach((b) => b.addEventListener("click", () => {
    const a = find(b.dataset.power), on = b.dataset.turn === "on";
    // Cortar la corriente con el aire en marcha no le sienta bien: se pregunta antes
    const running = !on && a?.disponible && a.modo && a.modo !== "off";
    if (running && !confirm(`${a.nombre} está en marcha. Mejor apagarlo antes. ¿Cortar la corriente igualmente?`)) return;
    houseCommand("corriente", { entidad: b.dataset.power, encendida: on, forzar: running || undefined }, b.dataset.power);
  }));
  root.querySelectorAll("[data-music]").forEach((b) => b.addEventListener("click", () => houseCommand("musica", { accion: b.dataset.music }, "music")));
  root.querySelectorAll("[data-vol]").forEach((b) => b.addEventListener("click", () => {
    const level = Math.min(1, Math.max(0, (h.musica?.volumen ?? 0) + +b.dataset.vol));
    houseCommand("musica", { accion: "volumen", nivel: level }, "music");
  }));
}

// ---------- Wifi de invitados (docs/WIFI.md) ----------

async function loadWifi() {
  if (state.wifiAt && Date.now() - state.wifiAt < 30 * 60_000) return renderWifi();
  try {
    const r = await fetch("/api/wifi", { cache: "no-store" });
    state.wifi = r.ok ? await r.json() : null;  // 404: sin configurar, no se enseña
    state.wifiAt = Date.now();
  } catch (e) { console.warn(e); }
  renderWifi();
}

function renderWifi() {
  const el = $("wifi"), w = state.wifi;
  el.hidden = !w;
  if (!w) return;
  // El SVG lo genera el servidor (segno): negro sobre blanco también en modo oscuro, para que la cámara lo lea
  el.innerHTML = `<span class="wifi-qr">${w.svg}</span>
    <span class="wifi-t"><span class="lbl">📶 WIFI DE INVITADOS</span><b>${esc(w.ssid)}</b>
    ${w.portal ? `<span class="wifi-portal">Contraseña del portal: <b>${esc(w.portal)}</b></span>` : ""}
    <small>${w.unifi ? "Cámara del móvil y aquí sale «Dejar entrar»." : w.portal ? "Cámara del móvil y, en la página que se abre, la contraseña." : "Apunta con la cámara del móvil."} Toca para ampliar.</small></span>`;
}

function openWifi() {
  closeModal();  // por si estaba abierta otra cosa (la lista de avisos se refresca sola)
  const w = state.wifi;
  if (!w) return;
  $("modal").querySelector(".modal-card").setAttribute("style", "--event:#2E9E5B");
  $("modal-cal").textContent = "WIFI DE INVITADOS";
  $("modal-title").textContent = w.ssid;
  $("modal-when").textContent = w.unifi
    ? "1. Apunta con la cámara del móvil y toca el aviso. 2. Sale aquí abajo: toca «Dejar entrar» y ya está."
      + (w.portal ? " (O escribe la contraseña del portal en la página que se abre.)" : "")
    : w.portal
      ? "1. Apunta con la cámara del móvil y toca el aviso. 2. En la página que se abre, escribe la contraseña."
      : "Apunta con la cámara del móvil y toca el aviso que sale.";
  $("modal-extra").innerHTML = `<span class="wifi-big">${w.svg}</span>`
    + (w.clave ? `<span class="wifi-key">Clave de la wifi: <b>${esc(w.clave)}</b></span>` : "")
    + (w.portal ? `<span class="wifi-key">Contraseña del portal: <b>${esc(w.portal)}</b></span>` : "");
  $("modal").hidden = false;
  $("modal-close").focus();
}

// Quién espera en el portal de UniFi: un aviso abajo con «Dejar entrar», en cualquier vista y en el bloqueo
async function loadGuests() {
  const g = state.guests;
  if (g.on === false && Date.now() - g.checkedAt < 5 * 60_000) return;  // sin consola: se mira de vez en cuando
  try {
    const d = await getJSON("/api/wifi/invitados");
    Object.assign(g, { on: d.configurado, checkedAt: Date.now() });
    if (!g.busy) g.list = d.esperando || [];
  } catch (e) { console.warn(e); }
  renderGuests();
}

function renderGuests() {
  const g = state.guests;
  const ids = new Set(g.list.map((x) => x.id));
  g.hidden = new Set([...g.hidden].filter((id) => ids.has(id)));
  const list = g.list.filter((x) => !g.hidden.has(x.id)).slice(0, 3);
  // Uno nuevo de noche: se enciende la pantalla (el invitado está delante)
  if (list.some((x) => !g.seen.has(x.id))) wakeScreen();
  g.seen = ids;
  const el = $("guest-toast");
  el.hidden = !list.length;
  if (!list.length) return;
  const ago = (iso) => {
    const m = iso ? Math.round((Date.now() - new Date(iso)) / 60_000) : null;
    return m == null || isNaN(m) ? "" : m < 1 ? " · ahora mismo" : ` · hace ${m} min`;
  };
  el.innerHTML = list.map((x) => { const err = g.errorFor === x.id && g.error; return `<div class="guest-row"><span class="e">📶</span>
    <div class="grow"><b>${esc(x.nombre)}</b>
      <small class="${err ? "err" : ""}">${err ? esc(err) : `Quiere entrar en la wifi de invitados${ago(x.desde)}`}</small></div>
    <button class="k-btn" data-guest-later="${esc(x.id)}">Ahora no</button>
    <button class="k-btn main" data-guest-ok="${esc(x.id)}" ${g.busy ? "disabled" : ""}>${g.busy === x.id ? "Un momento…" : "Dejar entrar"}</button></div>`; }).join("");
  el.querySelectorAll("[data-guest-later]").forEach((b) => b.addEventListener("click", () => { g.hidden.add(b.dataset.guestLater); renderGuests(); }));
  el.querySelectorAll("[data-guest-ok]").forEach((b) => b.addEventListener("click", () => letGuestIn(b.dataset.guestOk)));
}

async function letGuestIn(id) {
  const g = state.guests;
  if (g.busy) return;
  Object.assign(g, { busy: id, error: null, errorFor: null });
  renderGuests();
  try {
    const r = await fetch(`/api/wifi/invitados/${encodeURIComponent(id)}/autorizar`, { method: "POST" });
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || "No se ha podido");
    g.list = d.esperando || [];
  } catch (e) {
    Object.assign(g, { error: e.message || "No se ha podido", errorFor: id });
  }
  g.busy = null;
  renderGuests();
}

// ---------- Consumo eléctrico ----------

const watts = (w) => w == null ? "–" : w >= 1000 ? `${(w / 1000).toLocaleString(ES, { maximumFractionDigits: 2 })} kW` : `${Math.round(w)} W`;

function renderConsumption() {
  renderMeter();
  renderGas();
  const block = state.power;
  const c = block?.data;
  if (!c) {
    const msg = block?.error ? "Home Assistant no responde." : block ? "Añade la sección «consumo» en config.yaml." : "Cargando…";
    [["power-now", "⚡", "Consumo ahora", "#F5A623"], ["power-hours", "📊", "Hoy, hora a hora", "#3F7FD9"], ["power-devices", "🔌", "Por aparato", "#8E5BC8"]]
      .forEach(([id, ic, title, tint]) => { $(id).innerHTML = head(ic, title, tint) + `<p class="empty">${msg}</p>`; });
    return;
  }
  const e = energy();
  const color = e?.now ? priceColor(e.now.eur_kwh, e.min, e.max) : "var(--ink-soft)";
  $("power-now").innerHTML = head("⚡", "Consumo ahora", "#F5A623",
    c.ahora_eur_h != null ? `<span class="pill solid" style="--tint:${color}">${euros(c.ahora_eur_h)} €/h</span>` : "") + `
    <div class="pnow"><b>${c.ahora_w == null ? "–" : c.ahora_w >= 1000 ? (c.ahora_w / 1000).toLocaleString(ES, { maximumFractionDigits: 2 }) : Math.round(c.ahora_w)}</b>
      <span>${c.ahora_w != null && c.ahora_w >= 1000 ? "kW" : "W"}</span></div>
    <p class="note">${[c.tension != null ? `${Math.round(c.tension)} V` : "", c.intensidad != null ? `${c.intensidad.toLocaleString(ES, { maximumFractionDigits: 1 })} A` : "",
      e?.now ? `luz a ${euros(e.now.eur_kwh)} €/kWh` : ""].filter(Boolean).join(" · ")}</p>` + staleNote(block);

  // Hoy hora a hora: barras de kWh del color del precio de esa hora
  const hours = c.horas || [];
  const maxK = Math.max(0.01, ...hours.map((h) => h.kwh));
  const priceOf = (t) => e?.today.find((p) => p.time === t)?.eur_kwh;
  const slots = Array.from({ length: Math.max(24, hours.length) }, (_, i) => hours[i]); // 25 el día del cambio de hora
  const bars = slots.map((h) => h
    ? `<div class="bar" style="height:${Math.max(3, (h.kwh / maxK) * 100)}%;background:${priceOf(h.time) != null ? priceColor(priceOf(h.time), e.min, e.max) : "var(--ink-muted)"}"></div>`
    : `<div class="bar empty-bar"></div>`).join("");
  const total = c.hoy_kwh != null ? `<span class="pill" style="--tint:#3F7FD9">${c.hoy_kwh.toLocaleString(ES, { maximumFractionDigits: 1 })} kWh${c.hoy_eur != null ? ` · ${c.hoy_eur.toLocaleString(ES, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €` : ""}</span>` : "";
  $("power-hours").innerHTML = head("📊", "Hoy, hora a hora", "#3F7FD9", total) + (hours.length
    ? `<div class="bars">${bars}</div><div class="axis"><span>0</span><span>3</span><span>6</span><span>9</span><span>12</span><span>15</span><span>18</span><span>21</span><span>23</span></div>
       <p class="note" style="margin-top:8px">Cada barra, del color del precio de la luz a esa hora.${c.horas_fuente === "potencia" ? " Calculado con la potencia de la casa." : ""}</p>`
    : `<p class="empty">Añade la potencia de la casa (consumo → potencia_total) o un contador de energía (consumo → energia_total) en config.yaml.</p>`);
  // Tocar una barra: su hora, los kWh y lo que han costado con el precio de esa hora
  tapBars($("power-hours").querySelector(".bars"), "consumo", slots, (i) => {
    const h = slots[i], p = priceOf(h.time);
    const kwh = h.kwh.toLocaleString(ES, { maximumFractionDigits: h.kwh >= 10 ? 1 : 2 });
    return `<small>${barHours(slots, i)}${p != null ? ` · luz a ${euros(p)} €/kWh` : ""}</small>
      <b>${kwh} kWh${h.eur != null ? ` · ${h.eur.toLocaleString(ES, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €` : ""}</b>`;
  });

  const devs = c.aparatos || [];
  const ref = Math.max(1, c.ahora_w || 0, ...devs.map((d) => d.w || 0));
  const scrolled = $("power-devices").querySelector(".scroll")?.scrollTop || 0; // se repinta cada 15 s: que no vuelva arriba
  $("power-devices").innerHTML = head("🔌", "Por aparato", "#8E5BC8") + (devs.length
    ? `<div class="scroll devs">${devs.map((d) => `<div class="dev${d.disponible ? "" : " na"}">
        <div class="dev-top"><span>${esc(d.nombre)}</span><b>${d.disponible ? watts(d.w) : "sin datos"}</b></div>
        <div class="dbar"><div style="width:${d.disponible ? Math.min(100, ((d.w || 0) / ref) * 100) : 0}%"></div></div></div>`).join("")}</div>
       ${c.ahora_w ? `<p class="note">Las barras, sobre el total de la casa (${watts(c.ahora_w)}).</p>` : ""}`
    : `<p class="empty">Añade aparatos en config.yaml (consumo → aparatos).</p>`);
  if (scrolled) $("power-devices").querySelector(".scroll")?.scrollTo(0, scrolled);
}

async function loadConsumption() {
  try { state.power = await getJSON("/api/consumo"); }
  catch (e) { console.warn(e); }
  // El contador (Datadis) cambia una vez al día: basta con pedirlo cada 10 minutos
  if (!state.meterAt || Date.now() - state.meterAt > 600_000) {
    try { state.meter = (await getJSON("/api/contador")).data; state.meterAt = Date.now(); }
    catch (e) { console.warn(e); }
  }
  // El gas (horas de caldera de Netatmo): el panel las pide cada 10 minutos; aquí, cada 5
  if (!state.gasAt || Date.now() - state.gasAt > 300_000) {
    try { state.gas = (await getJSON("/api/gas")).data; state.gasAt = Date.now(); }
    catch (e) { console.warn(e); }
  }
  if (state.view === "consumo") renderConsumption();
}

// Lo que mide el contador según Datadis: kWh y € del mes por periodo y potencias máximas frente a la contratada
const PERIOD_COLOR = { valle: "var(--green)", llano: "var(--amber)", punta: "var(--red)" };
const kwh1 = (v) => v == null ? "–" : v.toLocaleString(ES, { maximumFractionDigits: v >= 100 ? 0 : 1 });
const eur2 = (v) => v == null ? "" : `${v.toLocaleString(ES, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
const kw2 = (v) => v == null ? "–" : v.toLocaleString(ES, { maximumFractionDigits: 2 });

function renderMeter() {
  const m = state.meter, el = $("meter");
  el.hidden = !m;
  if (!m) return;
  const shortDay = (iso) => new Date(iso + "T12:00").toLocaleDateString(ES, { day: "numeric", month: "short" }).replace(".", "");
  const monthName = (ym) => cap(new Date(ym + "-15T12:00").toLocaleDateString(ES, { month: "long" }));
  const pill = m.hasta ? `<span class="pill" style="--tint:#2E8B7A">hasta el ${shortDay(m.hasta)}</span>` : "";
  if (!m.hasta) {
    el.innerHTML = head("🧾", "Contador", "#2E8B7A", pill) +
      `<p class="empty">${m.error ? `Datadis: ${esc(m.error)}` : "Esperando los primeros datos de Datadis…"}</p>`;
    return;
  }
  // Dos bloques: el periodo en curso y el anterior. Por factura (datadis.dia_inicio_factura) o por meses naturales.
  // Con los términos fijos en config.yaml, cada uno dice también la factura entera: la anterior, para compararla con
  // la de verdad; la de ahora, llevada al cierre del periodo con lo que va de consumo.
  const stat = (label, b) => {
    const t = b?.total, f = b?.factura;
    return `<div class="mt-stat"><span>${label}</span>
      ${m.por_factura && b ? `<small class="mt-dates">${shortDay(b.desde)} – ${shortDay(b.hasta)}</small>` : ""}
      <b>${t ? kwh1(t.kwh) : "–"}<small> kWh</small></b>
      <em>${t?.eur != null ? `${eur2(t.eur)} energía` : ""}${t?.estimado ? " · días estimados" : ""}</em>
      ${f ? `<em class="mt-bill">≈ ${eur2(f.eur)} ${f.completo ? "con fijos" : "al cierre"}</em>` : ""}</div>`;
  };
  const mes = m.actual?.total;
  const split = mes && mes.kwh > 0 ? `<div class="mt-split">${["valle", "llano", "punta"].map((p) =>
      `<div style="flex:${mes.periodos[p]};background:${PERIOD_COLOR[p]}"></div>`).join("")}</div>
    <div class="mt-legend">${["valle", "llano", "punta"].map((p) => `<span><i style="background:${PERIOD_COLOR[p]}"></i>${cap(p)} ${Math.round(mes.periodos[p] / mes.kwh * 100)} %</span>`).join("")}</div>` : "";

  // Potencia máxima: la del último mes con datos, P1 (punta y llano) y P2 (valle), sobre la contratada
  const last = (m.potencia || [])[0];
  const row = (p, label) => {
    const v = last?.[p];
    if (!v) return "";
    const lim = v.contratada, use = lim ? v.kw / lim : null;
    const color = use == null ? "var(--ink-muted)" : use > 1 ? "var(--red)" : use > 0.9 ? "var(--amber)" : "var(--green)";
    const scale = Math.max(v.kw, (lim || v.kw) * 1.25);
    const when = new Date(v.cuando);
    return `<div class="mt-pow">
      <div class="dev-top"><span>${label}</span><b style="color:${color}">${kw2(v.kw)} kW${lim ? `<small> de ${kw2(lim)}</small>` : ""}</b></div>
      <div class="mt-bar"><div style="width:${Math.min(100, v.kw / scale * 100)}%;background:${color}"></div>
        ${lim ? `<i style="left:${lim / scale * 100}%" title="Contratada"></i>` : ""}</div>
      <p class="note">${when.toLocaleDateString(ES, { day: "numeric", month: "short" }).replace(".", "")} a las ${hm(when)}${use != null && use > 1 ? ` · ${Math.round((use - 1) * 100)} % por encima de la contratada` : ""}</p></div>`;
  };
  const history = (m.potencia || []).slice(1).map((r) => `${monthName(r.mes)}: ${["p1", "p2"].filter((p) => r[p]).map((p) => `${p.toUpperCase()} ${kw2(r[p].kw)}`).join(" · ")}`).join(" — ");
  el.innerHTML = head("🧾", "Contador", "#2E8B7A", pill) + `
    <div class="mt-stats">${stat(m.por_factura ? "Factura en curso" : "Este mes", m.actual)}${stat(m.por_factura ? "Última factura" : "Mes pasado", m.anterior)}</div>
    ${split}
    ${last ? `<h3 class="mt-h">Potencia máxima · ${monthName(last.mes).toLowerCase()}</h3>${row("p1", "P1 · punta y llano")}${row("p2", "P2 · valle")}
      ${history ? `<p class="note mt-hist">${history}</p>` : ""}` : ""}
    ${m.error ? `<p class="stale">Datadis: ${esc(m.error)}</p>` : ""}`;
}

// Lo que se va gastando de gas: horas de caldera de Netatmo × kWh por hora + agua caliente, con la TUR del día
const hours1 = (h) => h == null ? "–" : `${h.toLocaleString(ES, { maximumFractionDigits: h >= 10 ? 0 : 1 })} h`;

function renderGas() {
  const g = state.gas, el = $("gas-spend");
  el.hidden = !g;
  if (!g) return;
  const tint = "#E0663A";
  if (!g.actualizado) {
    el.innerHTML = head("🔥", "Gas", tint) +
      `<p class="empty">${g.error ? `Netatmo: ${esc(g.error)}` : "Esperando las horas de caldera de Netatmo…"}</p>`;
    return;
  }
  const shortDay = (iso) => new Date(iso + "T12:00").toLocaleDateString(ES, { day: "numeric", month: "short" }).replace(".", "");
  const stat = (label, b, total) => `<div class="mt-stat"><span>${label}</span>
      <b>${b.eur != null ? eur2(b.eur) : "–"}</b>
      <em>${hours1(b.horas)} de caldera · ${kwh1(b.kwh)} kWh</em>
      ${total && b.eur_total != null ? `<em class="mt-bill">≈ ${eur2(b.eur_total)} con fijos</em>` : ""}</div>`;
  const reading = g.lectura ? `<p class="note gas-read">Desde la lectura del ${shortDay(g.lectura.desde)}: <b>${eur2(g.lectura.eur)}</b>
      (${kwh1(g.lectura.kwh)} kWh, ${hours1(g.lectura.horas)})${g.lectura.eur_total != null ? ` · ≈ ${eur2(g.lectura.eur_total)} con fijos` : ""}</p>` : "";
  el.innerHTML = head("🔥", "Gas", tint, g.eur_kwh != null ? `<span class="pill" style="--tint:${tint}">${euros(g.eur_kwh)} €/kWh</span>` : "") + `
    <div class="mt-stats gas-stats">${stat("Hoy", g.hoy)}${stat("Ayer", g.ayer)}${stat("Este mes", g.mes, true)}</div>
    ${reading}
    <p class="note">Estimado: ${kwh1(g.kwh_por_hora)} kWh por hora de caldera (Netatmo) y ${kwh1(g.agua_caliente_kwh_dia)} kWh al día de agua caliente.</p>
    ${g.error ? `<p class="stale">Netatmo: ${esc(g.error)}</p>` : ""}`;
}

// ---------- Tareas: Recordatorios ----------

function dueLabel(v, now) {
  if (!v) return "";
  const d = new Date(v.length <= 10 ? v + "T00:00" : v);
  if (isNaN(d)) return "";
  const late = d < startOfDay(now);
  return `<span class="due${late ? " late" : ""}">${late ? "vencido " : ""}${esc(relDay(d, now).toLowerCase())}</span>`;
}

// Lo marcado como comprado sigue en la lista (tachado y al final) hasta que el Atajo lo completa en Recordatorios
const pendingItems = (l) => (l?.items || []).filter((i) => !i.marcado);

function listCard(l, now, ic, tint, markable = false) {
  const sorted = markable ? [...pendingItems(l), ...l.items.filter((i) => i.marcado)] : l.items;
  const row = (i) => {
    const body = `<div class="grow">${esc(i.titulo)}${i.notas ? ` <small>${esc(i.notas)}</small>` : ""}</div>`
      + (i.marcado ? `<span class="due bought">comprado</span>` : i.panel ? `<span class="due from-panel">desde el panel</span>` : "")
      + dueLabel(i.vence, now);
    if (!markable) return `<li>${body}</li>`;
    return `<li><button class="mark${i.marcado ? " on" : ""}" data-t="${esc(i.titulo)}" ${state.markBusy === i.titulo ? "disabled" : ""}>
      <span class="tick" aria-hidden="true">${i.marcado ? "✓" : ""}</span>${body}</button></li>`;
  };
  const left = pendingItems(l).length;
  const items = l.items.length
    ? `<ul class="items">${sorted.map(row).join("")}</ul>`
    : `<p class="empty">${l.updated ? "No queda nada pendiente." : "Esta lista aún no ha llegado desde el iPhone."}</p>`;
  const hint = markable && l.items.length
    ? `<p class="note mark-hint">${left < l.items.length ? "Lo tachado se completa en Recordatorios la próxima vez que el iPhone envíe la lista." : "Toca lo que ya esté comprado para tacharlo."}</p>` : "";
  const old = l.updated && Date.now() / 1000 - l.updated > 12 * 3600
    ? `<p class="stale">Recibida por última vez ${relDay(new Date(l.updated * 1000), now)} a las ${hm(new Date(l.updated * 1000))}</p>` : "";
  const count = left ? `<span class="pill">${left}</span>` : "";
  return head(ic, l.nombre, tint, count) + `<div class="scroll">${items}</div>` + hint + old;
}

async function markBought(titulo) {
  if (state.markBusy) return;
  state.markBusy = titulo;
  renderLists();
  try {
    const r = await fetch("/api/recordatorios/marcar", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ titulo }) });
    if (r.ok && state.home) state.home.recordatorios = (await r.json()).recordatorios;
  } catch (e) { console.warn(e); }
  state.markBusy = null;
  render();
}

function renderLists() {
  const now = new Date();
  const [shop, ...others] = lists();
  $("shopping").innerHTML = shop ? listCard(shop, now, "🛒", "#2E9E5B", true) : head("🛒", "Compra", "#2E9E5B") + `<p class="empty">Sin listas configuradas.</p>`;
  $("shopping").querySelectorAll("[data-t]").forEach((b) => b.addEventListener("click", () => markBought(b.dataset.t)));
  $("lists").innerHTML = others.length
    ? others.map((l) => `<article class="card fill">${listCard(l, now, "✅", "#3F7FD9")}</article>`).join("")
    : `<article class="card fill">${head("✅", "Tareas", "#3F7FD9")}<p class="empty">Añade más listas de Recordatorios en config.yaml.</p></article>`;
}

// ---------- Tareas: tablón de notas ----------

const NOTE_TINT = { amarillo: "#F5C542", rosa: "#E8708A", verde: "#3BA55C", azul: "#3F7FD9" };

function ago(ts, now) {
  const d = new Date(ts * 1000);
  const m = Math.floor((now - d) / 60_000);
  if (m < 1) return "ahora";
  if (m < 60) return `hace ${m} min`;
  if (m < 24 * 60) return `hace ${Math.floor(m / 60)} h`;
  const days = Math.round((startOfDay(now) - startOfDay(d)) / 86_400_000);
  return days === 1 ? "ayer" : d.toLocaleDateString(ES, days < 7 ? { weekday: "short", day: "numeric" } : { day: "numeric", month: "short" });
}

function renderNotes() {
  const n = state.notes;
  const now = new Date();
  const list = n.list || [];
  const notes = list.length ? `<div class="notes-grid">${list.map((x) => {
    const who = state.users.find((u) => u.id === x.autor);
    const asking = n.confirm === x.id;
    return `<div class="postit${n.fresh.has(x.id) ? " fresh" : ""}" style="--n:${NOTE_TINT[x.color] || NOTE_TINT.amarillo}">
      <p>${esc(x.texto)}</p>
      <div class="note-foot">${who ? `<span class="note-face" style="--c:${esc(who.color)}" title="${esc(who.nombre)}" aria-label="De ${esc(who.nombre)}">${initial(who)}</span>` : ""}
        <span class="note-by">${ago(x.creada, now)}</span>
        <button class="note-del${asking ? " ask" : ""}" data-del="${esc(x.id)}" aria-label="Quitar la nota">${asking ? "¿Quitar?" : "✕"}</button></div>
    </div>`;
  }).join("")}</div>`
    : `<p class="empty">${n.list ? "Ninguna nota. Toca «＋ Nota» para dejar un recado." : "Cargando…"}</p>`;
  $("notes").innerHTML = head("📌", "Notas", "#E8A33D", (list.length ? `<span class="pill">${list.length}</span>` : "")
    + `<button class="note-new" id="note-new">＋ Nota</button>`)
    + (n.error ? `<p class="stale">${esc(n.error)}</p>` : "") + `<div class="scroll">${notes}</div>`;
  $("note-new").onclick = openNoteForm;
  // Quitar pide un segundo toque; si no llega en 4 s, se olvida
  $("notes").querySelectorAll("[data-del]").forEach((b) => b.onclick = () => {
    clearTimeout(n.confirmTimer);
    if (n.confirm === b.dataset.del) { removeNote(b.dataset.del); return; }
    n.confirm = b.dataset.del;
    n.confirmTimer = setTimeout(() => { n.confirm = null; renderNotes(); }, 4000);
    renderNotes();
  });
}

function paintNoteColors() {
  const n = state.notes;
  const colors = n.colors.length ? n.colors : Object.keys(NOTE_TINT);
  if (!colors.includes(n.color)) n.color = colors[0];
  $("note-colors").innerHTML = colors.map((c) => `<button type="button" class="note-dot${c === n.color ? " on" : ""}"
    data-color="${c}" style="--n:${NOTE_TINT[c] || NOTE_TINT.amarillo}" aria-label="Color ${c}" aria-pressed="${c === n.color}"></button>`).join("");
  $("note-colors").querySelectorAll(".note-dot").forEach((b) => b.onclick = () => { n.color = b.dataset.color; paintNoteColors(); });
}

function openNoteForm() {
  const n = state.notes;
  n.confirm = null;
  paintNoteColors();
  $("note-text").maxLength = n.max;
  $("note-text").value = n.draft;
  $("note-error").hidden = true;
  $("note-modal").hidden = false;
  $("note-text").focus();
}

function closeNoteForm() {
  $("note-modal").hidden = true;
  if (document.activeElement === $("note-text")) $("note-text").blur();
}

// Devuelve null si ha ido bien o el texto del error
async function notesCall(url, method, body = null) {
  if (state.notes.busy) return "Espera un momento";
  state.notes.busy = true;
  let error = null;
  try {
    const r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : null });
    if (r.ok) { applyNotes(await r.json()); afterNotes(); }
    else error = (await r.json().catch(() => ({}))).detail || "No se ha podido guardar";
  } catch (e) { console.warn(e); error = "Sin conexión con el servidor"; }
  state.notes.busy = false;
  return error;
}

async function addNote() {
  const n = state.notes;
  const texto = $("note-text").value.trim();
  if (!texto || n.busy) return;
  $("note-save").disabled = true;
  const error = await notesCall("/api/notas", "POST", { texto, autor: state.user?.id, color: n.color });
  $("note-save").disabled = false;
  if (error) { $("note-error").textContent = error; $("note-error").hidden = false; return; }
  n.draft = "";
  closeNoteForm();
  renderNotes();
}

async function removeNote(id) {
  const n = state.notes;
  n.confirm = null;
  n.error = await notesCall(`/api/notas/${encodeURIComponent(id)}`, "DELETE");
  renderNotes();
}

function applyNotes(d) {
  const n = state.notes;
  n.list = d.notas;
  n.colors = d.colores || [];
  n.max = d.max_texto || 300;
  n.error = null;
  // Lo visto solo avanza: si llega una respuesta vieja, no vuelve a dar por nuevo lo que ya se ha visto aquí
  for (const [u, t] of Object.entries(d.vistas || {})) n.seen[u] = Math.max(n.seen[u] || 0, t);
}

async function loadNotes() {
  try { applyNotes(await getJSON("/api/notas")); }
  catch (e) { console.warn(e); return; }
  afterNotes();
}

function afterNotes() {
  renderLockNotes();
  if (!state.user) return;
  if (state.view === "tareas") { markNotesSeen(); renderNotes(); }  // si se están mirando, ya están vistas
  renderNotesBadge();
  maybeNoteToast();
}

// ---------- Notas nuevas de la otra persona: aviso al entrar y número en Tareas ----------

// Las notas de otros que `u` (por defecto, quien ha entrado) aún no ha visto, de la más nueva a la más vieja
function unreadNotes(u = state.user) {
  const n = state.notes;
  if (!u || !n.list) return [];
  const since = n.seen[u.id] || 0;
  return n.list.filter((x) => x.autor !== u.id && x.creada > since);
}

// Vistas hasta la más nueva que hay en pantalla (en el servidor, para que valga en todos los aparatos)
function markNotesSeen() {
  const n = state.notes, u = state.user;
  const unread = unreadNotes();
  if (!unread.length) return;
  unread.forEach((x) => n.fresh.add(x.id));
  const hasta = Math.max(...n.list.map((x) => x.creada));
  n.seen[u.id] = Math.max(n.seen[u.id] || 0, hasta);
  hideNoteToast();
  renderNotesBadge();
  fetch("/api/notas/vistas", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ usuario: u.id, hasta }) }).catch((e) => console.warn(e));
}

// 📌 en cada avatar del bloqueo con las notas de la otra persona que aún no ha visto: se ve sin tener que entrar
function renderLockNotes() {
  document.querySelectorAll("#avatars .avatar").forEach((b) => {
    const u = state.users.find((x) => x.id === b.dataset.id);
    if (!u) return;
    const count = unreadNotes(u).length;
    let tag = b.querySelector(".avatar-note");
    b.setAttribute("aria-label", `Entrar como ${u.nombre}` + (count ? `: ${count === 1 ? "una nota nueva" : `${count} notas nuevas`}` : ""));
    if (!count) { tag?.remove(); return; }
    if (!tag) { tag = document.createElement("span"); tag.className = "avatar-note"; b.querySelector(".face").append(tag); }
    tag.textContent = `📌 ${count}`;
  });
}

function renderNotesBadge() {
  const b = document.querySelector('.nav[data-go="tareas"]');
  if (!b) return;
  const count = unreadNotes().length;
  let em = b.querySelector(".badge");
  if (!count) { em?.remove(); b.removeAttribute("aria-label"); return; }
  if (!em) { em = document.createElement("em"); em.className = "badge"; b.append(em); }
  em.textContent = count;
  b.setAttribute("aria-label", `Tareas: ${count === 1 ? "una nota nueva" : `${count} notas nuevas`}`);
}

// Al entrar (o si llega una nota mientras se usa el panel), una vez por nota y por entrada
function maybeNoteToast() {
  const n = state.notes;
  if (state.view === "tareas") return;
  const unread = unreadNotes();
  if (!unread.some((x) => !n.notified.has(x.id))) return;
  unread.forEach((x) => n.notified.add(x.id));
  const authors = [...new Set(unread.map((x) => x.autor))];
  const who = authors.length === 1 ? state.users.find((u) => u.id === authors[0]) : null;
  const newest = unread[0];
  const title = (unread.length === 1 ? "Nota nueva" : `${unread.length} notas nuevas`) + (who ? ` de ${who.nombre}` : "");
  const t = $("note-toast");
  t.style.setProperty("--n", NOTE_TINT[newest.color] || NOTE_TINT.amarillo);
  t.innerHTML = (who ? `<span class="note-face big" style="--c:${esc(who.color)}">${initial(who)}</span>` : `<span class="nt-ic">📌</span>`)
    + `<div class="grow"><b>${esc(title)}</b><p>${esc(newest.texto)}</p></div>
    <div class="nt-actions"><button class="k-btn" data-later>Luego</button><button class="k-btn main" data-see>Ver</button></div>`;
  t.querySelector("[data-later]").onclick = hideNoteToast;
  t.querySelector("[data-see]").onclick = () => go("tareas");
  t.hidden = false;
  clearTimeout(n.toastTimer);
  n.toastTimer = setTimeout(hideNoteToast, 30_000);  // si nadie lo toca; el número en Tareas sigue
}

function hideNoteToast() {
  clearTimeout(state.notes.toastTimer);
  $("note-toast").hidden = true;
}

function setupNotes() {
  $("note-form").addEventListener("submit", (e) => { e.preventDefault(); addNote(); });
  $("note-cancel").addEventListener("click", closeNoteForm);
  $("note-modal").addEventListener("click", (e) => { if (e.target === $("note-modal")) closeNoteForm(); });
  $("note-text").addEventListener("input", (e) => { state.notes.draft = e.target.value; });
}

// ---------- Tareas: mantenimiento de la casa (docs/MANTENIMIENTO.md) ----------

// Lo de cada cuánto, en los botones del formulario: [cuántas, unidad, texto]
const MAINT_EVERY = [[1, "semanas", "1 semana"], [2, "semanas", "2 semanas"], [1, "meses", "1 mes"], [2, "meses", "2 meses"],
  [3, "meses", "3 meses"], [6, "meses", "6 meses"], [12, "meses", "1 año"], [24, "meses", "2 años"]];
// Ideas que no están en la lista de partida (app/mantenimiento.yaml); el intervalo es orientativo y se cambia ahí mismo
const MAINT_IDEAS = [["Descalcificar la cafetera", 3, "meses"], ["Limpiar el horno", 2, "meses"], ["Dar la vuelta al colchón", 6, "meses"]];

// «cada mes», pero «cada 2 meses»
const everyPhrase = (i) => `cada ${everyText(i).replace(/^1 /, "")}`;

function everyText(i) {
  const known = MAINT_EVERY.find(([n, u]) => n === i.cada && u === i.unidad);
  if (known) return known[2];
  return i.unidad === "meses" && i.cada % 12 === 0 ? `${i.cada / 12} años` : `${i.cada} ${i.unidad}`;
}

function maintDue(i, now) {
  const n = daysTo(i.proxima, now);
  if (n < 0) return `<span class="due late">${n === -1 ? "ayer" : `hace ${-n} días`}</span>`;
  if (n === 0) return `<span class="due today">hoy</span>`;
  const d = new Date(i.proxima + "T12:00");
  return `<span class="due">${n === 1 ? "mañana" : n <= 30 ? `en ${n} días`
    : esc(d.toLocaleDateString(ES, n < 300 ? { day: "numeric", month: "short" } : { month: "short", year: "numeric" }))}</span>`;
}

function renderMaint() {
  const m = state.maint, now = new Date(), list = m.list || [];
  const late = list.filter((i) => daysTo(i.proxima, now) <= 0).length;
  const rows = list.map((i) => {
    const due = daysTo(i.proxima, now) <= 0;
    return `<li><button class="maint-row" data-maint="${esc(i.id)}"><span class="grow">${esc(i.nombre)} <small>${esc(everyPhrase(i))}</small></span>${maintDue(i, now)}</button>
      ${due ? `<button class="maint-done" data-done="${esc(i.id)}" ${m.busy ? "disabled" : ""}>Hecho</button>` : ""}</li>`;
  }).join("");
  $("maint").innerHTML = head("🔧", "Mantenimiento", "#2E8B7A", (late ? `<span class="pill">${late}</span>` : "")
    + `<button class="note-new maint-new" id="maint-new">＋ Añadir</button>`)
    + (m.error ? `<p class="stale">${esc(m.error)}</p>` : "")
    + `<div class="scroll">${list.length ? `<ul class="items">${rows}</ul>`
      : `<p class="empty">${m.list ? "Filtros, caldera, revisiones… Añade lo que se repite y el panel avisa cuando toque." : "Cargando…"}</p>`}</div>`;
  $("maint-new").onclick = () => openMaintForm(null);
  $("maint").querySelectorAll("[data-maint]").forEach((b) => b.onclick = () => openMaint(b.dataset.maint));
  $("maint").querySelectorAll("[data-done]").forEach((b) => b.onclick = () => maintDone(b.dataset.done));
}

async function loadMaint() {
  try { applyMaint(await getJSON("/api/mantenimiento")); }
  catch (e) { console.warn(e); }
}

function applyMaint(d) {
  Object.assign(state.maint, { list: d.cosas, max: d.max_nombre || 80, error: null });
  if (state.view === "tareas" && state.user) renderMaint();
}

// Devuelve null si ha ido bien o el texto del error
async function maintCall(url, method, body = null) {
  const m = state.maint;
  if (m.busy) return "Espera un momento";
  m.busy = true;
  let error = null;
  try {
    const r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : null });
    const d = await r.json().catch(() => ({}));
    m.busy = false;
    if (r.ok) { applyMaint(d); loadHome(); }  // y que el chip de «Ahora importa» salga o se vaya ya
    else {
      error = typeof d.detail === "string" ? d.detail : "No se ha podido guardar";
      if (r.status === 404) loadMaint();      // la han quitado desde otro aparato
    }
  } catch (e) { console.warn(e); error = "Sin conexión con el servidor"; }
  m.busy = false;
  return error;
}

// «Hecho», «una semana más», deshacer o quitar; con la ficha abierta, el error sale en ella
async function maintAction(id, action, method = "POST") {
  const url = `/api/mantenimiento/${encodeURIComponent(id)}`;
  const error = await maintCall(action ? `${url}/${action}` : url, method, action === "hecho" ? { usuario: state.user?.id } : null);
  if (!$("modal").hidden && $("modal").dataset.kind === "mant") {
    if (error) { $("maint-msg").textContent = error; $("maint-msg").hidden = false; }
    else if (action === "deshacer") openMaint(id);
    else closeModal();
  } else { state.maint.error = error; renderMaint(); }
  return error;
}

// Tras «Hecho» desde la lista se abre su ficha: enseña la próxima fecha y deja deshacerlo si ha sido sin querer
async function maintDone(id) {
  if (!await maintAction(id, "hecho") && state.user && state.view === "tareas") openMaint(id);
}

function openMaint(id) {
  const i = (state.maint.list || []).find((x) => x.id === id);
  if (!i) return;
  closeModal();
  const now = new Date(), n = daysTo(i.proxima, now), last = i.hechos[i.hechos.length - 1];
  const day = (iso, extra = {}) => new Date(iso + "T12:00").toLocaleDateString(ES, { day: "numeric", month: "long", year: "numeric", ...extra });
  const doneToday = last && last.fecha === dayKey(now);
  const recent = last && daysTo(last.fecha, now) >= -7;  // después ya no es un error que deshacer
  $("modal").dataset.kind = "mant";
  $("modal").querySelector(".modal-card").setAttribute("style", "--event:#2E8B7A");
  $("modal-cal").textContent = "MANTENIMIENTO";
  $("modal-title").textContent = i.nombre;
  $("modal-when").textContent = `${everyPhrase(i).replace("c", "C")} · ${n < 0 ? "tocaba" : n === 0 ? "toca hoy," : "toca"} el ${day(i.proxima, { weekday: "long" })}`;
  const who = (h) => state.users.find((u) => u.id === h.usuario)?.nombre;
  const times = i.hechos.slice(-3).reverse().map((h) => `<li>${h.fecha === dayKey(now) ? "Hoy" : esc(day(h.fecha))}${who(h) ? ` · ${esc(who(h))}` : ""}</li>`).join("");
  $("modal-extra").classList.add("rich");
  // De dónde sale el plazo y si la fecha la puso el panel a ojo, en las cosas de la lista de partida
  const note = i.nota ? `<p class="maint-note">${esc(i.nota)}</p>` : "";
  const guess = i.estimada === i.proxima ? `<p class="maint-note"><b>Fecha estimada.</b> Si sabes cuándo se hizo la última vez, cámbiala.</p>` : "";
  $("modal-extra").innerHTML = `${note}${guess}<p class="imp-h">Últimas veces</p>${times ? `<ul class="av-list">${times}</ul>` : `<p class="empty">Aún no se ha apuntado ninguna.</p>`}
    <div class="imp-acts">${doneToday ? "" : `<button class="k-btn main maint-main" data-act="hecho">Hecho hoy</button>`}
      ${recent ? `<button class="k-btn" data-act="deshacer">Deshacer «Hecho»</button>` : ""}
      ${n <= 7 ? `<button class="k-btn" data-act="posponer">Una semana más</button>` : ""}
      <button class="k-btn" data-edit>Cambiar</button><button class="k-btn maint-del" data-remove>Quitar</button></div>
    <p class="note-error" id="maint-msg" hidden></p>`;
  const extra = $("modal-extra");
  extra.querySelectorAll("[data-act]").forEach((b) => b.onclick = () => maintAction(id, b.dataset.act));
  extra.querySelector("[data-edit]").onclick = () => { closeModal(); openMaintForm(i); };
  // Quitar pide un segundo toque, como en las notas
  extra.querySelector("[data-remove]").onclick = (e) => {
    if (e.target.dataset.sure) { maintAction(id, "", "DELETE"); return; }
    e.target.dataset.sure = "1";
    e.target.textContent = "¿Quitar?";
    setTimeout(() => { delete e.target.dataset.sure; e.target.textContent = "Quitar"; }, 4000);
  };
  $("modal").hidden = false;
  $("modal-close").focus();
}

function maintNext([n, unit]) {
  const now = new Date();
  if (unit === "semanas") return dayKey(addDays(now, 7 * n));
  const lastDay = new Date(now.getFullYear(), now.getMonth() + n + 1, 0).getDate();
  return dayKey(new Date(now.getFullYear(), now.getMonth() + n, Math.min(now.getDate(), lastDay)));
}

function paintMaintForm() {
  const m = state.maint, used = new Set((m.list || []).map((i) => i.nombre.toLowerCase()));
  // Un intervalo que no está en los botones (puesto por la API) sale como uno más
  const options = MAINT_EVERY.some(([n, u]) => n === m.every[0] && u === m.every[1]) ? MAINT_EVERY
    : [...MAINT_EVERY, [...m.every, everyText({ cada: m.every[0], unidad: m.every[1] })]];
  $("maint-every").innerHTML = options.map(([n, u, t]) => {
    const on = n === m.every[0] && u === m.every[1];
    return `<button type="button" class="t-name${on ? " on" : ""}" data-n="${n}" data-u="${u}" aria-pressed="${on}">${t}</button>`;
  }).join("");
  $("maint-every").querySelectorAll("button").forEach((b) => b.onclick = () => setMaintEvery([+b.dataset.n, b.dataset.u]));
  const ideas = m.editing ? [] : MAINT_IDEAS.filter(([name]) => !used.has(name.toLowerCase()));
  $("maint-ideas").hidden = !ideas.length;
  $("maint-ideas").innerHTML = ideas.map(([name], i) => `<button type="button" class="maint-idea" data-i="${i}">${name}</button>`).join("");
  $("maint-ideas").querySelectorAll("button").forEach((b) => b.onclick = () => {
    const [name, n, u] = ideas[+b.dataset.i];
    $("maint-name").value = name;
    setMaintEvery([n, u]);
  });
}

function setMaintEvery(every) {
  state.maint.every = every;
  if (!state.maint.touched) $("maint-next").value = maintNext(every);  // la fecha elegida a mano no se toca
  paintMaintForm();
}

function openMaintForm(item) {
  const m = state.maint;
  Object.assign(m, { editing: item?.id || null, touched: Boolean(item) });
  $("maint-title").textContent = item ? "Cambiar" : "Mantenimiento nuevo";
  $("maint-name").value = item?.nombre || "";
  $("maint-name").maxLength = m.max;
  if (item) $("maint-next").value = item.proxima;
  setMaintEvery(item ? [item.cada, item.unidad] : [3, "meses"]);
  $("maint-error").hidden = true;
  $("maint-modal").hidden = false;
}

function closeMaintForm() {
  $("maint-modal").hidden = true;
  if ($("maint-form").contains(document.activeElement)) document.activeElement.blur();
}

async function saveMaint() {
  const m = state.maint;
  const body = { nombre: $("maint-name").value.trim(), cada: m.every[0], unidad: m.every[1], proxima: $("maint-next").value };
  $("maint-save").disabled = true;
  const error = await maintCall(m.editing ? `/api/mantenimiento/${encodeURIComponent(m.editing)}` : "/api/mantenimiento",
    m.editing ? "PUT" : "POST", body);
  $("maint-save").disabled = false;
  if (error) { $("maint-error").textContent = error; $("maint-error").hidden = false; return; }
  closeMaintForm();
}

function setupMaint() {
  $("maint-form").addEventListener("submit", (e) => { e.preventDefault(); saveMaint(); });
  $("maint-cancel").addEventListener("click", closeMaintForm);
  $("maint-modal").addEventListener("click", (e) => { if (e.target === $("maint-modal")) closeMaintForm(); });
  $("maint-next").addEventListener("input", () => { state.maint.touched = true; });
}

// ---------- Tickets del súper (docs/TICKETS.md) ----------

const monthName = (key, opts = { month: "long" }) => new Date(key + "-15T12:00").toLocaleDateString(ES, opts);

async function loadTickets() {
  try { state.tickets.data = await getJSON("/api/tickets"); state.tickets.error = false; }
  catch (e) { console.warn(e); state.tickets.error = true; }
  if (state.view === "tickets" && state.user) renderTickets();
}

function renderTickets() {
  const t = state.tickets, d = t.data;
  if (!d) {
    $("tk-month").innerHTML = head("🧾", "Súper", "#2E9E5B") + `<p class="empty">${t.error ? "No se han podido cargar los tickets." : "Cargando…"}</p>`;
    return;
  }
  const last = d.meses.length - 1;
  const at = Math.max(0, t.month ? d.meses.findIndex((m) => m.mes === t.month) : last);
  const m = d.meses[at], prev = d.meses[at - 1];
  const count = Object.values(m.por).reduce((n, c) => n + c.tickets, 0);
  const missing = Object.values(m.por).reduce((n, c) => n + c.sin_importe, 0);

  // El mes: total y lo de cada súper; tocar un súper deja solo sus tickets en la lista
  $("tk-month").innerHTML = head("🧾", `Súper · ${monthName(m.mes)}`, "#2E9E5B",
    `<span class="pill">${count} ${count === 1 ? "ticket" : "tickets"}</span>`)
    + `<div class="tk-total"><b>${eur2(m.total)}</b>${prev ? `<span>${monthName(prev.mes)}: ${eur2(prev.total)}</span>` : ""}</div>`
    + d.supers.map((s) => {
      const c = m.por[s.id], p = prev?.por[s.id];
      return `<button class="tk-super${t.market === s.id ? " on" : ""}" data-market="${esc(s.id)}" aria-pressed="${t.market === s.id}" style="--tint:${esc(s.color)}">
        <span class="dev-top"><span>${esc(s.nombre)}</span><b>${eur2(c.total)}</b></span>
        <span class="dbar"><i style="width:${m.total > 0 ? Math.max(0, Math.min(100, c.total / m.total * 100)) : 0}%"></i></span>
        <small>${c.tickets} ${c.tickets === 1 ? "ticket" : "tickets"}${p ? ` · ${monthName(prev.mes)}: ${eur2(p.total)}` : ""}</small></button>`;
    }).join("")
    + (missing ? `<p class="stale">${missing === 1 ? "Un ticket sin importe no suma" : `${missing} tickets sin importe no suman`} en el total.</p>` : "");
  $("tk-month").querySelectorAll("[data-market]").forEach((b) => b.onclick = () => {
    t.market = t.market === b.dataset.market ? null : b.dataset.market;
    renderTickets();
  });

  // Los 12 meses, con un color por súper; tocar uno lo enseña
  const max = Math.max(1, ...d.meses.map((x) => x.total));
  $("tk-year").innerHTML = head("📊", "Mes a mes", "#6E6358",
    d.supers.map((s) => `<span class="tk-key" style="--tint:${esc(s.color)}">${esc(s.nombre)}</span>`).join(""))
    + `<p class="tk-years">${(d.anos || []).slice(0, 2).map((y) => `<span>Total ${y.ano}: <b>${eur2(y.total)}</b></span>`).join("")}</p>`
    + `<div class="tk-bars">${d.meses.map((x, i) => `<button data-month="${x.mes}" class="${i === at ? "on" : ""}" aria-pressed="${i === at}" aria-label="${monthName(x.mes)}: ${eur2(x.total)}">
      <em>${x.total ? Math.round(x.total) : ""}</em><span class="tk-bar">${d.supers.map((s) =>
        `<i style="height:${Math.max(0, x.por[s.id].total) / max * 100}%;background:${esc(s.color)}"></i>`).join("")}</span>
      <small>${monthName(x.mes, { month: "short" }).slice(0, 3)}</small></button>`).join("")}</div>`;
  $("tk-year").querySelectorAll("[data-month]").forEach((b) => b.onclick = () => { t.month = b.dataset.month; renderTickets(); });

  const list = d.tickets.filter((x) => x.fecha.startsWith(m.mes) && (!t.market || x.super === t.market));
  const market = (id) => d.supers.find((s) => s.id === id) || { nombre: id, color: "#6E6358" };
  const why = (t.market !== "dia" && d.error)
    || (!d.configurado && !d.tickets.length ? "Falta conectar el correo o el Atajo de los tickets (docs/TICKETS.md)."
      : `Ningún ticket ${t.market ? `de ${market(t.market).nombre} ` : ""}en ${monthName(m.mes)}.`);
  const top = $("tk-list").querySelector(".scroll")?.scrollTop || 0, same = $("tk-list").dataset.of === `${m.mes}|${t.market}`;
  $("tk-list").dataset.of = `${m.mes}|${t.market}`;
  $("tk-list").innerHTML = head("📄", `Tickets de ${monthName(m.mes)}`, "#6E6358")
    + (list.length ? `<div class="scroll">${list.map((x) => {
      const s = market(x.super), day = new Date(x.fecha);
      return `<button class="tk-row" data-ticket="${esc(x.id)}" style="--tint:${esc(s.color)}"><i></i>
        <span class="grow"><b>${esc(s.nombre)}</b><small>${cap(day.toLocaleDateString(ES, { weekday: "long", day: "numeric" }))}${x.fecha.endsWith("T00:00") ? "" : ` · ${hm(day)}`}</small></span>
        <strong${x.total == null ? ' class="na"' : ""}>${x.total == null ? "sin importe" : eur2(x.total)}</strong></button>`;
    }).join("")}</div>` : `<p class="empty">${esc(why)}</p>`)
    + (d.no_reconocidos ? `<p class="stale">${d.no_reconocidos} PDF del correo no se ${d.no_reconocidos === 1 ? "ha" : "han"} reconocido.</p>` : "");
  if (same) $("tk-list").querySelector(".scroll")?.scrollTo(0, top);
  $("tk-list").querySelectorAll("[data-ticket]").forEach((b) => b.onclick = () => openTicket(d.tickets.find((x) => x.id === b.dataset.ticket), market));
}

// El PDF, como imagen: ni el WebView de la tablet ni Fully enseñan un PDF dentro de la página
async function openTicket(x, market) {
  const s = market(x.super), day = new Date(x.fecha), url = `/api/tickets/${encodeURIComponent(x.id)}`;
  $("modal").dataset.kind = `ticket:${x.id}`;
  $("modal").querySelector(".modal-card").setAttribute("style", `--event:${s.color}`);
  $("modal-cal").textContent = s.nombre.toUpperCase();
  $("modal-title").textContent = x.total == null ? "Sin importe" : eur2(x.total);
  $("modal-when").textContent = cap(day.toLocaleDateString(ES, { weekday: "long", day: "numeric", month: "long", year: "numeric" }));
  const extra = $("modal-extra");
  extra.classList.add("rich");
  extra.innerHTML = '<div class="tk-pages"><p class="empty">Cargando…</p></div>'
    + (typeof fully === "undefined" ? `<a class="tk-pdf" href="${url}/pdf" target="_blank" rel="noopener">Abrir el PDF</a>` : "");
  extra.scrollTop = 0;
  $("modal").hidden = false;
  $("modal-close").focus();
  const open = () => !$("modal").hidden && $("modal").dataset.kind === `ticket:${x.id}`;
  const box = extra.querySelector(".tk-pages");
  try {
    for (let n = 0, pages = 1; n < pages; n++) {
      const r = await fetch(`${url}/pagina/${n}`);
      if (!r.ok) throw new Error(`${url}: ${r.status}`);
      pages = Number(r.headers.get("X-Paginas")) || 1;
      const src = URL.createObjectURL(await r.blob());
      if (!open()) { URL.revokeObjectURL(src); return; }
      if (!n) box.textContent = "";
      const img = new Image();
      img.alt = `Ticket, página ${n + 1}`;
      img.onload = () => URL.revokeObjectURL(src);
      img.src = src;
      box.append(img);
    }
  } catch (e) {
    console.warn(e);
    if (open()) box.innerHTML = '<p class="empty">No se ha podido abrir el ticket.</p>';
  }
}

// ---------- Pintar ----------

function render() {
  tick();
  renderAlerts();
  renderLockWeather();
  renderImporta();
  if (!state.user) return;
  switch (state.view) {
    case "hoy": renderBandWeather(); renderNext(); renderWeek(); renderHoyBottom(); break;
    case "calendario": renderCalendar(); break;
    case "tiempo": renderWeatherFull(); break;
    case "casa": renderHouse(); break;
    case "energia": renderEnergy(); renderNextDays(); renderHeatCost(); renderCar(); renderTrips(); break;
    case "consumo": renderConsumption(); break;
    case "tickets": renderTickets(); break;
    case "tareas": renderLists(); renderMenuList(); renderNotes(); renderMaint(); break;
    case "tv": if (!state.tv.current) renderTV(); break;
  }
}

// ---------- Datos ----------

async function getJSON(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}

async function loadHome() {
  try { state.home = await getJSON("/api/hogar"); $("offline").hidden = true; }
  catch (e) { console.warn(e); $("offline").hidden = false; }
  render();
}

async function loadHouse() {
  try { state.house = await getJSON("/api/casa"); }
  catch (e) { console.warn(e); }
  // El historial (gráficas y rangos) cambia despacio: el servidor lo guarda 5 min
  if (!state.houseHistAt || Date.now() - state.houseHistAt > 5 * 60_000) {
    try { state.houseHist = await getJSON("/api/casa/historial"); state.houseHistAt = Date.now(); }
    catch (e) { console.warn(e); }
  }
  if (state.view === "casa" && !state.busy && !Object.keys(state.pending).length) renderHouse();
}

async function loadTrips() {
  await Promise.all(state.users.map(async (u) => {
    try { state.trips[u.id] = (await getJSON(`/api/usuario/${encodeURIComponent(u.id)}`)).trayecto; }
    catch (e) { console.warn(e); }
  }));
  render();
}

// ---------- Arranque sin servidor ----------
// Si ZimaOS reinicia, la página no se queda en un error: el service worker guarda el shell (web/sw.js) y, mientras el
// servidor no conteste, el bloqueo enseña la hora y «Conectando…» en el sitio de los avatares, reintentando cada 3 s.
// Los service workers solo funcionan en https (o localhost): por http el panel arranca igual si el servidor está.

function registerShell() {
  if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("sw.js").catch((e) => console.warn(e));
}

async function waitForServer() {
  for (let tries = 1; ; tries++) {
    try {
      const info = await getJSON("/api/usuarios");
      $("boot").hidden = true;
      return info;
    } catch (e) {
      console.warn(e);
      $("boot").hidden = false;
      $("boot-detail").textContent = tries < 3 ? "Se reintenta cada 3 s" : `Sin respuesta del servidor · intento ${tries}, cada 3 s`;
      await new Promise((ok) => setTimeout(ok, 3000));
    }
  }
}

async function start() {
  setupRail();
  $("modal-close").addEventListener("click", closeModal);
  $("modal").addEventListener("click", (e) => { if (e.target === $("modal")) closeModal(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeModal(); closeNoteForm(); closeMaintForm(); } });
  setupNotes();
  setupMaint();
  setupNight();
  registerShell();
  tick();
  setInterval(tick, 10_000);  // el reloj sigue aunque el servidor aún no conteste
  const info = await waitForServer();
  state.users = info.usuarios;
  state.idleMs = (info.volver_al_bloqueo_s || 120) * 1000;
  state.darkMode = info.modo_oscuro;
  Object.assign(state.night, { cfg: info.noche || null, brightness: info.brillo_noche ?? 10, offMin: info.apagar_tras_min ?? 10 });
  renderAvatars();
  photoCheck(new Date());
  ["pointerdown", "keydown"].forEach((ev) => document.addEventListener(ev, resetIdle, { passive: true }));
  // Al girar el móvil, la curva del tiempo se vuelve a dibujar al tamaño nuevo
  let resizing;
  addEventListener("resize", () => { clearTimeout(resizing); resizing = setTimeout(render, 150); });
  await loadHome();
  loadMenu();
  loadHouse();
  loadNotes();
  loadMusic();
  // La casa cambia más a menudo (alguien enciende el aire, cambia la canción): cada 15 s mientras se mira
  setInterval(() => { if (state.user && state.view === "casa") loadHouse(); }, 15_000);
  setInterval(() => { if (state.user && state.view === "consumo") loadConsumption(); }, 15_000);
  setInterval(loadMusic, 8_000);   // «Sonando ahora»: también en el bloqueo
  loadGuests();
  setInterval(loadGuests, 6_000);  // invitados esperando en el portal de UniFi: también en el bloqueo
  setInterval(loadNotes, 30_000);  // también en el bloqueo: 📌 en los avatares, número en Tareas y aviso
  setInterval(() => { loadHome(); refreshUsers(); if (state.user) loadTrips(); if (state.user && state.view === "tareas") loadMaint();
    if (state.user && state.view === "tickets") loadTickets(); }, REFRESH_MS);
  setInterval(loadMenu, 30 * 60_000);  // cambia el lunes; lo pasado a la compra se recoge al tocar
  // Temporizadores y fogón: cada 5 s (también con la pantalla bloqueada) y la cuenta atrás, cada segundo
  loadKitchen();
  setInterval(loadKitchen, 5_000);
  setInterval(() => { if (state.kitchen.data?.temporizadores?.length) renderKitchen(); }, 1_000);
}

start();
