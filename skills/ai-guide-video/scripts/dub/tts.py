"""Generate one narration clip with ElevenLabs text-to-speech.

Usage: tts.py <voice_id> <model_id> <text> <out.mp3>
The API key is read from the macOS keychain item "elevenlabs-api-key" and is never printed.
Prints: model, HTTP status, characters sent, output duration (s), chars per second.
"""
import json, os, subprocess, sys, urllib.error, urllib.request


def api_key():
    if os.environ.get("ELEVENLABS_API_KEY"):
        return os.environ["ELEVENLABS_API_KEY"]
    r = subprocess.run(["security", "find-generic-password", "-a", os.environ["USER"],
                        "-s", "elevenlabs-api-key", "-w"], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("keychain item elevenlabs-api-key not found")
    return r.stdout.strip()


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout
    return float(out.strip() or 0)


def main():
    voice_id, model_id, text, out = sys.argv[1:5]
    body = json.dumps({"text": text, "model_id": model_id}).encode()
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128",
        data=body, headers={"xi-api-key": api_key(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as f:
            data = f.read()
    except urllib.error.HTTPError as e:
        try:
            detail = json.load(e).get("detail")
        except Exception:
            detail = None
        status = detail.get("status") if isinstance(detail, dict) else str(detail)[:120]
        print(f"{model_id} http={e.code} error={status}")
        sys.exit(1)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    open(out, "wb").write(data)
    d = duration(out)
    print(f"{model_id} http=200 chars={len(text)} sec={d:.2f} cps={len(text) / d:.2f}" if d else f"{model_id} http=200 no_duration")


if __name__ == "__main__":
    main()
