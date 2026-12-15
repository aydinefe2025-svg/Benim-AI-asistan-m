"""Explicitly operated Streamlit UI for persistent bounded agent colony."""
from __future__ import annotations

import os
import json
import re
import sqlite3
from pathlib import Path

from core.agent_colony import AgentColony, PotentialDuplicateLesson
from core.agent_review_loop import AgentReviewLoop
from core.cano_offline_workspace import render_offline_workspace
from core.cano_remaining_count import solve_integer_task
from core.cano_autonomous_improvement import run_bounded_improvement_cycle, run_owner_colony_cycle
from core.collaborative_mission import CollaborativeMission
from core.scientific_sources import scientific_sources
from core.claim_evidence_comparison import compare_claim_to_sources
from core.benchmark_harness import parse_memory_benchmark_cases, run_colony_memory_benchmark
from core.colony_postgres import ColonySnapshotStore
from core.cano_command_center import _snapshot
from core.colony_restore import restore_colony_json_bytes, restore_owner_backup
from core.task_panel import _session_database_path
from core.provider_failure import MESSAGES, failure_category, safe_failure_message
from core.research_status import label_unverified_claim_headings


def snapshots_match(left, right):
    """Compare table snapshots without treating row order as data."""
    def canonical(value):
        if isinstance(value, dict):
            return {key: canonical(item) for key, item in value.items()}
        if isinstance(value, list):
            rows = [canonical(item) for item in value]
            if all(isinstance(item, dict) for item in rows):
                rows.sort(key=lambda item: json.dumps(
                    item, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
            return rows
        return value

    return json.dumps(canonical(left), sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")) == json.dumps(
        canonical(right), sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class AnswerAdapter:
    def __init__(self, answer):
        self.answer = answer

    def chat(self, model, system, prompt):
        return self.answer(system + "\n\n" + prompt)


def mission_failure_message(exc, failure=None):
    """Show failure location without exposing raw provider/database exception text."""
    failure = failure if isinstance(failure, dict) else {}
    phase_labels = {
        "mission_setup": "görev hazırlığı",
        "model_call": "model sağlayıcı çağrısı",
        "sqlite_stage_write": "yerel aşama kaydı",
        "owner_backup_checkpoint": "hesap PostgreSQL yedek kontrolü",
        "completion_write": "görev tamamlama kaydı",
    }
    phase = phase_labels.get(failure.get("phase"), "başlangıç/ön kontrol")
    role = failure.get("role")
    role_text = f", {role} rolü" if isinstance(role, str) and role else ""
    if failure.get("phase") == "model_call":
        # Provider adapters retain only allowlisted status/code metadata on the
        # exception. Use that to give the operator a useful category without
        # ever rendering provider response text or request contents.
        detail = MESSAGES[failure_category(exc)]
        return (f"Görev durdu: {phase}{role_text}. {detail} "
                "Görev tamamlanmadı; son kayıtlı aşamalar korundu. "
                "İnceleyip daha sonra yeniden sürdürebilirsiniz.")
    error_type = failure.get("exception_type")
    if not isinstance(error_type, str) or not error_type:
        error_type = type(exc).__name__[:80]
    return (f"Görev durdu: {phase}{role_text} başarısız oldu "
            f"(hata türü: {error_type}). Görev tamamlanmadı; son kayıtlı aşamaları arayüzde kontrol edin. "
            "Hassas olabilecek hata metni güvenlik için gösterilmedi.")


def render_cell_overview(target, agents):
    """Show the current stored logical-cell state, not process health."""
    from html import escape

    by_id = {row["id"]: row for row in agents}
    active = sum(row["state"] == "active" for row in agents)
    inactive = sum(row["state"] == "inactive" for row in agents)
    unknown = len(agents) - active - inactive
    labels = {"active": ("Etkin", "#5eead4"),
              "inactive": ("Pasif", "#fca5a5")}
    cards = []
    for row in agents:
        state, color = labels.get(row["state"], ("Bilinmiyor", "#cbd5e1"))
        role = escape(str(row["role"]), quote=True)
        short = escape(str(row["id"])[:8], quote=True)
        parent = by_id.get(row["parent_id"])
        lineage = ("Üst hücre: " + escape(str(parent["id"])[:8], quote=True)
                   if parent else "Kurucu" if row["parent_id"] is None else "Üst hücre kaydı yok")
        generation = escape(str(row["generation"]), quote=True)
        cards.append(
            f'<article style="border:1px solid #34445b;border-radius:14px;padding:14px;'
            f'min-width:0;background:#17263a"><div style="color:{color};font-size:.78rem">'
            f'● {state}</div><div style="font-weight:650;overflow-wrap:anywhere">'
            f'{role}</div><div style="font-size:.78rem;color:#c4d1df">'
            f'{short} · Nesil {generation}<br>{lineage}</div></article>')
    items = "".join(cards) or '<p>Henüz kayıtlı hücre yok.</p>'
    target.markdown(
        '<section class="cano-cell-overview" aria-label="Hücre ağı" '
        'style="background:#101b2a;border:1px solid #34445b;color:#f1f5f9;'
        'padding:18px;border-radius:18px;margin-bottom:12px">'
        '<h2 style="color:#f1f5f9;font-size:1.2rem;margin:0 0 8px">Hücre ağı</h2>'
        f'<p style="color:#c4d1df">{len(agents)} kayıt · {active} etkin · '
        f'{inactive} pasif · {unknown} bilinmiyor</p>'
        '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px">'
        + items + '</div><p style="font-size:.78rem;color:#c4d1df;margin:12px 0 0">'
        'Bu görünüm yerel koloni kayıtlarını gösterir; işletim sistemi süreç sağlığı veya '
        'canlı saldırı tespiti değildir.</p></section>', unsafe_allow_html=True)


def render_colony_panel(st, answer=None, *, owner_key=None, database_url=None,
                        local_benchmark_route=None, overview=None):
    expand_restore = bool(st.session_state.pop("_cano_restore_panel_open_requested", False))
    with st.sidebar.expander("🧬 Öğrenen uzman ajanlar", expanded=expand_restore):
        description = (
            "Ajanlar yapılandırılmış uzman örnekleridir; kendi kendine çalışan süreçler "
            "veya eğitilmiş yeni modeller değildir. İşlemler yalnızca düğmeye basınca çalışır.")
        if owner_key and database_url:
            st.caption(
                description + " Koloni değişiklikleri oturum SQLite'ında işlenir ve "
                "hesaba bağlı PostgreSQL yedeğine CAS doğrulamasıyla kaydedilir.")
        else:
            st.caption(
                description + " Kayıtlar oturuma özel geçici SQLite dosyasındadır; "
                "JSON yedeği alın.")
        base = os.environ.get("AGENT_COLONY_DB_PATH", "data/agent_colony.sqlite3")
        try:
            colony = AgentColony(_session_database_path(st, base), max_agents=12)
            with colony._db() as db:
                agents = [dict(row) for row in db.execute(
                    "SELECT id,role,generation,parent_id,state FROM colony_agents ORDER BY created_at,id")]
        except (OSError, ValueError, sqlite3.Error):
            st.error("Ajan veritabanı açılamadı.")
            return
        if overview is not None and isinstance(owner_key, str) and owner_key.strip():
            render_cell_overview(overview, agents)

        def _checkpoint(*, archive_prior=True):
            """CAS-verified owner backup after every explicitly run research stage."""
            if not (owner_key and database_url):
                return
            if (st.session_state.get("_cano_backup_owner_key") != owner_key
                    or "_cano_backup_expected" not in st.session_state):
                raise RuntimeError("Authenticated owner backup baseline is missing")
            current = _snapshot(colony)
            expected = st.session_state["_cano_backup_expected"]
            if (not current["agents"] and isinstance(expected, dict)
                    and any(expected.get(name)
                            for name in ("agents", "feedback", "reviews", "missions"))):
                # A missing local database must not erase an existing owner's
                # complete remote research archive. Restore it first.
                raise RuntimeError("Empty local colony cannot replace an existing owner backup")
            backup_store = ColonySnapshotStore(database_url)
            backup_store.verify_schema()
            backup_store.save_versioned_verified(
                owner_key, current,
                expected_prior=st.session_state["_cano_backup_expected"],
                archive_prior=archive_prior)
            st.session_state["_cano_backup_expected"] = current

        def _persist_mutation(mutate):
            # Refuse stale owner writes before changing the local colony.
            try:
                _checkpoint()
            except Exception:
                st.error("Kalıcı hesap yedeği doğrulanamadı; kayıt değiştirilmedi.")
                return False, None
            result = mutate()
            try:
                _checkpoint(archive_prior=False)
            except Exception:
                st.error("Değişiklik yerel oturumda korundu ama PostgreSQL yedeği "
                         "doğrulanamadı; JSON yedeği alın.")
                return False, result
            return True, result

        def _stage_checkpoint_callback():
            """One archived rollback boundary; each later stage is still read-back verified."""
            if not (owner_key and database_url):
                return None
            completed = [0]
            def save_stage():
                _checkpoint(archive_prior=(completed[0] == 0))
                completed[0] += 1
            return save_stage

        if not agents and owner_key and database_url:
            confirm_restore = st.checkbox(
                "Yedeğin yalnızca bu doğrulanmış hesaba ait olduğunu onaylıyorum; "
                "işlem yalnızca boş koloniye uygulanır.", value=False,
                key="colony_postgres_restore_confirm")
            if st.button("Kalıcı yedekten boş koloniyi geri yükle",
                         key="colony_postgres_restore"):
                if not confirm_restore:
                    st.warning("Geri yüklemek için önce açık onay verin.")
                else:
                    try:
                        owner_store = ColonySnapshotStore(database_url)
                        count = restore_owner_backup(
                            colony, owner_store, owner_key, approved=confirm_restore)
                        # The next checkpoint must compare against this exact
                        # authenticated remote readback, not an old empty baseline.
                        st.session_state["_cano_backup_owner_key"] = owner_key
                        st.session_state["_cano_backup_expected"] = owner_store.load(owner_key)
                        st.success(f"{count} uzman geri yüklendi ve SQLite kayıtları doğrulandı.")
                        st.rerun()
                    except LookupError:
                        st.warning("Bu hesap için kalıcı yedek bulunamadı.")
                    except (PermissionError, ValueError, RuntimeError,
                            OSError, sqlite3.Error):
                        st.error("Geri yükleme reddedildi; mevcut veriler korunuyor.")
                    except Exception:
                        st.error("Kalıcı yedeğe erişilemedi; mevcut veriler korunuyor.")
            if st.button("Eski PostgreSQL yedeklerini listele",
                         key="colony_show_archived_backups"):
                st.session_state["cano_show_archived_backups"] = True
            if st.session_state.get("cano_show_archived_backups"):
                try:
                    old_store = ColonySnapshotStore(database_url)
                    old_store.verify_schema()
                    versions = old_store.list_archived(owner_key)
                    if not versions:
                        st.info("Önceki yedek sürümü bulunamadı.")
                    else:
                        # Submitting clears the permission checkbox; no old
                        # confirmation can silently authorize a later restore.
                        with st.form("cano_archive_restore_form", clear_on_submit=True):
                            revision = st.selectbox(
                                "Geri yüklenecek eski yedek",
                                [item["revision"] for item in versions],
                                format_func=lambda value: "Yedek #" + str(value),
                                key="cano_archive_revision")
                            approved_archived = st.checkbox(
                                "Bu eski sürümü yalnızca boş kolonime geri yüklemeyi onaylıyorum",
                                value=False, key="cano_archive_confirm")
                            restore_archived = st.form_submit_button(
                                "Seçili eski yedeği geri yükle")
                        if restore_archived:
                            if not approved_archived:
                                st.warning("Eski yedeği geri yüklemek için yeni onay gerekli.")
                            else:
                                count = restore_owner_backup(
                                    colony, old_store, owner_key, approved=True,
                                    revision=revision)
                                # Archived revisions are promoted to current by
                                # restore_owner_backup. Bind this session to the
                                # verified readback so the next checkpoint can
                                # continue from the selected historical state.
                                st.session_state["_cano_backup_owner_key"] = owner_key
                                st.session_state["_cano_backup_expected"] = old_store.load(owner_key)
                                st.success(f"Eski yedekten {count} uzman geri yüklendi.")
                                st.rerun()
                except LookupError:
                    st.warning("Seçili eski yedek artık bulunamıyor.")
                except (ValueError, RuntimeError, PermissionError,
                        OSError, sqlite3.Error):
                    st.error("Eski sürüm geri yükleme reddedildi; mevcut kayıtlar korunuyor.")
                except Exception:
                    st.error("Yedek geçmişine erişilemedi; kayıtlar değiştirilmedi.")
        if not agents:
            backup_upload = st.file_uploader(
                "Ajan kolonisini JSON yedekten geri yükle",
                type=["json"], key="colony_json_backup_upload")
            if st.button("Ajan yedeğini geri yükle", key="colony_json_backup_restore"):
                if backup_upload is None:
                    st.warning("Önce daha önce indirdiğiniz JSON yedeğini seçin.")
                elif backup_upload.size > 2_000_000:
                    st.error("Yedek 2 MB sınırını aşıyor; veri değiştirilmedi.")
                else:
                    try:
                        saved, count = _persist_mutation(
                            lambda: restore_colony_json_bytes(
                                colony, backup_upload.getvalue()))
                        if saved:
                            st.success(f"{count} ajan JSON yedekten geri yüklendi." +
                                       (" Hesap yedeği doğrulandı." if owner_key and database_url
                                        else " Kalıcı kayıt için JSON yedeğini saklayın."))
                            st.rerun()
                    except Exception:
                        st.error("JSON geri yükleme veya PostgreSQL yedeği doğrulanamadı; "
                                 "yerel veriler değişmiş olabilir, JSON yedeğinizi koruyun.")
            if st.button("Kurucu araştırma ajanını oluştur", key="colony_founder"):
                try:
                    saved, _ = _persist_mutation(lambda: colony.create_founder(
                        "research", "You are a careful Turkish research agent. "
                        "Separate verified facts from assumptions and draft claims."))
                    if saved:
                        st.rerun()
                except (RuntimeError, ValueError, sqlite3.Error):
                    st.error("Kurucu ajan oluşturulamadı.")
            return

        labels = {a["id"]: f"{a['role']} (nesil {a['generation']}, {a['id'][:8]})"
                  for a in agents}
        selected = st.selectbox("Uzman ajan", list(labels), format_func=lambda k: labels[k],
                                key="colony_agent_select")
        with st.form("colony_spawn_form"):
            role = st.text_input("Yeni uzmanlık", max_chars=80)
            instructions = st.text_area("Yeni ajanın görevi", max_chars=1000)
            spawn = st.form_submit_button("Uzman ajan oluştur")
        if spawn:
            try:
                saved, child = _persist_mutation(
                    lambda: colony.spawn(selected, role, instructions, approved=True))
                if not saved:
                    return
                st.success("Uzman ajan kaydedildi: " + child[:8])
                st.rerun()
            except (ValueError, RuntimeError, PermissionError, sqlite3.Error):
                st.warning("Ajan oluşturulamadı; kota veya alanları kontrol edin.")

        st.caption("Kontrollü büyüme: eksik uzmanlıklar en fazla üçerli eklenir; "
                   "12 ajan kotası korunur. Bu, arka planda bağımsız çoğalma değildir.")
        if st.button("Koloniyi kontrollü büyüt (+3 uzman)", key="colony_grow"):
            try:
                saved, created = _persist_mutation(
                    lambda: colony.grow_specialists(approved=True, batch_size=3))
                if not saved:
                    return
                if created:
                    st.success(f"{len(created)} yeni uzman kaydedildi.")
                    st.rerun()
                else:
                    st.info("Yeni uzmanlık kalmadı veya ajan kotası doldu.")
            except (RuntimeError, ValueError, PermissionError, sqlite3.Error):
                st.error("Kontrollü büyüme tamamlanamadı.")

        with st.form("colony_feedback_form"):
            task = st.text_input("Dersin ilişkili olduğu görev (* = tüm görevler)",
                                 max_chars=300)
            lesson = st.text_area("Öğrenilecek ders", max_chars=1000)
            evidence = st.text_input("İnceleme/kanıt referansı", max_chars=300)
            accepted = st.checkbox("Bu dersi sonraki görevlerde kullanmayı onaylıyorum")
            save = st.form_submit_button("Dersi kaydet")
        if save:
            try:
                saved, _ = _persist_mutation(
                    lambda: colony.feedback(selected, task, lesson, evidence, accepted=accepted))
                if not saved:
                    return
                st.success("Ders kaydedildi." if accepted else "Ders inceleme bekliyor.")
            except (ValueError, sqlite3.Error, KeyError):
                st.warning("Ders kaydedilemedi.")

        # Teacher advice is imported as evidence, not executed as instructions.
        # No model/provider is called by this form; it uses the existing owner
        # snapshot transaction and pending-lesson review path.
        with st.form("cano_mentor_import_" + selected, clear_on_submit=True):
            st.caption("Öğretmen katkısı · ChatGPT veya Claude çıktısını CANO'ya ders adayı olarak ekle. "
                       "Kaynak etiketi kullanıcı beyanıdır; otomatik API çağrısı veya doğrulama değildir.")
            mentor = st.selectbox("Öğretmen kaynağı", ("ChatGPT", "Claude"),
                                  key="cano_mentor_source_" + selected)
            mentor_task = st.text_input("Öğretmen katkısının konusu", max_chars=300)
            mentor_lesson = st.text_area("Öğretmenden öğrenilecek öneri", max_chars=1000)
            mentor_ref = st.text_input("Özgün yanıt veya deney referansı", max_chars=250)
            mentor_save = st.form_submit_button("Öğretmen katkısını incelemeye al")
        if mentor_save:
            try:
                if mentor not in ("ChatGPT", "Claude") or not mentor_ref.strip():
                    raise ValueError("Mentor provenance required")
                saved, _ = _persist_mutation(lambda: colony.feedback(
                    selected, mentor_task, mentor_lesson,
                    "mentor_import_v1:" + mentor + "; reference:" + mentor_ref.strip(),
                    accepted=False))
                if not saved:
                    return
                st.success("Öğretmen katkısı incelemeye alındı; etkin hafıza değişmedi.")
            except (ValueError, sqlite3.Error, KeyError):
                st.warning("Öğretmen katkısı kaydedilemedi; konu, öneri ve referans gerekli.")

        page_key = "cano_active_feedback_offset_" + selected
        offset = st.session_state.get(page_key, 0)
        if type(offset) is not int or offset < 0:
            offset = 0
        active_feedback = colony.list_accepted_feedback(selected, limit=51, offset=offset)
        if not active_feedback and offset:
            offset = 0
            st.session_state[page_key] = 0
            active_feedback = colony.list_accepted_feedback(selected, limit=51)
        if active_feedback:
            with st.expander("Kabul edilmiş dersleri gözden geçir", expanded=False):
                st.caption("Bu uzmanın kendi dersleri. Geri çekilen ders silinmez, "
                           "ancak bu uzman ve alt uzmanları tarafından kullanılmaz. "
                           "Üst uzmandan gelen bir dersi geri çekmek için o uzmanı seçin.")
                choices = {row["id"]: row for row in active_feedback[:50]}
                if offset and st.button("Önceki ders sayfası", key="cano_feedback_prev_" + selected):
                    st.session_state[page_key] = max(0, offset - 50)
                    st.rerun()
                    return
                if len(active_feedback) > 50 and st.button(
                        "Sonraki ders sayfası", key="cano_feedback_next_" + selected):
                    st.session_state[page_key] = offset + 50
                    st.rerun()
                    return
                feedback_id = st.selectbox(
                    "Geri çekilecek ders", list(choices),
                    format_func=lambda value: f"#{value} · {choices[value]['lesson'][:180]}",
                    key="cano_active_feedback_choice_" + selected)
                feedback_item = choices[feedback_id]
                st.write("Ders:", feedback_item["lesson"])
                st.write("Görev:", feedback_item["task"])
                st.write("Kanıt:", feedback_item["evidence"])
                with st.form("cano_feedback_withdraw_" + selected + "_" + str(feedback_id),
                             clear_on_submit=True):
                    confirm = st.checkbox(
                        "Bu dersi etkin hafızadan çıkarmayı onaylıyorum",
                        value=False, key="cano_feedback_withdraw_confirm_" + selected + "_" + str(feedback_id))
                    withdraw = st.form_submit_button("Dersi yeniden incelemeye al")
                if withdraw:
                    if confirm is not True:
                        st.warning("Ders geri çekilmeden önce açık onay gerekli.")
                    else:
                        try:
                            saved, _ = _persist_mutation(lambda:
                                colony.withdraw_feedback(selected, feedback_id, approved=True))
                            if not saved:
                                return
                            cycle = st.session_state.get("cano_improvement_cycle")
                            if isinstance(cycle, dict) and cycle.get("feedback_id") == feedback_id:
                                st.session_state.pop("cano_improvement_cycle", None)
                            st.success("Ders geri çekildi; özgün kayıt ve kanıt korundu.")
                            st.rerun()
                            return
                        except (KeyError, ValueError, PermissionError, sqlite3.Error):
                            st.error("Ders geri çekilemedi.")
        render_offline_workspace(st, colony, selected, owner_key=owner_key)
        pending_key = "cano_pending_feedback_offset_" + selected
        pending_offset = st.session_state.get(pending_key, 0)
        if type(pending_offset) is not int or pending_offset < 0:
            pending_offset = 0
        pending_rows = colony.list_pending_feedback(selected, limit=51, offset=pending_offset)
        if not pending_rows and pending_offset:
            pending_offset = 0
            st.session_state[pending_key] = 0
            pending_rows = colony.list_pending_feedback(selected, limit=51)
        if pending_rows:
            with st.expander("İnceleme bekleyen ve geri çekilmiş dersler", expanded=False):
                st.caption("Dersin doğruluğunu ve özgün kanıtını inceleyin. "
                           "Onaylanana kadar hiçbir ajan bu dersi etkin hafızasında kullanmaz.")
                pending_choices = {row["id"]: row for row in pending_rows[:50]}
                if pending_offset and st.button("Önceki inceleme sayfası", key="cano_pending_prev_" + selected):
                    st.session_state[pending_key] = max(0, pending_offset - 50)
                    st.rerun()
                    return
                if len(pending_rows) > 50 and st.button("Sonraki inceleme sayfası", key="cano_pending_next_" + selected):
                    st.session_state[pending_key] = pending_offset + 50
                    st.rerun()
                    return
                pending_id = st.selectbox(
                    "İncelenecek ders", list(pending_choices),
                    format_func=lambda value: f"#{value} · {pending_choices[value]['lesson'][:180]}",
                    key="cano_pending_choice_" + selected)
                pending_item = pending_choices[pending_id]
                st.write("Ders:", pending_item["lesson"])
                st.write("Görev:", pending_item["task"])
                st.write("Kanıt:", pending_item["evidence"])
                with st.form("cano_feedback_review_" + selected + "_" + str(pending_id), clear_on_submit=True):
                    review_confirm = st.checkbox(
                        "Dersi ve kanıtını inceledim, etkin hafızaya alınmasını onaylıyorum",
                        value=False, key="cano_pending_approve_confirm_" + selected + "_" + str(pending_id))
                    review_submit = st.form_submit_button("İncelenen dersi etkinleştir")
                if review_submit:
                    if review_confirm is not True:
                        st.warning("Ders etkinleştirilmeden önce açık onay gerekli.")
                    else:
                        try:
                            saved, _ = _persist_mutation(lambda:
                                colony.approve_feedback(pending_id, approved=True, agent_id=selected))
                            if not saved:
                                return
                            st.success("İncelenen ders etkinleştirildi; özgün kayıt korundu.")
                            st.rerun()
                            return
                        except PotentialDuplicateLesson:
                            st.warning("Benzer bir ders zaten onaylı; aday incelemede kalıyor.")
                        except (KeyError, ValueError, PermissionError, sqlite3.Error):
                            st.error("Ders etkinleştirilemedi.")
        learning = colony.evaluate_learning(selected)
        st.caption(
            f"Öğrenme kaydı: {learning['accepted_lessons']} kabul edilmiş ders; "
            f"{learning['distinct_evidence']} farklı kanıt etiketi. "
            f"Kanıt çeşitliliği eşiği: {'sağlandı' if learning['retrieval_ready'] else 'henüz sağlanmadı'}. "
            "Bu, model ağırlıklarının eğitildiği veya kanıtların doğrulandığı anlamına gelmez."
        )
        if answer is not None and not learning["accepted_lessons"]:
            st.info(
                "Ders etkisini ölçmek için önce bu uzmanda en az bir dersi "
                "kabul edip kaydedin; ardından kapalı/açık karşılaştırma burada görünür."
            )
        if answer is not None and learning["accepted_lessons"]:
            with st.expander("📊 Kabul edilmiş derslerin etkisini ölç", expanded=False):
                st.caption(
                    "Aynı insan etiketli testleri önce dersler kapalı, sonra açık çalıştırır. "
                    "Beş vakaya kadar; her vaka için dört sağlayıcı çağrısı (en fazla 20). "
                    "Sağlayıcı kotanızdan ücret/kota tüketebilir. Yalnız bu düğmeye bastığınızda çalışır. "
                    "Tam yanıt eşleşmesi ölçülür; genel doğruluk veya bilimsel geçerlilik değildir."
                )
                with st.form("colony_memory_benchmark_form"):
                    dataset_ref = st.text_input(
                        "Test etiketi (A-Z, 0-9, tire, alt çizgi; boşluk yok)", max_chars=120)
                    cases_json = st.text_area(
                        "İnsan tarafından etiketlenmiş testler (JSON)", max_chars=12_000,
                        placeholder='[{"case_id":"vaka-1","prompt":"...","expected":"..."}]')
                    cold_memory = False
                    if local_benchmark_route is not None:
                        cold_memory = st.checkbox(
                            "Yerel Ollama: her ölçüm çağrısında modeli yeniden yükle "
                            "(daha yavaş, sabit üretim ayarları; otomatik yedek sağlayıcı yok)",
                            value=False, key="cano_memory_cold_profile")
                    benchmark_run = st.form_submit_button(
                        "Ders açık/kapalı karşılaştırmasını başlat")
                if benchmark_run:
                    try:
                        cases = parse_memory_benchmark_cases(cases_json)
                        if (not isinstance(dataset_ref, str)
                                or not re.fullmatch(r"[A-Za-z0-9._:-]{1,120}",
                                                    dataset_ref.strip())):
                            raise ValueError("Geçersiz test etiketi; boşluk olmamalı")
                        # Persist and read back the current accepted lessons before
                        # making the explicitly requested provider calls.
                        _checkpoint(archive_prior=False)
                        measurement_client, measurement_model = (
                            local_benchmark_route if cold_memory is True
                            else (AnswerAdapter(answer), "configured-provider"))
                        measured = run_colony_memory_benchmark(
                            colony, selected, cases, client=measurement_client,
                            model=measurement_model,
                            source_refs=(dataset_ref.strip(),), safety_pass=False)
                        saved, receipt = _persist_mutation(
                            lambda: colony.record_benchmark(
                                selected, dataset_ref.strip(), measured))
                        if not saved:
                            return
                        st.session_state["cano_memory_benchmark"] = {
                            "agent_id": selected,
                            "dataset_ref": dataset_ref.strip(),
                            "receipt_id": receipt["id"],
                            "measurement_profile": "local-cold-load" if cold_memory is True else "configured-provider",
                            "measurement_model": measurement_model,
                            "result": measured,
                        }
                    except (ValueError, RuntimeError, PermissionError, OSError,
                            sqlite3.Error) as exc:
                        st.warning("Karşılaştırma başlatılamadı; sağlayıcı veya test alanlarını kontrol edin.")
                benchmark = st.session_state.get("cano_memory_benchmark")
                if benchmark and benchmark.get("agent_id") == selected:
                    measured = benchmark["result"]
                    baseline = measured["baseline"]
                    candidate = measured["candidate"]
                    st.write(
                        f"İlk deneme (eski ölçüm): dersler kapalı {baseline.passed}/{baseline.total} "
                        f"({baseline.score:.0%}); açık {candidate.passed}/{candidate.total} "
                        f"({candidate.score:.0%}); fark: {measured['delta']:+.0%}."
                    )
                    repeat = measured.get("repeat_metrics")
                    repeat_delta = measured.get("repeat_delta")
                    reliable = measured.get("comparison_reliable")
                    if repeat is not None:
                        off, on = repeat["baseline"], repeat["candidate"]
                        st.write(
                            f"İki denemede de başarılı: dersler kapalı "
                            f"{off['both_passes_passed']}/{baseline.total}; açık "
                            f"{on['both_passes_passed']}/{candidate.total}; "
                            f"tekrarlanabilir başarı farkı: {repeat_delta:+.0%}."
                        )
                        st.caption(
                            f"İkinci deneme: kapalı {off['second_pass_passed']}/{baseline.total}; "
                            f"açık {on['second_pass_passed']}/{candidate.total}. "
                            f"Başarısız çağrılar: kapalı {off['failed_calls']}/{off['total_calls']}; "
                            f"açık {on['failed_calls']}/{on['total_calls']}."
                        )
                        if reliable is not True:
                            st.warning("Güvenilir iyileşme kanıtı değil: denemeler tutarsız "
                                       "veya sağlayıcı çağrısı başarısız. İlk puanı başarı saymayın.")
                    else:
                        st.info("Eski oturum ölçümü: iki denemede ortak başarı sayısı mevcut değil.")
                    st.caption(
                        "Tekrar tutarlılığı — kapalı: "
                        f"{measured['reproducible']['baseline']}; açık: "
                        f"{measured['reproducible']['candidate']}. "
                        f"Geriye giden vakalar: {len(measured['regressed_case_ids'])}. "
                        "Bu küçük test seti CANO'nun genel performansını kanıtlamaz; "
                        "dersler otomatik etkinleştirilmez. Ölçüm özeti kalıcı hesap yedeğine "
                        "bağlıysa sonraki oturumda korunur."
                    )
                    safe_report = {
                        "agent_id": selected,
                        "dataset_ref": benchmark["dataset_ref"],
                        "measurement_profile": benchmark.get("measurement_profile", "unspecified"),
                        "measurement_model": benchmark.get("measurement_model", "unspecified"),
                        "baseline_passed": baseline.passed,
                        "candidate_passed": candidate.passed,
                        "total_cases": baseline.total,
                        "delta": measured["delta"],
                        "reproducible": measured["reproducible"],
                        "regressed_case_ids": measured["regressed_case_ids"],
                        "improved_case_ids": measured["improved_case_ids"],
                        "case_results": measured["case_results"],
                        "repeat_metrics": repeat,
                        "repeat_delta": repeat_delta,
                        "comparison_reliable": reliable,
                        "benchmark_sha256": measured["benchmark_sha256"],
                        "comparison": measured["comparison"],
                        "model_weights_updated": False,
                        "safety_pass": False,
                    }
                    st.download_button(
                        "Ölçüm raporunu indir (istemler/yanıtlar içermez)",
                        data=json.dumps(safe_report, ensure_ascii=False, indent=2),
                        file_name="cano-ders-etki-olcumu.json",
                        mime="application/json", key="cano_memory_benchmark_download")
        stored_benchmarks = colony.list_benchmarks(selected, limit=5)
        if stored_benchmarks:
            st.caption("Bu uzmanın kalıcı A/B ölçüm özetleri "
                       "(ham istem ve model yanıtları saklanmaz):")
            for saved_benchmark in stored_benchmarks:
                st.caption(
                    f"{saved_benchmark['created_at']} · "
                    f"{saved_benchmark['dataset_ref']} · "
                    f"ilk deneme: ders kapalı {saved_benchmark['baseline_passed']}/"
                    f"{saved_benchmark['total_cases']} → açık "
                    f"{saved_benchmark['candidate_passed']}/"
                    f"{saved_benchmark['total_cases']} · "
                    f"gerileme {saved_benchmark['regressed_cases']}."
                )
                if "repeat_metrics_json" in saved_benchmark:
                    repeat_saved = json.loads(saved_benchmark["repeat_metrics_json"])
                    off, on = repeat_saved["baseline"], repeat_saved["candidate"]
                    total = saved_benchmark["total_cases"]
                    st.caption(
                        f"İki denemede de başarılı: {off['both_passes_passed']}/{total} → "
                        f"{on['both_passes_passed']}/{total}; başarısız çağrılar "
                        f"{off['failed_calls']} / {on['failed_calls']}."
                    )
                    if not (saved_benchmark["baseline_reproducible"]
                            and saved_benchmark["candidate_reproducible"]):
                        st.warning("Güvenilir iyileşme kanıtı değil: kayıt tutarsız denemeler içeriyor.")
                else:
                    st.caption("Eski kayıt: ikinci deneme ayrıntıları mevcut değil.")
        if answer is None:
            if isinstance(owner_key, str) and owner_key.strip():
                st.caption("Model bağlantısı yok: desteklenen kesin adet ve tam sayı işlemleri yerelde çalışır.")
                with st.form("colony_run_form"):
                    goal = st.text_area("Ajana verilecek görev", max_chars=1200)
                    run = st.form_submit_button("Uzmanı çalıştır")
                if run:
                    expected = solve_integer_task(goal)
                    if expected is None:
                        st.warning("Bu görev yerel motor tarafından desteklenmiyor; model çağrısı yapılmadı.")
                    else:
                        try:
                            result = colony.run(selected, goal, client=None, model="local-arithmetic")
                            if (result.get("execution_mode") != "deterministic_arithmetic"
                                    or result.get("model_called") is not False
                                    or result.get("output") != str(expected)):
                                raise RuntimeError("Local task route mismatch")
                            st.success(f"Yerel sonuç: {result['output']} · 0 model çağrısı")
                        except (RuntimeError, ValueError, OSError, KeyError, sqlite3.Error, AttributeError):
                            st.error("Yerel görev doğrulanamadı; sonuç gösterilmiyor.")
            else:
                st.warning("Görev yürütmek için model sağlayıcısı gerekli.")
        else:
            with st.form("colony_run_form"):
                goal = st.text_area("Ajana verilecek görev", max_chars=1200)
                run = st.form_submit_button("Uzmanı çalıştır")
            if run:
                try:
                    result = colony.run(selected, goal, client=AnswerAdapter(answer),
                                        model="configured-provider")
                    st.session_state["colony_last_draft"] = result["output"]
                    st.success("Taslak üretildi; bağımsız doğrulama gerekiyor.")
                except (RuntimeError, ValueError, OSError) as exc:
                    st.error("Ajan görevi tamamlanamadı. " + safe_failure_message(exc))
        if st.session_state.get("colony_last_draft"):
            st.text_area("Son doğrulanmamış taslak",
                         value=st.session_state["colony_last_draft"],
                         height=200, disabled=True)
        if answer is not None and (len(agents) >= 2 or (owner_key and database_url)):
            st.caption(
                "Sınırlı CANO gelişim döngüsü: 4 inceleme/aday çağrısı + en fazla "
                "40 kıyas çağrısı (toplam en fazla 44). Sağlayıcı kotası veya ücret doğabilir; yalnızca "
                "aşağıdaki onay kutusu ve düğmeyle çalışır. Aday kazansa bile belleğe "
                "eklenmesi için ayrıca sen onay verirsin. Model çağrısı olmadan çözülen kesin adet "
                "soruları hafıza ölçümüne dahil edilmez; model gerektiren farklı sorular kullan.")
            with st.form("colony_review_form"):
                reviewer_options = [a["id"] for a in agents if a["id"] != selected]
                reviewer = (st.selectbox("Eleştiren uzman", reviewer_options,
                                         format_func=lambda k: labels[k])
                            if reviewer_options else None)
                review_goal = st.text_area(
                    "Geliştirme görevi", max_chars=1200)
                run_improvement = st.checkbox(
                    "Bir ders adayı üretip iki ayrı beş vakalık test takımında sınamayı onaylıyorum "
                    "(en fazla 44 model çağrısı; sağlayıcı kotası tüketebilir)",
                    value=False, key="cano_bounded_improvement_opt_in")
                run_team_first = False
                if owner_key and database_url:
                    run_team_first = st.checkbox(
                        "Bütünleşik CANO döngüsü: en fazla 3 eksik uzman oluştur, ekip görevini "
                        "çalıştır ve iki test takımında gelişimi ölç (en fazla 48 mantıksal "
                        "model çağrısı; kota/ücret doğabilir; dersi etkinleştirmek için ayrıca onay gerekir)",
                        value=False, key="cano_owner_integrated_cycle_opt_in")
                cold_improvement = False
                if local_benchmark_route is not None:
                    cold_improvement = st.checkbox(
                        "Yerel Ollama: gelişim testlerinde modeli her çağrıda yeniden yükle "
                        "(daha yavaş, sabit ayarlar; başka sağlayıcıya geçmez)",
                        value=False, key="cano_improvement_cold_profile")
                dataset_ref = st.text_input(
                    "Beş insan etiketli test için sürüm/etiket", max_chars=120)
                cases_json = st.text_area(
                    "Beş sabit test (JSON; case_id, prompt, expected)",
                    max_chars=12000,
                    placeholder='[{"case_id":"test-1","prompt":"...","expected":"..."}]')
                holdout_ref = st.text_input("İkinci test takımı etiketi (farklı)", max_chars=120)
                holdout_json = st.text_area("Önceden belirlenmiş beş yeni doğrulama testi (JSON)", max_chars=12000)
                review_run = st.form_submit_button(
                    "CANO incelemesini ve sınırlı döngüyü çalıştır")
            if review_run:
                try:
                    if run_improvement or run_team_first:
                        if not run_team_first and reviewer is None:
                            raise ValueError("A distinct reviewer is required")
                        measurement_client, measurement_model = (
                            local_benchmark_route if cold_improvement is True
                            else (AnswerAdapter(answer), "configured-provider"))
                        if run_team_first is True:
                            outcome = run_owner_colony_cycle(
                                colony, review_goal, cases_json, dataset_ref,
                                client=measurement_client, model=measurement_model,
                                holdout_cases_json=holdout_json, holdout_dataset_ref=holdout_ref,
                                checkpoint=_stage_checkpoint_callback(), approved=True)
                            st.session_state["colony_last_mission"] = outcome["mission"]
                            st.info(f"Hesap yedeği doğrulandı: {len(outcome['created'])} yeni uzman, "
                                    f"{len(outcome['mission']['stages'])} ekip aşaması, "
                                    f"{outcome['model_invocations']} mantıksal model çağrısı.")
                            result = outcome["improvement"]
                            if result is None:
                                st.warning("Ekip görevi tamamlanmadı; öğrenme başlatılmadı.")
                                return
                        else:
                            saved, result = _persist_mutation(lambda:
                                run_bounded_improvement_cycle(
                                    colony, selected, reviewer, review_goal, cases_json,
                                    dataset_ref, client=measurement_client,
                                    model=measurement_model, holdout_cases_json=holdout_json,
                                    holdout_dataset_ref=holdout_ref))
                            if not saved:
                                return
                        result["measurement_profile"] = (
                            "local-cold-load" if cold_improvement is True else "configured-provider")
                        result["measurement_model"] = measurement_model
                        st.session_state["cano_improvement_cycle"] = result
                        st.session_state["colony_last_review"] = (
                            AgentReviewLoop(colony).get(result["review_id"])
                            if result.get("review_id") else None)
                        if result["status"] == "review_pending":
                            if result.get("learning_gate") == "gain_with_saturated_control_v2":
                                st.info("Bir test takımında ölçülen iyileşme, diğerinde tam puan "
                                        "korundu; iki takımda ayrı ayrı kazanç kanıtlanmadı. "
                                        "Ders yalnızca inceleme için kaydedildi.")
                            else:
                                st.success(
                                    "Aday her iki test takımında iyileşme gösterdi; yalnızca inceleme "
                                    "bekleyen ders olarak kaydedildi.")
                        elif result["status"] == "blocked":
                            if result.get("review_id"):
                                message = ("Döngü tamamlanamadı; biten inceleme arşivlendi, "
                                           "aday etkinleştirilmedi. ")
                            else:
                                message = ("İnceleme aşaması tamamlanamadı; görev ve ders adayı "
                                           "kaydedilmedi. ")
                            error_type = result.get("failure_type")
                            suffix = (f" (hata türü: {error_type})"
                                      if isinstance(error_type, str) and error_type.isascii()
                                      and error_type.replace("_", "").isalnum()
                                      and len(error_type) <= 64 else "")
                            st.warning(message + MESSAGES.get(
                                result.get("failure_category"), MESSAGES["unknown"]) + suffix)
                        else:
                            st.info(
                                "Döngü tamamlandı ancak aday sabit testlerde "
                                "iyileşme eşiğini geçmedi; aktif hafıza değişmedi.")
                    else:
                        if reviewer is None:
                            raise ValueError("A distinct reviewer is required")
                        saved, record = _persist_mutation(lambda: AgentReviewLoop(colony).execute(
                            selected, reviewer, review_goal,
                            client=AnswerAdapter(answer), model="configured-provider"))
                        if not saved:
                            return
                        st.session_state["colony_last_review"] = record
                        st.success("Üç model çağrısı tamamlandı; inceleme kaydı oluşturuldu.")
                except (ValueError, RuntimeError, OSError, sqlite3.Error, PermissionError) as exc:
                    st.error("İnceleme döngüsü tamamlanamadı; aktif dersler değişmedi. "
                             "Önceden kaydedilmiş uzmanlar ve görev aşamaları korunur.")
            cycle = st.session_state.get("cano_improvement_cycle")
            if cycle and cycle["status"] == "blocked":
                if cycle.get("review_id"):
                    status_text = ("İnceleme kaydı korundu; aday/test aşaması tamamlanamadı. "
                                   "Aktif hafızaya ders eklenmedi. ")
                else:
                    status_text = ("İnceleme aşamasında görev kaydı oluşturulamadı; "
                                   "aktif hafıza değişmedi. ")
                error_type = cycle.get("failure_type")
                suffix = (f" (hata türü: {error_type})"
                          if isinstance(error_type, str) and error_type.isascii()
                          and error_type.replace("_", "").isalnum()
                          and len(error_type) <= 64 else "")
                st.caption(status_text + MESSAGES.get(
                    cycle.get("failure_category"), MESSAGES["unknown"]) + suffix)
            elif cycle:
                st.caption(
                    f"Test sonucu: aday {cycle['benchmark']['candidate_passed']}/"
                    f"{cycle['benchmark']['total_cases']}, mevcut bellek "
                    f"{cycle['benchmark']['baseline_passed']}/"
                    f"{cycle['benchmark']['total_cases']}; fark "
                    f"{cycle['benchmark']['delta']:+.0%}. "
                    f"Tekrar tutarlılığı: {cycle['benchmark']['reproducible']}; "
                    f"gerileme: {len(cycle['benchmark']['regressed_case_ids'])}.")
                if cycle.get("holdout_benchmark"):
                    held = cycle["holdout_benchmark"]
                    st.caption(f"İkinci takım: {held['baseline_passed']}/{held['total_cases']} → "
                               f"{held['candidate_passed']}/{held['total_cases']}; "
                               f"gerileme: {len(held['regressed_case_ids'])}; "
                               f"tekrar: {held['reproducible']}.")
                if cycle["status"] == "review_pending" and cycle.get("holdout_benchmark"):
                    st.text_area(
                        "İnceleme bekleyen ders adayı", value=cycle["lesson"],
                        disabled=True, key="cano_pending_improvement_lesson")
                    if st.button("Bu dersi sonraki görevlerde kullanmayı onayla",
                                 key="cano_approve_improvement_lesson"):
                        try:
                            saved, approved = _persist_mutation(lambda:
                                colony.approve_feedback(
                                    cycle["feedback_id"], approved=True))
                            if saved:
                                st.success(
                                    "Ders kabul edildi; bu uzmanın sonraki görevlerinde "
                                    "hafıza bağlamına eklenecek. Model ağırlıkları değişmedi.")
                                st.session_state.pop("cano_improvement_cycle", None)
                                st.rerun()
                        except PotentialDuplicateLesson:
                            st.warning("Benzer bir ders zaten onaylı; bu aday incelemede kalıyor.")
                        except (KeyError, ValueError, PermissionError, sqlite3.Error):
                            st.error("Ders onaylanamadı; etkin hafıza değişmedi.")
        if st.session_state.get("colony_last_review"):
            review = st.session_state["colony_last_review"]
            for key, title in (("draft", "İlk taslak"),
                               ("critique", "Eleştiri"),
                               ("revision", "Düzeltilmiş taslak")):
                st.text_area(title, value=review[key], disabled=True,
                             height=130, key="review_" + key)
        if answer is not None and len(agents) >= 2:
            with st.form("colony_collaborative_mission_form"):
                mission_goal = st.text_area("Ortak araştırma görevi", max_chars=1200)
                crossref_opt_in = st.checkbox(
                    "Crossref DOI kaynak adaylarını da ara (görev metni dış servise gider; "
                    "tam belge doğrulanmaz)", value=False,
                    key="colony_crossref_opt_in")
                mission_run = st.form_submit_button("CANO ekibini birlikte çalıştır (4 aşama)")
            if mission_run:
                mission_manager = None
                try:
                    # Refuse model charges when the owner backup is stale or unavailable.
                    _checkpoint()
                    mission_manager = CollaborativeMission(colony)
                    mission = mission_manager.execute(
                        mission_goal, client=AnswerAdapter(answer),
                        model="configured-provider",
                        source_lookup=scientific_sources if crossref_opt_in else None,
                        on_checkpoint=_stage_checkpoint_callback())
                    # The fourth stage's completion status must also be durable.
                    _checkpoint(archive_prior=False)
                    st.session_state["colony_last_mission"] = mission
                    st.success("Dört aşamalı ekip görevi tamamlandı; bağımsız doğrulama bekliyor.")
                except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
                    st.error(mission_failure_message(
                        exc, getattr(mission_manager, "last_failure", None)))
        if st.session_state.get("colony_last_mission"):
            mission = st.session_state["colony_last_mission"]
            st.caption("4 model çağrısı: plan, araştırma, eleştiri, sentez. "
                       "Bu sonuç bağımsız doğrulanmış bilgi değildir.")
            for stage in mission["stages"]:
                st.text_area("Ekip aşaması: " + stage["role"],
                             value=label_unverified_claim_headings(stage["output"]), height=140, disabled=True,
                             key="mission_" + stage["role"])
                if stage["role"] == "planner" and "source_lookup_status" in stage:
                    status = stage["source_lookup_status"]
                    if status == "unavailable":
                        st.warning("Crossref metadata sorgusu başarısız; kaynak doğrulanmadı.")
                    elif status == "no_candidates":
                        st.info("Crossref'te güvenilir biçimde ayrıştırılabilen DOI adayı bulunamadı.")
                    else:
                        st.caption("Crossref bibliyografik DOI adayları — tam belge okunmadı, doğrulanmadı.")
                    for lead in stage.get("source_leads", []):
                        st.caption("Doğrulanmamış aday: " + lead["title"] + " — " + lead["url"])
            planner = next((stage for stage in mission["stages"] if stage["role"] == "planner"), {})
            source_documents = planner.get("source_documents", [])
            if planner.get("source_leads") and not source_documents:
                st.caption("Kaynak metni yalnızca bu düğmeye bastığında Europe PMC üzerinden aranır (en fazla iki DOI adayı).")
                if st.button("Açık erişimli kaynak pasajlarını oku", key="read_mission_sources_" + mission["id"]):
                    try:
                        manager = CollaborativeMission(colony)
                        saved, _ = _persist_mutation(
                            lambda: manager.inspect_source_documents(mission["id"]))
                        if not saved:
                            return
                        st.session_state["colony_last_mission"] = manager.get(mission["id"])
                        st.rerun()
                    except (ValueError, RuntimeError, OSError, sqlite3.Error):
                        st.error("Kaynak metni okunamadı; görev taslağı ve iddiası değişmedi.")
            elif source_documents:
                st.subheader("Kaynak pasajları ve iddia karşılaştırması")
                st.caption("Kaynak alıntısı tek başına doğrulama değildir. Karşılaştırma metin eşleşmesi tarar ve iddiayı review_pending durumunda bırakır.")
                for document in source_documents:
                    st.write("Kaynak:", document.get("title") or document.get("doi", ""))
                    st.write("URL:", document.get("url", ""))
                    st.caption("Kaynak okuma durumu: " + str(document.get("status", "unknown")))
                    excerpt = document.get("excerpt", "")
                    if excerpt:
                        st.text_area("Kaynak özeti", value=excerpt, height=120, disabled=True,
                                     key="mission_source_excerpt_" + mission["id"] + "_" + document.get("doi", "unknown"))
                comparable = [document for document in source_documents if document.get("excerpt")]
                if comparable:
                    claim_text = st.text_area(
                        "Karşılaştırılacak iddia (ekip taslağından seçip buraya yapıştır)",
                        max_chars=2000, key="mission_claim_compare_" + mission["id"])
                    selected_index = st.selectbox(
                        "Karşılaştırılacak kaynak pasajı", list(range(len(comparable))),
                        format_func=lambda index: comparable[index].get("title") or comparable[index].get("doi", "Kaynak"),
                        key="mission_claim_source_" + mission["id"])
                    if st.button("İddia ile pasajı karşılaştır", key="compare_mission_claim_" + mission["id"]):
                        try:
                            result = compare_claim_to_sources(claim_text, [{
                                "title": comparable[selected_index].get("title") or comparable[selected_index].get("doi", "Kaynak"),
                                "url": comparable[selected_index]["url"],
                                "content": comparable[selected_index]["excerpt"],
                            }])
                            labels = {
                                "possible_support": "Olası metin eşleşmesi",
                                "possible_contradiction": "Olası açık çelişki",
                                "insufficient_text_match": "Yeterli metin eşleşmesi yok",
                            }
                            st.info(labels[result["assessment"]])
                            for match in result["passages"]:
                                st.write(match["passage"])
                                st.caption("Eşleşen terimler: " + ", ".join(match["matched_terms"]) +
                                           " · örtüşme: " + f'{match["match_ratio"]:.0%}' +
                                           " · karşılaştırılan metin SHA-256: " + match["citation"]["compared_text_sha256"])
                            st.warning("Yalnızca sözcük örtüşmesi/açık olumsuzluk tarandı. Kaynağın özgünlüğü ve iddianın doğruluğu bağımsız inceleme bekliyor; durum review_pending kalır.")
                        except ValueError as exc:
                            st.error(str(exc))
                else:
                    st.info("Okunan kayıtlarda karşılaştırılabilir kaynak alıntısı yok.")
        if answer is not None and len(agents) >= 2:
            mission_manager = CollaborativeMission(colony)
            interrupted = mission_manager.interrupted()
            if interrupted:
                st.warning("Kesintiye uğrayan veya hâlâ çalışan ekip görevleri var.")
                for item in interrupted:
                    st.caption(item["status"] + ": " + item["task"][:160])
                    if item["status"] == "blocked":
                        if st.button("Görevi kaldığı yerden sürdür: " + item["id"][:8],
                                     key="resume_mission_" + item["id"]):
                            try:
                                _checkpoint()
                                result = mission_manager.resume(
                                    item["id"], client=AnswerAdapter(answer),
                                    model="configured-provider",
                                    on_checkpoint=_stage_checkpoint_callback())
                                _checkpoint(archive_prior=False)
                                st.session_state["colony_last_mission"] = result
                                st.success("Kayıtlı aşamalar korunarak görev sürdürüldü.")
                                st.rerun()
                            except (RuntimeError, ValueError, KeyError,
                                    OSError, sqlite3.Error) as exc:
                                st.error(mission_failure_message(
                                    exc, getattr(mission_manager, "last_failure", None)))
                if any(item["status"] == "running" for item in interrupted):
                    if st.button("1 saatten eski yarım görevleri kurtarmaya aç",
                                 key="recover_stale_colony_missions"):
                        try:
                            saved, recovered = _persist_mutation(
                                lambda: mission_manager.recover_stale(older_than_seconds=3600))
                            if not saved:
                                return
                            st.info(f"{len(recovered)} eski görev yeniden denemeye açıldı.")
                            st.rerun()
                        except (ValueError, RuntimeError, OSError, sqlite3.Error):
                            st.error("Yarım görev kurtarma tamamlanamadı; yerel kayıtlar korundu.")
        with colony._db() as db:
            data = {"agents": [dict(row) for row in db.execute(
                "SELECT * FROM colony_agents ORDER BY created_at,id")],
                    "feedback": [dict(row) for row in db.execute(
                "SELECT * FROM colony_feedback ORDER BY id")]}
        with colony._db() as db:
            data["missions"] = [dict(row) for row in db.execute(
                "SELECT * FROM colony_missions ORDER BY created_at,id")] if db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='colony_missions'"
            ).fetchone() else []
        with colony._db() as db:
            data["reviews"] = [dict(row) for row in db.execute(
                "SELECT * FROM colony_reviews ORDER BY created_at,id")] if db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='colony_reviews'"
            ).fetchone() else []
        with colony._db() as db:
            data["benchmarks"] = colony._benchmark_rows(db, ordered=True)
        if owner_key and database_url:
            st.caption("PostgreSQL yedeği doğrulanmış kullanıcı hesabına bağlıdır.")
            if st.button("Ajan kayıtlarını kalıcı veritabanına yedekle",
                         key="colony_postgres_save"):
                # The cockpit previously read and bound the owner's exact
                # snapshot to this session. Refuse sidebar writes without
                # that provenance: otherwise a stale tab could bypass the
                # compare-and-swap protection in the main command center.
                if (st.session_state.get("_cano_backup_owner_key") != owner_key
                        or "_cano_backup_expected" not in st.session_state):
                    st.error("Hesap yedeği doğrulanamadı; eski sekmeden kayıt yazılmadı. "
                             "Oturumu yenileyip hesabınıza ait yedeği kontrol edin.")
                else:
                    try:
                        snapshot_store = ColonySnapshotStore(database_url)
                        snapshot_store.verify_schema()
                        snapshot_store.save_versioned_verified(
                            owner_key, data,
                            expected_prior=st.session_state["_cano_backup_expected"])
                        st.session_state["_cano_backup_expected"] = data
                        st.success("PostgreSQL yedeği hesap sürümüyle eşleşti; "
                                   "kaydedilip geri okundu.")
                    except Exception:
                        st.error("Hesabın yedeği değişmiş olabilir veya kayıt doğrulanamadı; "
                                 "eski kayıtların üzerine yazılmadı. Komuta Merkezi'ndeki "
                                 "şifreli dış yedeği alın.")
            if st.button("Kalıcı yedeği kontrol et", key="colony_postgres_check"):
                try:
                    saved = ColonySnapshotStore(database_url).load(owner_key)
                    if snapshots_match(saved, data):
                        st.success("Yedek mevcut ve bu oturumun bütün kayıtlarıyla eşleşiyor.")
                    elif saved is None:
                        st.warning("Bu kullanıcı için kalıcı yedek bulunamadı.")
                    else:
                        st.warning("Yedek mevcut ama bu oturumun kayıtlarından farklı; güncel olduğu doğrulanmadı.")
                except Exception:
                    st.error("Kalıcı yedek okunamadı.")
        if not (owner_key and database_url):
            st.download_button("Ajanları ve dersleri yedekle (şifrelenmemiş JSON)",
                               data=json.dumps(data, ensure_ascii=False, indent=2),
                               file_name="ajan-kolonisi-yedek.json",
                               mime="application/json", key="colony_backup")


