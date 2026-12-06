"""Form validation rules."""

from __future__ import annotations

from core.domain import (
    ATTACHMENT_MAX_FILES,
    ATTACHMENT_MAX_MB,
    HEADQUARTERS_PROVINCE,
    ContactOutcome,
    RequestStatus,
)
from core.event_requests import RequestDraft, WorkDraft, earliest_standard_date
from core.provinces import is_valid_province, normalize_code

MIN_PLAN_LENGTH = 20
MIN_RATIONALE_LENGTH = 20
MIN_DECISION_NOTE_LENGTH = 15


def _attachment_errors(files: list, no_attachment_reason: str) -> list[str]:
    errors = []
    if len(files) > ATTACHMENT_MAX_FILES:
        errors.append(f"En fazla {ATTACHMENT_MAX_FILES} dosya eklenebilir.")
    if oversized := [f.name for f in files if f.size > ATTACHMENT_MAX_MB * 1024 * 1024]:
        errors.append(f"{ATTACHMENT_MAX_MB} MB sınırını aşan dosyalar: {', '.join(oversized)}.")
    if not files and not no_attachment_reason.strip():
        errors.append("Dosya eklemiyorsanız nedenini belirtin.")
    return errors


def _decision_note_error(note: str, expected: str) -> list[str]:
    if len(note.strip()) >= MIN_DECISION_NOTE_LENGTH:
        return []
    return [f"Karar notu en az {MIN_DECISION_NOTE_LENGTH} karakter olmalıdır ({expected})."]


def validate_request(draft: RequestDraft) -> list[str]:
    errors = []
    if not draft.province or not is_valid_province(draft.province):
        errors.append("Geçerli bir il seçin.")
    if not draft.title.strip():
        errors.append("Etkinlik adı zorunludur.")
    if not draft.owner_name.strip():
        errors.append("Sorumlu kişinin adı soyadı zorunludur.")
    if not draft.owner_title.strip():
        errors.append("Sorumlu kişinin unvanı zorunludur.")
    if not draft.venue.strip():
        errors.append("Etkinlik yeri zorunludur.")
    if len(draft.plan.strip()) < MIN_PLAN_LENGTH:
        errors.append(f"Etkinlik planı en az {MIN_PLAN_LENGTH} karakter olmalıdır.")
    if draft.event_date < earliest_standard_date() and not draft.urgent:
        errors.append(
            "Etkinlik tarihi en az 14 gün sonrası olmalıdır. "
            "Daha yakın tarihli etkinlikler için talebi acil olarak işaretleyin."
        )
    if draft.urgent and not draft.urgency_reason.strip():
        errors.append("Acil talepler için gerekçe zorunludur.")
    return errors + _attachment_errors(draft.files, draft.no_attachment_reason)


def is_work_scope(code: object) -> bool:
    """Board work concerns either headquarters as a whole or one province."""
    return normalize_code(code) == HEADQUARTERS_PROVINCE or is_valid_province(code)


def validate_work(draft: WorkDraft) -> list[str]:
    """Unlike requests, board work has no lead-time rule: it is usually recorded after the fact."""
    errors = []
    if not draft.scope or not is_work_scope(draft.scope):
        errors.append("Çalışmanın kapsamını seçin: Genel Merkez veya bir il.")
    if not draft.title.strip():
        errors.append("Çalışma adı zorunludur.")
    if not draft.venue.strip():
        errors.append("Çalışmanın yeri zorunludur.")
    if not draft.member_name.strip():
        errors.append("Çalışmayı yapan kişinin adı soyadı zorunludur.")
    if not draft.member_title.strip():
        errors.append("Çalışmayı yapan kişinin görevi zorunludur.")
    if len(draft.description.strip()) < MIN_PLAN_LENGTH:
        errors.append(f"Yapılan çalışmanın açıklaması en az {MIN_PLAN_LENGTH} karakter olmalıdır.")
    if len(draft.rationale.strip()) < MIN_RATIONALE_LENGTH:
        errors.append(f"Gerekçe en az {MIN_RATIONALE_LENGTH} karakter olmalıdır.")
    return errors + _attachment_errors(draft.files, draft.no_attachment_reason)


def validate_decision(
    status: RequestStatus,
    contact: ContactOutcome,
    contacted_by: str,
    note: str,
) -> list[str]:
    errors = []
    if status == RequestStatus.APPROVED and contact == ContactOutcome.NONE:
        errors.append("Onay vermeden önce etkinlik sorumlusuyla görüşülmüş olmalıdır.")
    if contact != ContactOutcome.NONE and not contacted_by.strip():
        errors.append("Görüşmeyi yapan kişiyi belirtin.")
    return errors + _decision_note_error(note, "görüşme özeti ve karar gerekçesi")


def validate_work_decision(note: str) -> list[str]:
    """Board work is decided on its rationale; there is no event owner to call first."""
    return _decision_note_error(note, "kararın gerekçesi")
