"""Bounded local multilingual ASR; only trusted, operator-provisioned model files."""
from __future__ import annotations
import hashlib
from io import BytesIO
from pathlib import Path
import wave

MODEL_ID="openai/whisper-tiny"
REVISION="169d4a4341b33bc18d8881c4b69c2e104e1cc0af"
WEIGHT_SHA256="7ebd0e69e78190ffe1438491fa05cc1f5c1aa3a4c4db3bc1723adbb551ea2395"
MODEL_FILES=("config.json","generation_config.json","preprocessor_config.json",
             "tokenizer.json","tokenizer_config.json","special_tokens_map.json",
             "added_tokens.json","merges.txt","vocab.json","normalizer.json","model.safetensors")
# Immutable, explicitly allowed candidate; the existing default is unchanged.
SMALL_MODEL_ID="openai/whisper-small"
SMALL_REVISION="59deef86e24136770a848f1c22f4bd17af422e39"
SMALL_WEIGHT_SHA256="1d7734884874f1a1513ed9aa760a4f8e97aaa02fd6d93a3a85d27b2ae9ca596b"
MEDIUM_MODEL_ID="openai/whisper-medium"
MEDIUM_REVISION="bdac110e8578caad542ead4d14ae38f14a939608"
MEDIUM_WEIGHT_SHA256="62f73550fa6db24b0c6f6c5962bd0dae80fa644e93cde9cd9c3792971b47fd28"
TURBO_MODEL_ID="openai/whisper-large-v3-turbo"
TURBO_REVISION="615495ff87debe4710dd5b1510b2b6d592f032b0"
TURBO_WEIGHT_SHA256="542566a422ae4f3fd23f1ba11add198fca01bbf82e66e6a2857b3f608b1eb9d1"
MAX_AUDIO_BYTES=1_000_000


def model_spec(profile):
    if type(profile) is not str or profile not in ("tiny","small","medium","turbo"):
        raise ValueError("Unsupported local model profile")
    if profile=="tiny":
        return MODEL_ID,REVISION,WEIGHT_SHA256,160_000_000
    if profile=="small":
        return SMALL_MODEL_ID,SMALL_REVISION,SMALL_WEIGHT_SHA256,1_000_000_000
    if profile=="medium":
        return MEDIUM_MODEL_ID,MEDIUM_REVISION,MEDIUM_WEIGHT_SHA256,3_200_000_000
    return TURBO_MODEL_ID,TURBO_REVISION,TURBO_WEIGHT_SHA256,1_700_000_000


def validate_language(language):
    if type(language) is not str or language not in ("tr","en"):
        raise ValueError("Unsupported language")
    return language


def validate_model_dir(directory):
    p=Path(directory)
    if not p.is_absolute() or not p.is_dir():
        raise ValueError("Trusted local model directory unavailable")
    return p.resolve()


def decode_pcm(raw):
    if type(raw) is not bytes or not 44<=len(raw)<=MAX_AUDIO_BYTES:
        raise ValueError("Invalid audio size")
    if raw[:4]!=b"RIFF" or raw[8:12]!=b"WAVE" or int.from_bytes(raw[4:8],"little")+8!=len(raw):
        raise ValueError("Invalid WAV container")
    try:
        with wave.open(BytesIO(raw),"rb") as w:
            if w.getnchannels()!=1 or w.getsampwidth()!=2 or w.getframerate()!=16000 or w.getcomptype()!="NONE":
                raise ValueError("Expected mono 16 kHz 16 bit PCM")
            count=w.getnframes()
            if not 1600<=count<=480000:
                raise ValueError("Audio duration outside 0.1 to 30 seconds")
            data=w.readframes(count)
            if len(data)!=count*2 or not any(data):
                raise ValueError("Truncated or silent audio")
    except (EOFError,wave.Error) as exc:
        raise ValueError("Invalid PCM") from exc
    # PCM validation and scaling require no optional ML dependency.
    from array import array
    from struct import iter_unpack
    return array("f",(sample/32768.0 for (sample,) in iter_unpack("<h",data)))


def transcribe(raw,language,*,model_dir,profile="tiny"):
    model_id,revision,weight_sha256,max_weights=model_spec(profile)
    language=validate_language(language)
    audio=decode_pcm(raw)
    root=validate_model_dir(model_dir)
    for name in MODEL_FILES:
        p=root/name
        if not p.is_file() or not 1<=p.stat().st_size<=(max_weights if name=="model.safetensors" else 4_000_000):
            raise ValueError("Missing or oversized local model file")
    with (root/"model.safetensors").open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    if digest!=weight_sha256:
        raise ValueError("Pinned Whisper weight mismatch")
    # Explicit local architecture and processor; no dynamic repository code.
    import numpy as np
    import torch
    from transformers import WhisperProcessor,WhisperForConditionalGeneration
    processor=WhisperProcessor.from_pretrained(str(root),local_files_only=True)
    model=WhisperForConditionalGeneration.from_pretrained(str(root),local_files_only=True,
            use_safetensors=True,torch_dtype=torch.float32).eval()
    inputs=processor(np.asarray(audio,dtype=np.float32),sampling_rate=16000,return_tensors="pt",return_attention_mask=True)
    with torch.inference_mode():
        ids=model.generate(input_features=inputs.input_features,attention_mask=inputs.attention_mask,
            language=language,task="transcribe",do_sample=False,max_new_tokens=96,
            num_beams=5 if profile in ("medium","turbo") else 1)
    text=processor.batch_decode(ids,skip_special_tokens=True)[0].strip()
    if not text or len(text)>2000:
        raise ValueError("No usable bounded transcription")
    return {"text":text,"language":language,"model":model_id,"revision":revision,
            "weight_sha256":digest,"duration_seconds":len(audio)/16000,"provider_calls":0,
            "audio_transmitted":False,"transcription_verified":False}
