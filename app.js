// Gate Opener PWA
// Gates are stored only on this phone (localStorage), never in the repository,
// so tokens in gate URLs are not published with the site.

const STORAGE_KEY = "gate-opener.gates";
const TIMEOUT_MS = 10000;

const $ = (sel) => document.querySelector(sel);

// ---------------------------------------------------------------------------
// Storage
// ---------------------------------------------------------------------------

function loadGates() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || [];
  } catch {
    return [];
  }
}

function saveGates(gates) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(gates));
}

// ---------------------------------------------------------------------------
// Sending the gate request
// ---------------------------------------------------------------------------

// Load the URL as an image. Browsers allow this to any site without CORS,
// which is why many gate systems use a .gif URL as their "open" command.
function sendAsImage(url) {
  return new Promise((resolve) => {
    const img = new Image();
    const timer = setTimeout(() => resolve("unknown"), TIMEOUT_MS);
    img.onload = () => { clearTimeout(timer); resolve("ok"); };
    // onerror also fires when the server answered with something that is not
    // an image, so the gate may still have opened.
    img.onerror = () => { clearTimeout(timer); resolve("unknown"); };
    const sep = url.includes("?") ? "&" : "?";
    img.src = url + sep + "_t=" + Date.now(); // avoid cached responses
  });
}

async function sendWithFetch(gate) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  const opts = { method: "GET", mode: "no-cors", cache: "no-store", signal: controller.signal };

  if (gate.method === "post-form") {
    opts.method = "POST";
    opts.headers = { "Content-Type": "application/x-www-form-urlencoded" };
    opts.body = gate.body || "";
  } else if (gate.method === "post-json") {
    opts.method = "POST";
    opts.mode = "cors"; // JSON needs the server to allow cross-site requests
    opts.headers = { "Content-Type": "application/json" };
    opts.body = gate.body || "{}";
  }

  try {
    const res = await fetch(gate.url, opts);
    // In no-cors mode the answer is hidden from us: we only know it was sent.
    if (res.type === "opaque") return "sent";
    return res.ok ? "ok" : "fail";
  } catch {
    return "fail";
  } finally {
    clearTimeout(timer);
  }
}

// Ask gate_bridge.py to open the gate. It answers whether the gate confirmed it.
async function sendToBridge(gate) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 20000); // login + 2 releases
  try {
    const res = await fetch(gate.url.replace(/\/+$/, "") + "/open", {
      method: "POST",
      mode: "cors",
      cache: "no-store",
      headers: { "X-Gate-Key": gate.key || "" },
      signal: controller.signal,
    });
    const data = await res.json().catch(() => ({}));
    return { result: data.ok ? "ok" : "fail", message: data.message };
  } catch {
    return { result: "fail", message: "Could not reach the bridge. Are you on the right Wi-Fi?" };
  } finally {
    clearTimeout(timer);
  }
}

async function sendGate(gate) {
  if (gate.method === "bridge") return sendToBridge(gate);
  const result = gate.method === "image" ? await sendAsImage(gate.url) : await sendWithFetch(gate);
  return { result };
}

// ---------------------------------------------------------------------------
// Home screen
// ---------------------------------------------------------------------------

function renderHome() {
  const gates = loadGates();
  const box = $("#gates");
  box.innerHTML = "";
  box.classList.toggle("many", gates.length > 1);
  $("#empty").hidden = gates.length > 0;

  gates.forEach((gate) => {
    const btn = document.createElement("button");
    btn.className = "gate-btn";
    btn.textContent = gates.length > 1 ? gate.name : "Open " + gate.name;
    btn.addEventListener("click", () => openGate(gate, btn));
    box.appendChild(btn);
  });
}

async function openGate(gate, btn) {
  if (btn.classList.contains("busy")) return; // ignore double taps
  btn.classList.remove("ok", "fail");
  btn.classList.add("busy");
  navigator.vibrate?.(30);

  const { result, message } = await sendGate(gate);

  btn.classList.remove("busy");
  if (result === "fail") {
    btn.classList.add("fail");
    navigator.vibrate?.([80, 60, 80]);
    toast(message ? gate.name + ": " + message : "Could not reach " + gate.name + ". Check your connection.");
    setTimeout(() => btn.classList.remove("fail"), 2500);
  } else {
    void btn.offsetWidth; // restart the animation
    btn.classList.add("ok");
    navigator.vibrate?.(60);
    toast(message ? gate.name + ": " + message + (result === "ok" ? " ✓" : "")
                  : result === "ok" ? gate.name + " opening ✓" : "Sent to " + gate.name);
  }
}

let toastTimer;
function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2500);
}

// ---------------------------------------------------------------------------
// Settings
// ---------------------------------------------------------------------------

let editingIndex = null;

function showSettings(show) {
  $("#settings").hidden = !show;
  $("#home").hidden = show;
  $("#settingsBtn").hidden = show;
  if (show) renderGateList(); else { hideForm(); renderHome(); }
}

function renderGateList() {
  const list = $("#gateList");
  list.innerHTML = "";
  loadGates().forEach((gate, i) => {
    const li = document.createElement("li");
    const info = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = gate.name;
    const url = document.createElement("div");
    url.className = "url";
    url.textContent = gate.url.replace(/(token|key|password|pass|pwd)=[^&]*/gi, "$1=•••");
    info.append(name, url);

    const actions = document.createElement("div");
    actions.className = "actions";
    actions.append(
      smallBtn("↑", () => moveGate(i, -1), i === 0),
      smallBtn("Edit", () => showForm(i))
    );
    li.append(info, actions);
    list.appendChild(li);
  });
}

function smallBtn(label, onClick, disabled = false) {
  const b = document.createElement("button");
  b.className = "secondary";
  b.textContent = label;
  b.disabled = disabled;
  b.addEventListener("click", onClick);
  return b;
}

function moveGate(i, dir) {
  const gates = loadGates();
  const [g] = gates.splice(i, 1);
  gates.splice(i + dir, 0, g);
  saveGates(gates);
  renderGateList();
}

function showForm(index = null) {
  editingIndex = index;
  const form = $("#gateForm");
  const gate = index === null
    ? { name: "", url: "", method: "bridge", body: "", key: "" }
    : loadGates()[index];
  form.name.value = gate.name;
  form.url.value = gate.url;
  form.method.value = gate.method;
  form.body.value = gate.body || "";
  form.key.value = gate.key || "";
  $("#formTitle").textContent = index === null ? "Add gate" : "Edit gate";
  $("#deleteGate").hidden = index === null;
  updateFormHints();
  form.hidden = false;
  $("#addGate").hidden = true;
  form.name.focus();
}

function hideForm() {
  $("#gateForm").hidden = true;
  $("#addGate").hidden = false;
  editingIndex = null;
}

function updateFormHints() {
  const form = $("#gateForm");
  $("#bodyLabel").hidden = !form.method.value.startsWith("post");
  $("#keyLabel").hidden = form.method.value !== "bridge";
  // When the app is opened from the bridge itself, fill in its address.
  if (form.method.value === "bridge" && !form.url.value && location.port === "8787") {
    form.url.value = location.origin;
  }
  $("#httpWarn").hidden = !(location.protocol === "https:" && /^http:\/\//i.test(form.url.value.trim()));
}

function onSubmit(e) {
  e.preventDefault();
  const form = e.target;
  const gate = {
    name: form.name.value.trim(),
    url: form.url.value.trim(),
    method: form.method.value,
    body: form.body.value.trim(),
    key: form.key.value.trim(),
  };
  const gates = loadGates();
  if (editingIndex === null) gates.push(gate); else gates[editingIndex] = gate;
  saveGates(gates);
  hideForm();
  renderGateList();
  toast("Saved");
}

function onDelete() {
  if (editingIndex === null) return;
  const gates = loadGates();
  if (!confirm("Delete " + gates[editingIndex].name + "?")) return;
  gates.splice(editingIndex, 1);
  saveGates(gates);
  hideForm();
  renderGateList();
}

// ---------------------------------------------------------------------------
// Setup links: #setup=<base64 JSON> adds gates to a new phone.
// The part after # is never sent to the web server.
// ---------------------------------------------------------------------------

function encodeSetup(gates) {
  const bytes = new TextEncoder().encode(JSON.stringify(gates));
  let bin = "";
  bytes.forEach((b) => (bin += String.fromCharCode(b)));
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function decodeSetup(text) {
  const bin = atob(text.replace(/-/g, "+").replace(/_/g, "/"));
  const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0));
  return JSON.parse(new TextDecoder().decode(bytes));
}

async function shareSetup() {
  const gates = loadGates();
  if (!gates.length) return toast("Add a gate first");
  const link = location.origin + location.pathname + "#setup=" + encodeSetup(gates);
  try {
    await navigator.clipboard.writeText(link);
    toast("Setup link copied");
  } catch {
    prompt("Copy this setup link:", link);
  }
}

function importFromLink() {
  const m = location.hash.match(/^#setup=(.+)$/);
  if (!m) return;
  history.replaceState(null, "", location.pathname); // remove it from the address bar
  try {
    const incoming = decodeSetup(m[1]);
    if (!Array.isArray(incoming)) throw new Error();
    const names = incoming.map((g) => g.name).join(", ");
    if (!confirm("Add these gates to this phone?\n\n" + names)) return;
    const gates = loadGates();
    incoming.forEach((g) => {
      if (!g || !g.name || !g.url) return;
      const clean = { name: String(g.name), url: String(g.url),
                      method: g.method || "image", body: g.body || "",
                      key: g.key || "" };
      const i = gates.findIndex((x) => x.name === clean.name);
      if (i >= 0) gates[i] = clean; else gates.push(clean);
    });
    saveGates(gates);
    toast("Gates added");
  } catch {
    toast("That setup link is not valid");
  }
}

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------

$("#settingsBtn").addEventListener("click", () => showSettings(true));
$("#closeSettings").addEventListener("click", () => showSettings(false));
$("#addGate").addEventListener("click", () => showForm());
$("#cancelForm").addEventListener("click", hideForm);
$("#deleteGate").addEventListener("click", onDelete);
$("#gateForm").addEventListener("submit", onSubmit);
$("#gateForm").method.addEventListener("change", updateFormHints);
$("#gateForm").url.addEventListener("input", updateFormHints);
$("#shareSetup").addEventListener("click", shareSetup);

importFromLink();
renderHome();

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js");
}
