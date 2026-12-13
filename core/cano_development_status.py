"""Owner-only, read-only progress for CANO's verified web code-job receipts.

This view never inspects private goal text or owner identifiers. The source is
CodeJobStore.recent(), which already enforces the authenticated OIDC owner.
"""
from __future__ import annotations

import re

_CANONICAL_PR = re.compile(
    r"https://github\.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/[1-9][0-9]*\Z"
)
_CANONICAL_CI = re.compile(
    r"https://github\.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/[1-9][0-9]*\Z"
)
_CANONICAL_DEPLOY = re.compile(r"dep-[a-z0-9]{12,32}\Z")
_RENDER_SERVICE = "srv-dbiulm8473hc73amkjtg"
_STAGES = ("queued", "running", "pr_open", "ci_verified")
_ACTIVE = frozenset(_STAGES)
_BLOCKED_REASON_LABELS = {
    "missing_safe_target": "güvenli hedef dosya belirtilmedi",
    "non_actionable_goal": "uygulanabilir bir geliştirme hedefi bulunamadı",
    "unsafe_candidate": "önerilen kod güvenlik denetimini geçmedi",
    "model_invalid_output": "model yanıtı gerekli biçimde değildi",
    "model_invalid_json": "model yanıtı okunabilir JSON biçiminde değildi",
    "model_invalid_edits": "model düzenlemeleri eksik veya hatalıydı",
    "model_ambiguous_edits": "kaynak düzenlemeleri benzersiz veya çakışmasız değildi",
    "model_invalid_edit_result": "düzenlemeler geçerli bir kaynak değişikliği üretmedi",
    "candidate_invalid_text": "kaynak veya aday metin geçersizdi",
    "candidate_invalid_size": "aday izin verilen boyutu aştı",
    "candidate_no_change": "aday kaynakta değişiklik üretmedi",
    "candidate_invalid_python": "aday Python sözdizimi denetimini geçmedi",
    "candidate_imports_changed": "aday mevcut içe aktarmaları değiştirdi",
    "candidate_change_too_large": "aday izin verilen değişiklik sınırını aştı",
    "candidate_unsafe_operation_added": "aday güvenlik denetimini geçmedi",
    "source_or_model_unavailable": "kaynak veya model erişilemedi",
    "github_write_needs_reconcile": "GitHub yazımı ayrıca doğrulanmalı",
    "interrupted_no_github_branch": "kesilen iş için GitHub dalı bulunamadı",
}


def _safe_deployed_receipts(jobs):
    """Only trusted links for deployed jobs; reject arbitrary external URLs."""
    for row in jobs:
        if row.get("status") != "deployed":
            continue
        pr = row.get("pr_url")
        ci = row.get("ci_run_url")
        deploy = row.get("deploy_id")
        yield {
            "pr": pr if isinstance(pr, str) and _CANONICAL_PR.fullmatch(pr) else None,
            "ci": ci if isinstance(ci, str) and _CANONICAL_CI.fullmatch(ci) else None,
            "deploy": (
                f"https://dashboard.render.com/web/{_RENDER_SERVICE}/deploys/{deploy}"
                if isinstance(deploy, str) and _CANONICAL_DEPLOY.fullmatch(deploy)
                else None
            ),
        }


def summarize_recent_code_jobs(jobs):
    """Summarize owner entries with complete, canonical PR/CI/Render receipts.

    A stored deployed status is not evidence without its own PR, CI and
    Render identifiers. Even a complete receipt is not a fresh remote check.
    """
    records = [row for row in jobs if isinstance(row, dict)]
    counts = {}
    for row in records[:8]:
        if row.get("status") == "blocked":
            code = row.get("reason_code")
            label = _BLOCKED_REASON_LABELS.get(code, "Diğer") if isinstance(code, str) else "Diğer"
            counts[label] = counts.get(label, 0) + 1
    if len(counts) > 5:
        candidates = [(-n, label) for label, n in counts.items() if label != "Diğer"]
        ranked = []
        while candidates and len(ranked) < 4:
            pair = min(candidates)
            label = pair[1]
            ranked.append((label, counts[label]))
            candidates = [item for item in candidates if item[1] != label]
        keep = dict(ranked)
        other = counts.get("Diğer", 0) + sum(n for label, n in counts.items() if label != "Diğer" and label not in keep)
        if other:
            keep["Diğer"] = other
        counts = keep
    ordered = []
    while counts:
        label = min((-n, name) for name, n in counts.items())[1]
        ordered.append((label, counts.pop(label)))
    blocked_reason_counts = dict(ordered)
    completed = [
        receipt for receipt in _safe_deployed_receipts(records)
        if receipt["pr"] and receipt["ci"] and receipt["deploy"]
    ]
    labeled_deployed = sum(row.get("status") == "deployed" for row in records)
    stage_counts = {
        stage: sum(row.get("status") == stage for row in records)
        for stage in _STAGES
    }
    return {
        "total": len(records),
        "deployed": len(completed),
        "unverified_deployments": labeled_deployed - len(completed),
        "active": sum(stage_counts.values()),
        "stage_counts": stage_counts,
        "blocked": sum(row.get("status") == "blocked" for row in records),
        "blocked_reason_counts": blocked_reason_counts,
        "last_pr_url": completed[0]["pr"] if completed else None,
    }


def render_owner_code_status(st, jobs):
    """Render once in the main pane, only when the calling app authenticated."""
    # Materialize once: recent results may be single-pass iterables.
    # Both the summary and receipt links must inspect the same owner-scoped rows.
    jobs = list(jobs)
    stats = summarize_recent_code_jobs(jobs)
    # Keep one mobile status panel and use only fixed labels for the newest row.
    latest_status = jobs[0].get("status") if jobs and isinstance(jobs[0], dict) else None
    latest_label = (
        "En yeni kod işi: sırada. " if latest_status == "queued" else
        "En yeni kod işi: çalışıyor. " if latest_status == "running" else ""
    )
    if latest_status == "pr_open":
        latest_label = "En yeni kod işi: PR taslağı kaydı. "
    elif latest_status == "ci_verified":
        latest_label = "En yeni kod işi: CI doğrulama etiketi. "
    elif latest_status == "blocked":
        latest_label = "En yeni kod işi: engellendi. "
        reason = jobs[0].get("reason_code")
        if isinstance(reason, str) and reason in _BLOCKED_REASON_LABELS:
            latest_label += f"Neden: {_BLOCKED_REASON_LABELS[reason]}. "
        else:
            latest_label += "Neden: Diğer. "
    if stats["blocked_reason_counts"]:
        latest_label += (
            "Son engel nedenleri: "
            + " · ".join(
                f"{label} ({count})"
                for label, count in stats["blocked_reason_counts"].items()
            )
            + ". "
        )
    st.info(
        f"{latest_label}"
        f"🛠️ CANO kod işleri — Son {stats['total']} kayıt: "
        f"{stats['deployed']} tam makbuzlu yayın kaydı · "
        f"{stats['unverified_deployments']} makbuzu eksik yayın etiketi · "
        f"{stats['active']} sırada/çalışıyor (toplam) · "
        f"{stats['stage_counts']['queued']} sırada · "
        f"{stats['stage_counts']['running']} çalışıyor · "
        f"{stats['stage_counts']['pr_open']} PR taslağı kaydı · "
        f"{stats['stage_counts']['ci_verified']} CI doğrulama etiketi · "
        f"{stats['blocked']} engellendi. "
        "Görünen bağlantılar kayıt kanıtıdır; CI başarısı ve Render LIVE "
        "bu ekranda bağımsız olarak yeniden kontrol edilmemiştir."
    )
    if stats["last_pr_url"]:
        st.link_button("Son yayınlanan kod değişikliğini aç", stats["last_pr_url"])
    # Only show a complete same-job PR/CI/Render receipt; never mix
    # evidence from different jobs or present partial evidence as proof.
    receipt = next(
        (r for r in _safe_deployed_receipts(jobs)
         if r["pr"] and r["ci"] and r["deploy"]), None
    )
    if receipt is not None:
        if receipt["ci"]:
            st.link_button("GitHub CI makbuzunu aç", receipt["ci"])
        if receipt["deploy"]:
            st.link_button("Render dağıtım makbuzunu aç", receipt["deploy"])
    return stats
