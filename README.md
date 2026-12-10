# Gate Opener

A small web app (PWA) with one big button that opens the gate. Install it on your
phone's home screen and it works like a normal app.

## The main gate: use the gate bridge

The main gate isn't opened by a link. It's opened over a **WebSocket on the center's
local network** (`ws://192.168.157.93:19094/`): log in, then send
`ManualReleaseCheckpoint` twice. A phone browser can't do that directly, so a small
program, `bridge/gate_bridge.py`, runs on a computer at the center and does it for
the app. It sends exactly what the old hotkey script sent.

```
phone app  --(Wi-Fi)-->  gate_bridge.py on a PC  --(WebSocket)-->  gate system
```

### Set up the bridge (on a computer at the center that is always on)

1. Install Python, then run `pip install websocket-client`.
2. In the `bridge` folder, copy `config.example.json` to `config.json` and fill in
   the gate user and password. **Never commit `config.json`.** It's listed in
   `.gitignore`.
3. Check that it opens the gate: `python gate_bridge.py --test`
4. Start it: `python gate_bridge.py`. It prints an address like
   `http://192.168.1.20:8787/` and an **app key**.

### Set up a phone

1. Connect the phone to the center's Wi-Fi.
2. Open the address the bridge printed, for example `http://192.168.1.20:8787/`.
3. Tap **⚙︎**, then **+ Add gate**. Keep **Gate bridge** as the method (the address
   is filled in for you), paste the app key and save.
4. Add the page to the home screen (see below).

The button then shows the bridge's real answer: **Gate opened ✓**, or what went
wrong. For example, the gate rejected the login, or the phone isn't on the right Wi-Fi.

To start the bridge automatically, put a shortcut to `gate_bridge.py` in the
Windows Startup folder (press Win+R, type `shell:startup`).

## Publish with GitHub Pages

1. In this repository go to **Settings → Pages**.
2. Under **Build and deployment**, set **Source** to **Deploy from a branch**.
3. Choose branch **main** and folder **/ (root)**, then press **Save**.
4. After a minute the app is live at `https://<your-user>.github.io/gate-opener/`.

The published app works for gates that open with a simple link (for example a `.gif`
URL). For the main gate, open the app from the bridge's address instead. Phones
block an `https://` site from calling an `http://` address on the local network.

## Install it on your phone

- **iPhone (Safari):** open the link, tap **Share**, then **Add to Home Screen**.
- **Android (Chrome):** open the link, tap **⋮**, then **Install app** or **Add to Home screen**.

## Add a gate

1. Tap **⚙︎** and then **+ Add gate**.
2. Give it a name and paste the URL the website's gate button sends. You find that
   URL in the browser's developer tools: press F12, open the **Network** tab, press
   the gate button on the website, and copy the request's URL.
3. Pick how to send it:
   - **Gate bridge:** for gates opened through `gate_bridge.py` (the main gate).
   - **GET as image:** for `.gif` URLs. This works from any site, so try it first.
   - **GET:** a plain request to the URL.
   - **POST form data:** when the website sends form data, for example `gate=1&action=open`.
   - **POST JSON:** only works if the gate server allows requests from other sites (CORS).

With several gates you get one button per gate.

## Set up another phone

In settings, tap **Copy setup link** and send the link to the other phone. Opening
it adds the same gates there.

## Security

- **Gate URLs and tokens are stored only on the phone** (in the browser's storage).
  They are never in this repository, so publishing the site doesn't publish them.
- A setup link contains the gate URLs and tokens. Only send it to people who are
  allowed to open the gates.
- Anyone who has your unlocked phone can open the gate with the app.
- The gate password is only in `bridge/config.json` on the bridge computer. Phones
  only get the app key. If a phone is lost, delete `app_key` in `config.json` and
  restart the bridge. It makes a new key, and the old one stops working.

## Limits

- The app runs in the browser, so it can only send requests the browser allows from
  another site. A `.gif` URL or a simple GET/POST works. A gate that first needs a
  login with a password, or reads the server's answer, doesn't work from a web app.
  Those gates need a small server, or the Python script in the other project.
- Phones block `http://` addresses from an `https://` app. Gates on a local address
  like `http://192.168.x.x` usually won't work from the published site.
- For most send methods the app can't read the gate server's answer. It shows
  **Sent** instead of confirming that the gate opened.

## Files

| File | What it does |
|---|---|
| `index.html` | The page: gate buttons and settings |
| `app.js` | Sends the gate request, stores gates, makes setup links |
| `style.css` | Look and layout |
| `sw.js` | Service worker: makes the app installable and start quickly |
| `manifest.webmanifest` | App name, icon and colors for the home screen |
| `icons/` | App icons |
| `bridge/gate_bridge.py` | Runs at the center, opens the WebSocket gate for the app |
| `bridge/config.example.json` | Template for the bridge settings (copy to `config.json`) |
