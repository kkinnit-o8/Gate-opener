"""
Background hotkey gate opener / closer.

    NumPad "/"  -> open the gate  (login + ManualReleaseCheckpoint twice)
    NumPad "*"  -> close the gate (the close command set in config.json)
    Esc         -> quit (only when run in a console window, not with --background)

While it runs, the phone app's button also works: the script keeps an outgoing
connection to the ntfy.sh relay (see bridge/phone_relay.py), so it works with
Ethernet only and the phone can be on any network. On start it prints the
pairing link to open once on each phone.

The gate address, user, password and commands are read from
bridge/config.json, the same file the gate bridge uses, so the password is not
in this script.

Requires:
    pip install pynput websocket-client

Run normally to see status in a console window:
    python gate_hotkey.py

Or do one action without the keyboard listener (handy for testing):
    python gate_hotkey.py --open
    python gate_hotkey.py --close
    python gate_hotkey.py --pair     # only show the phone pairing link
    python gate_hotkey.py --shortcut # set up the iPhone shortcut (Back Tap)

Hidden, with no console window (this is what "Start Gate.vbs" does):
    python gate_hotkey.py --background
In that mode Esc does nothing, only one copy runs at a time, and
"Stop Gate.vbs" stops it.
"""

import os
import socket
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bridge"))
import gate_bridge  # noqa: E402  (shared gate code: login, open, close)
import phone_relay  # noqa: E402  (lets the phone app press the button)

try:
    import winsound
    HAS_WINSOUND = True
except ImportError:
    HAS_WINSOUND = False

NUMPAD_DIVIDE_VK = 111    # VK_DIVIDE on Windows   -> open
NUMPAD_MULTIPLY_VK = 106  # VK_MULTIPLY on Windows -> close


def beep_ok():
    if HAS_WINSOUND:
        winsound.Beep(1200, 150)
        winsound.Beep(1600, 150)


def beep_closed():
    if HAS_WINSOUND:
        winsound.Beep(1600, 150)  # falling tones = closing
        winsound.Beep(1200, 150)


def beep_fail():
    if HAS_WINSOUND:
        winsound.Beep(400, 300)


def run(action, cfg):
    """action is 'open' or 'close'. Returns (ok, message): ok is True if the gate confirmed it."""
    print("Opening gate..." if action == "open" else "Closing gate...")
    func = gate_bridge.open_gate if action == "open" else gate_bridge.close_gate
    status, result = func(cfg)
    print(result["message"])
    if status == 409:  # a press is already being handled
        return False, result["message"]
    if not result["ok"]:
        beep_fail()
    elif action == "open":
        beep_ok()
    else:
        beep_closed()
    return result["ok"], result["message"]


PID_FILE = Path(__file__).resolve().parent / "gate.pid"
SINGLE_INSTANCE_PORT = 47613  # a local port held while the script runs


def claim_single_instance():
    """Return a socket that stays open while this copy runs, or None if
    another copy already runs (it holds the port)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", SINGLE_INSTANCE_PORT))
        s.listen(1)
    except OSError:
        s.close()
        return None
    return s


def main():
    cfg = gate_bridge.load_config()
    background = "--background" in sys.argv

    if "--pair" in sys.argv:
        phone_relay.print_pairing(cfg["app_key"])
        return

    if "--shortcut" in sys.argv:
        phone_relay.ensure_shortcut_key(cfg, gate_bridge.CONFIG_FILE)
        phone_relay.print_shortcut_setup(cfg)
        return

    if "--open" in sys.argv or "--close" in sys.argv:
        ok, _ = run("open" if "--open" in sys.argv else "close", cfg)
        sys.exit(0 if ok else 1)

    lock = claim_single_instance()
    if lock is None:
        print("The gate script is already running. Not starting a second copy.")
        return
    PID_FILE.write_text(str(os.getpid()))

    # Phone app: listen for button presses through the relay, in the background.
    phone_relay.print_pairing(cfg["app_key"])
    phone_relay.PhoneRelay(cfg, lambda action: run(action, cfg)).start()

    from pynput import keyboard as pynput_keyboard

    def start(action):
        threading.Thread(target=run, args=(action, cfg), daemon=True).start()

    def on_press(key):
        vk = getattr(key, "vk", None)
        if vk == NUMPAD_DIVIDE_VK:
            start("open")
        elif vk == NUMPAD_MULTIPLY_VK:
            start("close")
        elif key == pynput_keyboard.Key.esc and not background:
            return False  # stops the listener

    if not cfg.get("close_type"):
        print("Note: the close command is not set up yet, so NumPad * will only "
              "report that. See the README.")
    if background:
        print('Listening: NumPad "/" opens, NumPad "*" closes. '
              'Stop with "Stop Gate.vbs".')
    else:
        print('Listening: NumPad "/" opens, NumPad "*" closes, Esc quits.')
    try:
        with pynput_keyboard.Listener(on_press=on_press) as listener:
            listener.join()
    finally:
        try:
            PID_FILE.unlink()
        except OSError:
            pass
        lock.close()
    print("Exiting.")


if __name__ == "__main__":
    main()
