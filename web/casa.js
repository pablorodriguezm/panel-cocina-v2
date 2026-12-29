// Casa completa (/casa): todo Home Assistant por estancias (docs/CASA-COMPLETA.md). El móvil solo habla con el panel.
"use strict";

const API = "/api/hogar-completo";
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const url = encodeURIComponent;
const num = (n, d = 1) => n == null ? "–" : n.toLocaleString("es-ES", { maximumFractionDigits: d });
const deg = (n) => n == null ? "–" : `${num(n)}°`;
const kwh = (n) => n == null ? "Sin dato" : `${n.toLocaleString("es-ES", { maximumFractionDigits: n >= 100 ? 0 : 2 })} kWh`;
const eur = (n) => n == null ? "" : n.toLocaleString("es-ES", { style: "currency", currency: "EUR" });
const plain = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* navegación privada */ } } };

let data = null, users = [], source = null, open = null, toastTimer, cameraTimer;
let pressing = false, dragging = false, late = false;   // con el dedo puesto no se repinta: se perdería el toque
let query = "", limit = 60, heatRoom = null, shown = "";
const shop = { periodo: "12m", orden: "veces", todos: false, faltan: false };
const energy = { que: "casa", periodo: "dia", dia: null };
let charts = {};

// ---------- Iconos de línea ----------

const P = {
  home: '<path d="M3 11l9-7 9 7v9H3z"/><path d="M10 20v-6h4v6"/>', heat: '<path d="M10 14V5a2 2 0 1 1 4 0v9a4 4 0 1 1-4 0z"/><path d="M12 9v8"/>',
  bolt: '<path d="M13 2L5 14h6l-1 8 9-13h-6z"/>', shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>', grid: '<rect x="3" y="3" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="2"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2"/>',
  back: '<path d="M20 12H4M11 5l-7 7 7 7"/>', dots: '<path d="M12 5v.01M12 12v.01M12 19v.01" stroke-width="3.5"/>', close: '<path d="M6 6l12 12M18 6L6 18"/>', chev: '<path d="M6 9l6 6 6-6"/>', left: '<path d="M14 6l-6 6 6 6"/>', right: '<path d="M10 6l6 6-6 6"/>',
  bulb: '<path d="M9 18h6M10 21h4"/><path d="M8.5 15C6.5 13.5 6 11.5 6 10a6 6 0 0 1 12 0c0 1.5-.5 3.5-2.5 5z"/>', lamp: '<path d="M8 3h8l3 8H5z"/><path d="M12 11v9M8 21h8"/>', spot: '<ellipse cx="12" cy="12" rx="9" ry="6.5" transform="rotate(-12 12 12)"/><ellipse cx="12" cy="11.5" rx="6" ry="4" transform="rotate(-12 12 11.5)"/><path d="M10 10.500l1.5-.5"/>',
  strip: '<path d="M4 7h16M4 12h16M4 17h16"/><path d="M8 7v.01M14 12v.01M10 17v.01" stroke-width="3.5"/>', out: '<path d="M7 9h10l-1.5 9h-7zM12 3v3M9 6h6"/><path d="M12 18v3"/>',
  palette: '<path d="M12 3a9 9 0 1 0 0 18c1.5 0 2-1 1.5-2.2-.6-1.5.3-2.8 2-2.800H18a3 3 0 0 0 3-3.500C20.5 7 16.7 3 12 3z"/><path d="M7.5 12v.01M9 8v.01M13.5 7v.01M17 10v.01" stroke-width="2.8"/>', tune: '<path d="M4 8h9M19 8h1M4 16h1M11 16h9"/><circle cx="16" cy="8" r="2.5"/><circle cx="8" cy="16" r="2.5"/>',
  power: '<path d="M12 3v9"/><path d="M6.5 7a8 8 0 1 0 11 0"/>', plug: '<path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4"/>', fan: '<circle cx="12" cy="12" r="2"/><path d="M12 10c-2-6 4-8 5-4 .5 2-2 3.5-3.2 5M14 12c6-2 8 4 4 5-2 .5-3.5-2-5-3.200M12 14c2 6-4 8-5 4-.5-2 2-3.5 3.2-5M10 12c-6 2-8-4-4-5 2-.5 3.5 2 5 3.2"/>', snow: '<path d="M12 2v20M3.5 7l17 10M20.5 7l-17 10"/>',
  blind: '<path d="M4 3h16M6 3v11h12V3M6 7h12M6 10.500h12M12 14v4"/><circle cx="12" cy="19.5" r="1.2"/>', tv: '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8"/>', speaker: '<rect x="6" y="2.5" width="12" height="19" rx="3"/><circle cx="12" cy="15" r="3.2"/><path d="M12 7v.01" stroke-width="3"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3M12 15v1.5"/>', unlock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.5-2"/>', door: '<path d="M3 21h18M6 21V4h12v17M14.5 12v1.5"/>', window: '<rect x="5" y="3" width="14" height="16" rx="1"/><path d="M12 3v16M5 11h14M3 21h18"/>',
  walk: '<circle cx="13" cy="4.5" r="1.8"/><path d="M12.5 8.500L9 11v3M12.5 8.500l-1 6 3 2.5 1 4M11 14l-1 4-3 3M13 10l3 2.500h2"/>', drop: '<path d="M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z"/>', flame: '<path d="M12 3c1 4 6 6 6 11a6 6 0 0 1-12 0c0-2 1-3.5 2.5-5 .3 1.8 1 2.5 2 3 .5-3-.5-6 1.5-9z"/>', wind: '<path d="M3 9h11a3 3 0 1 0-3-3M3 13h15a3 3 0 1 1-3 3M3 17h7"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.500v2M12 19.500v2M2.5 12h2M19.5 12h2M5.3 5.300l1.4 1.400M17.3 17.300l1.4 1.400M5.3 18.700l1.4-1.400M17.3 6.700l1.4-1.4"/>', sunset: '<path d="M2.5 17h19M7 17a5 5 0 0 1 10 0M12 4v4M9.5 6L12 8.5 14.5 6M4.5 10l1.5 1.500M19.5 10L18 11.5"/>', film: '<rect x="3" y="9" width="18" height="11" rx="2"/><path d="M3 9l2-4.5 16-1L21 9M9 4.500L7.5 9M15 4L13.5 9"/>', book: '<path d="M12 6c-2-1.5-5-2-9-2v14c4 0 7 .5 9 2 2-1.5 5-2 9-2V4c-4 0-7 .5-9 2zM12 6v14"/>', moon: '<path d="M20 14.500A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.500z"/>', leaf: '<path d="M5 19C4 10 9 4 20 4c0 11-6 16-13 14M5 21c1-5 4-8 9-10"/>', spark: '<path d="M12 3l2 7 7 2-7 2-2 7-2-7-7-2 7-2z"/>',
  car: '<path d="M4 16v-4l2-5.500h12L20 12v4zM4 12h16M6 16v2.500M18 16v2.5"/><path d="M7.5 14v.01M16.5 14v.01" stroke-width="3"/>', tower: '<path d="M7 21l4-18h2l4 18M5 8h14M7 12h10M9 12l6 5M15 12l-6 5"/>', camera: '<rect x="3" y="7" width="12" height="10" rx="2"/><path d="M15 11l6-3.500v9L15 13z"/>', battery: '<rect x="3" y="8" width="16" height="9" rx="2"/><path d="M21.5 11v3M6.5 11v3M9.5 11v3"/>',
  robot: '<rect x="5" y="8" width="14" height="11" rx="3"/><path d="M12 4v4M9.5 13v.01M14.5 13v.01" /><path d="M10 16h4"/>', update: '<path d="M20 11a8 8 0 1 0-2 6M20 5v6h-6"/>', person: '<circle cx="12" cy="8" r="4"/><path d="M4 21c.5-4.5 3.5-7 8-7s7.5 2.5 8 7"/>', chart: '<path d="M4 4v16h16M8 15l3.5-4 3 2.500L20 7"/>', list: '<path d="M9 6h11M9 12h11M9 18h11M4 6v.01M4 12v.01M4 18v.01" />', search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>', play: '<path d="M7 4.500l12 7.5-12 7.500z"/>', pause: '<path d="M8 5v14M16 5v14" stroke-width="3"/>', prev: '<path d="M18 5L8 12l10 7zM6 5v14"/>', next: '<path d="M6 5l10 7-10 7zM18 5v14"/>', star: '<path d="M12 3.500l2.7 5.5 6 .9-4.4 4.2 1 6-5.3-2.8-5.3 2.8 1-6L3.3 9.900l6-.9z"/>', tap: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3.5"/>', receipt: '<path d="M5 3l2 1.500L9.5 3 12 4.5 14.5 3 17 4.5 19 3v18l-2-1.5-2.5 1.5-2.5-1.500L9.5 21 7 19.5 5 21zM9 9h6M9 13h6"/>',
};
const svg = (n, cls = "") => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${P[n] || P.tap}</svg>`;
const TABS = [["inicio", "Inicio", "home"], ["clima", "Clima", "heat"], ["energia", "Energía", "bolt"], ["seguridad", "Seguridad", "shield"], ["todo", "Todo", "grid"]];
const COLORS = [[255, 147, 41], [255, 214, 170], [255, 255, 255], [255, 80, 60], [255, 90, 170], [150, 90, 255], [50, 110, 255], [40, 210, 190], [70, 210, 80], [255, 210, 40]];
const STATES = { on: "Encendido", off: "Apagado", open: "Abierto", closed: "Cerrado", opening: "Abriendo", closing: "Cerrando", locked: "Cerrada", unlocked: "Abierta", locking: "Cerrando", unlocking: "Abriendo", jammed: "Atascada",
  playing: "Sonando", paused: "En pausa", idle: "Inactivo", standby: "En espera", unavailable: "No disponible", unknown: "Sin datos", home: "En casa", not_home: "Fuera", charging: "Cargando", above_horizon: "De día", below_horizon: "De noche",
  sunny: "Soleado", "clear-night": "Despejado", cloudy: "Nublado", partlycloudy: "Algo nublado", rainy: "Lluvia", pouring: "Lluvia fuerte", fog: "Niebla", windy: "Viento", lightning: "Tormenta", "lightning-rainy": "Tormenta", snowy: "Nieve" };
const BINARY = { door: ["Abierta", "Cerrada", "door"], window: ["Abierta", "Cerrada", "window"], opening: ["Abierto", "Cerrado", "door"], garage_door: ["Abierta", "Cerrada", "door"], motion: ["Detectado", "No detectado", "walk"], occupancy: ["Hay alguien", "Nadie", "walk"], presence: ["Hay alguien", "Nadie", "walk"], moisture: ["¡Agua!", "Seco", "drop"], smoke: ["¡Humo!", "Sin humo", "flame"], gas: ["¡Gas!", "Sin gas", "flame"],
  connectivity: ["Conectado", "Sin conexión", "tap"], problem: ["Problema", "Bien", "tap"], battery: ["Baja", "Bien", "battery"], update: ["Pendiente", "Al día", "update"], plug: ["Enchufado", "Desenchufado", "plug"], running: ["En marcha", "Parado", "tap"], lock: ["Abierta", "Cerrada", "lock"] };
const SENSOR_ICON = { temperature: "heat", humidity: "drop", carbon_dioxide: "wind", pm25: "wind", illuminance: "sun", battery: "battery", power: "bolt", energy: "bolt" };

// ---------- Hablar con el servidor ----------

async function api(path, body) {
  const res = await fetch(API + path, body === undefined ? { cache: "no-store" } : body instanceof Blob ? { method: "POST", headers: { "Content-Type": body.type }, body } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const out = await res.json().catch(() => ({}));
  if (res.status === 401 && path !== "/entrar") showLogin();
  if (!res.ok) throw Object.assign(new Error(typeof out.detail === "string" ? out.detail : "El panel no contesta"), { status: res.status });
  return out;
}

// Lo que tarda en llegar (gráficas, historiales): se pinta lo que haya y se repinta al llegar
const cache = {};
function remote(path, maxAge = 60000) {
  const c = cache[path] ||= {};
  if (!c.busy && Date.now() - (c.at || 0) > maxAge) {
    c.busy = true;
    api(path).then((d) => { c.data = d; c.error = null; }, (e) => { c.error = e.message; }).finally(() => { c.busy = false; c.at = Date.now(); render(); });
  }
  return c;
}
const waiting = (c) => `<p class="empty" style="margin-top:16px">${esc(c.error || "Cargando…")}</p>`;

function toast(text) {
  $("#toast").textContent = text;
  $("#toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("#toast").hidden = true; }, 3500);
}

async function load() {
  try {
    data = await api("");
    $("#login").hidden = true;
    $("#app").hidden = false;
    listen();
    render();
  } catch (e) {
    if (e.status === 503) showLogin(e.message);
    else if (e.status !== 401) offline(data ? "Sin conexión con el panel" : "El panel no contesta. ¿Estás en la wifi de casa?");
  }
}

function listen() {
  if (source && source.readyState !== EventSource.CLOSED) return;
  source = new EventSource(API + "/cambios");
  source.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.todo) { load(); return; }
    Object.assign(data.entidades, msg.entidades);
    render();
  };
  source.onopen = () => { if (data) offline(); };
  source.onerror = () => { offline("Sin conexión con el panel"); if (source.readyState === EventSource.CLOSED) setTimeout(load, 5000); };
}

function offline(text) {
  const t = text || (data && !data.conectado ? "Sin conexión con Home Assistant" : "");
  $("#app").hidden = !$("#login").hidden;
  $("#offline").hidden = !t;
  $("#offline").textContent = t;
}

// Al volver a la app: iOS corta la conexión en segundo plano, así que se pide todo otra vez
document.addEventListener("visibilitychange", () => { if (!document.hidden && data && $("#login").hidden) load(); });
setInterval(() => { if (!document.hidden && $("#login").hidden) load(); }, 60000);

// ---------- Entrar ----------

async function showLogin(problem) {
  source?.close();
  data = null;
  Object.keys(cache).forEach((k) => delete cache[k]);
  if ($("#sheet").open) $("#sheet").close();
  $("#app").hidden = true;
  $("#login").hidden = false;
  $("#login-error").textContent = problem || "";
  try { users = (await (await fetch("/api/usuarios")).json()).usuarios; } catch { $("#login-error").textContent = "El panel no contesta"; return; }
  $("#people").innerHTML = users.map((u) => `<button type="button" class="person" data-user="${esc(u.id)}" aria-pressed="false" style="--c:${esc(u.color)}"><span class="face" style="${faceStyle(u)}">${faceText(u)}</span>${esc(u.nombre)}</button>`).join("");
  const last = store.get("casaUsuario");
  if (users.some((u) => u.id === last)) pick(last);
}

// El círculo de cada persona: su foto (se pone en Ajustes) o su inicial
const faceStyle = (u) => `--c:${esc(u?.color || "#6E6358")}${u?.foto ? `;background-image:url('${esc(u.foto)}')` : ""}`;
const faceText = (u) => u?.foto ? "" : esc((u?.nombre || data?.usuario || "?")[0].toUpperCase());

function pick(id) {
  $("#login-user").value = id;
  $$(".person").forEach((b) => b.setAttribute("aria-pressed", b.dataset.user === id));
  $("#login-pass").hidden = $("#login-go").hidden = false;
}

$("#people").addEventListener("click", (e) => {
  const b = e.target.closest("[data-user]");
  if (b) { pick(b.dataset.user); $("#password").focus(); }
});
$("#login").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#login-error").textContent = "";
  try {
    await api("/entrar", { usuario: $("#login-user").value, clave: $("#password").value });
    store.set("casaUsuario", $("#login-user").value);
    $("#password").value = "";
    load();
  } catch (err) { $("#login-error").textContent = err.message; }
});

// ---------- Cómo se cuenta cada cosa ----------

const domain = (id) => id.split(".")[0];
const ent = (id) => data.entidades[id] || (open?.id === id ? open.extra : undefined);
const every = () => Object.values(data.entidades);
const ofType = (ids, ...types) => ids.map((id) => data.entidades[id]).filter((e) => e && types.includes(e.tipo));
const countLights = (ids) => { const on = ofType(ids, "light").filter((e) => e.encendida); return on.filter((e) => !e.grupo).length || on.length; };
const lightsText = (n) => `${n} ${n === 1 ? "luz encendida" : "luces encendidas"}`;
const time = (iso) => new Date(iso).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" });
const localDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const parseDay = (s) => new Date(`${s}T12:00:00`);
function dayName(iso) {
  const d = new Date(iso), y = new Date();
  y.setDate(y.getDate() - 1);
  const date = d.toLocaleDateString("es-ES", { day: "numeric", month: "long" });
  return localDay(d) === localDay(new Date()) ? `Hoy · ${date}` : localDay(d) === localDay(y) ? `Ayer · ${date}` : date;
}
const ago = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : `${dayName(iso).split(" · ")[0]} a las ${time(iso)}`; };

function lightIcon(e) {
  const t = plain(`${e.id} ${e.nombre}`);
  return /strip|led|tira/.test(t) ? "strip" : /terraza|exterior|jardin/.test(t) ? "out" : /lampara|mesa|donut/.test(t) ? "lamp" : /spot|gu10|techo|lateral|bano|cocina|pasillo|entrada/.test(t) ? "spot" : "bulb";
}
function icon(e) {
  const d = e.tipo || domain(e.id);
  if (d === "light") return lightIcon(e);
  if (d === "binary_sensor") return BINARY[e.clase]?.[2] || "tap";
  if (d === "sensor") return SENSOR_ICON[e.clase] || "chart";
  if (d === "switch") return /ventil/i.test(e.nombre) ? "fan" : e.corriente_aire ? "snow" : "plug";
  if (["media_player", "remote"].includes(d)) return /tv|tele|qled|samsung/i.test(e.nombre) ? "tv" : "speaker";
  if (d === "lock") return e.estado === "locked" ? "lock" : "unlock";
  return { cover: "blind", climate: "heat", scene: "spark", script: "spark", alarm_control_panel: "shield", camera: "camera", automation: "robot", update: "update", person: "person", device_tracker: "person", button: "tap", number: "tune", select: "tune", todo: "list", calendar: "list", weather: "sun", sun: "sun" }[d] || "tap";
}
function sceneIcon(n) {
  const t = plain(n);
  return /noct|noche/.test(t) ? "moon" : /relax|descanso|natural|savanna/.test(t) ? "leaf" : /lectura|concentra/.test(t) ? "book" : /pelicula|cine|tokio/.test(t) ? "film" : /lumin|energia|resplen/.test(t) ? "sun" : /atardecer|dorado|sunset|atenuada/.test(t) ? "sunset" : "spark";
}
const active = (e) => e.disponible && (e.tipo === "climate" ? ["heating", "cooling"].includes(e.accion) : ["light", "switch"].includes(e.tipo) ? e.encendida : e.estado === "playing");
const isOpen = (e) => e.disponible && (e.tipo === "lock" ? e.estado !== "locked" : e.tipo === "cover" ? e.estado !== "closed" : e.estado === "on");

function status(e) {
  if (["button", "scene", "script"].includes(e.tipo)) return e.disponible ? "" : "No disponible";
  if (!e.disponible) return e.estado === "unknown" ? "Sin datos" : "No disponible";
  if (e.tipo === "light") return e.encendida ? (e.brillo ? `${e.brillo} %` : "Encendida") : "Apagada";
  if (e.tipo === "automation") return e.encendida ? "Activada" : "Desactivada";
  if (e.tipo === "cover" && e.posicion != null) return e.posicion === 0 ? "Cerrado" : e.posicion === 100 ? "Abierto" : `Abierto al ${e.posicion} %`;
  if (e.tipo === "climate") return `${deg(e.actual)}${e.estado === "off" ? " · Apagado" : e.consigna != null ? ` → ${deg(e.consigna)}` : ""}`;
  if (e.tipo === "media_player" && e.titulo && ["playing", "paused"].includes(e.estado)) return [e.titulo, e.artista].filter(Boolean).join(" · ");
  if (e.tipo === "todo") return `${e.estado} ${e.estado === "1" ? "pendiente" : "pendientes"}`;
  return rawStatus(e);
}
// Para cualquier entidad, también las que no salen en las estancias
function rawStatus(e) {
  const d = e.tipo || domain(e.id), n = e.estado === "" || e.estado == null ? NaN : Number(e.estado);
  if (d === "binary_sensor") return BINARY[e.clase]?.[e.estado === "on" ? 0 : e.estado === "off" ? 1 : 9] || ({ on: "Sí", off: "No" })[e.estado] || STATES[e.estado] || e.estado;
  if (d === "update") return e.estado === "on" ? "Pendiente" : e.estado === "off" ? "Al día" : STATES[e.estado] || e.estado;
  if (!isNaN(n) && !["select", "input_select"].includes(d)) return `${num(n, 2)} ${e.unidad || ""}`.trim();
  if (/^\d{4}-\d\d-\d\dT/.test(e.estado)) return ago(e.estado);
  return `${STATES[e.estado] || e.estado} ${e.unidad || ""}`.trim();
}

// ---------- Piezas ----------

function pill(e, withRoom) {
  const toggles = ["light", "switch"].includes(e.tipo) && !e.solo_ver && e.disponible;
  const sub = [status(e), withRoom && e.estancia && !plain(e.nombre).includes(plain(e.estancia)) ? e.estancia : ""].filter(Boolean).join(" · ");
  return `<button class="pill ${active(e) ? "on" : ""} ${["lock", "binary_sensor"].includes(e.tipo) && isOpen(e) ? "alert" : ""} ${e.disponible ? "" : "bad"}" data-do="${toggles ? "alternar" : e.tipo === "scene" ? "escena" : "abrir"}" data-hold data-id="${esc(e.id)}" ${toggles ? `aria-pressed="${!!e.encendida}"` : ""}>
    ${svg(e.tipo === "scene" ? sceneIcon(e.nombre) : icon(e))}${e.disponible ? "" : '<span class="badge" aria-hidden="true">!</span>'}<span class="t"><b>${esc(e.nombre)}</b><small>${esc(sub || "Escena")}</small></span></button>`;
}

function toggleRow(e) {
  return `<button class="lrow ${e.encendida && e.disponible ? "on" : ""}" style="width:100%" data-do="${e.disponible && !e.solo_ver ? "alternar" : "abrir"}" data-hold data-id="${esc(e.id)}" ${e.solo_ver ? "" : `role="switch" aria-checked="${!!e.encendida}"`}>
    <span class="lmain">${svg(icon(e))}<b>${esc(e.nombre)}</b>${e.disponible && !e.solo_ver ? "" : `<span class="v">${esc(status(e))}</span>`}</span>${e.disponible && !e.solo_ver ? '<span class="switch"></span>' : ""}</button>`;
}

// La fila entera es el regulador: arrastrar cambia el brillo, tocar enciende o apaga
function lightRow(e) {
  if (!e.regulable || !e.disponible || e.solo_ver) return toggleRow(e);
  const v = e.encendida ? e.brillo || 100 : 0, tone = e.rgb && Math.min(...e.rgb) < 235 ? `rgb(${e.rgb.map(Number)})` : "#E2A672";
  return `<div class="lrow ${e.encendida ? "on" : ""}" style="--p:${v}%;--tone:${tone}" ${v ? "" : "data-zero"}><span class="bar"></span>
    <button class="lmain" data-do="alternar" data-slide="brillo" data-id="${esc(e.id)}" aria-pressed="${!!e.encendida}">${svg(icon(e))}<b>${esc(e.nombre)}</b><span class="v">${v} %</span></button>
    <button class="icon-btn" data-do="abrir" data-id="${esc(e.id)}" aria-label="Brillo y color de ${esc(e.nombre)}">${svg(e.color || e.blancos ? "palette" : "tune")}</button></div>`;
}
function coverRow(e) {
  if (!e.puede_posicion || !e.disponible || e.solo_ver) return pill(e);
  const v = e.posicion ?? 0;
  return `<div class="lrow" style="--p:${v}%;--tone:#8FB0C8" ${v ? "" : "data-zero"}><span class="bar"></span><button class="lmain" data-do="abrir" data-slide="posicion" data-id="${esc(e.id)}">${svg("blind")}<b>${esc(e.nombre)}</b><span class="v">${v} %</span></button>
    <button class="icon-btn" data-do="abrir" data-id="${esc(e.id)}" aria-label="Más de ${esc(e.nombre)}">${svg("tune")}</button></div>`;
}

const step = (e, dir, small) => `<button class="round ${small ? "s" : ""}" data-do="grados" data-dir="${dir}" data-id="${esc(e.id)}" aria-label="${dir > 0 ? "Subir" : "Bajar"} ${esc(e.nombre)}">${dir > 0 ? "+" : "−"}</button>`;
function climatePill(e) {
  const can = e.disponible && !e.solo_ver && e.consigna != null && e.estado !== "off";
  const now = !e.disponible ? "No disponible" : `${deg(e.actual)}${e.accion === "heating" ? " · calentando" : e.accion === "cooling" ? " · enfriando" : e.estado === "off" ? " · Apagado" : ""}`;
  return `<div class="pill temp ${e.disponible ? "" : "bad"}" ${active(e) ? 'style="color:var(--accent)"' : ""}>${svg(icon(e))}<button class="t" style="min-height:46px" data-do="abrir" data-id="${esc(e.id)}"><b>${esc(e.nombre)}</b><small>${now}</small></button>${can ? `<span class="ctl">${step(e, -1, true)}<span class="big">${deg(e.consigna)}</span>${step(e, 1, true)}</span>` : ""}</div>`;
}
function mediaPill(e) {
  const live = ["playing", "paused"].includes(e.estado);
  return `<div class="pill ${e.disponible ? "" : "bad"}">${e.caratula && live ? `<img class="art" alt="" src="${API}/caratula/${url(e.id)}?v=${e.caratula}">` : svg(icon(e))}
    <button class="t" style="min-height:46px" data-do="abrir" data-id="${esc(e.id)}"><b>${esc(e.nombre)}</b><small>${esc(status(e))}</small></button>
    ${live && e.puede.play && !e.solo_ver ? `<button class="round s" data-do="play" data-id="${esc(e.id)}" aria-label="${e.estado === "playing" ? "Pausar" : "Reproducir"} ${esc(e.nombre)}">${svg(e.estado === "playing" ? "pause" : "play")}</button>` : ""}</div>`;
}
const camera = (e) => `<button class="cam" data-do="abrir" data-id="${esc(e.id)}"><img alt="Imagen de ${esc(e.nombre)}" data-camera="${esc(e.id)}">${e.bateria != null ? `<span class="bat">Batería ${num(e.bateria, 0)} %</span>` : ""}<span class="n">${esc(e.nombre)}</span></button>`;
const grid = (html, cls = "") => html ? `<div class="grid ${cls}">${html}</div>` : "";
const section = (emoji, title, html) => html ? `<h2>${emoji ? `<span class="em" aria-hidden="true">${emoji}</span>` : ""}${title}</h2>${html}` : "";
const card = (title, html, side = "") => html ? `<section class="card"><header><h2>${title}</h2>${side}</header>${html}</section>` : "";
const offAll = (room) => `<button class="off-all" data-do="${room ? "apagar-estancia" : "apagar-todo"}" ${room ? `data-id="${esc(room)}"` : ""}>${svg("power")}Apagar todas</button>`;

// ---------- Inicio y estancias ----------

function roomInfo(r) {
  const temp = ofType(r.entidades, "climate").find((e) => e.actual != null && !e.solo_ver)?.actual ?? ofType(r.entidades, "sensor").find((e) => e.clase === "temperature" && e.valor != null)?.valor;
  const on = countLights(r.entidades), playing = ofType(r.entidades, "media_player").some((e) => e.estado === "playing");
  return { temp, on, text: [on ? lightsText(on) : ofType(r.entidades, "light").length ? "Luces apagadas" : "", playing ? "Sonando" : ""].filter(Boolean).join(" · ") };
}

const isDanger = (e) => e.tipo === "binary_sensor" && ["moisture", "smoke", "gas"].includes(e.clase) && e.estado === "on";
const doors = () => every().filter((e) => !e.ajena && (e.tipo === "lock" || (e.tipo === "binary_sensor" && ["door", "window", "opening", "garage_door"].includes(e.clase))));

function viewHome() {
  const me = users.find((u) => u.id === data.usuario), on = countLights(Object.keys(data.entidades)), hour = new Date().getHours();
  const list = doors(), opened = list.filter(isOpen), lost = list.filter((e) => e.tipo === "lock" && !e.disponible);
  const all = remote("/todo", 60000).data?.entidades || [];
  const people = all.filter((e) => domain(e.id) === "person"), weather = all.find((e) => domain(e.id) === "weather");
  const buy = remote("/compra?periodo=12m", 1800000).data, up = buy?.subidas.length, lack = buy?.faltan.filter((p) => !p.en_lista).length;
  const news = [lack ? `Os ${lack === 1 ? "puede faltar 1 cosa" : `pueden faltar ${lack} cosas`}` : "", up ? `${up} ${up === 1 ? "producto ha subido" : "productos han subido"} de precio` : ""].filter(Boolean).join(" · ");
  const pending = all.filter((e) => domain(e.id) === "update" && e.estado === "on").length, low = lowBatteries(all).length;
  return `<div class="home-top"><h1>${hour < 6 || hour >= 21 ? "Buenas noches" : hour < 14 ? "Buenos días" : "Buenas tardes"}</h1><button class="face" style="${faceStyle(me)}" data-do="ajustes" aria-label="Ajustes">${faceText(me)}</button></div>
    ${weather ? `<p class="soft" style="margin-top:4px">${esc(rawStatus(weather))}</p>` : ""}
    <div class="chips">${every().filter(isDanger).map((e) => `<button class="chip on" data-do="abrir" data-id="${esc(e.id)}">${svg(icon(e))}${esc(e.nombre)}: ${esc(status(e))}</button>`).join("")}
      ${on ? `<button class="chip on" data-do="apagar-todo">${svg("bulb")}${lightsText(on)}</button>` : ""}
      <button class="chip ${opened.length ? "on" : ""}" data-go="seguridad">${svg(opened.length ? "unlock" : "lock")}${opened.length ? opened.length === 1 ? `${esc(opened[0].nombre)}: ${status(opened[0]).toLowerCase()}` : `${opened.length} abiertas` : lost.length ? `${esc(lost[0].nombre)}: sin datos` : "Todo cerrado"}</button>
      ${data.potencia_w != null ? `<button class="chip" data-go="energia">${svg("bolt")}${data.potencia_w >= 1000 ? `${num(data.potencia_w / 1000, 2)} kW` : `${num(data.potencia_w, 0)} W`}</button>` : ""}
      ${people.map((p) => `<button class="chip" data-do="ficha" data-id="${esc(p.id)}">${svg("person")}${esc(p.nombre)}: ${esc(rawStatus(p).toLowerCase())}</button>`).join("")}
      ${low ? `<button class="chip" data-go="todo/baterias">${svg("battery")}${low} ${low === 1 ? "batería baja" : "baterías bajas"}</button>` : ""}${pending ? `<button class="chip" data-go="todo/actualizaciones">${svg("update")}${pending} ${pending === 1 ? "actualización" : "actualizaciones"}</button>` : ""}</div>
    <div class="cols home"><div class="a">${section("", "Favoritos", data.favoritos.length ? grid(data.favoritos.map((id) => data.entidades[id]).filter(Boolean).map((e) => pill(e, true)).join("")) : '<p class="empty">Mantén pulsado un dispositivo y toca «Añadir a favoritos» para tenerlo aquí.</p>')}</div>
    <div class="b">${section("", "Sonando", grid(every().filter((e) => e.tipo === "media_player" && e.estado === "playing").map(mediaPill).join(""), "wide"))}${wide() ? homeExtras() : ""}</div>
    <div class="c">${section("", "Estancias", grid(data.estancias.map((r) => { const i = roomInfo(r); return `<button class="pill" data-go="estancia/${url(r.id)}"><span style="font-size:25px" aria-hidden="true">${esc(r.icono)}</span><span class="t"><b>${esc(r.nombre)}</b><small>${esc(i.text)}</small></span>${i.temp != null ? `<span class="big">${deg(i.temp)}</span>` : ""}</button>`; }).join(""), "wide"))}
      ${section("", "La compra", grid(`<button class="pill" data-go="compra">${svg("receipt")}<span class="t"><b>Compras y gasto</b><small>${news || "Lo que más compráis y lo gastado"}</small></span></button>`, "wide"))}</div></div>`;
}

// Al lado, cuando hay sitio: el consumo de hoy y las cámaras
const wide = () => innerWidth >= 1000;
function homeExtras() {
  const d = remote(`/energia?que=casa&periodo=dia&dia=${localDay(new Date())}`, 60000).data, cams = every().filter((e) => e.tipo === "camera");
  return `${d?.configurado && d.total != null ? section("", "Consumo de hoy", `<p class="hero" style="font-size:38px">${num(d.total, 2)}<small class="soft">kWh</small></p>${dayChart("inicio", d, "Consumo de hoy")}`) : ""}
    ${section("", cams.length > 1 ? "Cámaras" : "Cámara", cams.length ? `<div class="cams">${cams.map(camera).join("")}</div>` : "")}`;
}

function viewRoom(id) {
  const r = data.estancias.find((x) => x.id === id);
  if (!r) return '<p class="empty">Esa estancia ya no está.</p>';
  const get = (...t) => ofType(r.entidades, ...t), on = countLights(r.entidades);
  const lights = get("light"), scenes = get("scene");
  const list = `${lights.length ? `<div class="rows">${lights.map(lightRow).join("")}</div>` : ""}${lights.length && scenes.length ? "<hr>" : ""}
    ${scenes.length ? `${lights.length ? '<h2 style="margin-bottom:14px">Escenas</h2>' : ""}<div class="scenes">${scenes.map((e) => `<button class="scene" data-do="escena" data-id="${esc(e.id)}">${svg(sceneIcon(e.nombre))}${esc(e.nombre)}</button>`).join("")}</div>` : ""}`;
  // Lo demás de la estancia (ajustes de los aparatos, otros sensores…), por aparato: que no quede nada solo en HA
  const more = (remote("/todo", 60000).data?.entidades || []).filter((e) => (e.estancia || "sin-estancia") === r.id && !e.en_casa);
  const groups = {};
  more.forEach((e) => (groups[e.aparato || "Otros"] ||= []).push(e));
  return `${card(lights.length ? "Luces" : "Escenas", lights.length || scenes.length ? list : "", on ? offAll(r.id) : "")}
    ${card("Clima", get("climate").length ? `<div class="rows">${get("climate").map(climatePill).join("")}</div>` : "")}
    ${card("Persianas", get("cover").length ? `<div class="rows">${get("cover").map(coverRow).join("")}</div>` : "")}
    ${card("Enchufes", get("switch").length ? `<div class="rows">${get("switch").map(toggleRow).join("")}</div>` : "")}
    ${card("Música y TV", get("media_player").length ? `<div class="rows">${get("media_player").map(mediaPill).join("")}</div>` : "")}
    ${card("Cámara", get("camera").length ? `<div class="cams">${get("camera").map(camera).join("")}</div>` : "")}
    ${card("Estado", grid(get("lock", "alarm_control_panel", "binary_sensor", "sensor").map((e) => pill(e)).join("")))}
    ${more.length && id !== "sin-estancia" ? `<section class="card"><h2>Más aquí</h2>${Object.entries(groups).sort(([a], [b]) => (a === "Otros") - (b === "Otros") || a.localeCompare(b)).map(([name, items]) => `<details class="session" data-keep="mas-${esc(name)}"><summary><b class="t">${esc(name)}</b><span class="soft" style="margin-left:auto">${items.length}</span>${svg("chev", "chev")}</summary><div class="box" style="margin-bottom:14px">${items.map(anyRow).join("")}</div></details>`).join("")}</section>` : ""}`;
}

// ---------- Gráficas ----------

function ticks(lo, hi, n = 3) {
  const raw = (hi - lo) / n || 1, p = 10 ** Math.floor(Math.log10(raw)), s = [1, 2, 2.5, 5, 10].find((m) => m * p >= raw - 1e-9) * p;
  const from = Math.floor(lo / s + 1e-9) * s, out = [];
  for (let v = from; out.length < 8; v += s) { out.push(+v.toFixed(6)); if (v >= hi - 1e-9) break; }
  return out;
}

/* `pts`: [x, y] con x entre 0 y `xMax`; `bars`: barras en vez de curva. Una sola escala. Tocar o pasar por encima dice el
   valor de cada punto (`tip`). */
const chart = (id, o) => { charts[id] = { o }; return `<div data-plot="${id}">${plot(id, o, 340)}</div>`; };
// Se dibuja con el ancho que tiene de verdad: así la letra y las líneas miden lo mismo en todas las pantallas
function fitCharts(root) {
  root.querySelectorAll("[data-plot]").forEach((b) => { if (b.clientWidth && b.clientWidth !== 340) b.innerHTML = plot(b.dataset.plot, charts[b.dataset.plot].o, b.clientWidth); });
}

function plot(id, o, W) {
  const { pts, xMax, bars, zero, target, old, heat, unit = "", tip, label } = o, xLabels = typeof o.xLabels === "function" ? o.xLabels(W) : o.xLabels;
  const H = Math.round(Math.min(440, Math.max(190, W * 0.36))), L = 34, R = 4, T = 8, B = 22, ys = [...pts, ...(target || []), ...(old || [])].map((p) => p[1]).filter((v) => v != null);
  if (!ys.length) return '<p class="empty" style="margin-top:12px">Sin datos en este periodo.</p>';
  let lo = zero ? 0 : Math.min(...ys), hi = Math.max(...ys);
  if (hi - lo < 0.02) hi = lo + (zero ? 0.02 : 1);
  const tk = ticks(lo, hi);
  lo = tk[0]; hi = tk[tk.length - 1];
  const x = (v) => L + v / xMax * (W - L - R), y = (v) => T + (hi - v) / (hi - lo) * (H - T - B), f = (v) => v.toFixed(1);
  const line = (list, stepped) => { let d = "", prev = null; list.forEach(([a, b]) => { if (b == null) { prev = null; return; } d += prev == null ? `M${f(x(a))} ${f(y(b))}` : stepped ? `H${f(x(a))}V${f(y(b))}` : `L${f(x(a))} ${f(y(b))}`; prev = b; }); return d; };
  const slot = (W - L - R) / xMax, bw = Math.min(24, Math.max(2, slot - 2));
  const barPath = (a, b) => { const cx = x(a + 0.5), top = y(b), h = y(0) - top, r = Math.min(4, h, bw / 2); return b > 0 ? `<path class="bar" d="M${f(cx - bw / 2)} ${f(y(0))}V${f(top + r)}q0 ${f(-r)} ${f(r)} ${f(-r)}h${f(bw - 2 * r)}q${f(r)} 0 ${f(r)} ${f(r)}V${f(y(0))}z"/>` : ""; };
  const good = pts.filter((p) => p[1] != null);
  charts[id] = { o, pts: good, x: (a) => x(bars ? a + 0.5 : a) / W, W, tip };
  return `<div class="plot" data-chart="${id}"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">
    <defs><linearGradient id="g-${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--accent)" stop-opacity=".28"/><stop offset="1" stop-color="var(--accent)" stop-opacity=".03"/></linearGradient></defs>
    ${tk.map((v) => `<line class="gl" x1="${L}" x2="${W - R}" y1="${f(y(v))}" y2="${f(y(v))}"/><text x="${L - 6}" y="${f(y(v) + 4)}" text-anchor="end">${num(v, 2)}${unit}</text>`).join("")}
    ${(heat || []).map(([a, b]) => `<rect class="heat" x="${f(x(a))}" width="${f(Math.max(1, x(b) - x(a)))}" y="${H - B - 5}" height="5"/>`).join("")}
    ${old ? `<path class="old" d="${line(old)}"/>` : ""}${target ? `<path class="target" d="${line(target, true)}"/>` : ""}
    ${bars ? pts.map(([a, b]) => barPath(a, b)).join("") : `${zero && good.length > 1 ? `<path fill="url(#g-${id})" d="${line(good)}V${f(y(0))}H${f(x(good[0][0]))}z"/>` : ""}<path class="ln" d="${line(pts)}"/>`}
    ${xLabels.map(([v, t]) => `<text x="${f(x(v))}" y="${H - 5}" text-anchor="${v === 0 && !bars ? "start" : "middle"}">${t}</text>`).join("")}<line class="cross" y1="${T}" y2="${H - B}"/></svg><span class="tip" hidden></span></div>`;
}

function inspect(e) {
  const box = e.target.closest?.("[data-chart]"), c = box && charts[box.dataset.chart];
  if (!c?.pts?.length) return;
  const rect = box.getBoundingClientRect(), at = (e.clientX - rect.left) / rect.width;
  const p = c.pts.reduce((a, b) => Math.abs(c.x(b[0]) - at) < Math.abs(c.x(a[0]) - at) ? b : a);
  const line = box.querySelector(".cross"), tip = box.querySelector(".tip"), pos = c.x(p[0]);
  line.setAttribute("x1", pos * c.W); line.setAttribute("x2", pos * c.W); line.style.visibility = "visible";
  tip.textContent = c.tip(p); tip.hidden = false;
  tip.style.left = `${Math.min(rect.width - tip.offsetWidth, Math.max(0, pos * rect.width - tip.offsetWidth / 2))}px`;
}
document.addEventListener("pointermove", inspect);
document.addEventListener("pointerdown", inspect);
document.addEventListener("pointerout", (e) => { const b = e.target.closest?.("[data-chart]"); if (b && e.pointerType === "mouse" && !b.contains(e.relatedTarget)) { b.querySelector(".tip").hidden = true; b.querySelector(".cross").style.visibility = "hidden"; } });

const clock = (m) => `${String(Math.floor(m / 60) % 24).padStart(2, "0")}:${String(Math.round(m % 60)).padStart(2, "0")}`;
const hours = (w) => { const s = w < 520 ? 360 : w < 1000 ? 180 : 120; return Array.from({ length: 1440 / s }, (_, i) => [i * s, clock(i * s)]); };
const minuteOf = (t) => +t.slice(11, 13) * 60 + +t.slice(14, 16);
const dayChart = (id, d, label) => chart(id, { pts: d.puntos.map(([t, v]) => [minuteOf(t), v]), xMax: 1440, xLabels: hours, zero: true, tip: (q) => `${clock(q[0])} · ${num(q[1], 2)} kWh`, label });

// ---------- Energía ----------

const PERIODS = [["dia", "Día"], ["semana", "Semana"], ["mes", "Mes"], ["ano", "Año"]];
function moveDay(dir) {
  const d = parseDay(energy.dia || localDay(new Date())), p = energyPeriod();
  if (p === "dia") d.setDate(d.getDate() + dir); else if (p === "semana") d.setDate(d.getDate() + 7 * dir);
  else { d.setDate(1); if (p === "mes") d.setMonth(d.getMonth() + dir); else d.setFullYear(d.getFullYear() + dir, 0); }
  energy.dia = localDay(d) >= localDay(new Date()) ? null : localDay(d);
}
const energyPeriod = () => energy.que === "gas" && energy.periodo === "dia" ? "semana" : energy.periodo;

function viewEnergy() {
  const p = energyPeriod(), day = energy.dia || localDay(new Date()), c = remote(`/energia?que=${energy.que}&periodo=${p}&dia=${day}`, energy.dia ? 3600000 : 60000), d = c.data;
  const short = (s) => parseDay(s).toLocaleDateString("es-ES", { day: "numeric", month: "short" });
  const title = p === "dia" ? (energy.dia ? short(day) : "Hoy") : p === "mes" ? parseDay(day).toLocaleDateString("es-ES", { month: "long" }) : p === "ano" ? day.slice(0, 4) : d ? `${short(d.desde)} – ${short(d.hasta)}` : short(day);
  const top = `<div class="energy-top"><div class="tabs" role="tablist">${[["casa", "Casa", "home"], ["coche", "Coche", "car"], ["red", "Red", "tower"], ["gas", "Gas", "flame"]].map(([id, n, i]) => `<button role="tab" aria-selected="${energy.que === id}" data-do="energia" data-que="${id}">${svg(i)}${n}</button>`).join("")}</div>
    <div class="when"><div><button class="icon-btn" data-do="mover" data-dir="-1" aria-label="Anterior">${svg("left")}</button><b>${title}</b><button class="icon-btn" data-do="mover" data-dir="1" aria-label="Siguiente" ${energy.dia ? "" : "disabled"}>${svg("right")}</button></div>
      <select class="pick" id="periodo" aria-label="Periodo">${PERIODS.filter(([id]) => energy.que !== "gas" || id !== "dia").map(([id, n]) => `<option value="${id}" ${id === p ? "selected" : ""}>${n}</option>`).join("")}</select></div></div>`;
  if (!d) return top + waiting(c);
  if (!d.configurado) return `${top}<p class="empty">${energy.que === "gas" ? "Falta conectar Netatmo para calcular el gas (docs/GAS.md)." : "Falta «consumo.energia_total» en config.yaml para esta pestaña."}</p>`;
  const what = { casa: "Total consumido", coche: "Cargado en el coche", red: "Comprado a la red", gas: "Gas gastado, estimado" }[d.que];
  const first = d.desde, days = Math.round((parseDay(d.hasta) - parseDay(first)) / 864e5) + 1;
  const pos = (t) => p === "dia" ? minuteOf(t) : p === "ano" ? +t.slice(5, 7) - 1 : Math.round((parseDay(t) - parseDay(first)) / 864e5);
  const name = (v) => p === "dia" ? clock(v) : p === "ano" ? new Date(2026, v, 1).toLocaleDateString("es-ES", { month: "long" }) : (() => { const x = parseDay(first); x.setDate(x.getDate() + v); return x.toLocaleDateString("es-ES", { weekday: "short", day: "numeric" }); })();
  const pts = d.puntos.map(([t, v]) => [pos(t), v]), bars = p !== "dia";
  const xLabels = p === "dia" ? hours : p === "ano" ? [..."EFMAMJJASOND"].map((l, i) => [i + 0.5, l]) : p === "semana" ? [..."LMXJVSD"].map((l, i) => [i + 0.5, l]) : (w) => Array.from({ length: days }, (_, i) => i + 1).filter((n) => (n - 1) % (w < 520 ? 7 : w < 1000 ? 3 : 1) === 0).map((n) => [n - 0.5, n]);
  const shareRow = (i, ic) => `<div>${svg(ic)}<span class="t">${esc(i.nombre)}${i.eur != null ? `<small>${eur(i.eur)}</small>` : ""}</span><span class="n">${kwh(i.kwh)}</span><span class="p">${i.pct == null ? "–" : `${i.pct} %`}</span></div>`;
  const ICON = { Casa: "home", Coche: "car", Calefacción: "flame", "Agua caliente": "drop", Resto: "dots" };
  // La tabla: el día, por horas; lo demás, igual que las barras
  const table = {};
  pts.forEach(([v, k]) => { const key = p === "dia" ? Math.floor(v / 60) * 60 : v; table[key] = (table[key] || 0) + k; });
  return `${top}<div class="cols energy"><div class="a"><p class="soft">${what}</p><p class="hero">${d.total == null ? "–" : num(d.total, d.total >= 100 ? 0 : 2)}<small class="soft">kWh</small></p>
    ${d.eur != null ? `<p class="soft">${eur(d.eur)} con impuestos, sin términos fijos${d.horas != null ? ` · ${num(d.horas)} h de caldera` : ""}</p>` : ""}
    <h3 style="margin-top:28px;justify-content:space-between">${p === "dia" ? d.paso_min === 5 ? "Consumo cada 5 minutos" : "Consumo por horas" : p === "ano" ? "Consumo por meses" : "Consumo por días"}<span class="soft" style="font-weight:400;font-size:14px">kWh</span></h3>
    ${chart("energia", { pts, bars, xMax: p === "dia" ? 1440 : p === "ano" ? 12 : days, xLabels, zero: true, tip: (q) => `${name(q[0])} · ${num(q[1], 2)} kWh`, label: `${what}, ${title}` })}</div>
    <div class="b"><div class="lists">${d.desglose.length ? `<div><h3>Usado por</h3><div class="box">${d.desglose.map((i) => shareRow(i, ICON[i.nombre] || (/clima|aire/i.test(i.nombre) ? "snow" : /ventil/i.test(i.nombre) ? "fan" : "plug"))).join("")}</div></div>` : ""}
    ${d.tramos.length ? `<div><h3>Por periodo de la tarifa</h3><div class="box">${d.tramos.map((i) => shareRow(i, { Valle: "moon", Llano: "sunset", Punta: "sun" }[i.nombre])).join("")}</div></div>` : ""}</div>
    ${pts.length ? `<details data-keep="tabla" style="margin-top:12px"><summary class="more">Ver como tabla ${svg("chev", "chev")}</summary><div class="plain">${Object.entries(table).sort((a, b) => a[0] - b[0]).map(([k, v]) => `<div><span class="t soft">${name(+k)}</span><b>${kwh(+v.toFixed(3))}</b></div>`).join("")}</div></details>` : ""}</div></div>`;
}

// ---------- La compra ----------
// Solo aquí, con clave: la vista «Tickets» de la tablet no enseña productos (app/compra.py)

const SHOP_PERIODS = [["mes", "Este mes"], ["3m", "3 meses"], ["12m", "12 meses"]];
function viewShop() {
  const c = remote(`/compra?periodo=${shop.periodo}`, 300000), d = c.data;
  const tab = (key, id, text) => `<button role="tab" aria-selected="${shop[key] === id}" data-do="compra" data-key="${key}" data-value="${id}">${text}</button>`;
  const top = `<div class="tabs" role="tablist" aria-label="Periodo">${SHOP_PERIODS.map(([id, n]) => tab("periodo", id, n)).join("")}</div>`;
  if (!d) return top + waiting(c);
  const dot = (p) => `<i class="shop-dot" style="--c:${esc(d.supers[p.super].color)}"></i>`;
  const much = (p) => p.medida === "kg" ? `${num(p.cantidad, 2)} kg` : `${num(p.cantidad, 0)} ud.`;
  const list = [...d.productos].sort(shop.orden === "importe" ? (a, b) => b.importe - a.importe : () => 0), rows = shop.todos ? list : list.slice(0, 12);
  const moved = d.productos.filter((p) => Math.abs(p.cambio || 0) >= 2).sort((a, b) => Math.abs(b.cambio) - Math.abs(a.cambio)).slice(0, 8);
  const unit = (p) => p.medida === "kg" ? "/kg" : "", s = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const notes = [d.sin_leer ? `${s(d.sin_leer, "ticket", "tickets")} sin productos leídos` : "", d.a_medias ? `en ${s(d.a_medias, "ticket", "tickets")} puede faltar o sobrar algún producto` : ""].filter(Boolean).join("; ");
  const item = (p, n) => `<button data-do="producto" data-nombre="${esc(p.nombre)}">${dot(p)}<span class="t">${esc(p.nombre)}<small>${esc(d.supers[p.super].nombre)} · ${much(p)}</small></span><span class="n">${n}</span></button>`;
  const price = (p) => `<div>${dot(p)}<span class="t">${esc(p.nombre)}<small>${eur(p.antes)} → ${eur(p.precio)}${unit(p)}${p.al_mes >= 0.05 ? ` · unos ${eur(p.al_mes)} más al mes` : ""}</small></span><span class="n ${p.cambio > 0 ? "lead" : ""}">${p.cambio > 0 ? "+" : "−"}${Math.abs(p.cambio)} %</span></div>`;
  const lack = shop.faltan ? d.faltan : d.faltan.slice(0, 6);
  // Lo que ya estaba en la Compra no se quita desde aquí; lo pasado con este botón, sí, hasta que lo recoge el Atajo
  const need = (p) => `<div>${dot(p)}<span class="t">${esc(p.nombre)}<small>${p.cada === 1 ? "Cada día" : `Cada ${p.cada} días`}, hace ${p.hace}</small></span>${p.en_lista && !p.pasado ? '<small class="soft">En la Compra</small>'
    : `${p.pasado ? "" : `<button class="shop-no" data-do="saltar" data-clave="${esc(p.clave)}" aria-label="${esc(p.nombre)}: no hace falta">${svg("close")}</button>`}<button class="chip" aria-pressed="${p.pasado}" data-do="pasar" data-clave="${esc(p.clave)}" aria-label="${esc(p.nombre)}: ${p.pasado ? "quitar de" : "añadir a"} la Compra">${p.pasado ? "Añadido" : "Añadir"}</button>`}</div>`;
  const most = Math.max(1, ...d.categorias.map((k) => k.importe));
  const group = (k) => {
    const top = Math.max(1, ...k.meses.map((m) => m.importe)), mine = d.productos.filter((p) => p.categoria === k.id).sort((a, b) => b.importe - a.importe);
    const month = (m) => parseDay(`${m}-01`).toLocaleDateString("es-ES", { month: "long" });
    return `<details class="session shop-cat" data-keep="compra-${esc(k.id)}"><summary><span class="t"><span class="row"><b>${esc(k.nombre)}</b><b>${eur(k.importe)}</b></span><span class="shop-bar"><i style="width:${Math.max(0, k.importe) / most * 100}%"></i></span><small class="soft">${k.pct} %${shop.periodo === "mes" ? "" : ` · ${eur(k.al_mes)} al mes`}</small></span>${svg("chev", "chev")}</summary>
      <div class="shop-months" role="img" aria-label="${esc(k.nombre)}, mes a mes: ${k.meses.map((m) => `${month(m.mes)}, ${eur(m.importe)}`).join("; ")}">${k.meses.map((m) => `<span><em>${m.importe >= 0.5 ? Math.round(m.importe) : ""}</em><i style="height:${Math.max(0, m.importe) / top * 70}px"></i><small>${month(m.mes)[0].toUpperCase()}</small></span>`).join("")}</div>
      ${mine.length ? `<div class="box" style="margin-bottom:16px">${mine.map((p) => item(p, eur(p.importe))).join("")}</div>` : '<p class="soft" style="padding-bottom:14px">Nada en este periodo.</p>'}</details>`;
  };
  return `${top}<div class="cols climate" style="margin-top:22px"><div class="a"><p class="soft">Gastado</p><p class="hero">${num(d.gastado, 2)}<small class="soft">€</small></p>
    <p class="soft">${s(d.compras, "compra", "compras")}${d.media != null ? ` · ${eur(d.media)} de media` : ""}${d.cada_dias ? ` · una cada ${num(d.cada_dias)} días` : ""}</p>
    ${d.faltan.length ? `<h3 style="margin:28px 0 4px">Os puede faltar</h3><p class="soft" style="margin-bottom:12px">Lo que compráis cada cierto tiempo y ya toca. «Añadir» lo pasa a la lista de la Compra.</p><div class="box">${lack.map(need).join("")}</div>
      ${d.faltan.length > 6 ? `<button class="more" data-do="compra" data-key="faltan" data-value="${shop.faltan ? "" : "1"}">${shop.faltan ? "Ver menos" : `Ver los ${d.faltan.length}`}</button>` : ""}` : ""}
    ${d.subidas.length ? `<h3 style="margin:28px 0 4px">Ha subido</h3><p class="soft" style="margin-bottom:12px">Lo que compráis a menudo y este último mes ha costado más que nunca en 12 meses.</p><div class="box">${d.subidas.map(price).join("")}</div>` : ""}
    <h3 style="margin-top:28px">En qué se va</h3>${d.categorias.map(group).join("") || '<p class="soft">Aún no hay productos.</p>'}</div>
    <div class="b"><h3 style="margin-bottom:12px">Lo que más compráis</h3><div class="tabs" role="tablist" aria-label="Orden">${tab("orden", "veces", "Más veces")}${tab("orden", "importe", "Más gasto")}</div>
    ${rows.length ? `<div class="box" style="margin-top:14px">${rows.map((p) => item(p, shop.orden === "importe" ? eur(p.importe) : s(p.veces, "vez", "veces"))).join("")}</div>
      ${list.length > 12 ? `<button class="more" style="margin-top:12px" data-do="compra" data-key="todos" data-value="${shop.todos ? "" : "1"}">${shop.todos ? "Ver menos" : `Ver los ${list.length}`}</button>` : ""}` : '<p class="empty">Sin productos en este periodo.</p>'}
    ${notes ? `<p class="soft" style="margin-top:14px">${notes[0].toUpperCase()}${notes.slice(1)}.</p>` : ""}</div>
    <div class="c">${moved.length ? `<h3 style="margin-bottom:12px">Cambios de precio</h3><div class="box">${moved.map((p) => price({ ...p, al_mes: 0 })).join("")}</div>` : ""}
    <h3 style="margin-top:28px">Por año</h3><div class="plain">${d.anos.map((y) => `<div><span class="t soft">${y.ano}</span><b>${eur(y.total)}</b></div>`).join("") || '<p class="soft">Aún no hay tickets.</p>'}</div></div></div>`;
}

async function missing(path, clave) {
  const { faltan } = await api(path, { clave });
  Object.entries(cache).forEach(([k, c]) => { if (k.startsWith("/compra?") && c.data) c.data.faltan = faltan; });
  if (path.endsWith("saltar")) toast("No se avisa hasta que lo volváis a comprar");
  render();
}

// La ficha de un producto: su categoría, que se puede cambiar
function openProduct(name) {
  const d = cache[`/compra?periodo=${shop.periodo}`]?.data, p = d?.productos.find((x) => x.nombre === name);
  if (!p) return;
  open = {};
  $("#sheet").innerHTML = `${sheetHead(p.nombre, `${d.supers[p.super].nombre} · ${p.veces} ${p.veces === 1 ? "vez" : "veces"} · ${eur(p.importe)}`)}
    <div class="field"><span>Categoría</span>${chips(d.todas.map((k) => `<button class="chip" aria-pressed="${k.id === p.categoria}" data-do="categoria" data-nombre="${esc(p.nombre)}" data-id="${esc(k.id)}">${esc(k.nombre)}</button>`).join(""))}</div>`;
  if (!$("#sheet").open) $("#sheet").showModal();
}

// ---------- Clima ----------

function viewClimate() {
  const rooms = data.habitaciones.map((id) => data.entidades[id]).filter(Boolean), airs = every().filter((e) => e.tipo === "climate" && !e.solo_ver && !data.habitaciones.includes(e.id));
  const e = rooms.find((r) => r.id === heatRoom) || rooms[0], c = remote("/calefaccion", 180000);
  const sensors = every().filter((s) => s.tipo === "sensor" && ["temperature", "humidity", "carbon_dioxide", "pm25"].includes(s.clase) && s.disponible).sort((a, b) => (a.estancia || "~").localeCompare(b.estancia || "~"));
  const outside = (s) => /terraza|exterior|jard|outdoor/i.test(`${s.estancia} ${s.nombre} ${s.id}`);
  const list = (l) => l.length ? `<div class="box">${l.map((s) => `<button data-do="abrir" data-id="${esc(s.id)}">${svg(icon(s))}<span class="t">${esc(s.estancia || s.nombre)}<small>${esc(s.nombre)}</small></span><span class="n">${esc(status(s))}</span></button>`).join("")}</div>` : "";
  const name = (id) => data.entidades[id]?.nombre || id, room = c.data?.salas[e?.id], k = room?.curva;
  let html = "", tabs = "", side = "", below = "";
  if (e) {
    tabs = `<div class="rooms" role="tablist">${rooms.map((r) => `<button role="tab" aria-selected="${r === e}" data-do="sala" data-id="${esc(r.id)}">${esc(r.nombre)}<span>${deg(r.actual)}</span></button>`).join("")}</div>`;
    html = `<div style="display:flex;justify-content:space-between;align-items:center"><h3 class="${e.accion === "heating" ? "lead" : ""}">${svg("flame")}${!e.disponible ? "No disponible" : e.accion === "heating" ? "Calentando" : e.estado === "off" ? "Apagada" : "Sin pedir calor"}</h3><button class="more" data-do="abrir" data-id="${esc(e.id)}">Modos</button></div>
      ${e.disponible && e.consigna != null && !e.solo_ver ? `<div class="setpoint">${step(e, -1)}${deg(e.consigna)}${step(e, 1)}</div>` : ""}`;
    if (!c.data) html += waiting(c);
    else {
      const heat = [];
      k?.serie.forEach((s, i) => { if (s[2] > 0) heat.push([i * k.paso, Math.min((i + 1) * k.paso, k.ahora)]); });
      html += k ? `<h3 style="margin-top:26px">Hoy${k.vs_ayer?.hora != null ? `<span class="soft" style="font-weight:400;font-size:14.5px">${k.vs_ayer.hora ? `${k.vs_ayer.hora > 0 ? "+" : ""}${deg(k.vs_ayer.hora)} que` : "igual que"} ayer a esta hora</span>` : ""}</h3>
        ${chart("sala", { pts: k.serie.map((s, i) => [i * k.paso, s[0]]), target: k.serie.map((s, i) => [i * k.paso, s[1]]), old: k.ayer.map((v, i) => [i * k.paso, v]), heat, xMax: k.minutos_dia, xLabels: hours, unit: "°", tip: (q) => { const s = k.serie[q[0] / k.paso]; return `${clock(q[0])} · ${deg(q[1])}${s?.[1] != null ? ` · consigna ${deg(s[1])}` : ""}`; }, label: `Temperatura de hoy en ${e.nombre}` })}
        <div class="key"><span><i></i>Temperatura</span><span><i class="k2"></i>Consigna</span><span><i class="k3"></i>Ayer</span>${heat.length ? "<span>La franja de abajo: calentando</span>" : ""}</div>` : '<p class="empty" style="margin-top:16px">Sin historial de esta habitación.</p>';
      const mine = c.data.sesiones.filter((s) => s.pasos.some((x) => x.sala === e.id));
      let day = "";
      side = `<h3>${svg("flame")}Sesiones de calefacción</h3>${mine.length ? mine.slice(0, 12).map((s, n) => { const dn = dayName(s.desde), head = dn !== day ? `<p class="soft" style="margin-top:16px;font-weight:500">${dn}</p>` : ""; day = dn; const change = s.respuesta[e.id];
        return `${head}<details class="session" data-keep="sesion-${s.desde}" ${n ? "" : "open"}><summary><span><b style="font-size:19px">${time(s.desde)}–${s.en_curso ? "ahora" : time(s.hasta)}</b><br><span class="soft">Pidió calor primero: ${esc(name(s.primera))}</span></span><span class="lead">${s.minutos} min</span>${svg("chev", "chev")}</summary>
          <div class="plain">${s.pasos.map((x) => `<div><span class="soft" style="width:52px">${time(x.cuando)}</span><span class="t">${esc(name(x.sala))}</span><span><span class="lead" style="font-weight:500">${x.nivel}</span> <span class="soft">· ${x.minutos} min</span></span></div>`).join("")}</div>${change != null ? `<p class="soft" style="padding-bottom:14px">Cambio en ${esc(e.nombre)}: <b style="color:var(--ink)">${change > 0 ? "+" : ""}${num(change)} °C</b></p>` : ""}</details>`; }).join("") : '<p class="soft" style="margin-top:10px">Ni hoy ni ayer ha pedido calor.</p>'}`;
      below = `<h3 style="justify-content:space-between">Cambios de consigna<span class="soft" style="font-weight:400">${room.consignas.length}</span></h3><div class="plain">${room.consignas.slice(0, 15).map((x) => `<div><span class="t soft">${ago(x.cuando)}</span><b>${num(x.grados)} °C</b></div>`).join("") || '<p class="soft">Ninguno desde ayer.</p>'}</div>`;
    }
    const g = remote(`/energia?que=gas&periodo=mes&dia=${localDay(new Date())}`, 600000).data;
    if (g?.configurado && g.total != null) below += `<h3 style="margin:34px 0 12px">${svg("receipt")}Gas de este mes</h3><div class="box"><button data-do="energia" data-que="gas">${svg("flame")}<span class="t">${kwh(g.total)}<small>Estimado · ${num(g.horas)} h de caldera</small></span><span class="n">${eur(g.eur)}</span></button></div>`;
  }
  return `${tabs}<div class="cols climate"><div class="a">${html}</div><div class="b">${side}</div><div class="c">${below}${section("❄️", "Aire", airs.length ? `<div class="rows">${airs.map(climatePill).join("")}</div>` : "")}${section("🌡️", "Dentro", list(sensors.filter((s) => !outside(s))))}${section("🪴", "Fuera", list(sensors.filter(outside)))}</div></div>`;
}

// ---------- Seguridad ----------

function viewSecurity() {
  const list = doors(), by = (...k) => list.filter((e) => k.includes(e.tipo === "lock" ? "lock" : e.clase));
  const motion = every().filter((e) => !e.ajena && e.tipo === "binary_sensor" && ["motion", "occupancy", "presence"].includes(e.clase));
  const safety = every().filter((e) => !e.ajena && e.tipo === "binary_sensor" && ["moisture", "smoke", "gas"].includes(e.clase));
  const c = remote("/detecciones", 30000), events = c.data?.detecciones || [], days = {};
  events.slice(0, limit).forEach((x) => (days[dayName(x.cuando)] ||= []).push(x));
  const car = every().filter((e) => e.ajena || (e.estancia && plain(e.estancia) === "garaje" && ["cover", "lock"].includes(e.tipo)));
  return `<div class="cols security"><div class="a">${section("📹", "Cámaras", every().some((e) => e.tipo === "camera") ? `<div class="cams">${every().filter((e) => e.tipo === "camera").map(camera).join("")}</div>` : "")}</div>
    <div class="c">${section("🚪", "Puertas y ventanas", grid(by("lock", "door", "garage_door", "opening").map((e) => pill(e, true)).join("") + by("window").map((e) => pill(e, true)).join("")))}
    ${section("🚗", "Garaje y coche", grid(car.map((e) => pill(e)).join("")))}
    ${section("🔥", "Agua, humo y gas", grid(safety.map((e) => pill(e, true)).join("")))}</div>
    <div class="b">${section("🚶", "Detecciones", `${grid(motion.map((e) => pill(e, true)).join(""))}${!c.data ? waiting(c) : events.length ? Object.entries(days).map(([d, l]) => `<section class="card"><p style="font-weight:500">${d}</p><div class="line">${l.map((x) => { const e = data.entidades[x.id]; return e ? `<button data-do="abrir" data-id="${esc(x.id)}"><span class="dot ${["on", "unlocked", "open"].includes(x.estado) ? "on" : ""}"></span><b>${esc(e.nombre)}</b><span>${esc(status({ ...e, disponible: true, estado: x.estado }))}</span><small>${esc(e.estancia || "")}</small><small>${time(x.cuando)}</small></button>` : ""; }).join("")}</div></section>`).join("") + (events.length > limit ? '<button class="more" data-do="mas">Ver más</button>' : "") : '<p class="soft" style="margin-top:14px">Sin movimientos desde ayer.</p>'}`)}</div></div>`;
}

// ---------- Todo ----------

const lowBatteries = (all) => all.filter((e) => e.clase === "battery" && (domain(e.id) === "binary_sensor" ? e.estado === "on" : domain(e.id) === "sensor" && e.estado !== "" && Number(e.estado) <= 20));
const CATEGORIES = [
  ["automatizaciones", "Automatizaciones", "robot", (e, d) => d === "automation"], ["baterias", "Baterías", "battery", (e) => e.clase === "battery"], ["actualizaciones", "Actualizaciones", "update", (e, d) => d === "update"],
  ["personas", "Personas y móviles", "person", (e, d) => ["person", "device_tracker"].includes(d)], ["luces", "Luces", "bulb", (e, d) => d === "light"], ["interruptores", "Interruptores", "plug", (e, d) => ["switch", "input_boolean"].includes(d)],
  ["clima", "Clima", "heat", (e, d) => d === "climate"], ["puertas", "Persianas y cerraduras", "lock", (e, d) => ["cover", "lock", "alarm_control_panel"].includes(d)], ["multimedia", "Música y TV", "speaker", (e, d) => ["media_player", "remote"].includes(d)],
  ["escenas", "Escenas y botones", "tap", (e, d) => ["scene", "script", "button", "input_button"].includes(d)], ["energia", "Potencia y energía", "bolt", (e, d) => d === "sensor" && ["power", "energy", "current", "voltage", "power_factor", "apparent_power", "reactive_power"].includes(e.clase)], ["ambiente", "Temperatura y aire", "drop", (e, d) => d === "sensor" && ["temperature", "humidity", "carbon_dioxide", "pm25", "pm1", "pm10", "illuminance", "atmospheric_pressure", "pressure", "volatile_organic_compounds", "aqi", "sound_pressure"].includes(e.clase)],
  ["sensores", "Otros sensores", "chart", (e, d) => d === "sensor"], ["detectores", "Detectores y avisos", "walk", (e, d) => d === "binary_sensor"], ["ajustes", "Ajustes de aparatos", "tune", (e, d) => ["number", "select", "input_number", "input_select", "text", "time"].includes(d)],
  ["listas", "Listas y calendarios", "list", (e, d) => ["todo", "calendar"].includes(d)], ["otros", "Lo demás", "grid", () => true],
];
const categoryOf = (e) => CATEGORIES.find((c) => c[3](e, domain(e.id)))[0];

function anyRow(e) {
  const d = domain(e.id), toggles = ["automation", "switch", "light", "input_boolean"].includes(d) && !e.solo_ver && ["on", "off"].includes(e.estado);
  const sub = [d === "update" && e.estado === "on" && e.version ? `${e.version[0]} → ${e.version[1]}` : "", e.estancia || ""].filter(Boolean).join(" · ");
  const inner = `${svg(icon(e))}<span class="t">${esc(e.nombre)}${sub ? `<small>${esc(sub)}</small>` : ""}</span>`;
  return toggles ? `<div class="${e.estado === "on" ? "on" : ""}" style="padding-right:6px"><button data-do="ficha" data-id="${esc(e.id)}" style="display:flex;align-items:center;gap:13px;flex:1;min-width:0;min-height:44px">${inner}</button><button data-do="alternar-todo" data-id="${esc(e.id)}" class="switch" role="switch" aria-checked="${e.estado === "on"}" aria-label="${esc(e.nombre)}"></button></div>`
    : `<button data-do="ficha" data-id="${esc(e.id)}">${inner}<span class="n" style="font-weight:500">${["button", "scene", "script", "input_button"].includes(d) ? "" : esc(rawStatus(e).slice(0, 60))}</span></button>`;
}

function resultsAll() {
  const c = remote("/todo", 60000), all = c.data?.entidades, cat = route().arg;
  if (!all) return waiting(c);
  const words = plain(query).split(/\s+/).filter(Boolean);
  const n = {};
  all.forEach((e) => { const k = categoryOf(e); n[k] = (n[k] || 0) + 1; });
  if (!cat && !words.length) {
    return `<div class="grid cats" style="margin-top:16px">${CATEGORIES.filter((x) => n[x[0]]).map(([id, name, ic]) => `<button class="pill" data-go="todo/${id}">${svg(ic)}<span class="t"><b>${name}</b><small>${n[id]}</small></span></button>`).join("")}</div><p class="soft" style="margin-top:18px">${all.length} entidades en total. Está todo lo de Home Assistant.</p>`;
  }
  let found = all.filter((e) => (!cat || categoryOf(e) === cat) && words.every((w) => plain(`${e.nombre} ${e.id} ${e.estancia} ${e.aparato}`).includes(w)));
  if (cat === "actualizaciones") found = [...found].sort((a, b) => (b.estado === "on") - (a.estado === "on"));
  if (cat === "baterias") { const v = (e) => e.estado === "on" ? 0 : isNaN(parseFloat(e.estado)) ? 999 : +e.estado; found = [...found].sort((a, b) => v(a) - v(b)); }
  const list = `<p class="soft" style="margin:14px 0 10px">${found.length} ${found.length === 1 ? "resultado" : "resultados"}</p>${found.length ? `<div class="box">${found.slice(0, limit).map(anyRow).join("")}</div>` : ""}${found.length > limit ? '<button class="more" data-do="mas">Ver más</button>' : ""}`;
  // Con sitio, las categorías se quedan a la izquierda y se salta de una a otra
  return wide() ? `<div class="browse"><div class="menu">${CATEGORIES.filter((x) => n[x[0]]).map(([id, name, ic]) => `<button data-go="todo/${id}" ${id === cat ? 'aria-current="true"' : ""}>${svg(ic)}<span>${name}</span><small>${n[id]}</small></button>`).join("")}</div><div>${list}</div></div>` : list;
}

// ---------- Pintar ----------

const route = () => { const [tab, ...rest] = location.hash.slice(1).split("/"); return { tab: tab || "inicio", arg: rest.length ? decodeURIComponent(rest.join("/")) : null }; };

function render() {
  if (!data) return;
  if (pressing || dragging) { late = true; return; }
  late = false;
  offline();
  Object.entries(pending).forEach(([id, p]) => { if (data.entidades[id]) data.entidades[id].consigna = p.valor; });
  const { tab, arg } = route(), current = ["estancia", "compra"].includes(tab) ? "inicio" : tab, moved = shown !== location.hash || !$("#view").childElementCount;
  if (moved) limit = 60;
  $("#nav").innerHTML = TABS.map(([id, name, ic]) => `<button data-go="${id}" ${current === id ? 'aria-current="page"' : ""}>${svg(ic)}${name}</button>`).join("");
  const title = tab === "estancia" ? data.estancias.find((r) => r.id === arg)?.nombre || "Estancia" : tab === "compra" ? "La compra" : tab === "todo" && arg ? CATEGORIES.find((c) => c[0] === arg)?.[1] || "Todo" : TABS.find((t) => t[0] === tab)?.[1] || "";
  $("#bar").hidden = tab === "inicio";
  $("#bar").innerHTML = `<div>${arg || tab === "compra" ? `<button class="icon-btn" data-go="${current}" aria-label="Volver">${svg("back")}</button>` : ""}<h1>${esc(title)}</h1><button class="icon-btn" data-do="ajustes" aria-label="Ajustes">${svg("dots")}</button></div>`;
  $("#view").className = tab === "estancia" ? "room" : "";
  charts = {};
  const keep = new Map($$("#view details[data-keep]").map((d) => [d.dataset.keep, d.open])), scroll = $(".rooms")?.scrollLeft, top = scrollY;
  if (tab === "todo") {
    // El buscador no se repinta con cada cambio: se perdería lo que se está escribiendo
    if (moved || !$("#q")) {
      if (moved) query = "";
      $("#view").innerHTML = `<input class="search" id="q" type="search" placeholder="${arg ? "Buscar aquí" : "Buscar: batería, lavadora, Tesla…"}" aria-label="Buscar" value="${esc(query)}"><div id="results"></div>`;
    }
    $("#results").innerHTML = resultsAll();
  } else {
    // Las cámaras ya puestas se conservan, para que no parpadeen
    const old = new Map($$("#view [data-camera]").map((i) => [i.dataset.camera, i]));
    $("#view").innerHTML = tab === "estancia" ? viewRoom(arg) : tab === "clima" ? viewClimate() : tab === "energia" ? viewEnergy() : tab === "compra" ? viewShop() : tab === "seguridad" ? viewSecurity() : viewHome();
    $$("#view [data-camera]").forEach((i) => { const was = old.get(i.dataset.camera); if (was) i.replaceWith(was); });
    cameras();
  }
  fitCharts($("#view"));
  if (moved) { shown = location.hash; scrollTo(0, 0); }
  else { if (scrollY !== top) scrollTo(0, top); $$("#view details[data-keep]").forEach((d) => { if (keep.has(d.dataset.keep)) d.open = keep.get(d.dataset.keep); }); if (scroll) $(".rooms").scrollLeft = scroll; }
  $$("#view .lrow").forEach(near);
  if (open?.id && $("#sheet").open) drawSheet();
}

// Con el tirador justo encima del nombre o del número, se quita: se ve hasta dónde llega por el color
function near(row) {
  const v = row.querySelector("[data-slide] .v");
  if (!v) return;
  const name = document.createRange();
  name.selectNodeContents(row.querySelector("[data-slide] b"));
  const r = row.getBoundingClientRect(), at = r.left + parseFloat(row.style.getPropertyValue("--p")) / 100 * r.width;
  row.toggleAttribute("data-near", [v, name].some((x) => { const t = x.getBoundingClientRect(); return at > t.left - 10 && at < t.right + 10; }));
}

function cameras(again) {
  clearTimeout(cameraTimer);
  const list = $$("[data-camera]");
  if (!list.length) return;
  if (!document.hidden) list.filter((i) => again || !i.src).forEach((i) => { i.src = `${API}/camara/${url(i.dataset.camera)}?t=${Date.now()}`; });
  cameraTimer = setTimeout(() => cameras(true), 10000);
}

// ---------- Detalle ----------

const sheetHead = (title, sub) => `<header><div><h2 id="sheet-title">${esc(title)}</h2><p class="soft">${esc(sub)}</p></div><button class="icon-btn" style="background:var(--fill)" data-do="cerrar" aria-label="Cerrar">${svg("close")}</button></header>`;
const slider = (label, value, attrs, text, cls = "") => `<label class="field" style="display:block"><span>${label}<b>${text}</b></span><input type="range" class="${cls}" value="${value}" ${attrs}></label>`;
const btn = (act, text, extra = "") => `<button class="chip" data-do="orden" data-accion="${act}" ${extra}>${text}</button>`;
const chips = (html) => html ? `<div class="chips even">${html}</div>` : "";

function controls(e) {
  if (e.solo_ver) return ["sensor", "binary_sensor", "camera"].includes(e.tipo) ? "" : '<p class="soft" style="margin-top:14px">Es de solo ver: desde aquí no se maneja.</p>';
  if (!e.disponible) return "";
  if (["light", "switch", "automation", "input_boolean"].includes(e.tipo)) return `${chips(btn(e.encendida ? "apagar" : "encender", `${svg("power")}${e.tipo === "automation" ? (e.encendida ? "Desactivar" : "Activar") : e.encendida ? "Apagar" : "Encender"}`) + (e.tipo === "automation" ? btn("lanzar", `${svg("play")}Ejecutar ahora`, 'data-confirm="¿Ejecutar ahora esta automatización?"') : ""))}
    ${e.ultima ? `<p class="soft" style="margin-top:12px">Última vez: ${ago(e.ultima)}</p>` : ""}
    ${e.regulable ? slider("Brillo", e.encendida && e.brillo || 1, 'min="1" max="100" data-accion="brillo"', e.encendida && e.brillo ? `${e.brillo} %` : "Apagada") : ""}
    ${e.blancos ? slider("Blanco", e.kelvin || 3000, `min="${e.blancos[0]}" max="${e.blancos[1]}" step="50" data-accion="blanco"`, e.kelvin ? `${Math.round(e.kelvin)} K` : "", "white") : ""}
    ${e.color ? `<div class="field"><span>Color</span><div class="colors">${COLORS.map((c) => `<button data-do="color" data-rgb="${c}" style="background:rgb(${c})" aria-label="Color ${c.join(" ")}"></button>`).join("")}</div></div>` : ""}`;
  if (e.tipo === "cover") return `${chips(btn("abrir", "Abrir") + (e.puede_parar ? btn("parar", "Parar") : "") + btn("cerrar", "Cerrar"))}${e.puede_posicion ? slider("Abierto", e.posicion ?? 0, 'min="0" max="100" step="5" data-accion="posicion"', `${e.posicion ?? "–"} %`) : ""}`;
  if (e.tipo === "climate") return `${e.consigna != null ? `<div class="setpoint">${step(e, -1)}${deg(e.consigna)}${step(e, 1)}</div>` : ""}${chips(e.modos.map((m) => btn("modo", esc(m.nombre), `data-valor="${esc(m.id)}" aria-pressed="${m.id === e.estado}"`)).join(""))}${chips(e.presets.map((p) => btn("preset", esc(p.nombre), `data-valor="${esc(p.id)}" aria-pressed="${p.id === e.preset}"`)).join(""))}`;
  if (e.tipo === "media_player") return `${chips((e.puede.anterior ? btn("anterior", svg("prev"), 'aria-label="Anterior"') : "") + (e.puede.play ? btn("play", svg(e.estado === "playing" ? "pause" : "play"), `aria-label="${e.estado === "playing" ? "Pausar" : "Reproducir"}"`) : "") + (e.puede.siguiente ? btn("siguiente", svg("next"), 'aria-label="Siguiente"') : ""))}
    ${chips((e.puede.encender && ["off", "standby"].includes(e.estado) ? btn("encender", "Encender") : "") + (e.puede.apagar && !["off", "standby"].includes(e.estado) ? btn("apagar", "Apagar") : ""))}
    ${e.puede.volumen && e.volumen != null ? slider("Volumen", Math.round(e.volumen * 100), 'min="0" max="100" data-accion="volumen"', `${Math.round(e.volumen * 100)} %`) : ""}
    ${e.fuentes.length && e.estado !== "off" ? `<div class="field"><span>Fuente</span><div class="chips" style="margin:0">${e.fuentes.map((f) => btn("fuente", esc(f), `data-valor="${esc(f)}" aria-pressed="${f === e.fuente}"`)).join("")}</div></div>` : ""}`;
  if (["number", "input_number"].includes(e.tipo) && e.min != null && e.max != null) return slider("Valor", e.valor ?? e.min, `min="${e.min}" max="${e.max}" step="${e.paso}" data-accion="valor" data-unit="${esc(e.unidad || "")}"`, `${num(e.valor, 2)} ${esc(e.unidad || "")}`);
  if (["select", "input_select"].includes(e.tipo)) return `<div class="chips">${e.opciones.map((o) => btn("opcion", esc(STATES[o] || o), `data-valor="${esc(o)}" aria-pressed="${o === e.estado}"`)).join("")}</div>`;
  if (e.tipo === "scene") return chips(btn("activar", "Activar"));
  if (["button", "input_button", "script"].includes(e.tipo)) return chips(btn("pulsar", "Pulsar", `data-confirm="¿Pulsar «${esc(e.nombre)}»?"`));
  return "";
}

function historyHtml(h, e) {
  if (h.cambios) return h.cambios.length ? `<div class="plain">${h.cambios.map((c) => `<div><span class="t">${esc(status({ ...e, disponible: !["unavailable", "unknown"].includes(c.estado), estado: c.estado, encendida: c.estado === "on", brillo: null, posicion: null, titulo: null }) || STATES[c.estado] || c.estado)}</span><span class="soft">${ago(c.cuando)}</span></div>`).join("")}</div>` : '<p class="soft">Sin cambios en las últimas 24 h.</p>';
  const start = Date.now() - h.minutos * 60000, at = (m) => time(start + m * 60000);
  return `${chart("ficha", { pts: h.curva, xMax: h.minutos, xLabels: [[0, at(0)], [h.minutos / 2, at(h.minutos / 2)], [h.minutos * 0.94, "Ahora"]], tip: (p) => `${at(p[0])} · ${num(p[1], 2)} ${e.unidad || ""}`, label: `Últimas 24 horas, de ${num(h.min, 2)} a ${num(h.max, 2)}` })}<p class="key"><span>Mín. ${num(h.min, 2)}</span><span>Máx. ${num(h.max, 2)}</span></p>`;
}

function drawSheet() {
  const s = $("#sheet"), e = ent(open.id), scroll = s.scrollTop, inHome = !!data.entidades[open.id];
  if (!e) { s.close(); return; }
  const fav = data.favoritos.includes(e.id), was = s.querySelector("details")?.open, attrs = Object.entries(open.extra?.atributos || {});
  const oldCam = s.querySelector("[data-camera]");
  s.innerHTML = `${sheetHead(e.nombre, [e.estancia, status(e)].filter(Boolean).join(" · "))}
    ${e.tipo === "camera" ? `<div class="cam" style="margin-top:16px"><img alt="Imagen de ${esc(e.nombre)}" data-camera="${esc(e.id)}"></div>` : ""}${e.bateria != null ? `<p class="soft" style="margin-top:12px">Batería: ${num(e.bateria, 0)} %</p>` : ""}
    ${controls(e)}${open.extra?.pendientes ? `<div class="field"><span>Pendiente</span><div class="plain">${open.extra.pendientes.map((x) => `<div>${esc(x)}</div>`).join("") || '<p class="soft">Nada pendiente.</p>'}</div></div>` : ""}
    ${open.history ? `<div class="field"><span>Últimas 24 h</span>${historyHtml(open.history, e)}</div>` : ""}
    ${attrs.length ? `<details style="margin-top:14px" ${was ? "open" : ""}><summary class="more">Todos los datos ${svg("chev", "chev")}</summary><div class="plain" style="font-size:14.5px"><div><span class="soft t">Entidad</span><span style="overflow-wrap:anywhere">${esc(e.id)}</span></div>${attrs.map(([k, v]) => `<div><span class="soft t">${esc(k)}</span><span style="max-width:60%;overflow-wrap:anywhere">${esc(v)}</span></div>`).join("")}</div></details>` : ""}
    ${inHome ? `<div class="manage"><button data-do="favorito" data-on="${!fav}">${fav ? "★ Quitar de favoritos" : "☆ Añadir a favoritos"}</button><button data-do="ocultar">Ocultar</button></div>` : ""}`;
  if (oldCam) s.querySelector("[data-camera]")?.replaceWith(oldCam);
  fitCharts(s);
  s.querySelectorAll("input[type=range]").forEach(fill);
  s.scrollTop = scroll;
  if (e.tipo === "camera") cameras();
}

const fill = (i) => i.style.setProperty("--p", `${(i.value - i.min) / (i.max - i.min) * 100}%`);

async function details(mine) {
  try {
    const extra = await api(`/entidad/${url(mine.id)}`);
    if (open !== mine) return;
    mine.extra = extra;
    if (data && !$("#sheet").open) $("#sheet").showModal();
    render();
  } catch (e) { toast(e.message); }
}
async function openSheet(id) {
  const mine = open = { id };
  if (data.entidades[id]) { drawSheet(); if (!$("#sheet").open) $("#sheet").showModal(); }
  await details(mine);
  if (["scene", "button", "script", "camera"].includes(domain(id))) return;
  try { mine.history = await api(`/historial/${url(id)}`); } catch { return; }
  if (open === mine) render();
}

// ---------- La foto del avatar (docs/FOTOS.md) ----------
// Se encuadra aquí y se manda ya cuadrada: así no sale del móvil la foto entera ni dónde se hizo.

let crop = null;
const CROP = 512;
const whoAmI = () => users.find((u) => u.id === data.usuario);

function openCrop(file) {
  const img = new Image(), src = URL.createObjectURL(file);
  img.onerror = () => { URL.revokeObjectURL(src); toast("Esa foto no se puede abrir aquí"); };
  img.onload = () => {
    URL.revokeObjectURL(src);
    if (!data || !$("#sheet").open) return;
    crop = { img, zoom: 1, x: .5, y: img.naturalHeight > img.naturalWidth ? .4 : .5 };  // en un retrato, la cara va arriba
    $("#sheet").innerHTML = `${sheetHead("Encuadra tu foto", "Arrástrala para moverla")}
      <canvas id="crop" class="crop" width="${CROP}" height="${CROP}" role="img" aria-label="Así quedará tu avatar"></canvas>
      <label class="field" style="display:block"><span>Zoom</span><input type="range" id="crop-zoom" min="1" max="5" step="0.02" value="1"></label>
      <div class="chips even"><button class="chip" data-do="ajustes">Cancelar</button><button class="chip" aria-pressed="true" data-do="guardar-foto">Guardar</button></div>`;
    drawCrop();
  };
  img.src = src;
}

function drawCrop() {
  const { img, zoom } = crop, side = Math.min(img.naturalWidth, img.naturalHeight) / zoom;
  const inside = (v, size) => Math.max(side / 2 / size, Math.min(1 - side / 2 / size, v));
  crop.x = inside(crop.x, img.naturalWidth);
  crop.y = inside(crop.y, img.naturalHeight);
  const g = $("#crop").getContext("2d");
  g.fillStyle = "#fff";  // un PNG con transparencia
  g.fillRect(0, 0, CROP, CROP);
  g.drawImage(img, crop.x * img.naturalWidth - side / 2, crop.y * img.naturalHeight - side / 2, side, side, 0, 0, CROP, CROP);
  fill($("#crop-zoom"));
}

$("#sheet").addEventListener("pointerdown", (e) => { if (e.target.id === "crop") { e.target.setPointerCapture(e.pointerId); crop.from = { id: e.pointerId, x: e.clientX, y: e.clientY }; } });
$("#sheet").addEventListener("pointermove", (e) => {
  if (e.target.id !== "crop" || crop?.from?.id !== e.pointerId) return;
  const { img, zoom, from } = crop, scale = Math.min(img.naturalWidth, img.naturalHeight) / zoom / e.target.clientWidth;
  crop.x -= (e.clientX - from.x) * scale / img.naturalWidth;
  crop.y -= (e.clientY - from.y) * scale / img.naturalHeight;
  from.x = e.clientX;
  from.y = e.clientY;
  drawCrop();
});
["pointerup", "pointercancel"].forEach((t) => $("#sheet").addEventListener(t, () => { if (crop) crop.from = null; }));

async function savePhoto(b) {
  b.disabled = true;
  try {
    const blob = await new Promise((ok) => $("#crop").toBlob(ok, "image/jpeg", .9));
    whoAmI().foto = (await api("/foto", blob)).foto;
    render();
    openSettings();
    toast("Foto guardada. En la tablet sale en un minuto");
  } finally { b.disabled = false; }
}

function openSettings() {
  open = {};
  crop = null;
  const me = whoAmI();
  $("#sheet").innerHTML = `${sheetHead("Ajustes", me?.nombre || data.usuario)}
    ${me ? `<div class="field"><span>Tu foto</span><div class="my-photo"><span class="face" style="${faceStyle(me)}">${faceText(me)}</span>
      <label class="chip">${me.foto ? "Cambiar" : "Elegir foto"}<input type="file" id="photo-file" accept="image/*"></label>${me.foto ? '<button class="chip" data-do="quitar-foto">Quitar</button>' : ""}</div></div>` : ""}
    <div class="field"><span>Ocultos</span>${data.ocultos.length ? `<div class="box">${data.ocultos.map((o) => `<div><span class="t">${esc(o.nombre)}<small>${esc(o.id)}</small></span><button class="more" data-do="mostrar" data-id="${esc(o.id)}">Mostrar</button></div>`).join("")}</div>` : '<p class="soft">No has ocultado nada. Se hace desde la ficha de cada dispositivo y vale para los dos.</p>'}</div>
    ${chips('<a class="chip" style="color:inherit;text-decoration:none" href="/">Panel de cocina</a><button class="chip" data-do="salir">Cerrar sesión</button>')}`;
  if (!$("#sheet").open) $("#sheet").showModal();
}

// ---------- Tocar ----------

async function send(id, accion, extra = {}) {
  let ok = false;
  try { await api("/orden", { entidad: id, accion, ...extra }); ok = true; }
  catch (e) {
    if (e.status === 400 && accion === "apagar" && /en marcha/.test(e.message)) {
      if (confirm("El aire está en marcha. ¿Cortar la corriente de todas formas?")) return send(id, accion, { ...extra, forzar: true });
    } else toast(e.message);
    load();  // la orden no se ha hecho: se vuelve a lo que diga la casa
  }
  if (!data?.entidades[id] || !ok) {  // lo que no está en las estancias no llega por los cambios al momento: se vuelve a pedir
    setTimeout(() => { if (cache["/todo"]) cache["/todo"].at = 0; if (open?.id === id) details(open); else render(); }, 600);
  }
  return ok;
}

// La consigna se manda cuando se deja de tocar + o −, no en cada toque. El valor pendiente va aparte: si mientras tanto
// llega un cambio de la casa, trae todavía la consigna de antes
const pending = {};
function degrees(e, dir) {
  const valor = Math.min(e.max ?? 30, Math.max(e.min ?? 7, (pending[e.id]?.valor ?? e.consigna) + dir * e.paso));
  e.consigna = valor;
  clearTimeout(pending[e.id]?.timer);
  pending[e.id] = { valor, timer: setTimeout(() => { delete pending[e.id]; send(e.id, "consigna", { valor }); }, 700) };
  render();
}

const ACTIONS = {
  abrir: (b) => openSheet(b.dataset.id), ficha: (b) => openSheet(b.dataset.id), cerrar: () => $("#sheet").close(), ajustes: openSettings,
  alternar: (b) => { const e = ent(b.dataset.id), on = !e.encendida; e.encendida = on; render(); return send(e.id, on ? "encender" : "apagar"); },
  "alternar-todo": (b) => { const e = cache["/todo"].data.entidades.find((x) => x.id === b.dataset.id), on = e.estado !== "on"; e.estado = on ? "on" : "off"; render(); return send(e.id, on ? "encender" : "apagar"); },
  escena: async (b) => { const n = ent(b.dataset.id).nombre; if (await send(b.dataset.id, "activar")) toast(`Escena «${n}»`); },
  play: (b) => send(b.dataset.id, "play"),
  grados: (b) => degrees(ent(b.dataset.id), +b.dataset.dir),
  orden: async (b) => { if (b.dataset.confirm && !confirm(b.dataset.confirm)) return; const ok = await send(open.id, b.dataset.accion, b.dataset.valor === undefined ? {} : { valor: b.dataset.valor }); if (ok && ["pulsar", "lanzar", "activar"].includes(b.dataset.accion)) toast("Hecho"); },
  color: (b) => send(open.id, "color", { rgb: b.dataset.rgb.split(",").map(Number) }),
  "apagar-todo": async () => { if (confirm("¿Apagar todas las luces de la casa?")) await api("/apagar-luces", {}); },
  "apagar-estancia": (b) => api("/apagar-luces", { estancia: b.dataset.id }),
  favorito: async (b) => { await api("/favorito", { entidad: open.id, puesto: b.dataset.on === "true" }); await load(); },
  ocultar: async () => { const id = open.id; await api("/ocultar", { entidad: id, puesto: true }); $("#sheet").close(); toast("Oculto. Se recupera en Ajustes"); await load(); },
  mostrar: async (b) => { await api("/ocultar", { entidad: b.dataset.id, puesto: false }); $("#sheet").close(); await load(); },
  "guardar-foto": savePhoto,
  "quitar-foto": async () => { await api("/foto/quitar", {}); whoAmI().foto = null; render(); openSettings(); },
  salir: async () => { await api("/salir", {}); showLogin(); },
  sala: (b) => { heatRoom = b.dataset.id; render(); },
  producto: (b) => openProduct(b.dataset.nombre),
  categoria: async (b) => {
    await api("/compra/categoria", { producto: b.dataset.nombre, categoria: b.dataset.id });
    Object.keys(cache).filter((k) => k.startsWith("/compra?")).forEach((k) => { cache[k].at = 0; });
    $("#sheet").close(); toast(`${b.dataset.nombre}: ${b.textContent}`); render();
  },
  pasar: (b) => missing("/compra/pasar", b.dataset.clave),
  saltar: (b) => missing("/compra/saltar", b.dataset.clave),
  compra: (b) => { shop[b.dataset.key] = b.dataset.value; render(); },
  energia: (b) => { energy.que = b.dataset.que; if (route().tab !== "energia") { energy.periodo = "mes"; energy.dia = null; location.hash = "energia"; } else render(); },
  mover: (b) => { moveDay(+b.dataset.dir); render(); },
  mas: () => { limit += 100; render(); },
};

// Mantener pulsado abre la ficha; arrastrar en una luz o en el estor lo regula
let press = null, swallow = false;
document.addEventListener("pointerdown", (e) => {
  pressing = true;
  swallow = false;
  const b = e.target.closest("[data-slide], [data-hold]");
  if (!b || e.button) return;
  press = { b, x: e.clientX, y: e.clientY, timer: setTimeout(() => { if (press && !dragging) { swallow = true; pressing = false; openSheet(b.dataset.id); press = null; } }, 550) };
});
document.addEventListener("pointermove", (e) => {
  if (!press) return;
  const dx = e.clientX - press.x, dy = e.clientY - press.y, row = press.b.closest(".lrow");
  if (!dragging && Math.hypot(dx, dy) > 8) {
    clearTimeout(press.timer);
    if (!press.b.dataset.slide || Math.abs(dy) > Math.abs(dx)) { press = null; return; }
    dragging = true;
    press.b.setPointerCapture(e.pointerId);
  }
  if (dragging && row) {
    const r = row.getBoundingClientRect();
    press.value = Math.max(0, Math.min(100, Math.round((e.clientX - r.left) / r.width * 100)));
    row.style.setProperty("--p", `${press.value}%`);
    row.toggleAttribute("data-zero", !press.value);
    row.querySelector(".v").textContent = `${press.value} %`;
    near(row);
  }
});
function release(e) {
  clearTimeout(press?.timer);
  if (dragging && press) {
    const x = ent(press.b.dataset.id), v = press.value;
    swallow = true;
    if (x && v !== undefined && e.type === "pointerup") {
      if (press.b.dataset.slide === "posicion") { x.posicion = v; send(x.id, "posicion", { valor: v }); }
      else { x.encendida = v > 0; x.brillo = v || null; send(x.id, v ? "brillo" : "apagar", v ? { valor: v } : {}); }
    }
    late = true;
  }
  press = null;
  dragging = pressing = false;
  setTimeout(() => { if (late) render(); }, 60);  // después del «click», para no quitarle el botón de debajo
}
document.addEventListener("pointerup", release);
document.addEventListener("pointercancel", release);
// Con ratón, el botón derecho hace lo mismo que mantener pulsado
let byMouse = false;
document.addEventListener("pointerdown", (e) => { byMouse = e.pointerType === "mouse"; if (e.button) pressing = false; });
document.addEventListener("contextmenu", (e) => { const b = e.target.closest("[data-hold], [data-slide]"); if (!b) return; e.preventDefault(); if (byMouse) openSheet(b.dataset.id); });
// Al girar el iPad, partir la pantalla o cambiar la ventana de tamaño
let sizeTimer;
addEventListener("resize", () => { clearTimeout(sizeTimer); sizeTimer = setTimeout(render, 120); });

document.addEventListener("click", async (ev) => {
  if (swallow) { swallow = false; ev.preventDefault(); return; }
  if (ev.target === $("#sheet")) { $("#sheet").close(); return; }
  const go = ev.target.closest("[data-go]"), b = ev.target.closest("[data-do]");
  if (go) location.hash = go.dataset.go;
  else if (b) { try { await ACTIONS[b.dataset.do](b); } catch (e) { toast(e.message); } }
});
document.addEventListener("input", (e) => {
  if (e.target.id === "crop-zoom") { crop.zoom = +e.target.value; drawCrop(); return; }
  if (e.target.id === "q") { query = e.target.value; limit = 60; $("#results").innerHTML = resultsAll(); }
  if (e.target.type === "range") {
    dragging = true;
    fill(e.target);
    const { accion, unit } = e.target.dataset, text = e.target.closest("label").querySelector("b");
    text.textContent = accion === "valor" ? `${num(+e.target.value, 2)} ${unit}` : accion === "blanco" ? `${e.target.value} K` : `${e.target.value} %`;
  }
});
document.addEventListener("change", (e) => {
  if (e.target.id === "photo-file") { if (e.target.files[0]) openCrop(e.target.files[0]); return; }
  if (e.target.id === "periodo") { energy.periodo = e.target.value; pressing = false; render(); return; }
  if (e.target.type !== "range" || !open?.id) return;
  const { accion } = e.target.dataset, v = +e.target.value, x = ent(open.id);
  dragging = false;
  if (accion === "brillo") { x.brillo = v; x.encendida = true; } else if (accion === "posicion") x.posicion = v; else if (accion === "volumen") x.volumen = v / 100; else if (accion === "valor") x.valor = v; else x.kelvin = v;
  send(open.id, accion, { valor: accion === "volumen" ? v / 100 : v });
});
$("#sheet").addEventListener("close", () => { open = crop = null; dragging = pressing = false; });
addEventListener("hashchange", () => { pressing = false; render(); });

(async () => {
  try { users = (await (await fetch("/api/usuarios")).json()).usuarios; } catch { /* load() lo cuenta */ }
  load();
})();
