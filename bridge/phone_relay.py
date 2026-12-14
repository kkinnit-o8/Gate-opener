"""
Phone relay: lets the phone app open the gate through the internet.

The gate computer only has Ethernet, so phones can't connect to it. Instead this
code keeps an outgoing connection to a free message relay (ntfy.sh) and waits.
When the button in the app is pressed, the app posts a signed "open" message to
the relay, this code receives it, opens the gate, and posts the answer back.

    phone app  --->  ntfy.sh  <---  this computer  --->  gate

Nothing secret is sent through the relay:
  * The topic names are derived from the app key, and the key itself is never sent.
  * Every message is signed with the app key (HMAC-SHA256), so nobody can fake one.
  * Messages carry a time and a random number, so an old message can't be replayed.

The app key is "app_key" in bridge/config.json (made automatically on first start).
A phone gets it once, by opening the pairing link this program prints.

iPhone Shortcuts (Snarveier) can open the gate too, without a browser. Shortcuts
can't do HMAC, so a shortcut message is signed with a plain SHA-256 hash and its
own key, "shortcut_key" in config.json (made by gate_hotkey.py --shortcut).
Delete that key to switch shortcuts off; the app is not affected. A shortcut
message is one line of text:

    sc1 <time, ISO 8601> <random number> <sha256("KEY|open|time|number")>

The answer goes to a separate reply topic as plain text, with the random number
as its title, so the shortcut can fetch just its own answer.
"""

import hashlib
import hmac
import json
import re
import secrets
import threading
import time
import urllib.request
from datetime import datetime

RELAY = "https://ntfy.sh"
APP_URL = "https://kkinnit-o8.github.io/Gate-opener/"
MAX_AGE_SEC = 120  # how old a button press may be (allows for clock differences)


def topics(key):
    def t(kind):
        return "go" + hashlib.sha256(f"gate-opener-{kind}:{key}".encode()).hexdigest()[:40]
    return t("cmd"), t("reply")


def shortcut_reply_topic(sc_key):
    return "go" + hashlib.sha256(f"gate-opener-screply:{sc_key}".encode()).hexdigest()[:40]


def shortcut_sign(sc_key, iso_time, number):
    return hashlib.sha256(f"{sc_key}|open|{iso_time}|{number}".encode()).hexdigest()


SHORTCUT_RE = re.compile(r"sc1 (\S+) (\d{1,12}) ([0-9a-fA-F]{64})")
ISO_RE = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:[.,]\d+)?(Z|[+-]\d{2}:?\d{2})")


def parse_iso_time(text):
    """'2026-12-14T20:15:03+01:00' (or ...Z) -> Unix seconds, or None."""
    m = ISO_RE.fullmatch(text)
    if not m:
        return None
    zone = "+0000" if m.group(2) == "Z" else m.group(2).replace(":", "")
    return datetime.strptime(m.group(1) + zone, "%Y-%m-%dT%H:%M:%S%z").timestamp()


def ensure_shortcut_key(cfg, config_file):
    """Make "shortcut_key" in config.json if it isn't there yet. Returns it."""
    if not cfg.get("shortcut_key"):
        data = json.loads(config_file.read_text(encoding="utf-8"))
        data["shortcut_key"] = secrets.token_hex(16)
        config_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        cfg["shortcut_key"] = data["shortcut_key"]
        print("Made a new shortcut key and saved it in config.json.")
    return cfg["shortcut_key"]


def print_shortcut_setup(cfg):
    sc_key = cfg["shortcut_key"]
    cmd_topic, _ = topics(cfg["app_key"])
    reply = shortcut_reply_topic(sc_key)
    print("iPhone shortcut (Snarveier) - the values to paste in:\n")
    print("  Text to sign (step 3), before the variables:")
    print(f"    {sc_key}|open|\n")
    print("  Send address (step 5):")
    print(f"    {RELAY}/\n")
    print("  topic (step 5):")
    print(f"    {cmd_topic}\n")
    print("  Answer address (step 7), then add the random number at the end:")
    print(f"    {RELAY}/{reply}/raw?poll=1&since=30s&title=\n")
    print("Restart the gate script (Stop Gate.vbs, then Start Gate.vbs) so it uses the key.")


def sign(key, payload):
    return hmac.new(key.encode(), payload.encode(), hashlib.sha256).hexdigest()


def pairing_link(key):
    return f"{APP_URL}#k={key}"


def print_pairing(key):
    link = pairing_link(key)
    print("Phone app: open this link once on each phone, then add it to the home screen:")
    print(f"    {link}")
    try:
        import qrcode  # optional: pip install qrcode
        qr = qrcode.QRCode(border=1)
        qr.add_data(link)
        qr.print_ascii(invert=True)
    except ImportError:
        print("    (pip install qrcode to show it as a QR code you can scan)")


class PhoneRelay:
    def __init__(self, cfg, handle_action, log=print, relay=RELAY):
        """handle_action(action) -> (ok: bool, message: str). Action is 'open' or 'close'."""
        self.key = cfg["app_key"]
        self.cmd_topic, self.reply_topic = topics(self.key)
        self.sc_key = cfg.get("shortcut_key") or ""
        self.sc_reply_topic = shortcut_reply_topic(self.sc_key) if self.sc_key else None
        self.handle_action = handle_action
        self.log = log
        self.relay = relay.rstrip("/")
        self.seen = {}  # nonce -> time, to refuse replays
        self.connected = False

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    # -- receiving --------------------------------------------------------

    def _run(self):
        since = None  # first time: only new messages
        delay = 2
        first_error = True
        while True:
            try:
                url = f"{self.relay}/{self.cmd_topic}/json"
                if since:
                    url += f"?since={since}"  # after a reconnect: what we missed
                with urllib.request.urlopen(url, timeout=90) as stream:  # relay sends keepalives
                    if not self.connected:
                        self.log("Phone relay connected. Waiting for button presses.")
                    self.connected = True
                    first_error = True
                    delay = 2
                    for line in stream:
                        event = json.loads(line)
                        if event.get("event") == "message":
                            since = event["id"]  # resume here after a reconnect
                            self._handle(event.get("message", ""))
            except Exception as e:
                if self.connected or first_error:
                    self.log(f"Phone relay: no connection ({e}). Retrying...")
                    first_error = False
                self.connected = False
                time.sleep(delay)
                delay = min(delay * 2, 60)

    def _handle(self, text):
        if text.startswith("sc1 "):
            return self._handle_shortcut(text)
        try:
            outer = json.loads(text)
            payload, sig = outer["p"], outer["s"]
            if not hmac.compare_digest(sig, sign(self.key, payload)):
                return self.log("Phone relay: ignored a message with a wrong signature.")
            msg = json.loads(payload)
            action, sent_ms, nonce = msg["a"], int(msg["t"]), str(msg["n"])
        except Exception:
            return  # not one of ours

        now = time.time()
        self.seen = {n: t for n, t in self.seen.items() if now - t < 2 * MAX_AGE_SEC}
        if abs(now - sent_ms / 1000) > MAX_AGE_SEC:
            return self.log("Phone relay: ignored an old button press.")
        if nonce in self.seen:
            return
        self.seen[nonce] = now

        if action not in ("open", "close"):
            return self._reply(nonce, False, f"Unknown action '{action}'")
        self.log(f"Phone: {action} gate...")
        ok, message = self.handle_action(action)
        self._reply(nonce, ok, message)

    def _handle_shortcut(self, text):
        m = SHORTCUT_RE.fullmatch(text.strip())
        if not m or not self.sc_key:
            return self.log("Phone relay: ignored a shortcut message (shortcuts not set up, or bad format).")
        iso_time, number, sig = m.groups()

        def answer(message):
            self._reply_shortcut(number, message)

        if not hmac.compare_digest(sig.lower(), shortcut_sign(self.sc_key, iso_time, number)):
            self.log("Phone relay: ignored a shortcut with a wrong signature.")
            return answer("Feil: Signaturen stemmer ikke. Sjekk nøkkelen i Tekst-handlingen.")
        sent = parse_iso_time(iso_time)
        if sent is None:
            return answer("Feil: Klokkeslett mangler. Slå på ISO 8601-tid i Formater dato.")

        now = time.time()
        self.seen = {n: t for n, t in self.seen.items() if now - t < 2 * MAX_AGE_SEC}
        if abs(now - sent) > MAX_AGE_SEC:
            self.log("Phone relay: ignored an old shortcut press.")
            return answer(f"Feil: Telefonen og PC-en har {int(abs(now - sent))} sekunders forskjell i klokka.")
        nonce = "sc:" + number
        if nonce in self.seen:
            return
        self.seen[nonce] = now

        self.log("Phone shortcut: open gate...")
        ok, message = self.handle_action("open")
        answer("Port åpnet ✓" if ok else f"Feil: {message}")

    def _reply_shortcut(self, number, message):
        try:
            req = urllib.request.Request(f"{self.relay}/{self.sc_reply_topic}",
                                         data=message.encode("utf-8"), method="POST",
                                         headers={"Title": number})
            urllib.request.urlopen(req, timeout=15).close()
        except Exception as e:
            self.log(f"Phone relay: could not send the shortcut answer ({e}).")

    # -- answering --------------------------------------------------------

    def _reply(self, nonce, ok, message):
        payload = json.dumps({"n": nonce, "ok": ok, "m": message, "t": int(time.time() * 1000)})
        body = json.dumps({"p": payload, "s": sign(self.key, payload)}).encode()
        try:
            req = urllib.request.Request(f"{self.relay}/{self.reply_topic}", data=body, method="POST")
            urllib.request.urlopen(req, timeout=15).close()
        except Exception as e:
            self.log(f"Phone relay: could not send the answer ({e}).")
