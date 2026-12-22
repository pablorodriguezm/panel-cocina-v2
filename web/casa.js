// Casa completa (/casa): todo Home Assistant por estancias (docs/CASA-COMPLETA.md). El móvil solo habla con el panel.
"use strict";

const API = "/api/hogar-completo";
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const deg = (n) => n == null ? "–" : `${n.toLocaleString("es-ES", { maximumFractionDigits: 1 })}°`;
const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* navegación privada */ } } };

let data = null, users = [], source = null, open = null, dragging = false, everything = null, query = "", toastTimer, cameraTimer;

const ICONS = {
  inicio: '<path d="M3 11l9-7 9 7v9H3z"/><path d="M10 20v-6h4v6"/>',
  estancias: '<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="8" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/><rect x="13" y="13" width="8" height="8" rx="2"/>',
  clima: '<path d="M10 14V5a2 2 0 1 1 4 0v9a4 4 0 1 1-4 0z"/><path d="M12 9v8"/>',
  todo: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
};
const TABS = [["inicio", "Inicio"], ["estancias", "Estancias"], ["clima", "Clima"], ["todo", "Todo"]];
const COLORS = [[255, 147, 41], [255, 214, 170], [255, 255, 255], [255, 80, 60], [255, 90, 170], [150, 90, 255], [50, 110, 255], [40, 210, 190], [70, 210, 80], [255, 210, 40]];
const STATES = { on: "Encendido", off: "Apagado", open: "Abierto", closed: "Cerrado", opening: "Abriendo", closing: "Cerrando",
  locked: "Cerrada", unlocked: "Abierta", locking: "Cerrando", unlocking: "Abriendo", jammed: "Atascada", playing: "Sonando",
  paused: "En pausa", idle: "Inactivo", standby: "En espera", unavailable: "No disponible", unknown: "Sin datos", home: "En casa", not_home: "Fuera" };
const BINARY = { door: ["Abierta", "Cerrada", "🚪"], window: ["Abierta", "Cerrada", "🪟"], opening: ["Abierto", "Cerrado", "🚪"], garage_door: ["Abierta", "Cerrada", "🚗"],
  motion: ["Movimiento", "Sin movimiento", "🚶"], occupancy: ["Hay alguien", "Nadie", "🚶"], presence: ["Hay alguien", "Nadie", "🚶"],
  moisture: ["¡Agua!", "Seco", "💧"], smoke: ["¡Humo!", "Sin humo", "🔥"], gas: ["¡Gas!", "Sin gas", "🔥"] };
const SENSOR_ICON = { temperature: "🌡️", humidity: "💧", carbon_dioxide: "🌬️", pm25: "🌫️", illuminance: "☀️" };

// ---------- Hablar con el servidor ----------

async function api(path, body) {
  const res = await fetch(API + path, body === undefined ? { cache: "no-store" }
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const out = await res.json().catch(() => ({}));
  if (res.status === 401 && path !== "/entrar") { showLogin(); }
  if (!res.ok) throw Object.assign(new Error(typeof out.detail === "string" ? out.detail : "El panel no contesta"), { status: res.status });
  return out;
}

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
  if ($("#sheet").open) $("#sheet").close();
  $("#app").hidden = true;
  $("#login").hidden = false;
  $("#login-error").textContent = problem || "";
  try { users = (await (await fetch("/api/usuarios")).json()).usuarios; } catch { $("#login-error").textContent = "El panel no contesta"; return; }
  $("#people").innerHTML = users.map((u) => `<button type="button" class="person" data-user="${esc(u.id)}" aria-pressed="false" style="--c:${esc(u.color)}"><span class="face">${esc(u.nombre[0])}</span>${esc(u.nombre)}</button>`).join("");
  const last = store.get("casaUsuario");
  if (users.some((u) => u.id === last)) pick(last);
}

function pick(id) {
  $("#login-user").value = id;
  document.querySelectorAll(".person").forEach((b) => b.setAttribute("aria-pressed", b.dataset.user === id));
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

const ent = (id) => data.entidades[id];
const ofType = (ids, ...types) => ids.map(ent).filter((e) => e && types.includes(e.tipo));
const lightsOn = (ids) => ofType(ids, "light").filter((e) => e.encendida && !e.grupo);
const active = (e) => e.disponible && (e.tipo === "climate" ? ["heating", "cooling"].includes(e.accion) : e.tipo === "cover" ? false
  : e.encendida || e.estado === "playing" || (e.tipo === "binary_sensor" && e.estado === "on") || e.estado === "unlocked");

function icon(e) {
  if (e.tipo === "binary_sensor") return BINARY[e.clase]?.[2] || "•";
  if (e.tipo === "sensor") return SENSOR_ICON[e.clase] || "📈";
  if (e.tipo === "switch") return /ventil/i.test(e.nombre) ? "🌀" : e.corriente_aire ? "❄️" : "🔌";
  if (e.tipo === "media_player") return /tv|tele|qled|samsung/i.test(e.nombre) ? "📺" : "🔊";
  return { light: "💡", cover: "🪟", climate: "🌡️", scene: "✨", lock: e.estado === "locked" ? "🔒" : "🔓", alarm_control_panel: "🛡️", camera: "📷" }[e.tipo] || "•";
}

function status(e) {
  if (!e.disponible) return "No disponible";
  if (e.tipo === "light") return e.encendida ? (e.brillo ? `Encendida · ${e.brillo} %` : "Encendida") : "Apagada";
  if (e.tipo === "cover" && e.posicion != null) return e.posicion === 0 ? "Cerrado" : e.posicion === 100 ? "Abierto" : `Abierto al ${e.posicion} %`;
  if (e.tipo === "climate") return `${deg(e.actual)}${e.estado === "off" ? " · Apagado" : e.consigna != null ? ` → ${deg(e.consigna)}` : ""}`;
  if (e.tipo === "media_player" && e.titulo && ["playing", "paused"].includes(e.estado)) return [e.titulo, e.artista].filter(Boolean).join(" · ");
  if (e.tipo === "binary_sensor") return BINARY[e.clase]?.[e.estado === "on" ? 0 : 1] || STATES[e.estado] || e.estado;
  if (e.tipo === "sensor") return e.valor == null ? e.estado : `${e.valor.toLocaleString("es-ES", { maximumFractionDigits: 1 })} ${e.unidad || ""}`;
  return STATES[e.estado] || e.estado;
}

function tile(e, withRoom) {
  const toggles = ["light", "switch"].includes(e.tipo) && !e.solo_ver && e.disponible;
  const scene = e.tipo === "scene";
  return `<div class="tile ${active(e) ? "on" : ""} ${e.disponible ? "" : "off-line"}">
    <button class="tile-main" data-do="${toggles ? "alternar" : scene ? "escena" : "abrir"}" data-id="${esc(e.id)}" ${toggles ? `aria-pressed="${!!e.encendida}"` : ""}>
      <span class="emoji" aria-hidden="true">${icon(e)}</span>
      <span><b>${esc(e.nombre)}</b><small>${esc(scene ? "Escena" : status(e))}${withRoom && e.estancia && !e.nombre.includes(e.estancia) ? `<br>${esc(e.estancia)}` : ""}</small></span>
    </button>${toggles || scene ? `<button class="tile-more" data-do="abrir" data-id="${esc(e.id)}" aria-label="Más de ${esc(e.nombre)}">⋯</button>` : ""}</div>`;
}

function climateRow(e) {
  const can = e.disponible && !e.solo_ver && e.consigna != null && e.estado !== "off";
  const step = (dir, sign) => `<button class="round" data-do="grados" data-dir="${dir}" data-id="${esc(e.id)}" aria-label="${dir > 0 ? "Subir" : "Bajar"} ${esc(e.nombre)}">${sign}</button>`;
  return `<div class="row"><button class="grow" style="text-align:left;min-height:44px" data-do="abrir" data-id="${esc(e.id)}"><b>${esc(e.nombre)}</b>
    <small class="${e.accion === "heating" ? "heat" : e.accion === "cooling" ? "cool" : ""}">${!e.disponible ? "No disponible" : e.accion === "heating" ? `${deg(e.actual)} · calentando` : e.accion === "cooling" ? `${deg(e.actual)} · enfriando` : `${deg(e.actual)}${e.estado === "off" ? " · Apagado" : ""}`}</small></button>
    ${can ? `${step(-1, "−")}<span class="big">${deg(e.consigna)}</span>${step(1, "+")}` : ""}</div>`;
}

function mediaRow(e) {
  const live = ["playing", "paused"].includes(e.estado);
  return `<div class="row">${e.caratula && live ? `<img class="art" alt="" src="${API}/caratula/${encodeURIComponent(e.id)}?v=${e.caratula}">` : `<span class="emoji" aria-hidden="true">${icon(e)}</span>`}
    <button class="grow" style="text-align:left;min-height:44px" data-do="abrir" data-id="${esc(e.id)}"><b>${esc(e.nombre)}</b><small>${esc(status(e))}</small></button>
    ${live && e.puede.play && !e.solo_ver ? `<button class="round" data-do="play" data-id="${esc(e.id)}" aria-label="${e.estado === "playing" ? "Pausar" : "Reproducir"} ${esc(e.nombre)}">${e.estado === "playing" ? "⏸︎" : "▶︎"}</button>` : ""}</div>`;
}

function roomInfo(r) {
  const temp = ofType(r.entidades, "climate").find((e) => e.actual != null && !e.solo_ver)?.actual
    ?? ofType(r.entidades, "sensor").find((e) => e.clase === "temperature" && e.valor != null)?.valor;
  const on = lightsOn(r.entidades).length || ofType(r.entidades, "light").filter((e) => e.encendida).length;
  return { temp, on, text: [on ? `${on} ${on === 1 ? "luz encendida" : "luces encendidas"}` : "", ofType(r.entidades, "media_player").some((e) => e.estado === "playing") ? "Sonando" : "", !on && ofType(r.entidades, "light").length ? "Luces apagadas" : ""].filter(Boolean).join(" · ") };
}

const roomRow = (r) => {
  const i = roomInfo(r);
  return `<button class="row" data-go="estancia/${encodeURIComponent(r.id)}"><span class="emoji" aria-hidden="true">${esc(r.icono)}</span>
    <span class="grow"><b>${esc(r.nombre)}</b><small>${esc(i.text)}</small></span>${i.temp != null ? `<span class="big">${deg(i.temp)}</span>` : ""}</button>`;
};

// ---------- Vistas ----------

const block = (title, inner, cls = "") => inner ? `<h2>${title}</h2><div class="grid ${cls}">${inner}</div>` : "";

function viewHome() {
  const all = Object.values(data.entidades), me = users.find((u) => u.id === data.usuario);
  const on = lightsOn(Object.keys(data.entidades)).length || all.filter((e) => e.tipo === "light" && e.encendida).length;
  const locks = all.filter((e) => e.tipo === "lock");
  const opened = locks.filter((e) => e.estado !== "locked");  // también las que no dan datos: no se sabe si están cerradas
  const alarms = all.filter((e) => e.tipo === "binary_sensor" && ["moisture", "smoke", "gas"].includes(e.clase) && e.estado === "on");
  const hour = new Date().getHours();
  return `<header><h1>${hour < 6 || hour >= 21 ? "Buenas noches" : hour < 14 ? "Buenos días" : "Buenas tardes"}</h1>
      <button class="face" style="--c:${esc(me?.color || "#6E6358")}" data-do="ajustes" aria-label="Ajustes">${esc((me?.nombre || data.usuario)[0].toUpperCase())}</button></header>
    <div class="chips">${alarms.map((e) => `<button class="chip on" data-do="abrir" data-id="${esc(e.id)}">⚠️ ${esc(e.nombre)}: ${esc(status(e))}</button>`).join("")}
      ${on ? `<button class="chip on" data-do="apagar-todo">💡 ${on} ${on === 1 ? "luz encendida" : "luces encendidas"}</button>` : '<span class="chip">💡 Luces apagadas</span>'}
      ${opened.length ? opened.map((e) => `<button class="chip on" data-do="abrir" data-id="${esc(e.id)}">${e.disponible ? "🔓" : "❔"} ${esc(e.nombre)}: ${esc(status(e).toLowerCase())}</button>`).join("") : locks.length ? '<span class="chip">🔒 Todo cerrado</span>' : ""}</div>
    <h2>Favoritos</h2>${data.favoritos.length ? `<div class="grid">${data.favoritos.map(ent).filter(Boolean).map((e) => tile(e, true)).join("")}</div>`
      : '<p class="empty">Abre un dispositivo y toca «Añadir a favoritos» para tenerlo aquí.</p>'}
    ${block("Sonando", all.filter((e) => e.tipo === "media_player" && e.estado === "playing").map(mediaRow).join(""), "wide")}
    ${block("Estancias", data.estancias.map(roomRow).join(""), "wide")}`;
}

function viewRoom(id) {
  const r = data.estancias.find((x) => x.id === id);
  if (!r) return `<button class="back" data-go="estancias">‹ Estancias</button><p class="empty">Esa estancia ya no está.</p>`;
  const pickT = (...t) => ofType(r.entidades, ...t), i = roomInfo(r);
  return `<button class="back" data-go="estancias">‹ Estancias</button><header><h1>${esc(r.icono)} ${esc(r.nombre)}</h1>${i.temp != null ? `<span class="big">${deg(i.temp)}</span>` : ""}</header>
    ${i.on ? `<div class="chips"><button class="chip on" data-do="apagar-estancia" data-id="${esc(r.id)}">💡 Apagar las luces</button></div>` : ""}
    ${pickT("camera").map((e) => `<h2>${esc(e.nombre)}</h2><img class="camera" alt="${esc(e.nombre)}" data-camera="${esc(e.id)}">`).join("")}
    ${block("Luces", pickT("light").map((e) => tile(e)).join(""))}
    ${pickT("scene").length ? `<h2>Escenas</h2><div class="chips">${pickT("scene").map((e) => `<button class="chip" data-do="escena" data-id="${esc(e.id)}">${esc(e.nombre)}</button>`).join("")}</div>` : ""}
    ${block("Persianas", pickT("cover").map((e) => tile(e)).join(""))}
    ${block("Clima", pickT("climate").map(climateRow).join(""), "wide")}
    ${block("Música y TV", pickT("media_player").map(mediaRow).join(""), "wide")}
    ${block("Enchufes", pickT("switch").map((e) => tile(e)).join(""))}
    ${block("Estado", pickT("lock", "alarm_control_panel", "binary_sensor", "sensor").map((e) => tile(e)).join(""))}`;
}

function viewClimate() {
  const all = Object.values(data.entidades), by = (a, b) => (a.estancia || "~").localeCompare(b.estancia || "~");
  const outside = /terraza|exterior|jard/i;
  const sensors = all.filter((e) => e.tipo === "sensor" && ["temperature", "humidity", "carbon_dioxide"].includes(e.clase) && e.disponible).sort(by);
  const rows = (list) => list.map((e) => `<button class="row" data-do="abrir" data-id="${esc(e.id)}"><span class="emoji" aria-hidden="true">${icon(e)}</span><span class="grow"><b>${esc(e.estancia || e.nombre)}</b><small>${esc(e.nombre)}</small></span><span class="big">${esc(status(e))}</span></button>`).join("");
  return `<h1>Clima</h1>${block("Calefacción y aire", all.filter((e) => e.tipo === "climate" && !e.solo_ver).sort(by).map(climateRow).join(""), "wide")}
    ${block("Dentro", rows(sensors.filter((e) => !outside.test(`${e.estancia} ${e.nombre}`))), "wide")}
    ${block("Fuera", rows(sensors.filter((e) => outside.test(`${e.estancia} ${e.nombre}`))), "wide")}`;
}

function resultsAll() {
  if (!everything) return '<p class="empty">Cargando…</p>';
  const plain = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const words = plain(query).split(/\s+/).filter(Boolean);
  const found = everything.filter((e) => { const t = plain(`${e.nombre} ${e.id} ${e.estancia}`); return words.every((w) => t.includes(w)); });
  return `<p class="soft" style="margin-top:12px">${found.length} de ${everything.length} entidades${found.length > 80 ? " · se ven las 80 primeras" : ""}</p>
    <div class="list">${found.slice(0, 80).map((e) => `<button data-do="historial" data-id="${esc(e.id)}"><span>${esc(e.nombre)}<small>${esc(e.id)}${e.estancia ? ` · ${esc(e.estancia)}` : ""}</small></span><b>${esc(String(STATES[e.estado] || e.estado).slice(0, 40))} ${esc(e.unidad || "")}</b></button>`).join("")}</div>`;
}

async function loadEverything() {
  try { everything = (await api("/todo")).entidades; } catch (e) { toast(e.message); return; }
  if ($("#results")) $("#results").innerHTML = resultsAll();
}

const route = () => { const [tab, ...rest] = location.hash.slice(1).split("/"); return { tab: tab || "inicio", arg: rest.length ? decodeURIComponent(rest.join("/")) : null }; };
let shown = "";

function render() {
  if (!data || dragging) return;
  offline();
  Object.entries(pending).forEach(([id, p]) => { if (ent(id)) ent(id).consigna = p.valor; });
  const { tab, arg } = route(), current = tab === "estancia" ? "estancias" : tab, moved = shown !== location.hash;
  $("#nav").innerHTML = TABS.map(([id, name]) => `<button data-go="${id}" ${current === id ? 'aria-current="page"' : ""}><svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[id]}</svg>${name}</button>`).join("");
  if (tab === "todo") {
    // El buscador no se repinta con cada cambio: se perdería lo que se está escribiendo
    if (moved || !$("#q")) {
      $("#view").innerHTML = `<h1>Todo</h1><p class="soft" style="margin:4px 0 14px">Todo lo que sabe Home Assistant, para consultarlo.</p>
        <input class="search" id="q" type="search" placeholder="Buscar: batería, lavadora, Tesla…" aria-label="Buscar" value="${esc(query)}"><div id="results">${resultsAll()}</div>`;
      loadEverything();
    }
  } else {
    // Las cámaras ya puestas se conservan, para que no parpadeen
    const old = new Map([...document.querySelectorAll("[data-camera]")].map((i) => [i.dataset.camera, i]));
    $("#view").innerHTML = tab === "estancia" ? viewRoom(arg) : tab === "clima" ? viewClimate()
      : tab === "estancias" ? `<h1>Estancias</h1><div class="grid wide" style="margin-top:16px">${data.estancias.map(roomRow).join("")}</div>` : viewHome();
    document.querySelectorAll("[data-camera]").forEach((i) => { const was = old.get(i.dataset.camera); if (was) i.replaceWith(was); });
    cameras();
  }
  if (moved) { shown = location.hash; scrollTo(0, 0); }
  if (open && $("#sheet").open && !open.fixed) drawSheet();
}

function cameras(again) {
  clearTimeout(cameraTimer);
  const list = [...document.querySelectorAll("[data-camera]")];
  if (!list.length) return;
  if (!document.hidden) list.filter((i) => again || !i.src).forEach((i) => { i.src = `${API}/camara/${encodeURIComponent(i.dataset.camera)}?t=${Date.now()}`; });
  cameraTimer = setTimeout(() => cameras(true), 10000);
}

// ---------- Detalle ----------

const sheetHead = (title, sub) => `<header><div><h2 id="sheet-title">${esc(title)}</h2><p class="soft">${esc(sub)}</p></div><button class="round" data-do="cerrar" aria-label="Cerrar">✕</button></header>`;
const slider = (label, value, attrs, text, cls = "") => `<label class="field" style="display:block"><span>${label}<b>${text}</b></span><input type="range" class="${cls}" value="${value}" ${attrs}></label>`;
const btn = (act, text, extra = "") => `<button class="chip" data-do="orden" data-accion="${act}" ${extra}>${text}</button>`;

function controls(e) {
  if (!e.disponible) return "";
  if (e.solo_ver) return ["sensor", "binary_sensor"].includes(e.tipo) ? "" : '<p class="soft" style="margin-top:16px">Es de solo ver: desde aquí no se maneja.</p>';
  if (["light", "switch"].includes(e.tipo)) return `<div class="buttons">${btn(e.encendida ? "apagar" : "encender", e.encendida ? "Apagar" : "Encender")}</div>
    ${e.regulable ? slider("Brillo", e.brillo || 1, 'min="1" max="100" data-accion="brillo"', e.brillo ? `${e.brillo} %` : "Apagada") : ""}
    ${e.blancos ? slider("Blanco", e.kelvin || 3000, `min="${e.blancos[0]}" max="${e.blancos[1]}" step="50" data-accion="blanco"`, e.kelvin ? `${Math.round(e.kelvin)} K` : "", "white") : ""}
    ${e.color ? `<div class="field"><span>Color</span><div class="colors">${COLORS.map((c) => `<button data-do="color" data-rgb="${c}" style="background:rgb(${c})" aria-label="Color ${c.join(" ")}"></button>`).join("")}</div></div>` : ""}`;
  if (e.tipo === "cover") return `<div class="buttons">${btn("abrir", "Abrir")}${e.puede_parar ? btn("parar", "Parar") : ""}${btn("cerrar", "Cerrar")}</div>
    ${e.puede_posicion ? slider("Abierto", e.posicion ?? 0, 'min="0" max="100" step="5" data-accion="posicion"', `${e.posicion ?? "–"} %`) : ""}`;
  if (e.tipo === "climate") return `${e.consigna != null ? `<div class="setpoint"><button class="round" data-do="grados" data-dir="-1" data-id="${esc(e.id)}" aria-label="Bajar">−</button>${deg(e.consigna)}<button class="round" data-do="grados" data-dir="1" data-id="${esc(e.id)}" aria-label="Subir">+</button></div>` : ""}
    <div class="buttons">${e.modos.map((m) => btn("modo", esc(m.nombre), `data-valor="${esc(m.id)}" aria-pressed="${m.id === e.estado}"`)).join("")}</div>
    ${e.presets.length ? `<div class="buttons">${e.presets.map((p) => btn("preset", esc(p.nombre), `data-valor="${esc(p.id)}" aria-pressed="${p.id === e.preset}"`)).join("")}</div>` : ""}`;
  if (e.tipo === "media_player") return `<div class="buttons">${e.puede.anterior ? btn("anterior", "⏮︎", 'aria-label="Anterior"') : ""}${e.puede.play ? btn("play", e.estado === "playing" ? "⏸︎" : "▶︎", `aria-label="${e.estado === "playing" ? "Pausar" : "Reproducir"}"`) : ""}${e.puede.siguiente ? btn("siguiente", "⏭︎", 'aria-label="Siguiente"') : ""}
    ${e.puede.encender && ["off", "standby"].includes(e.estado) ? btn("encender", "Encender") : ""}${e.puede.apagar && !["off", "standby"].includes(e.estado) ? btn("apagar", "Apagar") : ""}</div>
    ${e.puede.volumen && e.volumen != null ? slider("Volumen", Math.round(e.volumen * 100), 'min="0" max="100" data-accion="volumen"', `${Math.round(e.volumen * 100)} %`) : ""}
    ${e.fuentes.length && e.estado !== "off" ? `<div class="field"><span>Fuente</span><div class="chips" style="margin:0">${e.fuentes.map((f) => btn("fuente", esc(f), `data-valor="${esc(f)}" aria-pressed="${f === e.fuente}"`)).join("")}</div></div>` : ""}`;
  if (e.tipo === "scene") return `<div class="buttons">${btn("activar", "Activar")}</div>`;
  return "";
}

function chart(h) {
  if (h.cambios) return h.cambios.length ? `<div class="list">${h.cambios.map((c) => `<div><span>${esc(STATES[c.estado] || c.estado)}</span><small>${new Date(c.cuando).toLocaleString("es-ES", { weekday: "short", hour: "2-digit", minute: "2-digit" })}</small></div>`).join("")}</div>` : '<p class="soft">Sin cambios en las últimas 24 h.</p>';
  const span = (h.max - h.min) || 1, d = h.curva.map(([m, v], i) => `${i ? "L" : "M"}${(m / h.minutos * 300).toFixed(1)} ${(95 - (v - h.min) / span * 90).toFixed(1)}`).join("");
  const n = (v) => v.toLocaleString("es-ES", { maximumFractionDigits: 2 });
  return `<svg class="chart" viewBox="0 0 300 100" preserveAspectRatio="none" role="img" aria-label="Últimas 24 horas, de ${n(h.min)} a ${n(h.max)}"><path d="${d}"/></svg><p class="soft" style="display:flex;justify-content:space-between"><span>Mín. ${n(h.min)}</span><span>Últimas 24 h</span><span>Máx. ${n(h.max)}</span></p>`;
}

function drawSheet() {
  const s = $("#sheet"), e = ent(open.id), scroll = s.scrollTop;
  if (!e) { s.close(); return; }
  const fav = data.favoritos.includes(e.id);
  s.innerHTML = `${sheetHead(e.nombre, [e.estancia, e.tipo === "scene" ? "Escena" : status(e)].filter(Boolean).join(" · "))}
    ${e.tipo === "camera" ? `<img class="camera" style="margin-top:16px" alt="${esc(e.nombre)}" src="${API}/camara/${encodeURIComponent(e.id)}?t=${open.at}">` : ""}
    ${controls(e)}${["sensor", "binary_sensor", "lock"].includes(e.tipo) ? `<div class="field" id="history">${open.history || '<p class="soft">Cargando…</p>'}</div>` : ""}
    <div class="manage"><button data-do="favorito" data-on="${!fav}">${fav ? "★ Quitar de favoritos" : "☆ Añadir a favoritos"}</button><button data-do="ocultar">Ocultar</button></div>`;
  s.querySelectorAll("input[type=range]").forEach(fill);
  s.scrollTop = scroll;
}

const fill = (i) => i.style.setProperty("--p", `${(i.value - i.min) / (i.max - i.min) * 100}%`);

function openSheet(id) {
  open = { id, at: Date.now() };
  drawSheet();
  if (!$("#sheet").open) $("#sheet").showModal();
  if (["sensor", "binary_sensor", "lock"].includes(ent(id)?.tipo)) loadHistory(id);
}

async function loadHistory(id) {
  const mine = open;
  try { mine.history = chart(await api(`/historial/${encodeURIComponent(id)}`)); } catch (e) { mine.history = `<p class="soft">${esc(e.message)}</p>`; }
  if (open === mine && $("#history")) $("#history").innerHTML = mine.history;
}

function openHistory(id) {
  const e = everything.find((x) => x.id === id);
  open = { id, fixed: true };
  $("#sheet").innerHTML = `${sheetHead(e.nombre, `${STATES[e.estado] || e.estado} ${e.unidad || ""}`)}<p class="soft">${esc(id)}</p><div class="field" id="history"><p class="soft">Cargando…</p></div>`;
  $("#sheet").showModal();
  loadHistory(id);
}

function openSettings() {
  open = { fixed: true };
  $("#sheet").innerHTML = `${sheetHead("Ajustes", users.find((u) => u.id === data.usuario)?.nombre || data.usuario)}
    <div class="field"><span>Ocultos</span>${data.ocultos.length ? `<div class="list">${data.ocultos.map((o) => `<div><span>${esc(o.nombre)}<small>${esc(o.id)}</small></span><button data-do="mostrar" data-id="${esc(o.id)}">Mostrar</button></div>`).join("")}</div>` : '<p class="soft">No has ocultado nada. Se hace desde el detalle de cada dispositivo y vale para los dos.</p>'}</div>
    <div class="buttons"><a class="chip" style="color:inherit;text-decoration:none" href="/">Panel de cocina</a><button class="chip" data-do="salir">Cerrar sesión</button></div>`;
  $("#sheet").showModal();
}

// ---------- Tocar ----------

async function send(id, accion, extra = {}) {
  try { await api("/orden", { entidad: id, accion, ...extra }); }
  catch (e) {
    if (e.status === 400 && accion === "apagar" && /en marcha/.test(e.message)) {
      if (confirm("El aire está en marcha. ¿Cortar la corriente de todas formas?")) return send(id, accion, { ...extra, forzar: true });
    } else toast(e.message);
    load();  // la orden no se ha hecho: se vuelve a lo que diga la casa
  }
}

// La consigna se manda cuando se deja de tocar + o −, no en cada toque
const pending = {};
function degrees(e, dir) {
  // El valor pendiente va aparte: si mientras tanto llega un cambio de la casa, trae todavía la consigna de antes
  const valor = Math.min(e.max ?? 30, Math.max(e.min ?? 7, (pending[e.id]?.valor ?? e.consigna) + dir * e.paso));
  e.consigna = valor;
  clearTimeout(pending[e.id]?.timer);
  pending[e.id] = { valor, timer: setTimeout(() => { delete pending[e.id]; send(e.id, "consigna", { valor }); }, 700) };
  render();
}

const ACTIONS = {
  abrir: (b) => openSheet(b.dataset.id),
  cerrar: () => $("#sheet").close(),
  ajustes: openSettings,
  historial: (b) => openHistory(b.dataset.id),
  alternar: (b) => { const e = ent(b.dataset.id), on = !e.encendida; e.encendida = on; render(); send(e.id, on ? "encender" : "apagar"); },
  escena: (b) => { send(b.dataset.id, "activar"); toast(`Escena «${ent(b.dataset.id).nombre}»`); },
  play: (b) => send(b.dataset.id, "play"),
  grados: (b) => degrees(ent(b.dataset.id), +b.dataset.dir),
  orden: (b) => send(open.id, b.dataset.accion, b.dataset.valor === undefined ? {} : { valor: b.dataset.valor }),
  color: (b) => send(open.id, "color", { rgb: b.dataset.rgb.split(",").map(Number) }),
  "apagar-todo": async () => { if (confirm("¿Apagar todas las luces de la casa?")) await api("/apagar-luces", {}); },
  "apagar-estancia": (b) => api("/apagar-luces", { estancia: b.dataset.id }),
  favorito: async (b) => { await api("/favorito", { entidad: open.id, puesto: b.dataset.on === "true" }); await load(); },
  ocultar: async () => { const id = open.id; await api("/ocultar", { entidad: id, puesto: true }); $("#sheet").close(); toast("Oculto. Se recupera en Ajustes (tu avatar)"); await load(); },
  mostrar: async (b) => { await api("/ocultar", { entidad: b.dataset.id, puesto: false }); $("#sheet").close(); await load(); },
  salir: async () => { await api("/salir", {}); showLogin(); },
};

document.addEventListener("click", async (ev) => {
  if (ev.target === $("#sheet")) { $("#sheet").close(); return; }
  const go = ev.target.closest("[data-go]"), b = ev.target.closest("[data-do]");
  if (go) location.hash = go.dataset.go;
  else if (b) { try { await ACTIONS[b.dataset.do](b); } catch (e) { toast(e.message); } }
});
document.addEventListener("input", (e) => {
  if (e.target.id === "q") { query = e.target.value; $("#results").innerHTML = resultsAll(); }
  if (e.target.type === "range") {
    dragging = true;
    fill(e.target);
    if (["brillo", "posicion", "volumen"].includes(e.target.dataset.accion)) e.target.closest("label").querySelector("b").textContent = `${e.target.value} %`;
  }
});
document.addEventListener("change", (e) => {
  if (e.target.type !== "range") return;
  const { accion } = e.target.dataset, v = +e.target.value, x = ent(open.id);
  dragging = false;
  if (accion === "brillo") { x.brillo = v; x.encendida = true; } else if (accion === "posicion") x.posicion = v; else if (accion === "volumen") x.volumen = v / 100; else x.kelvin = v;
  send(open.id, accion, { valor: accion === "volumen" ? v / 100 : v });
});
$("#sheet").addEventListener("close", () => { open = null; dragging = false; });
addEventListener("hashchange", render);

(async () => {
  try { users = (await (await fetch("/api/usuarios")).json()).usuarios; } catch { /* load() lo cuenta */ }
  load();
})();
