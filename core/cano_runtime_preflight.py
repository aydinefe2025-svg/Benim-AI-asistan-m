"""Read-only configuration inventory, not runtime or deployment certification."""
from importlib.metadata import PackageNotFoundError, version
import argparse
import hashlib
import json
import os
from pathlib import Path

from core.cano_local_transcription import MODEL_FILES, model_spec
from core.cano_semantic_vision import WEIGHT_BYTES, WEIGHT_SHA256

_MOTORS = {
    "stl": ("CANO_LOCAL_CAD_ENABLED", ()),
    "step": ("CANO_LOCAL_STEP_ENABLED", (("cadquery", "2.6.1"),)),
    "voice": ("CANO_LOCAL_VOICE_ENABLED", ()),
    "asr": ("CANO_LOCAL_ASR_ENABLED", (("torch", "2.8.0"), ("transformers", "4.57.3"), ("safetensors", "0.6.2"))),
    "vision": ("CANO_LOCAL_VISION_ENABLED", (("torch", "2.8.0"), ("transformers", "4.57.3"), ("safetensors", "0.6.2"), ("Pillow", "13.0.0"))),
    "browser": ("CANO_BROWSER_READER_ENABLED", (("playwright", "1.56.0"),)),
}


def _path(env, key, *, directory):
    value = env.get(key, "")
    if type(value) is not str or not value:
        return None
    try:
        p = Path(value)
        if p.is_absolute() and (p.is_dir() if directory else p.is_file()):
            return p.resolve(strict=True)
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _files(root, limits):
    if root is None:
        return False
    try:
        return all((root / name).is_file() and low <= (root / name).stat().st_size <= high
                   for name, low, high in limits)
    except (OSError, ValueError):
        return False


def _weight_matches(root, expected, max_bytes):
    try:
        path = root / "model.safetensors"
        with path.open("rb") as stream:
            digest = hashlib.sha256()
            total = 0
            while block := stream.read(1024 * 1024):
                total += len(block)
                if total > max_bytes:
                    return False
                digest.update(block)
            return total > 0 and digest.hexdigest() == expected
    except (OSError, ValueError):
        return False


def _asr_assets(env, *, verify_assets=False):
    profile = env.get("CANO_LOCAL_ASR_PROFILE", "tiny")
    if profile == "tiny":
        specs = (("CANO_LOCAL_ASR_MODEL_DIR", "tiny"),)
    elif profile in ("bilingual", "turbo_bilingual"):
        tr = "medium" if profile == "bilingual" else "turbo"
        specs = (("CANO_LOCAL_ASR_SMALL_DIR", "small"),
                 ("CANO_LOCAL_ASR_" + tr.upper() + "_DIR", tr))
    else:
        return ["invalid_asr_profile"]
    roots = []
    for setting, selected in specs:
        root = _path(env, setting, directory=True)
        _, _, expected, max_weights = model_spec(selected)
        limits = [(name, 1, max_weights if name == "model.safetensors" else 4_000_000)
                  for name in MODEL_FILES]
        if not _files(root, limits):
            return ["model_files_missing"]
        if verify_assets and not _weight_matches(root, expected, max_weights):
            return ["model_weight_identity_mismatch"]
        roots.append(root)
    if len(set(roots)) != len(roots):
        return ["asr_model_dirs_not_distinct"]
    return []


def inspect_runtime(env, *, verify_assets=False):
    """Report operator configuration only; never import optional packages or load models.

    No network calls, installation, execution, env mutation, path disclosure or
    authorization. A configured motor still needs its actual acceptance test.
    """
    result = {}
    for motor, (flag, packages) in _MOTORS.items():
        if env.get(flag) != "1":
            result[motor] = {"status": "disabled", "issues": []}
            continue
        issues = []
        if env.get("CANO_OWNER_PROOF_MODE") != "required":
            issues.append("owner_proof_required")
        for package, expected in packages:
            try:
                installed = version(package).split("+", 1)[0]
            except PackageNotFoundError:
                installed = None
            if installed != expected:
                issues.append("package:" + package.lower())
        if motor == "voice":
            # Preserve existing executable basename contract; resolving symlinks
            # above must not allow a differently named caller-supplied binary.
            root = _path(env, "CANO_LOCAL_VOICE_EXECUTABLE", directory=False)
            if root is None or Path(env.get("CANO_LOCAL_VOICE_EXECUTABLE", "")).name.lower() not in {
                    "espeak-ng", "espeak-ng.exe", "espeak", "espeak.exe"}:
                issues.append("voice_executable_missing")
        elif motor == "vision":
            root = _path(env, "CANO_LOCAL_VISION_MODEL_DIR", directory=True)
            if not _files(root, (("config.json", 1, 131072),
                                 ("model.safetensors", WEIGHT_BYTES, WEIGHT_BYTES))):
                issues.append("model_files_missing")
            elif verify_assets and not _weight_matches(root, WEIGHT_SHA256, WEIGHT_BYTES):
                issues.append("model_weight_identity_mismatch")
        elif motor == "asr":
            issues.extend(_asr_assets(env, verify_assets=verify_assets))
        elif motor == "browser":
            if env.get("CANO_BROWSER_ISOLATED_RUNTIME") != "1":
                issues.append("browser_isolation_required")
        result[motor] = {"status": "blocked" if issues else "configured", "issues": issues}
    return {"schema": "cano.runtime_preflight.v1", "motors": result,
            "provider_calls": 0, "live_tested": False, "release_ready": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only CANO optional runtime preflight")
    parser.add_argument("--require", nargs="+", choices=sorted(_MOTORS), default=[])
    parser.add_argument("--verify-assets", action="store_true",
                        help="Stream SHA-256 of enabled pinned model weights; no model loading")
    args = parser.parse_args(argv)
    result = inspect_runtime(os.environ, verify_assets=args.verify_assets)
    for motor in args.require:
        if result["motors"][motor]["status"] == "disabled":
            result["motors"][motor] = {"status": "blocked", "issues": ["required_motor_disabled"]}
    print(json.dumps(result, sort_keys=True))
    return 2 if any(m["status"] == "blocked" for m in result["motors"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
