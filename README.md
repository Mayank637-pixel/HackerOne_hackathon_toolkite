# Browser Integrity & Virtual Audio Loopback Prototype

Security assessment prototype developed for authorized hackathon evaluation of client-side proctoring signals, OS-level input/audio capture, and PipeWire virtual microphone routing on Linux.

> **Disclaimer:** For authorized security research, integrity testing, and defensive evaluation only. Rotate any test API keys and restore default system audio settings after testing.

## Repository Contents (4 Core Files)

| File | Role |
| :--- | :--- |
| `manifest.json` | Chrome Manifest V3 configuration injecting `hook.js` into the `MAIN` world at `document_start` across frames (`<all_urls>`). |
| `hook.js` | Overrides `Document.prototype` visibility/fullscreen getters (`hidden`, `visibilityState`, `fullscreenElement`), forces `Document.prototype.hasFocus()` to return `true`, filters visibility/focus/fullscreen/pointerlock event listeners, and masks `toString()` on the wrapped `addEventListener`. |
| `record_trigger.py` | Listens to Linux kernel input events via `evdev` (`/dev/input/event3`, configurable `--key` and `--toggle`) to start/stop `parecord` capture from a PipeWire output monitor stream and atomically publish `q_*.wav` files into `~/chakra_inbox/`. |
| `agent_worker.py` | Watches `~/chakra_inbox/` for `q_*.wav` files, sends audio directly to `gemini-3.5-flash-lite` (`google-genai`) with spoken-style system instructions and rolling turn history, synthesizes paced speech locally via `piper` (`en_US-ryan-medium`), converts output to 48 kHz stereo via `ffmpeg`, plays it into `ai_virtual_sink`, and cleans up temporary audio files. |

## Prerequisites & Setup

### 1. System Dependencies (Ubuntu / PipeWire)
* **PipeWire / PulseAudio CLI tools:** `pactl`, `parecord`, `paplay`
* **Audio conversion:** `ffmpeg`
* **Python packages:**
  * System or `evdev` package for `/dev/input/event*` access (ensure the running user has permissions on the input device)
  * Virtual environment (`~/chakra_agent/.venv`) with `google-genai` and `piper-tts` installed
* **Piper voice model:** Place `en_US-ryan-medium.onnx` inside `~/chakra_agent/` (or update `VOICE_MODEL` in `agent_worker.py`).

### 2. PipeWire Virtual Sink & Virtual Mic
Create a virtual playback sink (`ai_virtual_sink`) and remap its monitor (`ai_virtual_sink.monitor`) into a virtual microphone source (`ai_virtual_mic`):

```bash
pactl load-module module-null-sink media.class=Audio/Sink sink_name=ai_virtual_sink channel_map=front-left,front-right
pactl load-module module-remap-source \
  source_name=ai_virtual_mic \
  master=ai_virtual_sink.monitor \
  source_properties=device.description="Built-in_Virtual_Mic"
pactl set-default-source ai_virtual_mic
```

### 3. Chrome Extension (`manifest.json` + `hook.js`)
1. Open `chrome://extensions` and enable **Developer mode**.
2. Click **Load unpacked** and select the folder containing `manifest.json` and `hook.js`.
3. Refresh any open target tabs after changing the default PipeWire audio source so WebRTC picks up the updated device.

### 4. Running the Capture & Worker Processes
Before running `record_trigger.py`, replace the example `bluez_output.*` sink monitor name with your active output sink's `.monitor` stream (`pactl list short sources`) and verify your keyboard event path (`/dev/input/event*`).

```bash
# Terminal 1: Start push-to-record trigger (default: KEY_LEFTCTRL)
python3 record_trigger.py --key KEY_LEFTCTRL

# Terminal 2: Start multimodal + TTS worker
export GEMINI_API_KEY="YOUR_API_KEY"
~/chakra_agent/.venv/bin/python agent_worker.py
```

## Notes & Known Constraints
* `record_trigger.py` currently targets `/dev/input/event3` and a Bluetooth sink monitor string adjust both to match your machine's input device and active PipeWire monitor node.
* `agent_worker.py` requires `ffmpeg` in `PATH` inside `stream_to_virtual_mic()` to resample synthesized WAV output to `48000` Hz stereo before calling `paplay`.
* All temporary `.wav` chunks and `q_*.wav` inputs are removed in a `finally` block after processing.
