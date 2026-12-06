import os
import re
import subprocess
import sys
import time
import wave
from pathlib import Path
from google import genai
from google.genai import types

INBOX_DIR = Path.home() / "chakra_inbox"
WORK_DIR = Path.home() / "chakra_agent"
VOICE_MODEL = WORK_DIR / "en_US-ryan-medium.onnx"
VIRTUAL_MIC_DEVICE = "ai_virtual_sink"
MODEL_ID = "gemini-3.5-flash-lite"

SYSTEM_PROMPT = (
    "You are answering live spoken technical interview questions as a sharp, "
    "articulate engineering candidate. Listen carefully to the interviewer's audio "
    "question and give a concise, natural spoken answer (3 to 5 sentences max unless "
    "more depth is explicitly requested). Speak in first person using everyday "
    "conversational phrasing. NEVER use markdown, bullet points, numbered lists, "
    "asterisks, code blocks, or symbols that sound unnatural when read aloud. "
    "Include occasional natural transitions like 'Sure,', 'So the main trade-off here is', "
    "or 'In practice,' so it sounds like real human speech."
)


def wait_until_stable(path: Path, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    prev_size = -1
    while time.time() < deadline:
        if not path.exists():
            return False
        size = path.stat().st_size
        if size > 44 and size == prev_size:
            return True
        prev_size = size
        time.sleep(0.1)
    return path.exists() and path.stat().st_size > 44


def generate_spoken_reply(client: genai.Client, history: list, wav_path: Path) -> str:
    audio_bytes = wav_path.read_bytes()
    user_turn = types.Content(
        role="user",
        parts=[
            types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav"),
            types.Part.from_text(text="Answer the interviewer's question naturally as spoken audio."),
        ],
    )
    history.append(user_turn)

    response = client.models.generate_content(
        model=MODEL_ID,
        contents=history,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.6,
            max_output_tokens=260,
        ),
    )

    reply_text = (response.text or "").strip()
    # Strip any stray markdown characters just in case
    reply_text = re.sub(r"[*#`_~]", "", reply_text)
    reply_text = re.sub(r"\s+", " ", reply_text).strip()

    if reply_text:
        history.append(
            types.Content(
                role="model",
                parts=[types.Part.from_text(text=reply_text)],
            )
        )
        # Keep last 8 turns (4 Q&A pairs) so latency stays low
        if len(history) > 8:
            del history[:-8]

    return reply_text


def synthesize_with_pauses(text: str, out_wav: Path):
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    if not sentences:
        sentences = [text]

    chunk_files = []
    sample_rate = 22050
    sampwidth = 2
    nchannels = 1

    try:
        for idx, sentence in enumerate(sentences):
            chunk_path = WORK_DIR / f".tts_chunk_{idx}.wav"
            proc = subprocess.run(
                [
                    sys.executable, "-m", "piper",
                    "--model", str(VOICE_MODEL),
                    "--length-scale", "1.08",
                    "--sentence-silence", "0.25",
                    "--output_file", str(chunk_path),
                ],
                input=sentence.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            if chunk_path.exists():
                chunk_files.append(chunk_path)

        if not chunk_files:
            return

        with wave.open(str(chunk_files[0]), "rb") as w0:
            nchannels = w0.getnchannels()
            sampwidth = w0.getsampwidth()
            sample_rate = w0.getframerate()

        # 0.35s natural pause between sentences
        pause_frames = b"\x00" * int(sample_rate * 0.35 * sampwidth * nchannels)

        with wave.open(str(out_wav), "wb") as out_w:
            out_w.setnchannels(nchannels)
            out_w.setsampwidth(sampwidth)
            out_w.setframerate(sample_rate)

            for idx, cpath in enumerate(chunk_files):
                with wave.open(str(cpath), "rb") as cw:
                    out_w.writeframes(cw.readframes(cw.getnframes()))
                if idx < len(chunk_files) - 1:
                    out_w.writeframes(pause_frames)
    finally:
        for cpath in chunk_files:
            if cpath.exists():
                cpath.unlink()


def stream_to_virtual_mic(wav_path: Path):
    if not wav_path.exists():
        return
    fixed_wav = wav_path.with_name(".reply_48k.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(wav_path), "-ar", "48000", "-ac", "2", str(fixed_wav)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    subprocess.run(
        ["paplay", f"--device={VIRTUAL_MIC_DEVICE}", str(fixed_wav)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if fixed_wav.exists():
        fixed_wav.unlink()


def main():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("ERROR: GEMINI_API_KEY environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    if not VOICE_MODEL.exists():
        print(f"ERROR: Voice model not found at {VOICE_MODEL}", file=sys.stderr)
        sys.exit(1)

    INBOX_DIR.mkdir(parents=True, exist_ok=True)
    client = genai.Client(api_key=api_key)
    history = []
    reply_wav = WORK_DIR / ".reply_out.wav"

    print(f"[agent_worker] Watching {INBOX_DIR} -> streaming to {VIRTUAL_MIC_DEVICE}...", flush=True)

    while True:
        files = sorted(INBOX_DIR.glob("q_*.wav"))
        if not files:
            time.sleep(0.15)
            continue

        q_file = files[0]
        if not wait_until_stable(q_file):
            if q_file.exists():
                q_file.unlink()
            continue

        try:
            print(f"[agent_worker] Processing {q_file.name}...", flush=True)
            reply_text = generate_spoken_reply(client, history, q_file)
            print(f"[agent_worker] Reply: {reply_text}", flush=True)

            if reply_text:
                if reply_wav.exists():
                    reply_wav.unlink()
                synthesize_with_pauses(reply_text, reply_wav)
                stream_to_virtual_mic(reply_wav)
        except Exception as exc:
            print(f"[agent_worker] Error on {q_file.name}: {exc}", file=sys.stderr, flush=True)
        finally:
            if q_file.exists():
                q_file.unlink()
            if reply_wav.exists():
                reply_wav.unlink()
            print("[agent_worker] Cleaned up and waiting for next file.", flush=True)


if __name__ == "__main__":
    main()
