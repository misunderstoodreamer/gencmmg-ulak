"""Headquarters approval queue for branch requests and board work."""

import streamlit as st

from core import repository
from core.auth import require_role
from core.domain import (
    CONTACT_OUTCOME_LABELS,
    HEADQUARTERS_PROVINCE,
    SLA_HOURS,
    ContactOutcome,
    RecordKind,
    RequestStatus,
    Role,
    parse_kind,
)
from core.event_requests import (
    RequestAlreadyDecided,
    RequestNotFound,
    SelfReviewNotAllowed,
    decide_request,
    is_own_work,
)
from core.provinces import PROVINCES, province_label, province_name
from core.validation import MIN_DECISION_NOTE_LENGTH, validate_decision, validate_work_decision
from ui.components import (
    empty_state,
    field_box,
    load_requests,
    overdue_count,
    page_header,
    request_card,
    stat_row,
    status_counts,
)

ALL = "all"
_FLASH = "approval_flash"

user = require_role(Role.ADMIN)


def _decision_buttons() -> RequestStatus | None:
    """Approve and reject buttons of a review form; returns the chosen status once one is pressed."""
    approve_column, reject_column = st.columns(2)
    approve = approve_column.form_submit_button("Onayla", type="primary", icon=":material/check:", width="stretch")
    reject = reject_column.form_submit_button("Reddet", icon=":material/close:", width="stretch")
    if approve:
        return RequestStatus.APPROVED
    return RequestStatus.REJECTED if reject else None


def _save_decision(record_id: str, status: RequestStatus, note: str, **contact) -> None:
    """Persist a decision and close the dialog; failures are reported inside it."""
    try:
        with st.spinner("Karar kaydediliyor..."):
            _, notified = decide_request(record_id, status=status, note=note, decided_by=user.email, **contact)
    except RequestAlreadyDecided as exc:
        st.warning(f"Bu kayıt başka bir kullanıcı tarafından zaten sonuçlandırılmış ({exc}).")
        return
    except RequestNotFound:
        st.error("Kayıt bulunamadı; silinmiş olabilir.")
        return
    except SelfReviewNotAllowed:
        st.error("Kendi girdiğiniz çalışmayı siz değerlendiremezsiniz; başka bir yönetici karar vermelidir.")
        return
    except repository.RepositoryError as exc:
        st.error(f"Karar kaydedilemedi. {exc}")
        return

    st.session_state[_FLASH] = (record_id, status, notified)
    st.rerun()


@st.dialog("Talebi değerlendir", width="large")
def review_dialog(row) -> None:
    request_id = str(row["etkinlik_id"])
    st.markdown(f"**{row['etkinlik_adi']}**  \n`{request_id}` · {province_label(row['il_kodu'])}")
    st.info(
        f"Aranacak sorumlu: **{row.get('sorumlu_ad_soyad', '')}** ({row.get('sorumlu_unvan', '')})",
        icon=":material/call:",
    )

    with st.form(f"review_{request_id}", border=False):
        contact = st.radio(
            "Etkinlik sorumlusuyla görüşme",
            options=list(ContactOutcome),
            format_func=CONTACT_OUTCOME_LABELS.get,
        )
        contacted_by = st.text_input(
            "Görüşmeyi yapan",
            value=user.email,
            help="Başka biri görüştüyse adını ve soyadını yazın.",
        )
        note = st.text_area(
            "Karar notu",
            height=120,
            placeholder="Örn. 04.07.2026 14:30 — sorumlu ile görüşüldü, program ve mekân teyit edildi.",
            help=f"En az {MIN_DECISION_NOTE_LENGTH} karakter; görüşme özeti ve karar gerekçesi.",
        )
        status = _decision_buttons()

    if status is None:
        return
    if errors := validate_decision(status, contact, contacted_by, note):
        st.error("\n".join(f"- {e}" for e in errors))
        return
    _save_decision(request_id, status, note, contact=contact, contacted_by=contacted_by)


@st.dialog("Çalışmayı değerlendir", width="large")
def work_review_dialog(row) -> None:
    work_id = str(row["etkinlik_id"])
    st.markdown(f"**{row['etkinlik_adi']}**  \n`{work_id}` · {province_name(row['il_kodu'])}")
    st.caption(f"Çalışmayı yapan: {row.get('sorumlu_ad_soyad', '')} ({row.get('sorumlu_unvan', '')})")
    field_box("Gerekçe", row.get("calisma_gerekce"))

    with st.form(f"review_{work_id}", border=False):
        note = st.text_area(
            "Karar notu",
            height=120,
            placeholder="Örn. Çalışma yıllık plana uygun bulundu, kayda geçirilmesi onaylandı.",
            help=f"En az {MIN_DECISION_NOTE_LENGTH} karakter; kararın gerekçesi.",
        )
        status = _decision_buttons()

    if status is None:
        return
    if errors := validate_work_decision(note):
        st.error("\n".join(f"- {e}" for e in errors))
        return
    _save_decision(work_id, status, note)


page_header(
    "Onay havuzu",
    subtitle=(
        "Şube taleplerinde onaydan önce etkinlik sorumlusuyla görüşüp özetini kaydedin; "
        "YK çalışmalarında gerekçeyi değerlendirip kararınızı notla kaydedin."
    ),
    eyebrow="Genel Merkez",
)

if flash := st.session_state.pop(_FLASH, None):
    record_id, status, notified = flash
    st.toast(f"{record_id} {status.lower()}.", icon=":material/check_circle:")
    if not notified:
        st.warning(f"{record_id} için kaydı açan kişiye bildirim e-postası gönderilemedi.")

df = load_requests(kind=None)
if df.empty:
    empty_state("Henüz kayıt yok", "Şube talepleri ve YK çalışmaları burada listelenir.")
    st.stop()

counts = status_counts(df)
stat_row(
    [
        ("Bekleyen", counts[RequestStatus.PENDING]),
        (f"{SLA_HOURS} saati aşan", overdue_count(df)),
        ("Onaylanan", counts[RequestStatus.APPROVED]),
        ("Reddedilen", counts[RequestStatus.REJECTED]),
    ]
)
st.space("small")

with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
    status = st.segmented_control(
        "Durum",
        options=[ALL, *RequestStatus],
        format_func=lambda s: "Tümü" if s == ALL else str(s),
        default=RequestStatus.PENDING,
        required=True,
        label_visibility="collapsed",
    )
    kind = st.selectbox(
        "Tür",
        options=[ALL, *RecordKind],
        format_func=lambda k: "Tüm türler" if k == ALL else k.label,
        width=200,
        label_visibility="collapsed",
    )
    province = st.selectbox(
        "İl",
        options=[ALL, HEADQUARTERS_PROVINCE, *PROVINCES],
        format_func=lambda code: "Tüm iller" if code == ALL else province_label(code),
        width=240,
        label_visibility="collapsed",
    )

visible = df if status == ALL else df[df["durum"] == status]
if kind != ALL:
    visible = visible[visible["kayit_turu"] == kind]
if province != ALL:
    visible = visible[visible["il_kodu"] == province]
# Oldest first so the longest-waiting records are handled first.
visible = visible.sort_values("talep_zamani", ascending=True)

if visible.empty:
    empty_state("Filtreye uyan kayıt yok")

for _, row in visible.iterrows():
    card = request_card(row, show_province=True, show_kind=True)
    if row["durum"] != RequestStatus.PENDING:
        continue
    with card:
        if is_own_work(row, user.email):
            st.caption("Bu çalışmayı siz kayda geçirdiniz; kararı başka bir yönetici vermelidir.")
        elif st.button("Değerlendir", key=f"review-{row['etkinlik_id']}", icon=":material/rate_review:"):
            if parse_kind(row["kayit_turu"]) == RecordKind.BOARD_WORK:
                work_review_dialog(row)
            else:
                review_dialog(row)
