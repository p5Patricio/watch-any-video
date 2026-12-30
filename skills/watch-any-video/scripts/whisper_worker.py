"""Child process: transcribe one WAV file and exit, releasing CPU and GPU memory."""
import glob
import json
import os
import sys
import wave


def register_nvidia_dlls() -> None:
    """Expose CUDA libraries installed with pip (nvidia-*-cu12) on Windows."""
    if os.name != "nt":
        return
    for site_dir in sys.path:
        for bin_dir in glob.glob(os.path.join(site_dir, "nvidia", "*", "bin")):
            os.add_dll_directory(bin_dir)
            os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")


def main() -> None:
    job = json.loads(sys.argv[1])
    with wave.open(job["wav"]) as wav:
        pcm = wav.readframes(wav.getnframes())
    if job["device"] == "cuda":
        register_nvidia_dlls()

    import numpy as np
    from faster_whisper import WhisperModel

    audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768.0
    model = WhisperModel(job["model"], device=job["device"], compute_type=job["compute_type"],
                         cpu_threads=min(8, os.cpu_count() or 4))
    segments, info = model.transcribe(audio, vad_filter=True, beam_size=1)
    result = [[round(s.start, 2), round(s.end, 2), s.text.strip()] for s in segments]
    with open(job["out"], "w", encoding="utf-8") as out:
        json.dump({"segments": result, "language": info.language}, out)


if __name__ == "__main__":
    main()
