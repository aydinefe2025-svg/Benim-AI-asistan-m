"""Explicit local ImageNet classification. No external image transmission or model downloads."""
from __future__ import annotations

import hashlib
import math
from io import BytesIO
from pathlib import Path

MODEL_ID = "google/vit-base-patch16-224"
REVISION = "3f49326eb077187dfe1c2a2bb15fbd74e6ab91e3"
WEIGHT_SHA256 = "1cea07110a4a47edc51420b2dda6f3b8b58e7256e8f44b4ea6aa9696162ccb5d"
WEIGHT_BYTES = 346293852


def decode_image(raw):
    from PIL import Image
    if type(raw) is not bytes or not 1 <= len(raw) <= 1048576:
        raise ValueError("Image byte limit")
    try:
        with Image.open(BytesIO(raw)) as im:
            if (im.format not in ("PNG","JPEG") or im.mode not in ("RGB","L")
                    or getattr(im,"n_frames",1)!=1
                    or not all(1 <= v <= 512 for v in im.size)):
                raise ValueError("Image format or dimension limit")
            im.load()
            return im.convert("RGB")
    except (OSError,Image.DecompressionBombError,ValueError) as exc:
        raise ValueError("Invalid image") from exc


def rank_scores(scores, labels, min_score_pct, min_margin_pct):
    if (type(min_score_pct) is not int or not 0 <= min_score_pct <= 100
            or type(min_margin_pct) is not int or not 1 <= min_margin_pct <= 100):
        raise ValueError("Invalid score limits")
    if (type(scores) not in (list,tuple) or not 2 <= len(scores) <= 1000
            or type(labels) is not dict or set(labels)!=set(range(len(scores)))):
        raise ValueError("Invalid class vector")
    if any(type(k) is not int or type(v) is not str or not v.strip() or len(v)>512
           for k,v in labels.items()):
        raise ValueError("Invalid labels")
    if any(type(v) not in (float,int) or not math.isfinite(v) or not 0<=v<=1 for v in scores):
        raise ValueError("Invalid class scores")
    if not math.isclose(math.fsum(scores),1.0,rel_tol=0,abs_tol=1e-5):
        raise ValueError("Invalid class score sum")
    order=sorted(range(len(scores)),key=lambda i:(-scores[i],i))
    best,second=order[:2]
    matched=scores[best]*100>=min_score_pct and (scores[best]-scores[second])*100>=min_margin_pct
    return {"status":"matched" if matched else "unknown",
            "label":labels[best] if matched else None,
            "top":[{"class_id":i,"label":labels[i],"score":round(scores[i],8)} for i in order[:5]],
            "calibrated_probability":False,"provider_calls":0}


def classify_image(raw, *, model_dir, min_score_pct=60, min_margin_pct=15):
    """Use operator-provisioned trusted local model files only.

    Weight identity is pinned; model configuration/labels must be provisioned
    from the same trusted revision. Scores are uncalibrated, not guarantees.
    """
    image=decode_image(raw)
    # Reject invalid bounds before touching weights or importing the model.
    rank_scores([0.5,0.5],{0:"a",1:"b"},min_score_pct,min_margin_pct)
    root=Path(model_dir).resolve(strict=True)
    weights=root/"model.safetensors"
    if not root.is_dir() or not weights.is_file() or weights.stat().st_size!=WEIGHT_BYTES:
        raise ValueError("Pinned local weights unavailable")
    digest=hashlib.sha256()
    with weights.open("rb") as file:
        for block in iter(lambda:file.read(1024*1024),b""):
            digest.update(block)
    if digest.hexdigest()!=WEIGHT_SHA256:
        raise ValueError("Weight identity mismatch")
    import json
    config_path=root/"config.json"
    if not config_path.is_file() or not 1 <= config_path.stat().st_size <= 131072:
        raise ValueError("Invalid trusted model configuration")
    config=json.loads(config_path.read_text(encoding="utf-8"))
    expected={"model_type":"vit","hidden_size":768,"num_hidden_layers":12,
              "num_attention_heads":12,"intermediate_size":3072,"image_size":224,
              "patch_size":16,"num_channels":3}
    if any(config.get(k)!=v for k,v in expected.items()):
        raise ValueError("Unexpected ViT architecture")
    raw_labels=config.get("id2label")
    if type(raw_labels) is not dict or set(raw_labels)!=set(map(str,range(1000))):
        raise ValueError("Unexpected ImageNet labels")
    labels={i:raw_labels[str(i)] for i in range(1000)}
    rank_scores([0.001]*1000,labels,min_score_pct,min_margin_pct)
    # Explicit architecture and preprocessing; no dynamic code or remote calls.
    import torch
    from transformers import ViTConfig, ViTForImageClassification, ViTImageProcessor
    local_config=ViTConfig(**{k:v for k,v in expected.items() if k!="model_type"},
                           id2label=labels, num_labels=1000)
    processor=ViTImageProcessor(size={"height":224,"width":224},image_mean=[0.5]*3,image_std=[0.5]*3)
    model=ViTForImageClassification.from_pretrained(str(root),config=local_config,
        local_files_only=True,use_safetensors=True,torch_dtype=torch.float32).eval()
    with torch.inference_mode():
        output=model(**processor(images=image,return_tensors="pt")).logits
        if tuple(output.shape)!=(1,1000):
            raise ValueError("Unexpected inference shape")
        scores=torch.softmax(output[0],dim=0).tolist()
    result=rank_scores(scores,labels,min_score_pct,min_margin_pct)
    result.update({"model":MODEL_ID,"revision":REVISION,"weights_sha256":WEIGHT_SHA256,
                   "scope":"ImageNet-1k whole-image classification","general_visual_reasoning":False,
                   "image_transmitted":False,"inference_calls":1})
    return result


def main():
    import argparse
    import json
    parser=argparse.ArgumentParser(description="Local, pinned image classification")
    parser.add_argument("--image",type=Path,required=True)
    parser.add_argument("--model-dir",type=Path,required=True)
    parser.add_argument("--min-score",type=int,default=60)
    parser.add_argument("--min-margin",type=int,default=15)
    args=parser.parse_args()
    try:
        with args.image.open("rb") as image:
            raw=image.read(1048577)
        result=classify_image(raw,model_dir=args.model_dir,min_score_pct=args.min_score,
                              min_margin_pct=args.min_margin)
    except Exception:
        parser.exit(1,"Local vision rejected: verify image, dependencies and pinned local model files.\n")
    print(json.dumps(result,ensure_ascii=False,sort_keys=True))


if __name__=="__main__":
    main()
