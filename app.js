// Gate Opener: one button that asks the gate computer to open the gate.
//
// The gate computer (gate_hotkey.py) waits on the ntfy.sh relay. Pressing the
// button posts a signed "open" message there; the computer opens the gate and
// posts back the answer. See bridge/phone_relay.py for the other side.
//
// The app key comes from the pairing link (…/gate-opener/#k=KEY) printed by
// gate_hotkey.py. It's kept on this phone only and never sent anywhere: messages
// are only signed with it.

const RELAY = "https://ntfy.sh";
const KEY_STORAGE = "gate-opener.key";
const ANSWER_TIMEOUT_MS = 25000;

// Adding "&open" to the address (…/#k=KEY&open) presses the button as soon as
// the page loads. That's the shortcut link: phone shortcuts open it.
const AUTO_OPEN = /[#&]open(&|$)/.test(location.hash);

const btn = document.getElementById("gateBtn");
const statusEl = document.getElementById("status");

// ---------------------------------------------------------------------------
// Key from the pairing link
// ---------------------------------------------------------------------------

function getKey() {
  const m = location.hash.match(/[#&]k=([\w-]+)/);
  if (m) {
    localStorage.setItem(KEY_STORAGE, m[1]);
    // Drop "&open" so a reload or going back doesn't open the gate again.
    history.replaceState(null, "", location.pathname + "#k=" + m[1]);
    return m[1];
  }
  const saved = localStorage.getItem(KEY_STORAGE);
  if (saved) {
    // Keep the key in the address too: on iPhone the home-screen app gets its
    // own storage, so it reads the key from the address it was saved with.
    history.replaceState(null, "", location.pathname + "#k=" + saved);
  }
  return saved;
}

// ---------------------------------------------------------------------------
// Signing (must match phone_relay.py)
// ---------------------------------------------------------------------------

const enc = new TextEncoder();
const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");

async function sha256Hex(text) {
  return hex(await crypto.subtle.digest("SHA-256", enc.encode(text)));
}

async function topic(key, kind) {
  return "go" + (await sha256Hex(`gate-opener-${kind}:${key}`)).slice(0, 40);
}

async function hmacHex(key, text) {
  const k = await crypto.subtle.importKey("raw", enc.encode(key),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", k, enc.encode(text)));
}

// ---------------------------------------------------------------------------
// Pressing the button
// ---------------------------------------------------------------------------

// Start listening for the answer first, then send the command.
function waitForAnswer(key, replyTopic, nonce, ready) {
  return new Promise((resolve) => {
    const es = new EventSource(`${RELAY}/${replyTopic}/sse`);
    const finish = (answer) => { clearTimeout(timer); es.close(); resolve(answer); };
    const timer = setTimeout(() => finish({ ok: false, timeout: true }), ANSWER_TIMEOUT_MS);
    let sent = false;
    es.onopen = () => { if (!sent) { sent = true; ready(); } }; // send once, even if it reconnects
    es.onmessage = async (e) => {
      try {
        const { p, s } = JSON.parse(JSON.parse(e.data).message);
        if (s !== (await hmacHex(key, p))) return; // not from the gate computer
        const answer = JSON.parse(p);
        if (answer.n === nonce) finish({ ok: answer.ok, message: answer.m });
      } catch { /* ignore other messages */ }
    };
  });
}

async function press(key, action) {
  const nonce = hex(crypto.getRandomValues(new Uint8Array(12)));
  const payload = JSON.stringify({ a: action, t: Date.now(), n: nonce });
  const body = JSON.stringify({ p: payload, s: await hmacHex(key, payload) });
  const [cmdTopic, replyTopic] = await Promise.all([topic(key, "cmd"), topic(key, "reply")]);

  let sendError = null;
  const answer = await waitForAnswer(key, replyTopic, nonce, async () => {
    try {
      const res = await fetch(`${RELAY}/${cmdTopic}`, { method: "POST", body });
      if (!res.ok) throw new Error(res.status);
    } catch (e) {
      sendError = e;
    }
  });
  if (sendError && answer.timeout) return { ok: false, message: "No internet connection." };
  if (answer.timeout) {
    return { ok: false, message: "No answer from the gate computer. Is it on and running gate_hotkey.py?" };
  }
  return answer;
}

function setStatus(text, kind = "") {
  statusEl.textContent = text;
  statusEl.className = "status " + kind;
}

async function onPress(key) {
  if (btn.classList.contains("busy")) return; // ignore double taps
  btn.classList.remove("ok", "fail");
  btn.classList.add("busy");
  btn.textContent = "Opening…";
  setStatus("");
  navigator.vibrate?.(30);

  const result = await press(key, "open");

  btn.classList.remove("busy");
  btn.textContent = "Open gate";
  void btn.offsetWidth; // restart the animation
  if (result.ok) {
    btn.classList.add("ok");
    navigator.vibrate?.(60);
    setStatus((result.message || "Gate opened") + " ✓", "ok");
  } else {
    btn.classList.add("fail");
    navigator.vibrate?.([80, 60, 80]);
    setStatus(result.message || "Didn't work", "fail");
    setTimeout(() => btn.classList.remove("fail"), 2500);
  }
}

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------

const key = getKey();
if (key) {
  btn.hidden = false;
  btn.addEventListener("click", () => onPress(key));

  const shortcutUrl = location.origin + location.pathname + "#k=" + key + "&open";
  const copyBtn = document.getElementById("copyShortcut");
  copyBtn.hidden = false;
  copyBtn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(shortcutUrl);
      copyBtn.textContent = "Shortcut link copied ✓";
    } catch {
      prompt("Copy this shortcut link:", shortcutUrl);
    }
    setTimeout(() => (copyBtn.textContent = "Copy shortcut link"), 3000);
  });

  if (AUTO_OPEN) onPress(key);
} else {
  document.getElementById("notPaired").hidden = false;
}

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js");
}
