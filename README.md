# Gate Opener

A phone app with one big button that opens the main gate. It needs no settings.
It works while `gate_hotkey.py` is running on the gate computer.

```
phone app  --->  ntfy.sh relay  <---  gate_hotkey.py on the gate PC  --->  gate
          (internet)           (outgoing connection, Ethernet is fine)   (local network)
```

The gate computer only connects **out** to a free message relay (ntfy.sh) and
waits there. Phones don't need to be on the same network: Wi-Fi or mobile data
both work. When the button is pressed, the script does exactly what NumPad `/`
does: it logs in and sends `ManualReleaseCheckpoint` twice.

## 1. The gate computer (once)

1. Install Python, then:
   ```
   pip install pynput websocket-client qrcode
   ```
   (`qrcode` is optional. It shows the pairing link as a QR code.)
2. In the `bridge` folder, copy `config.example.json` to `config.json` and fill in
   the gate user and password. **Never commit `config.json`.** It's in `.gitignore`.
3. Start the script:
   ```
   python hotkey/gate_hotkey.py
   ```
   It prints a **pairing link** and a QR code, then:
   `Phone relay connected. Waiting for button presses.`
   NumPad `/` and `*` keep working as before.

**Start with Windows, no console window:** right-click `Start Gate.vbs` →
**Create shortcut**, then move the shortcut into the Startup folder (Win+R →
`shell:startup`). Double-click `Start Gate.vbs` once to start it now.
- Output goes to `gate_log.txt` in the repo folder (it also holds the pairing link).
- Only one copy runs; starting it again does nothing.
- In this hidden mode Esc does **not** stop it. Use `Stop Gate.vbs`.

## 2. Each phone (once)

1. Scan the QR code, or open the pairing link on the phone.
2. Add the page to the home screen:
   - **iPhone (Safari):** Share → **Add to Home Screen**
   - **Android (Chrome):** ⋮ → **Install app** / **Add to Home screen**

After that you just open the app and tap **Open gate**. The app shows the gate's
real answer: **Gate opened ✓**, or what went wrong. For example, the computer isn't
running the script, or the gate rejected the login.

To see the pairing link again: `python hotkey/gate_hotkey.py --pair`

## Publish with GitHub Pages (once)

Settings → Pages → Source **Deploy from a branch**, branch **main**, folder **/ (root)**.
The app is then at `https://kkinnit-o8.github.io/Gate-opener/`.

## Security

- **The gate password never leaves the gate computer.** It's only in `bridge/config.json`.
- Phones get an **app key** from the pairing link. Only paired phones can open the gate:
  every button press is signed with the key, and the key itself is never sent.
  Old or repeated messages are ignored, so a press can't be replayed later.
- The app key is `app_key` in `bridge/config.json`. **If a phone is lost**, empty
  `app_key` and restart the script. It makes a new key, all phones stop working,
  and you pair the phones you still trust again.
- Anyone who has the pairing link can open the gate. Only share it with people
  who are allowed to.

## Limits

- The gate computer needs internet access and the script must be running.
- It depends on the free ntfy.sh service. Without an account it allows a few
  hundred messages a day per internet address, which is plenty for a gate. If
  ntfy.sh is down, the phone button doesn't work, but the hotkey does.

## Files

| File | What it does |
|---|---|
| `index.html`, `app.js`, `style.css` | The phone app: one button |
| `sw.js`, `manifest.webmanifest`, `icons/` | Make it installable on the home screen |
| `hotkey/gate_hotkey.py` | Run this on the gate PC: hotkeys and the phone button |
| `bridge/phone_relay.py` | Receives button presses from the relay and checks them |
| `bridge/gate_bridge.py` | Gate code: login, open, close (and config loading) |
| `bridge/config.example.json` | Template for `bridge/config.json` |
