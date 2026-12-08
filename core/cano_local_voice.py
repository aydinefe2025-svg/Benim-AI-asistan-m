"""Opt-in offline text-to-speech through a trusted local eSpeak NG executable.

Only operator-selected binaries are accepted. Text is passed via stdin, never
as a command argument. No shell, external provider, or persistent audio storage.
"""
from __future__ import annotations

import hashlib
from io import BytesIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unicodedata
import wave

MAX_TEXT = 500
MAX_WAV = 8 * 1024 * 1024
VOICES = {"tr": "tr", "en": "en"}


def validate_request(text, language, speed):
    if type(text) is not str or len(text) > MAX_TEXT or not text.strip():
        raise ValueError("Expected bounded nonempty text")
    if any(unicodedata.category(c).startswith("C") and c not in "\n\r\t" for c in text):
        raise ValueError("Invalid text control character")
    if type(language) is not str or language not in VOICES:
        raise ValueError("Unsupported voice")
    if type(speed) is not int or not 100 <= speed <= 220:
        raise ValueError("Speech speed outside bounds")
    return text.strip(), language, speed


def inspect_wav(raw):
    if type(raw) is not bytes or not 44 <= len(raw) <= MAX_WAV:
        raise ValueError("Invalid WAV size")
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE" or int.from_bytes(raw[4:8],"little")+8 != len(raw):
        raise ValueError("Invalid WAV container length")
    try:
        with wave.open(BytesIO(raw),"rb") as stream:
            channels,width,rate,frames,compression,_=stream.getparams()
            if channels != 1 or width != 2 or not 8000 <= rate <= 48000 or not 1 <= frames <= rate*120 or compression != "NONE":
                raise ValueError("Unexpected PCM format")
            samples=stream.readframes(frames)
            if len(samples)!=frames*2 or not any(samples):
                raise ValueError("Truncated or silent PCM")
    except (wave.Error,EOFError) as exc:
        raise ValueError("Invalid PCM WAV") from exc
    return {"frames":frames,"sample_rate_hz":rate,"channels":channels,
            "sample_width_bytes":width,"duration_seconds":round(frames/rate,6),
            "audio_sha256":hashlib.sha256(raw).hexdigest(),"provider_calls":0}


def synthesize(text, language, speed, *, executable):
    text,language,speed=validate_request(text,language,speed)
    path=Path(executable)
    if not path.is_absolute() or not path.is_file() or path.name.lower() not in {"espeak-ng","espeak-ng.exe","espeak","espeak.exe"}:
        raise ValueError("Trusted local eSpeak executable unavailable")
    # The operator controls the executable path; no user widget can change it.
    # Avoid passing service credentials to the child process.
    env={k:os.environ[k] for k in ("SystemRoot","WINDIR","LANG","LC_ALL","TMP","TEMP") if k in os.environ}
    # Portable Windows eSpeak builds can default to a Unix data directory.
    # Only the trusted executable's own sibling data directory is eligible.
    data_args = []
    if path.name.lower() == "espeak-ng.exe" and (path.parent / "espeak-ng-data").is_dir():
        data_args = ["--path=" + str(path.parent)]
    with TemporaryDirectory(prefix="cano-voice-") as tmp:
        output=Path(tmp)/"speech.wav"
        try:
            subprocess.run([str(path),*data_args,"-v",VOICES[language],"-s",str(speed),"-b","1","-w",str(output),"--stdin"],
                           input=text.encode("utf-8"),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                           shell=False,timeout=20,check=True,env=env,cwd=tmp)
            if not output.is_file() or output.stat().st_size > MAX_WAV:
                raise ValueError("Invalid local speech output")
            with output.open("rb") as stream:
                raw=stream.read(MAX_WAV+1)
        except (OSError,subprocess.SubprocessError) as exc:
            raise ValueError("Local speech synthesis failed") from None
        inspect_wav(raw)
        return raw
