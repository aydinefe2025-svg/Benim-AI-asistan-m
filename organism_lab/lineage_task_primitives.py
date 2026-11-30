"""Finite V4-origin functional tasks, runnable inside actual CANO OS workers.

All three functions are deterministic and bounded.  'Affine learning' means
identifying one rule in a predefined 64-member GF(2) family from six examples;
it is not unsupervised or general-purpose learning.
"""
from __future__ import annotations

import hashlib

BITS = 5
CAPABILITIES = ("affine_binary_classifier", "sort_integer_batch", "sha256_digest")


def _rank(xs):
    basis = {}
    for x in xs:
        word = x | (1 << BITS)
        while word:
            pos = word.bit_length() - 1
            if pos in basis:
                word ^= basis[pos]
            else:
                basis[pos] = word
                break
    return len(basis)


def _label(mask, bias, x):
    return ((mask & x).bit_count() & 1) ^ bias


def affine_binary_classifier(job):
    """Infer a unique affine Boolean policy without seeing a heldout label."""
    train, x = job.get("train"), job.get("input")
    if type(x) is not int or not 0 <= x < 1 << BITS:
        raise ValueError("classification input must be a five-bit integer")
    if not isinstance(train, list) or len(train) != BITS + 1:
        raise ValueError("exactly six training examples required")
    examples, seen = [], set()
    for item in train:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError("invalid example pair")
        xi, yi = item
        if (type(xi) is not int or not 0 <= xi < 1 << BITS
                or type(yi) is not int or yi not in (0, 1) or xi in seen):
            raise ValueError("invalid or repeated training example")
        seen.add(xi)
        examples.append((xi, yi))
    if x in seen:
        raise ValueError("classifier benchmark must hold out the requested input")
    if _rank([xi for xi, _ in examples]) != BITS + 1:
        raise ValueError("training set is not full rank")
    matches = [(mask, bias) for mask in range(1 << BITS) for bias in (0, 1)
               if all(_label(mask, bias, xi) == yi for xi, yi in examples)]
    if len(matches) != 1:
        raise ValueError("no uniquely identified policy")
    return _label(*matches[0], x)


def sort_integer_batch(job):
    values = job.get("values")
    if not isinstance(values, list) or not 1 <= len(values) <= 64:
        raise ValueError("one to 64 integers required")
    if any(type(v) is not int or abs(v) > 10 ** 9 for v in values):
        raise ValueError("integer input outside finite budget")
    return sorted(values)


def sha256_digest(job):
    text = job.get("text")
    if not isinstance(text, str):
        raise ValueError("UTF-8 string required")
    try:
        encoded = text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("invalid UTF-8 string") from exc
    if not 1 <= len(encoded) <= 4096:
        raise ValueError("UTF-8 input budget exceeded")
    return hashlib.sha256(encoded).hexdigest()


DISPATCH = {
    "affine_binary_classifier": affine_binary_classifier,
    "sort_integer_batch": sort_integer_batch,
    "sha256_digest": sha256_digest,
}
