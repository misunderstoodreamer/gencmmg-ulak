"""Board work log: board members record their work, headquarters admins approve it."""

from datetime import date

import streamlit as st

from core import attachments, repository
from core.auth import require_role
from core.domain import HEADQUARTERS_PROVINCE, RecordKind, RequestStatus, Role
from core.event_requests import WorkDraft, submit_work
from core.provinces import PROVINCES, province_name
from core.validation import MIN_PLAN_LENGTH, MIN_RATIONALE_LENGTH, validate_work
from ui.components import (
    attachment_inputs,
    empty_state,
    load_requests,
    page_header,
    request_card,
    status_counts,
)

ALL = "all"
_FORM_VERSION = "board_work_form_version"
_FLASH = "board_work_flash"

user = require_role(Role.BOARD_MEMBER, Role.ADMIN)
st.session_state.setdefault(_FORM_VERSION, 0)

page_header(
    "YK çalışmaları",
    subtitle="Yaptığınız çalışmayı gerekçesiyle kayda geçirin; kayıt Genel Merkez yöneticilerinin onayına sunulur.",
    eyebrow="Genel Merkez",
)

if flash := st.session_state.pop(_FLASH, None):
    work_id, notified = flash
    st.success(f"Çalışmanız kayda alındı ve onaya gönderildi. Kayıt numarası: **{work_id}**", icon=":material/check_circle:")
    if not notified:
        st.warning("Genel Merkez'e bildirim e-postası gönderilemedi; kayıt yine de onay havuzunda.")

works = load_requests(kind=RecordKind.BOARD_WORK)
mine = works[works["temsilci_email"].str.lower() == user.email.lower()] if not works.empty else works
# Name and duty rarely change between records, so the form starts from the member's latest one.
latest = mine.sort_values("talep_zamani").iloc[-1] if not mine.empty else {}

new_tab, log_tab = st.tabs(["Yeni çalışma", "Kayıtlar"])

with new_tab:
    form_column, guide_column = st.columns([2.2, 1], gap="large")

    with guide_column, st.container(border=True, key="panel-guide"):
        st.markdown("**Kayıt süreci**")
        st.markdown(
            """
1. Yaptığınız çalışmayı ve gerekçesini yazıp gönderin.
2. Kayıt Genel Merkez onay havuzuna düşer.
3. Yönetici kararı ve notu e-posta ile size iletilir.

**Gerekçe:** Çalışmanın neden yapıldığını ve hangi ihtiyaca ya da hedefe hizmet ettiğini yazın;
yöneticiler kararını bu açıklamaya göre verir.
"""
        )
        st.caption(
            "Geçmiş tarihli çalışmalar da kaydedilebilir. "
            "Kayıtları yalnızca YK üyeleri ve yöneticiler görür; şube başkanlarına gösterilmez."
        )

    with form_column, st.container(border=True, key="panel-form"):
        version = st.session_state[_FORM_VERSION]
        with st.form(f"board_work_{version}", border=False):
            st.markdown("##### Çalışma")
            scope = st.selectbox(
                "Kapsam",
                options=[HEADQUARTERS_PROVINCE, *PROVINCES],
                format_func=province_name,
                help="Çalışma tek bir şubeyle ilgiliyse o ili seçin.",
            )
            title = st.text_input(
                "Çalışma adı", max_chars=200, placeholder="Örn. Üniversite kulüpleriyle iş birliği görüşmesi"
            )
            date_column, venue_column = st.columns([1, 2])
            work_date = date_column.date_input("Çalışma tarihi", value=date.today(), format="DD.MM.YYYY")
            venue = venue_column.text_input(
                "Yer", max_chars=300, placeholder="Örn. Genel Merkez toplantı salonu, çevrim içi"
            )

            st.markdown("##### Çalışmayı yapan")
            name_column, title_column = st.columns(2)
            # Keyed so that a changed default cannot reset what the member has typed.
            member_name = name_column.text_input(
                "Ad soyad",
                value=latest.get("sorumlu_ad_soyad", ""),
                max_chars=120,
                key=f"board_work_member_name_{version}",
            )
            member_title = title_column.text_input(
                "Görev",
                value=latest.get("sorumlu_unvan") or user.role.label,
                max_chars=120,
                key=f"board_work_member_title_{version}",
            )

            st.markdown("##### Yapılan çalışma")
            description = st.text_area(
                "Yapılan çalışma",
                label_visibility="collapsed",
                height=140,
                max_chars=1500,
                placeholder="Ne yapıldı, kimlerle görüşüldü, hangi sonuç elde edildi.",
                help=f"En az {MIN_PLAN_LENGTH} karakter.",
            )

            st.markdown("##### Gerekçe")
            rationale = st.text_area(
                "Gerekçe",
                label_visibility="collapsed",
                height=110,
                max_chars=1500,
                placeholder="Bu çalışma neden yapıldı? Hangi ihtiyaca ya da hedefe hizmet ediyor?",
                help=f"En az {MIN_RATIONALE_LENGTH} karakter.",
            )

            st.markdown("##### Ekler")
            files, no_attachment_reason = attachment_inputs(
                "Toplantı notu, fotoğraf, sunum vb.", reason_placeholder="Örn. Çalışmaya ait belge yok"
            )

            submitted = st.form_submit_button("Onaya gönder", type="primary", icon=":material/send:")

        if submitted:
            draft = WorkDraft(
                scope=scope,
                title=title,
                work_date=work_date,
                member_name=member_name,
                member_title=member_title,
                venue=venue,
                description=description,
                rationale=rationale,
                files=files,
                no_attachment_reason=no_attachment_reason,
            )
            if errors := validate_work(draft):
                st.error("Lütfen aşağıdaki alanları düzeltin:\n\n" + "\n".join(f"- {e}" for e in errors))
            else:
                try:
                    with st.spinner(
                        "Dosyalar yükleniyor ve çalışma kaydediliyor..." if draft.files else "Çalışma kaydediliyor..."
                    ):
                        result = submit_work(draft, submitted_by=user.email)
                except attachments.AttachmentError as exc:
                    st.error(f"Dosyalar yüklenemedi, çalışma kaydedilmedi. {exc}")
                except repository.RepositoryError as exc:
                    st.error(f"Çalışma kaydedilemedi. {exc}")
                else:
                    st.session_state[_FLASH] = result
                    st.session_state[_FORM_VERSION] += 1
                    st.rerun()

with log_tab:
    if works.empty:
        empty_state("Henüz çalışma kaydı yok", "Kayda geçirilen YK çalışmaları burada listelenir.")
    else:
        with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
            only_mine = st.toggle("Yalnızca benim kayıtlarım")
            listed = mine if only_mine else works
            counts = status_counts(listed)
            status = st.segmented_control(
                "Durum",
                options=[ALL, *RequestStatus],
                format_func=lambda s: f"Tümü  {len(listed)}" if s == ALL else f"{s}  {counts[s]}",
                default=ALL,
                required=True,
                label_visibility="collapsed",
            )

        visible = listed if status == ALL else listed[listed["durum"] == status]
        visible = visible.sort_values("talep_zamani", ascending=False)

        st.space("small")
        if visible.empty:
            empty_state("Bu filtreye uyan kayıt yok")
        for _, row in visible.iterrows():
            request_card(row, show_province=True)
