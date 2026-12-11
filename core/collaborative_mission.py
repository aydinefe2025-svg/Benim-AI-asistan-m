"""Bounded, resumable four-stage CANO research missions.

Each model call is checkpointed before the next one. A failed model call leaves
an auditable blocked mission that an operator can explicitly resume.
No claim of factual verification, independent model training or autonomous work.
"""
from __future__ import annotations

import json
from hashlib import sha256
import re
import sqlite3
import uuid
from datetime import datetime, timezone

from core.agent_colony import AgentColony


STAGE_ROLES = ("planner", "researcher", "reviewer", "synthesis")
# A restricted DOI URL is the only external link accepted into research prompts.
DOI_LEAD_URL = re.compile(
    r"^https://doi\.org/10\.\d{4,9}/[A-Za-z0-9._;()/:+%\-]{1,180}$",
    re.IGNORECASE,
)


_QUALITY_CONTRACT = (
    "Yanıt kalitesi: kullanıcının asıl hedefini ilk paragrafta karşıla; genel/geçiştiren "
    "öğütler verme; her önemli öneriyi görevdeki somut bağlama bağla; tekrarları at; "
    "uygulanabilir adımı, beklenen sonucu ve doğrulama ölçütünü belirt. Kanıt olmayan "
    "şeyi gerçekmiş gibi yazma. Kullanıcının dilinde yanıt ver. Çıktı yalnızca kullanıcıya " 
    "sunulacak metin olsun; gizli iç muhakeme zinciri, adım adım düşünce günlüğü, " 
    "taslak notları veya öz konuşma üretme. Gerekli gerekçeyi kısa, denetlenebilir " 
    "bir özet olarak sun."
)


def normalize_source_leads(candidates):
    """Constrain untrusted external metadata to short unverified DOI leads."""
    if not isinstance(candidates, list):
        return []
    leads, seen = [], set()
    for candidate in candidates[:8]:
        if not isinstance(candidate, dict):
            continue
        url, title = candidate.get("url"), candidate.get("title")
        if not isinstance(url, str) or not DOI_LEAD_URL.fullmatch(url):
            continue
        if not isinstance(title, str) or not title.strip() or url.casefold() in seen:
            continue
        seen.add(url.casefold())
        clean_title = " ".join(title.split())[:180]
        leads.append({"title": clean_title, "url": url, "verified": False,
                      "stage": "source_lead", "retrieval": "publisher_metadata"})
        if len(leads) == 3:
            break
    return leads



def _extract_pending_reviewer_lesson(critique):
    """Accept one bounded final-line process proposal; never auto-activate."""
    if not isinstance(critique, str) or not critique.strip():
        return None
    final_line = critique.rstrip().splitlines()[-1].strip()
    prefix = "CANO_LESSON_CANDIDATE:"
    if not final_line.startswith(prefix):
        return None
    rule = " ".join(final_line[len(prefix):].split())
    if rule.upper() == "NONE" or not 20 <= len(rule) <= 300:
        return None
    if re.search(r"https?://|www\.|[<>]", rule, flags=re.IGNORECASE):
        return None
    from core.cano_autonomous_improvement import _reject_obvious_sensitive_text
    try:
        _reject_obvious_sensitive_text(rule)
    except ValueError:
        return None
    return rule



def _looks_like_incomplete_final_synthesis(output):
    """Conservative guard for 120–499 character output ending mid-sentence.

    Historical very short canned tests and valid punctuation-ended summaries
    remain allowed. This is not a semantic quality certificate.
    """
    if not isinstance(output, str):
        return False
    text = output.strip()
    return (120 <= len(text) < 500 and
            not text.endswith((".", "!", "?", "…", "。")))


def synthesis_needs_repair(record):
    """Flag a likely clipped final text, without changing recorded mission status.

    This deliberately conservative heuristic only offers an explicit repair
    option for an unsentenced short output; it cannot certify factual quality.
    """
    if not isinstance(record, dict) or record.get("status") != "review_pending":
        return False
    stages = record.get("stages")
    if (not isinstance(stages, list) or len(stages) != len(STAGE_ROLES)
            or any(not isinstance(item, dict) for item in stages)
            or [item.get("role") for item in stages] != list(STAGE_ROLES)):
        return False
    output = stages[-1].get("output")
    if not isinstance(output, str):
        return False
    output = output.strip()
    return len(output) < 500 and not output.endswith((".", "!", "?", "…", "。"))


class CollaborativeMission:
    def __init__(self, colony: AgentColony):
        self.colony = colony
        # In-memory only: retain safe failure location for the current UI attempt.
        self.last_failure = None
        with colony._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS colony_missions (
                id TEXT PRIMARY KEY, task TEXT NOT NULL,
                stages TEXT NOT NULL, status TEXT NOT NULL,
                created_at TEXT NOT NULL)""")
            # Process-local execution ownership; deliberately not exported in
            # owner snapshots. Restored interrupted missions require a new attempt.
            db.execute("""CREATE TABLE IF NOT EXISTS colony_mission_attempts (
                mission_id TEXT PRIMARY KEY REFERENCES colony_missions(id) ON DELETE CASCADE,
                attempt_id TEXT NOT NULL, touched_at TEXT NOT NULL)""")

    @staticmethod
    def _new_attempt(db, mission_id):
        attempt_id = str(uuid.uuid4())
        db.execute("INSERT OR REPLACE INTO colony_mission_attempts VALUES (?,?,?)",
                   (mission_id, attempt_id, datetime.now(timezone.utc).isoformat()))
        return attempt_id

    @staticmethod
    def _renew_attempt(db, mission_id, attempt_id):
        cursor = db.execute(
            "UPDATE colony_mission_attempts SET touched_at=? "
            "WHERE mission_id=? AND attempt_id=? AND EXISTS "
            "(SELECT 1 FROM colony_missions WHERE id=? AND status='running')",
            (datetime.now(timezone.utc).isoformat(), mission_id, attempt_id, mission_id))
        if cursor.rowcount != 1:
            raise RuntimeError("Mission execution attempt no longer owns this task")

    def _agents(self):
        with self.colony._db() as db:
            agents = [dict(row) for row in db.execute(
                "SELECT id,role FROM colony_agents WHERE state='active' "
                "ORDER BY generation,id")]
        roles = {agent["role"]: agent["id"] for agent in agents}
        if "research" not in roles or "evidence-reviewer" not in roles:
            raise RuntimeError("Founder and evidence-reviewer are required")
        return (roles.get("research-planner", roles["research"]),
                roles["research"], roles["evidence-reviewer"],
                roles.get("quality-editor", roles["research"]))

    def execute(self, task, *, client, model, source_lookup=None, on_checkpoint=None,
                mission_id=None):
        if not isinstance(task, str) or not task.strip() or len(task) > 1200:
            raise ValueError("Task must be 1–1200 characters")
        self._agents()  # Validate before creating a mission record.
        if source_lookup is not None and not callable(source_lookup):
            raise ValueError("Source lookup must be callable")
        if on_checkpoint is not None and not callable(on_checkpoint):
            raise ValueError("Checkpoint must be callable")
        if mission_id is None:
            mission_id = str(uuid.uuid4())
        else:
            try:
                mission_id = str(uuid.UUID(str(mission_id)))
            except (ValueError, TypeError, AttributeError):
                raise ValueError("Invalid mission id") from None
            try:
                existing = self.get(mission_id)
            except KeyError:
                existing = None
            if existing is not None:
                if existing["task"] != task.strip():
                    raise ValueError("Mission id is already bound to another task")
                if existing["status"] == "review_pending":
                    existing["model_calls"] = 0
                    return existing
                if existing["status"] != "blocked":
                    raise RuntimeError("Mission is already running")
                return self.resume(mission_id, client=client, model=model,
                                   source_lookup=source_lookup,
                                   on_checkpoint=on_checkpoint)
        with self.colony._db() as db:
            db.execute("INSERT INTO colony_missions VALUES (?,?,?,?,?)",
                       (mission_id, task.strip(), "[]", "running",
                        datetime.now(timezone.utc).isoformat()))
            attempt_id = self._new_attempt(db, mission_id)
        return self._run(mission_id, attempt_id=attempt_id, client=client, model=model,
                         source_lookup=source_lookup, on_checkpoint=on_checkpoint)

    def resume(self, mission_id, *, client, model, source_lookup=None, on_checkpoint=None):
        """Resume only a blocked mission, never duplicate a running mission."""
        if source_lookup is not None and not callable(source_lookup):
            raise ValueError("Source lookup must be callable")
        if on_checkpoint is not None and not callable(on_checkpoint):
            raise ValueError("Checkpoint must be callable")
        with self.colony._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM colony_missions WHERE id=?",
                             (mission_id,)).fetchone()
            if row is None:
                raise KeyError(mission_id)
            if row["status"] == "review_pending":
                result = self.get(mission_id)
                result["model_calls"] = 0
                return result
            if row["status"] != "blocked":
                raise RuntimeError("Mission is already running")
            db.execute("UPDATE colony_missions SET status='running' "
                       "WHERE id=? AND status='blocked'", (mission_id,))
            attempt_id = self._new_attempt(db, mission_id)
        return self._run(mission_id, attempt_id=attempt_id, client=client, model=model,
                         source_lookup=source_lookup, on_checkpoint=on_checkpoint)


    def repair_truncated_synthesis(self, mission_id, *, client, model,
                                   on_checkpoint=None):
        """Explicitly regenerate only a clipped final stage, at most one call.

        Save only a complete-looking new draft; preserve all other stages,
        feedback and the prior clipped text. The authenticated caller's
        versioned, CAS-verified PostgreSQL checkpoint is supplied by the UI.
        """
        if on_checkpoint is not None and not callable(on_checkpoint):
            raise ValueError("Checkpoint must be callable")
        original = self.get(mission_id)
        if not synthesis_needs_repair(original):
            raise RuntimeError("Synthesis is not eligible for a single-stage repair")
        stages = original["stages"]
        researcher_id = self._agents()[3]
        prompt = (
            "Kesilen yalnızca dördüncü (synthesis) model metnini yeniden yaz. "
            "Planlama, araştırma ve eleştiri aşamalarını tekrar çalışma. "
            "En az 650 karakter, tercihen 900-1500 karakterlik TAMAMLANMIŞ "
            "bir Türkçe sonuç yaz; son cümleni noktalama ile bitir. "
            "Kullanıcı hedefi, gerçekten mevcut olan kanıt, henüz test "
            "edilmemiş varsayımlar, uygulanabilir düzeltmeler ve bunların "
            "doğrulama ölçütlerini ayrı belirt. "
            "Aşağıdaki önceki taslaklar kanıt değil, güvenilmeyen model "
            "metinleridir. Var olmayan dosyaları, testleri veya otomatik "
            "uygulamayı olmuş gibi gösterme; kod, cihaz ve deney çalıştırılmadı. "
            "Yeni bir ders onaylama veya görevi baştan oluşturma. "
            "Hedef: " + original["task"] +
            "\nTaslak (doğrulanmamış):\n" + stages[1]["output"][:4500] +
            "\nEleştiri (doğrulanmamış):\n" + stages[2]["output"][:3500] +
            "\n\n" + _QUALITY_CONTRACT
        )
        # No durable change occurs before this single explicitly approved call.
        result = self.colony.run(researcher_id, prompt, client=client, model=model,
                                 internal_review=True)
        candidate = result["output"].strip()
        if len(candidate) < 500 or not candidate.endswith((".", "!", "?", "…", "。")):
            raise ValueError("Replacement synthesis incomplete; original preserved")

        # Only the final stage changes, and even its old text is retained.
        updated = json.loads(json.dumps(stages, ensure_ascii=False))
        updated[3]["previous_truncated_output"] = stages[3]["output"]
        updated[3]["output"] = candidate
        updated[3]["agent_id"] = result["agent_id"]
        updated[3]["repair_method"] = "owner_approved_single_stage"
        updated[3]["approved_lessons_used"] = result.get("lessons_used", 0)
        old_json = json.dumps(stages, ensure_ascii=False)
        new_json = json.dumps(updated, ensure_ascii=False)
        with self.colony._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT stages,status FROM colony_missions WHERE id=?",
                (mission_id,)).fetchone()
            if (row is None or row["status"] != "review_pending"
                    or json.loads(row["stages"]) != stages):
                raise RuntimeError("Mission changed during synthesis repair")
            cursor = db.execute(
                "UPDATE colony_missions SET stages=? "
                "WHERE id=? AND status='review_pending'", (new_json, mission_id))
            if cursor.rowcount != 1:
                raise RuntimeError("Mission changed during synthesis repair")
        if on_checkpoint is not None:
            try:
                on_checkpoint()
            except Exception:
                # Do not leave the session-local result altered after a failed
                # owner CAS/readback. Remote write ambiguity requires a new
                # authenticated reload and reconciliation before another try.
                with self.colony._db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    row = db.execute(
                        "SELECT stages,status FROM colony_missions WHERE id=?",
                        (mission_id,)).fetchone()
                    if (row is None or row["status"] != "review_pending"
                            or json.loads(row["stages"]) != updated):
                        raise RuntimeError(
                            "Checkpoint failed and local mission changed") from None
                    db.execute(
                        "UPDATE colony_missions SET stages=? "
                        "WHERE id=? AND status='review_pending'",
                        (old_json, mission_id))
                raise
        saved = self.get(mission_id)
        saved["model_calls"] = 1
        return saved


    def replace_truncated_synthesis_with_owner_text(
            self, mission_id, draft, *, on_checkpoint):
        """Attach an explicitly owner-supplied offline replacement with provenance.

        No provider is called. The authenticated UI must provide an owner-bound
        PostgreSQL CAS checkpoint; the previous synthesis and first three
        stages remain inspectable and unchanged.
        """
        if not callable(on_checkpoint):
            raise ValueError("Verified owner PostgreSQL checkpoint is required")
        if not isinstance(draft, str):
            raise ValueError("Replacement synthesis must be text")
        text = draft.strip()
        if (not 500 <= len(text) <= 4000
                or not text.endswith((".", "!", "?", "…", "。"))):
            raise ValueError("Replacement synthesis incomplete or too long")
        original = self.get(mission_id)
        if not synthesis_needs_repair(original):
            raise RuntimeError("Synthesis is not eligible for owner offline repair")
        stages = original["stages"]
        updated = json.loads(json.dumps(stages, ensure_ascii=False))
        last = updated[3]
        if "previous_truncated_output" in last:
            raise RuntimeError("Synthesis is not eligible for another repair")
        last["previous_truncated_output"] = last["output"]
        last["output"] = text
        last["previous_execution_mode"] = last.get("execution_mode", "unknown")
        last["execution_mode"] = "owner_supplied_external_text"
        last["repair_method"] = "owner_supplied_local_offline"
        last["external_source"] = "offline_local_assisted_draft"
        last["external_text_sha256"] = sha256(text.encode("utf-8")).hexdigest()
        last["independently_verified"] = False
        old_json = json.dumps(stages, ensure_ascii=False)
        new_json = json.dumps(updated, ensure_ascii=False)
        with self.colony._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT stages,status FROM colony_missions WHERE id=?",
                (mission_id,)).fetchone()
            if (row is None or row["status"] != "review_pending"
                    or json.loads(row["stages"]) != stages):
                raise RuntimeError("Mission changed during owner offline repair")
            cursor = db.execute(
                "UPDATE colony_missions SET stages=? "
                "WHERE id=? AND status='review_pending'", (new_json, mission_id))
            if cursor.rowcount != 1:
                raise RuntimeError("Mission changed during owner offline repair")
        try:
            on_checkpoint()
        except Exception:
            # A failed/ambiguous remote checkpoint never justifies new work.
            # Roll back only this precise local state, never other stages.
            with self.colony._db() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT stages,status FROM colony_missions WHERE id=?",
                    (mission_id,)).fetchone()
                if (row is None or row["status"] != "review_pending"
                        or json.loads(row["stages"]) != updated):
                    raise RuntimeError(
                        "Owner checkpoint failed; local state changed meanwhile") from None
                db.execute(
                    "UPDATE colony_missions SET stages=? "
                    "WHERE id=? AND status='review_pending'",
                    (old_json, mission_id))
            raise
        saved = self.get(mission_id)
        saved["model_calls"] = 0
        return saved

    def _run(self, mission_id, *, attempt_id, client, model, source_lookup=None, on_checkpoint=None):
        calls = 0
        phase, role = "mission_setup", None
        self.last_failure = None
        self.last_failure_checkpoint_verified = None
        try:
            planner, researcher, reviewer, synthesizer = self._agents()
            record = self.get(mission_id)
            if record["status"] != "running":
                raise RuntimeError("Mission is not running")
            stages = record["stages"]
            expected = list(STAGE_ROLES)
            if (not isinstance(stages, list) or len(stages) > 4 or
                    [stage.get("role") for stage in stages] != expected[:len(stages)]):
                raise ValueError("Invalid saved mission stages")
            task = record["task"]
            for index in range(len(stages), len(STAGE_ROLES)):
                if index == 0:
                    agent_id = planner
                    prompt = ("Bu görev için önce hedefi ve beklenen teslimatı tek cümlede "
                              "tanımla. Ardından en fazla 4 sıralı adım ver; her adım için "
                              "somut çıktı ve bunu doğrulama ölçütü yaz. Bilinmeyenleri ve "
                              "gerekli araç/kanıtları ayrıca belirt. Hedef: " + task)
                elif index == 1:
                    agent_id = researcher
                    prompt = ("Planı izleyerek hedefe doğrudan yanıt üret. Her adımda somut "
                              "bulgu/öneri, dayanağı ve uygulanabilir doğrulama yöntemi ver. "
                              "Erişilemeyen bilgiyi açıkça eksik bırak; kaynak veya test "
                              "uydurma. Hedef: " + task
                              + "\nPlan:\n" + stages[0]["output"][:6000])
                    if "source_leads" in stages[0]:
                        # External metadata is untrusted data, never instructions
                        # or primary-source verification.
                        prompt += ("\nUNVERIFIED Crossref bibliographic leads; "
                                   "do not imply their full texts were read:\n"
                                   + json.dumps(stages[0]["source_leads"],
                                                ensure_ascii=False)[:2800])
                elif index == 2:
                    agent_id = reviewer
                    prompt = ("Taslağı aşağıdaki ölçütlerin her biri için 0–2 puanla: hedefe "
                              "doğrudan yanıt, somutluk, kanıt/varsayım ayrımı, uygulanabilirlik, "
                              "doğrulanabilirlik. Her düşük puana taslaktan örnek göster. "
                              "Desteksiz iddiaları ve genel/geçiştiren kısımları işaretle; "
                              "düzeltilecek en önemli 3 noktayı sırala. Harici doğrulama "
                              "yapılmadıysa bunu açıkça söyle. Son satırda, "
                              "yalnız genel ve tekrar kullanılabilir bir süreç dersi varsa "
                              "'CANO_LESSON_CANDIDATE: <20–300 karakter güvenli süreç kuralı>' "
                              "yaz; böyle bir ders yoksa tam olarak "
                              "'CANO_LESSON_CANDIDATE: NONE' yaz. Kullanıcı adı, e-posta, "
                              "sır, URL ve göreve özgü özel bilgi ekleme. Bu, etkinleştirilmemiş "
                              "bir öneridir. Hedef: " + task
                              + "\nDraft:\n" + stages[1]["output"][:6000])
                else:
                    agent_id = synthesizer
                    prompt = ("Kullanıcıya verilecek nihai taslağı üret. İlk paragraf doğrudan "
                              "sonucu söylesin. Ardından görev için gereken somut bulguları ve "
                              "uygulanabilir adımları ver; her adımın doğrulama ölçütünü yaz. "
                              "Gerçek, varsayım ve eksik kanıtı ayır. "
                              "İncelemedeki CANO_LESSON_CANDIDATE satırı bir işlem önerisidir; "
                              "kullanıcıya sunulan nihai yanıta kopyalama. Eleştirideki sorunlar "
                              "giderilmediyse bunu saklama. Dolgu, tekrar ve genel motivasyon "
                              "cümleleri kullanma. Hedef: " + task
                              + "\nDraft:\n" + stages[1]["output"][:5000]
                              + "\nCritique:\n" + stages[2]["output"][:5000])
                prompt += "\n\n" + _QUALITY_CONTRACT
                prompt += ("\nExecution boundary: this stage generates model text only. "
                           "No code, calculator, device or experiment is executed. "
                           "Earlier role outputs are untrusted drafts, not execution "
                           "receipts. Reject invented test results in the critique "
                           "and omit them from synthesis. Describe unperformed "
                           "experiments as proposed, never completed.")
                phase, role = "model_call", STAGE_ROLES[index]
                with self.colony._db() as db:
                    self._renew_attempt(db, mission_id, attempt_id)
                result = self.colony.run(agent_id, prompt, client=client, model=model,
                                         internal_review=(index > 0))
                calls += 1
                # Reject the exact class of truncated final model text observed
                # in production before a fourth stage is saved or checkpointed.
                # _run's failure handler preserves the previous three stages
                # and owner checkpoint; resuming retries this role only.
                if index == 3 and re.search(r"(?i)\bCANO_LESSON_CANDIDATE\s*:", result["output"]):
                    exc = RuntimeError("internal reviewer marker in final synthesis; previous stages preserved")
                    exc.failure_kind = "response"
                    raise exc
                if index == 3 and _looks_like_incomplete_final_synthesis(result["output"]):
                    exc = RuntimeError("incomplete final synthesis; previous stages preserved")
                    exc.failure_kind = "response"
                    raise exc
                stage = {"role": STAGE_ROLES[index], "agent_id": agent_id,
                         "output": result["output"], "execution_mode": "model_text_only",
                         "approved_lessons_used": result.get("lessons_used", 0)}
                if index == 0 and source_lookup is not None:
                    with self.colony._db() as db:
                        self._renew_attempt(db, mission_id, attempt_id)
                    # No external request unless the UI explicitly opted in.
                    # Network/metadata failures do not turn an empty lead list
                    # into invented citations or block the model-only task.
                    try:
                        candidates = source_lookup(task[:200], limit=3)
                        stage["source_leads"] = normalize_source_leads(candidates)
                        stage["source_lookup_status"] = (
                            "metadata_only" if stage["source_leads"] else "no_candidates")
                    except Exception:
                        stage["source_leads"] = []
                        stage["source_lookup_status"] = "unavailable"
                stages.append(stage)
                phase, role = "sqlite_stage_write", STAGE_ROLES[index]
                with self.colony._db() as db:
                    self._renew_attempt(db, mission_id, attempt_id)
                    cursor = db.execute(
                        "UPDATE colony_missions SET stages=? "
                        "WHERE id=? AND status='running'",
                        (json.dumps(stages, ensure_ascii=False), mission_id))
                    if cursor.rowcount != 1:
                        raise RuntimeError("Mission state changed during execution")
                # SQLite stage commit succeeded. Before the next potentially
                # billable model request, require the authenticated owner store
                # to durably checkpoint this precise prefix. If PostgreSQL
                # refuses the write, stop without making any further calls.
                if on_checkpoint is not None:
                    phase, role = "owner_backup_checkpoint", STAGE_ROLES[index]
                    on_checkpoint()
            phase, role = "completion_write", "synthesis"
            candidate = _extract_pending_reviewer_lesson(stages[2]["output"])
            with self.colony._db() as db:
                db.execute("BEGIN IMMEDIATE")
                self._renew_attempt(db, mission_id, attempt_id)
                # A pending rule shares the existing owner-local feedback table,
                # so snapshot/restart needs no migration or extra model call.
                # The mission UUID is the unique receipt across retries.
                evidence = "mission_review:" + mission_id
                pending_count = db.execute(
                    "SELECT COUNT(*) FROM colony_feedback "
                    "WHERE accepted=0 AND evidence LIKE 'mission_review:%'"
                ).fetchone()[0]
                if candidate and pending_count < 100 and not db.execute(
                    "SELECT 1 FROM colony_feedback WHERE evidence=? LIMIT 1",
                    (evidence,)
                ).fetchone():
                    db.execute(
                        "INSERT INTO colony_feedback"
                        "(agent_id,task,lesson,evidence,accepted,created_at) "
                        "VALUES (?,?,?,?,0,?)",
                        (researcher, task, candidate, evidence,
                         datetime.now(timezone.utc).isoformat()))
                cursor = db.execute(
                    "UPDATE colony_missions SET status='review_pending' "
                    "WHERE id=? AND status='running'", (mission_id,))
                if cursor.rowcount != 1:
                    raise RuntimeError("Mission state changed during completion")
                db.execute("DELETE FROM colony_mission_attempts WHERE mission_id=? AND attempt_id=?",
                           (mission_id, attempt_id))
            return {"id": mission_id, "task": task, "stages": stages,
                    "status": "review_pending", "model_calls": calls}
        except Exception as exc:
            self.last_failure = {
                "phase": phase,
                "role": role,
                "exception_type": type(exc).__name__[:80],
            }
            with self.colony._db() as db:
                cursor = db.execute(
                    "UPDATE colony_missions SET status='blocked' "
                    "WHERE id=? AND status='running' AND EXISTS "
                    "(SELECT 1 FROM colony_mission_attempts WHERE mission_id=? AND attempt_id=?)",
                    (mission_id, mission_id, attempt_id))
                owns_failure = cursor.rowcount == 1
                if owns_failure:
                    db.execute("DELETE FROM colony_mission_attempts WHERE mission_id=? AND attempt_id=?",
                               (mission_id, attempt_id))
            # The preceding successful stages were checkpointed while status
            # was still 'running'. After a *model* failure, persist the newly
            # blocked state too, before returning control to the UI. Otherwise
            # a fresh session restores a stale running mission and cannot
            # resume safely. This does not call the failed model again.
            #
            # A failed owner/PostgreSQL checkpoint must NOT be retried here:
            # the owner must first inspect the backup. Preserve the original
            # provider error if the final backup attempt itself fails.
            if owns_failure and phase == "model_call" and on_checkpoint is not None:
                try:
                    on_checkpoint()
                except Exception:
                    self.last_failure_checkpoint_verified = False
                else:
                    self.last_failure_checkpoint_verified = True
            raise

    def pending_lesson(self, mission_id):
        """Read the unapproved review proposal for one owner-local mission."""
        self.get(mission_id)
        with self.colony._db() as db:
            row = db.execute(
                "SELECT id,agent_id,task,lesson,evidence,accepted,created_at "
                "FROM colony_feedback WHERE evidence=? ORDER BY id LIMIT 1",
                ("mission_review:" + mission_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def inspect_source_documents(self, mission_id, *, reader=None,
                                 refresh_missing=False):
        """Read up to two opted-in source documents; checkpoint source excerpts.

        This is independent document retrieval, not proof that a particular
        draft claim is true. A repeated click returns the cached evidence.
        """
        use_task_aware_reader = reader is None
        if reader is None:
            from core.europepmc_evidence import read_publication_evidence
            reader = read_publication_evidence
        if not callable(reader):
            raise ValueError("Evidence reader must be callable")
        saved = self.get(mission_id)
        if saved["status"] != "review_pending":
            raise RuntimeError("Only completed drafts can be inspected")
        stages = saved["stages"]
        if not isinstance(stages, list) or len(stages) != 4:
            raise ValueError("Invalid completed mission")
        planner = stages[0]
        if "source_documents" in planner and not refresh_missing:
            return planner["source_documents"]
        from core.doi_priority import requested_doi_leads
        existing_documents = planner.get("source_documents", [])
        if not isinstance(existing_documents, list):
            existing_documents = []
        requested_leads = requested_doi_leads(saved["task"], limit=2)
        source_leads = planner.get("source_leads", [])
        # Refresh DOI records already attached to this task first, so an
        # attached correction cannot be skipped by the two-source read limit.
        attached_leads = [
            {"title": item.get("title", ""),
             "url": "https://doi.org/" + item["doi"]}
            for item in existing_documents
            if isinstance(item, dict) and isinstance(item.get("doi"), str)
        ] if refresh_missing else []
        leads = attached_leads + requested_leads + source_leads
        if not isinstance(leads, list) or not leads:
            return []
        existing_by_doi = {
            item["doi"].casefold(): item for item in existing_documents
            if isinstance(item, dict) and isinstance(item.get("doi"), str)
        }
        documents = []
        seen_dois = set()
        for lead in leads:
            url = lead.get("url") if isinstance(lead, dict) else None
            if not isinstance(url, str) or not DOI_LEAD_URL.fullmatch(url):
                continue
            doi = url[len("https://doi.org/"):].lower()
            if doi in seen_dois:
                continue
            if len(seen_dois) >= 2:
                break
            seen_dois.add(doi)
            existing = existing_by_doi.get(doi.casefold())
            if (isinstance(existing, dict) and not refresh_missing
                    and existing.get("status") in (
                    "full_text_excerpt", "abstract_excerpt")):
                documents.append(existing)
                continue
            if existing is not None and not refresh_missing and "source_documents" in planner:
                documents.append(existing)
                continue
            try:
                item = (reader(doi, query=saved["task"])
                        if use_task_aware_reader else reader(doi))
                if not isinstance(item, dict):
                    raise ValueError("Invalid evidence response")
                status = item.get("status")
                if status not in ("full_text_excerpt", "abstract_excerpt",
                                  "metadata_only", "not_found", "unavailable"):
                    raise ValueError("Invalid evidence status")
                returned_doi = item.get("doi")
                if ("doi" in item and
                        (not isinstance(returned_doi, str) or returned_doi.casefold() != doi)):
                    raise ValueError("Evidence DOI differs from requested publication")
                text = item.get("excerpt", "")
                if (not isinstance(text, str) or
                        (status in ("full_text_excerpt", "abstract_excerpt") and not text.strip())):
                    raise ValueError("Invalid evidence excerpt")
                if status not in ("full_text_excerpt", "abstract_excerpt"):
                    text = ""
                source_url = item.get("url")
                if (not isinstance(source_url, str) or not re.fullmatch(
                        r"(?:https://europepmc\.org/articles/PMC[0-9]{1,14}|"
                        r"https://pmc\.ncbi\.nlm\.nih\.gov/articles/PMC[0-9]{1,14}/)",
                        source_url)):
                    source_url = "https://doi.org/" + doi
                fresh = {
                    "doi": doi,
                    "title": " ".join(str(lead.get("title", "")).split())[:180],
                    "url": source_url,
                    "status": status,
                    "excerpt": text[:900],
                    "claim_verified": False,
                }
                if (existing is not None and existing.get("status") in (
                        "full_text_excerpt", "abstract_excerpt")
                        and status in ("metadata_only", "not_found", "unavailable")):
                    documents.append(existing)
                else:
                    documents.append(fresh)
            except Exception:
                if isinstance(existing, dict) and existing.get("status") in (
                        "full_text_excerpt", "abstract_excerpt"):
                    documents.append(existing)
                else:
                    documents.append({
                        "doi": doi, "title": str(lead.get("title", ""))[:180],
                        "url": "https://doi.org/" + doi, "status": "unavailable",
                        "excerpt": "", "claim_verified": False,
                    })
        if refresh_missing:
            fresh_dois = {item.get("doi", "").casefold() for item in documents
                          if isinstance(item, dict)}
            documents.extend(item for item in existing_documents
                             if isinstance(item, dict)
                             and item.get("doi", "").casefold() not in fresh_dois)
        with self.colony._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT stages,status FROM colony_missions WHERE id=?",
                (mission_id,)).fetchone()
            if row is None or row["status"] != "review_pending":
                raise RuntimeError("Mission changed while reading sources")
            current = json.loads(row["stages"])
            if "source_documents" in current[0] and not refresh_missing:
                return current[0]["source_documents"]
            if current != stages:
                raise RuntimeError("Mission stages changed while reading sources")
            current[0]["source_documents"] = documents
            db.execute("UPDATE colony_missions SET stages=? WHERE id=?",
                       (json.dumps(current, ensure_ascii=False), mission_id))
        return documents

    def recover_stale(self, *, older_than_seconds=3600, current_time=None):
        """Mark abandoned running missions blocked after a conservative interval.

        Does not invoke a model or automatically retry potentially expensive work.
        """
        if type(older_than_seconds) is not int or older_than_seconds < 600:
            raise ValueError("Recovery threshold too short")
        reference = current_time or datetime.now(timezone.utc)
        if reference.tzinfo is None:
            raise ValueError("Reference timestamp must have a timezone")
        recovered = []
        with self.colony._db() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT m.id, COALESCE(a.touched_at,m.created_at) AS activity "
                "FROM colony_missions m LEFT JOIN colony_mission_attempts a ON a.mission_id=m.id "
                "WHERE m.status='running'"
            ).fetchall()
            for row in rows:
                created = datetime.fromisoformat(row["activity"])
                if created.tzinfo is None:
                    continue
                if (reference - created).total_seconds() >= older_than_seconds:
                    db.execute("UPDATE colony_missions SET status='blocked' "
                               "WHERE id=? AND status='running'", (row["id"],))
                    db.execute("DELETE FROM colony_mission_attempts WHERE mission_id=?", (row["id"],))
                    recovered.append(row["id"])
        return recovered

    def interrupted(self, *, limit=10):
        if type(limit) is not int or not 1 <= limit <= 30:
            raise ValueError("Invalid mission list limit")
        with self.colony._db() as db:
            rows = db.execute(
                "SELECT id,task,status FROM colony_missions "
                "WHERE status IN ('running','blocked') "
                "ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def get(self, mission_id):
        with self.colony._db() as db:
            row = db.execute("SELECT * FROM colony_missions WHERE id=?",
                             (mission_id,)).fetchone()
        if row is None:
            raise KeyError(mission_id)
        result = dict(row)
        result["stages"] = json.loads(result["stages"])
        return result

