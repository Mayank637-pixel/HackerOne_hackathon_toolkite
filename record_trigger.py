import argparse
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
import evdev
from evdev import InputDevice, ecodes

INBOX_DIR = Path.home() / "chakra_inbox"
TMP_WAV = INBOX_DIR / ".recording_active.wav"


def find_keyboard() -> InputDevice:
    return InputDevice("/dev/input/event3")


def start_recording(proc_holder: list):
    if proc_holder[0] is not None:
        return
    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    if TMP_WAV.exists():
        TMP_WAV.unlink()

    cmd = [
    "parecord",
     "-d", "bluez_output.XX_XX_XX_XX_XX_XX.monitor", # needed to be changed to your bluetooth device name, you can find it by running `parecord -l`
    "--file-format=wav",
    "--rate=16000",
    "--channels=1",
    str(TMP_WAV),
    ]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    proc_holder[0] = proc


def stop_and_publish(proc_holder: list):
    proc = proc_holder[0]
    if proc is None:
        return
    proc_holder[0] = None

    # Allow parecord to flush the WAV header cleanly
    proc.send_signal(signal.SIGINT)
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()

    time.sleep(0.08)
    if TMP_WAV.exists() and TMP_WAV.stat().st_size > 44:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        final_path = INBOX_DIR / f"q_{ts}.wav"
        os.replace(TMP_WAV, final_path)  # Atomic move into watched folder


def main():
    parser = argparse.ArgumentParser(description="Push-to-record Chrome audio into ~/chakra_inbox")
    parser.add_argument(
        "--key",
        default="KEY_LEFTCTRL",
        help="evdev key name (default: KEY_RIGHTCTRL, e.g. KEY_F9, KEY_RIGHTALT)",
    )
    parser.add_argument(
        "--toggle",
        action="store_true",
        help="Press once to start recording, press again to stop and save",
    )
    args = parser.parse_args()

    key_code = getattr(ecodes, args.key, None)
    if key_code is None:
        print(f"Unknown key name: {args.key}", file=sys.stderr)
        sys.exit(1)

    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    dev = find_keyboard()
    proc_holder = [None]
    toggled_on = False

    def cleanup(signum=None, frame=None):
        stop_and_publish(proc_holder)
        sys.exit(0)

    signal.signal(signal.SIGINT, cleanup)
    signal.signal(signal.SIGTERM, cleanup)

    for event in dev.read_loop():
        if event.type != ecodes.EV_KEY or event.code != key_code:
            continue

        # event.value: 1 = key down, 0 = key up, 2 = key auto-repeat
        if not args.toggle:
            if event.value == 1:
                start_recording(proc_holder)
            elif event.value == 0:
                stop_and_publish(proc_holder)
        else:
            if event.value == 1:
                if not toggled_on:
                    toggled_on = True
                    start_recording(proc_holder)
                else:
                    toggled_on = False
                    stop_and_publish(proc_holder)


if __name__ == "__main__":
    main()
