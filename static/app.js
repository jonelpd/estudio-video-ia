// Estudio Video IA — interfaz
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

async function api(url, opts = {}) {
  const o = {...opts};
  if (o.body && !(o.body instanceof FormData)) { o.headers = {"Content-Type": "application/json"}; o.body = JSON.stringify(o.body); }
  const r = await fetch(url, o);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || r.statusText);
  return data;
}
async function upload(files) {
  const fd = new FormData();
  [...files].forEach(f => fd.append("files", f));
  return api("/api/upload", {method: "POST", body: fd});
}
function follow(jid, box, onDone, onErr) {
  box.classList.remove("hidden");
  const bar = $("div", box), txt = $("span", box);
  const t = setInterval(async () => {
    const j = await api(`/api/jobs/${jid}`);
    bar.style.width = (j.progreso * 100) + "%";
    txt.textContent = `${Math.round(j.progreso * 100)}% · ${j.mensaje}`;
    if (j.estado === "listo") { clearInterval(t); onDone(j.resultado); }
    if (j.estado === "error") { clearInterval(t); txt.textContent = "❌ " + j.error; onErr && onErr(); }
  }, 800);
}
function copyBtn(label, text) {
  return `<button class="copy" data-copy="${esc(text)}">📋 ${label}</button>`;
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-copy]");
  if (b) { navigator.clipboard.writeText(b.dataset.copy); b.textContent = "✅ Copiado"; }
});

// ------------------------------------------------------------ pestañas
$$("#tabs button").forEach(b => b.onclick = () => showTab(b.dataset.tab));
function showTab(id) {
  $$("#tabs button").forEach(x => x.classList.toggle("on", x.dataset.tab === id));
  $$(".tab").forEach(x => x.classList.toggle("on", x.id === id));
  if (id === "biblio") loadLibrary();
  if (id === "anim") refreshAnimPreview();
  if (id === "estudio") refreshTplPreview();
}
function segment(el, cb) {
  $$("button", el).forEach(b => b.onclick = () => {
    $$("button", el).forEach(x => x.classList.toggle("on", x === b)); cb && cb(b.dataset.v);
  });
}
const segVal = el => $("button.on", el).dataset.v;

// ------------------------------------------------------------ datos iniciales
let TEMPLATES = [], VOICES = [], CFG = {};
let tpl = "viral";
let AIMODELS = [];
async function init() {
  [TEMPLATES, VOICES, CFG] = await Promise.all([api("/api/templates"), api("/api/voices"), api("/api/config")]);
  const anims = await api("/api/animations");
  AIMODELS = await api("/api/ai/models");
  const mopts = AIMODELS.map(m => `<option value="${m.id}">${esc(m.nombre)}</option>`).join("");
  $("#iaModelo").innerHTML = mopts;
  $("#hiperModelo").innerHTML = AIMODELS.filter(m => m.id !== "personalizado").map(m => `<option value="${m.id}">${esc(m.nombre)}</option>`).join("");
  onModelChange();
  $("#lModelo").innerHTML = AIMODELS.filter(m => m.id !== "personalizado").map(m => `<option value="${m.id}">${esc(m.nombre)}</option>`).join("");
  onLongModel(); loadPending();
  const isLight = c => { const h = String(c).replace("#", ""); if (h.length < 6) return false;
    const [r, g, b] = [0, 2, 4].map(i => parseInt(h.substr(i, 2), 16)); return r * .299 + g * .587 + b * .114 > 160; };
  $("#plantillas").innerHTML = TEMPLATES.map(t =>
    `<div class="tpl ${t.id === tpl ? "on" : ""} ${isLight(t.bg[0]) ? "light" : ""}" data-id="${t.id}" style="background:linear-gradient(135deg,${t.bg[0]},${t.bg[1]});color:${t.accent}">
      <b>${esc(t.nombre)}</b><small>${esc(t.desc)}</small></div>`).join("");
  $$(".tpl").forEach(d => d.onclick = () => { tpl = d.dataset.id; $$(".tpl").forEach(x => x.classList.toggle("on", x === d)); refreshTplPreview(); });
  const vopts = VOICES.map(v => `<option value="${v.id}">${esc(v.nombre)}</option>`).join("");
  ["#voz", "#rVoz", "#vVoz", "#kVoz", "#lVoz"].forEach(s => { $(s).innerHTML = vopts; $(s).value = CFG.default_voice; });
  $("#rTpl").innerHTML = TEMPLATES.map(t => `<option value="${t.id}">${esc(t.nombre)}</option>`).join("");
  $("#aTipo").innerHTML = anims.map(a => `<option value="${a.id}">${a.dim} · ${esc(a.nombre)}</option>`).join("");
  $("#canalRef").value = CFG.youtube_channel || "";
  renderStatus();
  refreshTplPreview();
}
function renderStatus() {
  $("#status").innerHTML = `${CFG.ia_activa ? "🟢 Claude" : "🟡 Claude sin clave"} · ${CFG.fal_activo ? "🟢 Video IA" : "🟡 Video IA sin clave"} · ${CFG.ffmpeg ? "🟢 FFmpeg" : "🔴 Falta FFmpeg"}`;
  $("#iaWarn").textContent = CFG.fal_activo ? "" : "Para generar videos hiperrealistas añade tu clave de fal.ai en Ajustes (cada video consume créditos de tu cuenta de fal.ai).";
  if (CFG.web) $("#dlBtn").classList.remove("hidden"); else $("#dlBtn").classList.add("hidden");
  $("#ajustesEstado").innerHTML = `
    <p>Claude: ${CFG.anthropic_api_key ? "✅ configurada" : "—"} · fal.ai: ${CFG.fal_api_key ? "✅" : "—"} · ElevenLabs: ${CFG.elevenlabs_api_key ? "✅" : "—"} · YouTube: ${CFG.youtube_api_key ? "✅" : "—"}</p>
    ${CFG.ffmpeg ? "" : '<p class="warn">Instala FFmpeg: en Windows abre PowerShell y ejecuta <code>winget install Gyan.FFmpeg</code></p>'}`;
}

// ------------------------------------------------------------ ESTUDIO IA
let formato = "9:16", comercialLogo = null, musicaId = null;
segment($("#formato"), v => { formato = v; refreshTplPreview(); });
$("#duracion").oninput = e => $("#durLbl").textContent = e.target.value + "s";
$("#velocidad").oninput = e => $("#velLbl").textContent = (e.target.value >= 0 ? "+" : "") + e.target.value + "%";
$("#modoComercial").onchange = e => {
  $("#comercialBox").classList.toggle("hidden", !e.target.checked);
  $("#ideaBox").classList.toggle("hidden", e.target.checked);
  if (e.target.checked && tpl === "viral") $('.tpl[data-id="motion"]').click();
};
$("#cLogo").onchange = async e => { comercialLogo = (await upload(e.target.files))[0].id; };
$("#musicaFile").onchange = async e => { musicaId = (await upload(e.target.files))[0].id; };

function refreshTplPreview() {
  const t = TEMPLATES.find(x => x.id === tpl);
  if (!t) return;
  $("#tplDesc").textContent = t.nombre + " — " + t.desc;
  const first = $(".escena .titular");
  const titular = first?.value || ($("#modoComercial").checked ? ($("#cNegocio").value || "Tu negocio") : "Así se ve tu video");
  $("#tplPreview").src = `/api/preview/template/${tpl}?formato=${encodeURIComponent(formato)}&titular=${encodeURIComponent(titular)}&r=${Date.now()}`;
}

function comercialData() {
  if (!$("#modoComercial").checked) return null;
  return {negocio: $("#cNegocio").value, oferta: $("#cOferta").value, publico: $("#cPublico").value,
          cta: $("#cCta").value, contacto: $("#cContacto").value, logo_id: comercialLogo};
}

$("#btnGuion").onclick = async () => {
  const b = $("#btnGuion");
  const com = comercialData();
  const idea = com ? `Anuncio de ${com.negocio}` : $("#idea").value.trim();
  if (!idea || (com && !com.negocio)) return alert(com ? "Escribe el nombre del negocio" : "Escribe una idea");
  b.disabled = true;
  $("#guionMsg").textContent = $("#investigar").checked && !com ? "Investigando y escribiendo… (puede tardar 1 minuto)" : "Escribiendo guion…";
  try {
    const s = await api("/api/script", {method: "POST", body: {idea, formato, plantilla: tpl,
      duracion: +$("#duracion").value, investigar: $("#investigar").checked, comercial: com}});
    loadScript(s);
    $("#guionMsg").textContent = s.aviso || "✅ Guion listo. Revísalo abajo.";
  } catch (e) { $("#guionMsg").textContent = "❌ " + e.message; }
  b.disabled = false;
};

function loadScript(s) {
  $("#editor").classList.remove("hidden");
  $("#titulo").value = s.titulo || "";
  $("#descripcion").value = s.descripcion || "";
  $("#hashtags").value = (s.hashtags || []).join(" ");
  $("#investBox").classList.toggle("hidden", !s.investigacion);
  $("#invest").textContent = s.investigacion || "";
  $("#escenas").innerHTML = "";
  (s.escenas || []).forEach(addScene);
  if (s.plantilla) $(`.tpl[data-id="${s.plantilla}"]`)?.click();
  if (s.formato) $(`#formato button[data-v="${s.formato}"]`)?.click();
  refreshTplPreview();
  $("#editor").scrollIntoView({behavior: "smooth"});
}

function addScene(s = {}) {
  const d = document.createElement("div");
  d.className = "escena";
  d.innerHTML = `<div class="n"></div>
    <div><textarea class="narracion" rows="3" placeholder="Narración">${esc(s.narracion)}</textarea>
      <label>🎥 Prompt de video hiperrealista (si activas esa opción)<textarea class="pv" rows="2">${esc(s.prompt_video || s.visual || "")}</textarea></label></div>
    <div class="side">
      <input class="titular" placeholder="Texto en pantalla" value="${esc(s.titular)}">
      <input class="icono" placeholder="Emoji" value="${esc(s.icono)}">
      <label class="file">Imagen propia (opcional)<input type="file" class="img" accept="image/*"></label>
      ${s.imagen_id ? `<img src="/subidas/${s.imagen_id}.jpg">` : ""}
      <button class="del">🗑️ Quitar</button>
    </div>`;
  d.dataset.img = s.imagen_id || "";
  $(".del", d).onclick = () => { d.remove(); renumber(); };
  $(".img", d).onchange = async e => {
    const up = (await upload(e.target.files))[0];
    d.dataset.img = up.id;
    $("img", d)?.remove();
    $(".side", d).insertAdjacentHTML("beforeend", `<img src="${up.miniatura}">`);
  };
  $(".titular", d).onchange = refreshTplPreview;
  $("#escenas").appendChild(d);
  renumber();
}
function renumber() { $$(".escena .n").forEach((n, i) => n.textContent = i + 1); }
$("#addEscena").onclick = () => addScene();

function currentProject() {
  return {
    titulo: $("#titulo").value, descripcion: $("#descripcion").value,
    hashtags: $("#hashtags").value.split(/\s+/).filter(Boolean),
    escenas: $$(".escena").map(d => ({narracion: $(".narracion", d).value, titular: $(".titular", d).value,
      icono: $(".icono", d).value, imagen_id: d.dataset.img || null, prompt_video: $(".pv", d).value})),
    plantilla: tpl, formato, voz: $("#voz").value, velocidad: +$("#velocidad").value,
    musica: $("#musica").checked, musica_id: musicaId, subtitulos: $("#subs").checked,
    comercial: comercialData(), idea: $("#idea").value,
    hiperrealista: $("#hiper").checked, modelo_ia: $("#hiperModelo").value, calidad_ia: $("#hiperCal").value,
  };
}
$("#btnGuardarGuion").onclick = async () => {
  await api("/api/scripts", {method: "POST", body: currentProject()});
  $("#btnGuardarGuion").textContent = "✅ Guardado en Biblioteca › Guiones";
  setTimeout(() => $("#btnGuardarGuion").textContent = "💾 Guardar guion", 2500);
};
$("#btnCrear").onclick = async () => {
  const p = currentProject();
  if (!p.escenas.length) return alert("Añade al menos una escena");
  if (p.hiperrealista && !CFG.fal_activo) return alert("Añade tu clave de fal.ai en Ajustes para usar escenas hiperrealistas");
  if (p.hiperrealista && !confirm(`Se generarán ${p.escenas.length} videos con IA (consume créditos de fal.ai). ¿Continuar?`)) return;
  $("#btnCrear").disabled = true;
  $("#resultado").innerHTML = "";
  const {job} = await api("/api/render/studio", {method: "POST", body: p});
  follow(job, $("#prog"), r => {
    $("#btnCrear").disabled = false;
    showResult($("#resultado"), r, p);
  });
};
function showResult(box, r, p) {
  const tags = (p.hashtags || []).join(" ");
  const warn = (r.motor_voz || []).some(m => m === "silencio" || m === "sistema")
    ? `<p class="warn">⚠️ No se pudo usar la voz neuronal (¿sin internet?). Se usó voz ${r.motor_voz.join(", ")}.</p>` : "";
  box.innerHTML = `<div class="result"><video src="${r.video}" controls autoplay></video>
    <div><h3>✅ Video creado (${r.duracion}s) y guardado en tu Biblioteca</h3>${warn}
    <p><b>${esc(p.titulo)}</b> ${copyBtn("Título", p.titulo)}</p>
    <pre>${esc(p.descripcion)}</pre>${copyBtn("Descripción", p.descripcion + "\n\n" + tags)}
    <p>${esc(tags)} ${copyBtn("Hashtags", tags)}</p>
    <a href="${r.video}" download><button>⬇️ Descargar MP4</button></a>
    ${CFG.web ? "" : `<button onclick="api('/api/library/${r.carpeta}/open',{method:'POST'})">📁 Abrir carpeta</button>`}</div></div>`;
}

// ------------------------------------------------------------ VIDEO IA HIPERREALISTA
function onModelChange() {
  const m = AIMODELS.find(x => x.id === $("#iaModelo").value);
  if (!m) return;
  const durs = m.duraciones.filter((d, i, a) => a.length < 10 || d % 2 === 0 || d === a[0]);
  $("#iaDur").innerHTML = durs.map(d => `<option ${d === 8 ? "selected" : ""}>${d}</option>`).join("");
  $("#iaCal").innerHTML = m.calidades.map(c => `<option ${c === "1080p" ? "selected" : ""}>${c}</option>`).join("");
  $("#iaAudioBox").classList.toggle("hidden", !m.audio);
  $("#iaEndpointBox").classList.toggle("hidden", m.id !== "personalizado");
  $("#iaModeloDesc").textContent = m.desc;
}
$("#iaModelo").onchange = onModelChange;
$("#btnMejorar").onclick = async () => {
  const idea = $("#iaPrompt").value.trim();
  if (!idea) return alert("Escribe primero tu idea");
  $("#btnMejorar").disabled = true; $("#iaPromptMsg").textContent = "Escribiendo prompt de director…";
  try {
    const r = await api("/api/ai/prompt", {method: "POST", body: {idea, formato: $("#iaFmt").value, duracion: +$("#iaDur").value}});
    $("#iaPrompt").value = r.prompt; if (r.negativo) $("#iaNeg").value = r.negativo;
    $("#iaPromptMsg").textContent = r.aviso || "✅ Prompt mejorado";
  } catch (e) { $("#iaPromptMsg").textContent = "❌ " + e.message; }
  $("#btnMejorar").disabled = false;
};
$("#btnIA").onclick = async () => {
  const prompt = $("#iaPrompt").value.trim();
  if (!prompt) return alert("Escribe un prompt");
  if (!CFG.fal_activo) return alert("Añade tu clave de fal.ai en Ajustes");
  $("#btnIA").disabled = true; $("#iaRes").innerHTML = "";
  const p = {prompt, negativo: $("#iaNeg").value, modelo: $("#iaModelo").value, endpoint: $("#iaEndpoint").value,
    formato: $("#iaFmt").value, duracion: +$("#iaDur").value, calidad: $("#iaCal").value, audio: $("#iaAudio").checked,
    titulo: prompt.slice(0, 60)};
  try {
    const {job} = await api("/api/render/ai", {method: "POST", body: p});
    follow(job, $("#iaProg"), r => {
      $("#btnIA").disabled = false;
      showResult($("#iaRes"), r, {titulo: p.titulo, descripcion: prompt, hashtags: ["#IA", "#videoIA"]});
    }, () => $("#btnIA").disabled = false);
  } catch (e) { $("#btnIA").disabled = false; alert(e.message); }
};

// ------------------------------------------------------------ VIDEO LARGO (hasta 30 min)
let LPLAN = null;
const fmtMin = s => s >= 60 ? `${Math.floor(s / 60)} min${s % 60 ? " " + (s % 60) + " s" : ""}` : `${s} s`;
function longModel() { return AIMODELS.find(x => x.id === $("#lModelo").value) || AIMODELS[0]; }
function onLongModel() {
  const m = longModel(); if (!m) return;
  const prev = +$("#lEscena").value || 10, prevQ = $("#lCal").value;
  const opts = m.duraciones.filter(d => [4, 5, 6, 8, 10, 12, 15, 20, 30].includes(d));
  $("#lEscena").innerHTML = opts.map(d => `<option>${d}</option>`).join("");
  $("#lEscena").value = opts.reduce((a, b) => Math.abs(b - prev) < Math.abs(a - prev) ? b : a);
  $("#lCal").innerHTML = m.calidades.map(c => `<option>${c}</option>`).join("");
  $("#lCal").value = m.calidades.includes(prevQ) ? prevQ : m.calidades.includes("720p") ? "720p" : m.calidades[0];
  if (LPLAN) resetLongPlan();
  longCost();
}
function resetLongPlan() { LPLAN = null; $("#lPlan").classList.add("hidden"); }
function longCost() {
  const m = longModel(); if (!m) return null;
  const n = LPLAN ? $$("#lEscenas .lp").filter(t => t.value.trim()).length : Math.max(1, Math.round(+$("#lTotal").value / +$("#lEscena").value));
  const secs = n * +$("#lEscena").value;
  let pps = m.precios[$("#lCal").value] ?? m.precios["*"];
  if (Array.isArray(pps)) pps = ($("#lAudio").checked && m.audio) ? pps[1] : pps[0];
  const usd = pps ? (pps * secs).toFixed(2) : null;
  $("#lCoste").textContent = `${n} escenas · ${fmtMin(secs)} de video generado con IA · ` +
    (usd ? `coste aproximado en fal.ai: ${usd} USD` : "consulta el precio en fal.ai") + ".";
  return {n, secs, usd};
}
$("#lModelo").addEventListener("change", onLongModel);
$("#lTotal").addEventListener("change", () => { resetLongPlan(); longCost(); });
$("#lEscena").addEventListener("change", () => { resetLongPlan(); longCost(); });
$("#lCal").addEventListener("change", longCost);
$("#lAudio").addEventListener("change", longCost);

$("#btnLPlan").onclick = async () => {
  const idea = $("#lIdea").value.trim();
  if (!idea) return alert("Escribe la idea del video");
  $("#btnLPlan").disabled = true;
  try {
    const {job} = await api("/api/long/plan", {method: "POST", body: {idea, segundos: +$("#lTotal").value,
      duracion_escena: +$("#lEscena").value, formato: $("#lFmt").value, narracion: $("#lNarr").checked}});
    follow(job, $("#lPlanProg"), plan => { $("#btnLPlan").disabled = false; showLongPlan(plan); },
      () => { $("#btnLPlan").disabled = false; });
  } catch (e) { $("#btnLPlan").disabled = false; alert(e.message); }
};
function showLongPlan(plan) {
  LPLAN = plan;
  $("#lPlan").classList.remove("hidden");
  $("#lPlanAviso").textContent = plan.aviso || "";
  $("#lTitulo").value = plan.titulo || "";
  $("#lBiblia").value = plan.biblia || "";
  $("#lEscCount").textContent = `${plan.escenas.length} escenas (puedes editarlas)`;
  $("#lEscenas").innerHTML = plan.escenas.map((e, i) => `<div class="lscene"><b>Escena ${i + 1}</b>
    <label>🎥 Prompt<textarea class="lp" rows="2">${esc(e.prompt)}</textarea></label>
    <label>🎙️ Narración<textarea class="ln" rows="2">${esc(e.narracion)}</textarea></label></div>`).join("");
  $$("#lEscenas .lp").forEach(t => t.addEventListener("change", longCost));
  longCost();
}
function readLongPlan() {
  const ps = $$("#lEscenas .lp"), ns = $$("#lEscenas .ln");
  return {...LPLAN, titulo: $("#lTitulo").value, biblia: $("#lBiblia").value,
    escenas: ps.map((t, i) => ({prompt: t.value.trim(), narracion: ns[i].value.trim()})).filter(e => e.prompt)};
}
$("#btnLGo").onclick = async () => {
  if (!CFG.fal_activo) return alert("Añade tu clave de fal.ai en Ajustes");
  const plan = readLongPlan(), c = longCost();
  if (!plan.escenas.length) return alert("No hay escenas");
  if (!confirm(`Se generarán ${plan.escenas.length} clips con IA (${fmtMin(c.secs)}).` +
    (c.usd ? `\nCoste aproximado en tu cuenta de fal.ai: ${c.usd} USD.` : "") +
    `\nPuede tardar bastante. Si se interrumpe, podrás reanudarlo sin pagar de nuevo lo ya hecho.\n\n¿Continuar?`)) return;
  const p = {...plan, modelo: $("#lModelo").value, calidad: $("#lCal").value, formato: $("#lFmt").value,
    duracion_escena: +$("#lEscena").value, audio: $("#lAudio").checked, voz: $("#lVoz").value,
    musica: $("#lMusica").checked, subtitulos: $("#lSubs").checked};
  runLong("/api/render/long", p, plan);
};
async function runLong(url, body, meta) {
  $("#btnLGo").disabled = true; $("#lRes").innerHTML = "";
  try {
    const {job} = await api(url, {method: "POST", body});
    follow(job, $("#lProg"), r => {
      $("#btnLGo").disabled = false; loadPending();
      showResult($("#lRes"), r, {titulo: meta.titulo || r.carpeta, descripcion: meta.descripcion || "", hashtags: meta.hashtags || []});
      if (r.omitidas) $("#lRes").insertAdjacentHTML("afterbegin", `<p class="warn">Se omitieron ${r.omitidas} escenas que fallaron.</p>`);
    }, () => { $("#btnLGo").disabled = false; loadPending(); });
  } catch (e) { $("#btnLGo").disabled = false; alert(e.message); }
}
$("#lImport").onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  let data;
  try { data = JSON.parse(await f.text()); } catch { return alert("El archivo no es un proyecto válido"); }
  e.target.value = "";
  if (!confirm(`Importar «${data.titulo || f.name}» (${(data.escenas || []).length} escenas)? Las escenas sin clip se generarán con tu clave de fal.ai.`)) return;
  runLong("/api/long/import", data, data);
};
async function loadPending() {
  const list = await api("/api/long/pending").catch(() => []);
  $("#lPend").innerHTML = list.length ? `<h3>Proyectos largos sin terminar</h3>` + list.map(j => `<div class="row pend">
    <span><b>${esc(j.titulo || j.id)}</b> · ${j.hechas}/${j.escenas} escenas hechas · ${esc(j.creado)}</span>
    <button data-resume="${esc(j.id)}">▶️ Reanudar</button>
    ${j.hechas ? `<button data-join="${esc(j.id)}">🧩 Unir lo que hay</button>` : ""}
    <button data-borrar="${esc(j.id)}">🗑️ Borrar</button></div>`).join("") : "";
  $$("#lPend [data-resume]").forEach(b => b.onclick = () => runLong(`/api/long/resume/${b.dataset.resume}`, {}, {}));
  $$("#lPend [data-join]").forEach(b => b.onclick = () => runLong(`/api/long/resume/${b.dataset.join}`, {omitir_fallidas: true}, {}));
  $$("#lPend [data-borrar]").forEach(b => b.onclick = async () => {
    if (!confirm("¿Borrar este proyecto y sus clips ya generados?")) return;
    await api(`/api/long/${b.dataset.borrar}`, {method: "DELETE"}); loadPending();
  });
}

// ------------------------------------------------------------ ANIMACIÓN 2D/3D
let animLogo = null, animTimer;
function animParams() {
  return {tipo: $("#aTipo").value, texto: $("#aTexto").value, subtexto: $("#aSub").value,
    color1: $("#aC1").value, color2: $("#aC2").value, acento: $("#aAcc").value, color_texto: $("#aTxt").value,
    entrada: $("#aEntrada").value, duracion: +$("#aDur").value, formato: $("#aFmt").value,
    logo_id: animLogo, musica: $("#aMusica").checked};
}
function refreshAnimPreview() {
  clearTimeout(animTimer);
  animTimer = setTimeout(() => {
    $("#animPreview").src = "/api/preview/anim?p=" + encodeURIComponent(JSON.stringify(animParams())) + "&r=" + Date.now();
  }, 300);
}
$$("#anim input, #anim select").forEach(el => el.addEventListener("input", refreshAnimPreview));
$("#aLogo").onchange = async e => { animLogo = (await upload(e.target.files))[0].id; refreshAnimPreview(); };
$("#btnAnim").onclick = async () => {
  $("#btnAnim").disabled = true;
  const {job} = await api("/api/render/anim", {method: "POST", body: animParams()});
  follow(job, $("#aProg"), r => {
    $("#btnAnim").disabled = false;
    $("#aRes").innerHTML = `<video src="${r.video}" controls autoplay></video><a href="${r.video}" download><button>⬇️ Descargar</button></a>`;
  });
};

// ------------------------------------------------------------ REELS
let CLIPS = [], reelMusic = null;
const TRANS = ["fade", "slideleft", "slideup", "circleopen", "wipeleft", "zoomin", "dissolve", "pixelize", "radial", "smoothleft"];
const SOUNDS = ["whoosh", "pop", "impacto", "ninguno"];
const EFFECTS = ["zoom", "paneo", "ninguno"];
const drop = $("#drop");
drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
drop.ondragleave = () => drop.classList.remove("over");
drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); addClips(e.dataTransfer.files); };
$("#reelFiles").onchange = e => addClips(e.target.files);
$("#rMusicaFile").onchange = async e => { reelMusic = (await upload(e.target.files))[0].id; };
async function addClips(files) {
  $("#reelMsg").textContent = "Subiendo…";
  const ups = await upload(files);
  ups.filter(u => u.tipo !== "audio").forEach(u => CLIPS.push({...u, narracion: "", transicion: "fade", sonido: "whoosh", efecto: "zoom",
    duracion: u.tipo === "video" ? Math.min(u.duracion, 8).toFixed(1) : 3}));
  $("#reelMsg").textContent = `${CLIPS.length} archivos`;
  drawClips();
}
const opts = (arr, v) => arr.map(x => `<option ${x === v ? "selected" : ""}>${x}</option>`).join("");
function drawClips() {
  $("#clips").innerHTML = CLIPS.map((c, i) => `<div class="clip" data-i="${i}">
    <img src="${c.miniatura || ""}"><div class="muted">${i + 1}. ${c.tipo === "video" ? "🎞️" : "🖼️"} ${esc(c.nombre)} (${(+c.duracion_original || c.duracion)}s)</div>
    <textarea data-k="narracion" rows="2" placeholder="Narración (opcional)">${esc(c.narracion)}</textarea>
    <label>Duración (s)<input data-k="duracion" type="number" step="0.5" min="1" value="${c.duracion}"></label>
    <div class="grid2"><label>Transición<select data-k="transicion">${opts(TRANS, c.transicion)}</select></label>
    <label>Sonido<select data-k="sonido">${opts(SOUNDS, c.sonido)}</select></label></div>
    <label>Efecto<select data-k="efecto">${opts(EFFECTS, c.efecto)}</select></label>
    <div class="tools"><button data-a="up">⬆️</button><button data-a="down">⬇️</button><button data-a="del">🗑️</button></div></div>`).join("");
  $$("#clips .clip").forEach(el => {
    const i = +el.dataset.i;
    $$("[data-k]", el).forEach(inp => inp.onchange = () => CLIPS[i][inp.dataset.k] = inp.value);
    $$("[data-a]", el).forEach(b => b.onclick = () => {
      const a = b.dataset.a;
      if (a === "del") CLIPS.splice(i, 1);
      if (a === "up" && i > 0) [CLIPS[i - 1], CLIPS[i]] = [CLIPS[i], CLIPS[i - 1]];
      if (a === "down" && i < CLIPS.length - 1) [CLIPS[i + 1], CLIPS[i]] = [CLIPS[i], CLIPS[i + 1]];
      drawClips();
    });
  });
}
$("#btnAnalizar").onclick = async () => {
  if (!CLIPS.length) return alert("Primero sube tus videos o fotos");
  $("#btnAnalizar").disabled = true;
  $("#reelMsg").textContent = "La IA está mirando tus clips…";
  try {
    const r = await api("/api/reels/analyze", {method: "POST", body: {clips: CLIPS.map(c => ({id: c.id, tipo: c.tipo, duracion: c.duracion})), contexto: $("#reelContexto").value}});
    const byId = Object.fromEntries(CLIPS.map(c => [c.id, c]));
    CLIPS = r.orden.map(o => ({...byId[o.id], narracion: o.narracion || "", transicion: TRANS.includes(o.transicion) ? o.transicion : "fade",
      sonido: SOUNDS.includes(o.sonido) ? o.sonido : "whoosh", efecto: EFFECTS.includes(o.efecto) ? o.efecto : "zoom"}));
    $("#rTitulo").value = r.titulo || ""; $("#rDesc").value = r.descripcion || ""; $("#rHashtags").value = (r.hashtags || []).join(" ");
    $("#reelMsg").textContent = r.aviso || "✅ Ordenado y con guion. Ajusta lo que quieras.";
    drawClips();
  } catch (e) { $("#reelMsg").textContent = "❌ " + e.message; }
  $("#btnAnalizar").disabled = false;
};
$("#btnReel").onclick = async () => {
  if (!CLIPS.length) return alert("Sube tus clips primero");
  const p = {titulo: $("#rTitulo").value || "Mi reel", descripcion: $("#rDesc").value,
    hashtags: $("#rHashtags").value.split(/\s+/).filter(Boolean), formato: $("#rFmt").value, plantilla: $("#rTpl").value,
    voz: $("#rVoz").value, audio_original: +$("#rOrig").value / 100, musica: $("#rMusica").checked, musica_id: reelMusic,
    clips: CLIPS.map(c => ({id: c.id, narracion: c.narracion, transicion: c.transicion, sonido: c.sonido, efecto: c.efecto, duracion: +c.duracion}))};
  $("#btnReel").disabled = true;
  const {job} = await api("/api/render/reel", {method: "POST", body: p});
  follow(job, $("#rProg"), r => { $("#btnReel").disabled = false; showResult($("#rRes"), r, p); });
};

// ------------------------------------------------------------ VOZ
$("#btnProbar").onclick = async () => {
  $("#vMsg").textContent = "Generando…";
  try {
    const r = await api("/api/voice/test", {method: "POST", body: {voz: $("#vVoz").value, texto: $("#vTexto").value, velocidad: +$("#vVel").value}});
    $("#vAudio").src = r.audio; $("#vAudio").classList.remove("hidden"); $("#vAudio").play();
    $("#vMsg").textContent = `Motor: ${r.motor} · ${r.duracion}s`;
  } catch (e) { $("#vMsg").textContent = "❌ " + e.message; }
};
$("#btnClonar").onclick = async () => {
  if (!$("#clonePermiso").checked) return alert("Confirma que tienes permiso para clonar esta voz");
  const fd = new FormData();
  fd.append("nombre", $("#cloneNombre").value || "Mi voz");
  [...$("#cloneFiles").files].forEach(f => fd.append("files", f));
  $("#cloneMsg").textContent = "Clonando…";
  try {
    const r = await api("/api/voice/clone", {method: "POST", body: fd});
    $("#cloneMsg").textContent = "✅ Voz clonada: " + r.nombre + ". Ya aparece en todas las listas de voces.";
    VOICES = await api("/api/voices");
    const vopts = VOICES.map(v => `<option value="${v.id}">${esc(v.nombre)}</option>`).join("");
    ["#voz", "#rVoz", "#vVoz", "#kVoz", "#lVoz"].forEach(s => $(s).innerHTML = vopts);
  } catch (e) { $("#cloneMsg").textContent = "❌ " + e.message; }
};

// ------------------------------------------------------------ CANAL
let REPORT = null;
const fmtN = n => Intl.NumberFormat("es", {notation: "compact"}).format(n);
$("#btnCanal").onclick = async () => {
  $("#canalMsg").textContent = "Analizando tu canal y canales similares…";
  try {
    REPORT = await api("/api/channel/analyze", {method: "POST", body: {canal: $("#canalRef").value}});
    const c = REPORT.canal, m = REPORT.metricas;
    $("#canalMsg").textContent = "";
    $("#canalRes").innerHTML = `<h3><img src="${c.avatar}" style="width:32px;border-radius:50%;vertical-align:middle"> ${esc(c.nombre)}</h3>
      <div class="stats">
        <div class="stat"><b>${fmtN(c.suscriptores)}</b>suscriptores</div><div class="stat"><b>${fmtN(c.vistas)}</b>vistas totales</div>
        <div class="stat"><b>${fmtN(m.vistas_promedio || 0)}</b>vistas promedio (últimos)</div><div class="stat"><b>${m["engagement_%"] ?? "-"}%</b>engagement</div>
        <div class="stat"><b>${fmtN(m.vistas_prom_shorts || 0)}</b>prom. Shorts (${m.shorts})</div><div class="stat"><b>${fmtN(m.vistas_prom_largos || 0)}</b>prom. largos (${m.largos})</div>
        <div class="stat"><b>${m.dias_entre_videos ?? "-"}</b>días entre videos</div>
      </div>
      <p class="muted">Palabras que más funcionan: ${(m.palabras_ganadoras || []).join(", ")}</p>
      <h3>Tus videos con mejor rendimiento (vistas/día)</h3>
      <table><tr><th>Título</th><th>Vistas</th><th>Vistas/día</th><th>Publicado</th></tr>
      ${REPORT.mejores_videos.map(v => `<tr><td>${esc(v.titulo)}</td><td>${fmtN(v.vistas)}</td><td>${v.vistas_dia}</td><td>${v.publicado}</td></tr>`).join("")}</table>
      <h3>Canales similares</h3>
      <table><tr><th>Canal</th><th>Subs</th><th>Su mejor video</th></tr>
      ${(REPORT.similares || []).map(s => `<tr><td>${esc(s.nombre)}</td><td>${fmtN(s.suscriptores)}</td><td>${esc(s.mejores_videos?.[0]?.titulo || "")}</td></tr>`).join("")}</table>
      <button class="primary" id="btnIdeas" style="margin-top:14px">💡 Generar ideas listas para producir</button>
      <div id="ideas" class="ideas" style="margin-top:14px"></div>`;
    $("#btnIdeas").onclick = genIdeas;
  } catch (e) { $("#canalMsg").textContent = "❌ " + e.message; }
};
async function genIdeas() {
  $("#ideas").innerHTML = "<p class='muted'>Pensando ideas…</p>";
  try {
    const {ideas} = await api("/api/channel/ideas", {method: "POST", body: REPORT});
    $("#ideas").innerHTML = ideas.map((x, i) => `<div class="idea"><b>${esc(x.titulo)}</b><p class="muted">${esc(x.por_que)}</p>
      <small>${esc(x.formato)}</small><br><button class="primary" data-i="${i}">🎬 Producir en un clic</button></div>`).join("");
    $$("#ideas button").forEach(b => b.onclick = () => {
      const x = ideas[+b.dataset.i];
      $("#modoComercial").checked = false; $("#modoComercial").onchange({target: $("#modoComercial")});
      $("#idea").value = x.idea || x.titulo;
      $(`#formato button[data-v="${(x.formato || "").includes("16:9") ? "16:9" : "9:16"}"]`).click();
      showTab("estudio");
      $("#btnGuion").click();
    });
  } catch (e) { $("#ideas").innerHTML = "❌ " + esc(e.message); }
}

// ------------------------------------------------------------ BIBLIOTECA
let biblioMode = "videos";
segment($("#biblioSeg"), v => { biblioMode = v; loadLibrary(); });
async function loadLibrary() {
  const box = $("#biblioList");
  if (biblioMode === "videos") {
    const vids = await api("/api/library");
    box.innerHTML = vids.length ? vids.map(v => {
      const tags = v.hashtags.join(" ");
      return `<div class="item">${v.video ? `<video src="${v.video}" poster="${v.miniatura || ""}" controls preload="none"></video>` : ""}
        <h4>${esc(v.titulo)}</h4><div class="muted">${v.tipo} · ${v.formato || ""} · ${v.id.slice(0, 10)}</div>
        ${copyBtn("Título", v.titulo)}${copyBtn("Descripción", v.descripcion + "\n\n" + tags)}${copyBtn("Hashtags", tags)}
        <div class="row"><a href="${v.video}" download><button>⬇️</button></a>
        <button onclick="api('/api/library/${v.id}/open',{method:'POST'})">📁 Carpeta</button>
        <button onclick="if(confirm('¿Borrar este video?'))api('/api/library/${v.id}',{method:'DELETE'}).then(loadLibrary)">🗑️</button></div></div>`;
    }).join("") : "<p class='muted'>Aún no hay videos.</p>";
  } else {
    const ss = await api("/api/scripts");
    window._scripts = ss;
    box.innerHTML = ss.length ? ss.map((s, i) => `<div class="item"><h4>${esc(s.titulo)}</h4>
      <div class="muted">${s.guardado} · ${(s.escenas || []).length} escenas · ${s.formato || ""}</div>
      <pre>${esc((s.escenas || []).map(e => e.narracion).join(" ").slice(0, 240))}…</pre>
      <button class="primary" onclick="openScript(${i})">Abrir en Estudio</button>
      <button onclick="api('/api/scripts/${s.id}',{method:'DELETE'}).then(loadLibrary)">🗑️</button></div>`).join("") : "<p class='muted'>No hay guiones guardados.</p>";
  }
}
window.openScript = i => { const s = window._scripts[i]; showTab("estudio"); $("#idea").value = s.idea || ""; loadScript(s); };

// ------------------------------------------------------------ AJUSTES
$("#btnAjustes").onclick = async () => {
  CFG = await api("/api/config", {method: "POST", body: {anthropic_api_key: $("#kAnthropic").value,
    elevenlabs_api_key: $("#kEleven").value, fal_api_key: $("#kFal").value, youtube_api_key: $("#kYoutube").value, default_voice: $("#kVoz").value}});
  ["#kAnthropic", "#kEleven", "#kYoutube", "#kFal"].forEach(s => $(s).value = "");
  renderStatus();
  alert("Guardado");
};

init();
