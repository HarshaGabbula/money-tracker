"""Streamlit UI for Receipt Photo Upload, Tesseract OCR Review, and Match Linking."""

from __future__ import annotations

from datetime import date, datetime

import streamlit as st

from config.defaults import CATEGORIES
from config.theme import category_label, render_styled_table_html
from db.database import get_active_profile_id
from db.repositories import get_category_rules, get_receipts
from services.categorizer import classify_transaction
from services.formatting import (
    format_date_display,
    mask_sensitive_numbers,
    paise_to_inr,
    parse_amount_to_paise,
)
from services.importer import normalize_description
from services.receipt_ocr import (
    ReceiptOCRError,
    extract_text_from_image,
    find_matching_transactions,
    parse_receipt_text,
    save_receipt_with_dedup,
)


@st.cache_data(show_spinner=False)
def _cached_receipts(profile_id: str) -> list[dict]:
    return get_receipts()


def _clear_cache() -> None:
    st.cache_data.clear()


def render_receipts_page() -> None:
    st.header("Receipt OCR")
    st.caption(
        "Upload a receipt photo to extract merchant, date, and total locally with Tesseract OCR. "
        "Matching bank transactions are detected automatically so you never double-count."
    )

    tab_upload, tab_saved = st.tabs(["Upload & Scan Receipt", "Saved Receipts"])

    with tab_upload:
        _render_receipt_scanner()

    with tab_saved:
        _render_saved_receipts()


def _render_receipt_scanner() -> None:
    with st.container(border=True):
        uploaded = st.file_uploader(
            "Upload Receipt Photo (.jpg, .jpeg, .png, .webp)",
            type=["jpg", "jpeg", "png", "webp"],
            key="receipt_uploader",
        )

    if uploaded is None:
        return

    file_bytes = uploaded.getvalue()

    col_img, col_form = st.columns([1, 1.4], gap="large")
    with col_img:
        with st.container(border=True):
            st.image(file_bytes, caption=uploaded.name, use_container_width=True)

    cache_key = f"ocr_cache_{uploaded.name}_{len(file_bytes)}"
    if cache_key not in st.session_state:
        ocr_text = ""
        ocr_err: str | None = None
        try:
            ocr_text = extract_text_from_image(file_bytes, uploaded.name)
        except ReceiptOCRError as exc:
            ocr_err = str(exc)

        parsed = parse_receipt_text(ocr_text) if ocr_text else {"merchant": "", "receipt_date": None, "total_paise": None}
        st.session_state[cache_key] = {
            "raw_text": ocr_text,
            "error": ocr_err,
            "parsed": parsed,
        }

    ocr_state = st.session_state[cache_key]
    parsed = ocr_state["parsed"]

    with col_form:
        with st.container(border=True):
            if ocr_state["error"]:
                st.warning(ocr_state["error"])
            elif ocr_state["raw_text"]:
                st.success("OCR extracted receipt details below — please verify or correct before saving.")
                with st.expander("View Raw OCR Text"):
                    st.text(ocr_state["raw_text"])

            default_date = date.today()
            if parsed.get("receipt_date"):
                try:
                    default_date = datetime.strptime(parsed["receipt_date"], "%Y-%m-%d").date()
                except ValueError:
                    pass

            default_merchant = parsed.get("merchant") or ""
            default_amt = paise_to_inr(parsed["total_paise"], include_symbol=False) if parsed.get("total_paise") else ""
            guessed_cat = classify_transaction(
                normalize_description(default_merchant),
                "debit",
                get_category_rules(active_only=True),
            )
            default_cat_idx = CATEGORIES.index(guessed_cat) if guessed_cat in CATEGORIES else CATEGORIES.index("Other")

            merchant_in = st.text_input("Merchant *", value=default_merchant, key=f"rec_merch_{cache_key}")
            c1, c2 = st.columns(2)
            with c1:
                date_in = st.date_input(
                    "Receipt Date (DD/MM/YYYY) *",
                    value=default_date,
                    format="DD/MM/YYYY",
                    key=f"rec_date_{cache_key}",
                )
            with c2:
                amt_in = st.text_input("Total Amount (₹) *", value=default_amt, key=f"rec_amt_{cache_key}")

            cat_in = st.selectbox("Category", CATEGORIES, index=default_cat_idx, format_func=category_label, key=f"rec_cat_{cache_key}")
            notes_in = st.text_input("Notes (optional)", key=f"rec_notes_{cache_key}")

            parsed_paise = parse_amount_to_paise(amt_in)
            matches = (
                find_matching_transactions(
                    receipt_date_iso=date_in.isoformat(),
                    total_paise=parsed_paise,
                    merchant=merchant_in,
                )
                if parsed_paise
                else []
            )

            link_choice: int | None = None
            if matches:
                st.warning(
                    f"Found **{len(matches)}** existing transaction(s) near {format_date_display(date_in.isoformat())} "
                    f"for ~{paise_to_inr(parsed_paise)}. Link to avoid counting this expense twice:"
                )
                options: list[int | None] = [m["id"] for m in matches] + [None]

                def _fmt_opt(opt: int | None) -> str:
                    if opt is None:
                        return "Save as a NEW separate expense (not a duplicate)"
                    m = next(x for x in matches if x["id"] == opt)
                    return (
                        f"Link to {format_date_display(m['tx_date'])} | "
                        f"{mask_sensitive_numbers(m['description'])} | {paise_to_inr(m['amount_paise'])}"
                    )

                link_choice = st.radio(
                    "Action",
                    options=options,
                    format_func=_fmt_opt,
                    index=0,
                    key=f"rec_link_{cache_key}",
                )

            if st.button("Save Receipt", type="primary", key=f"rec_save_{cache_key}"):
                if not merchant_in.strip():
                    st.error("Please enter the merchant name.")
                    return
                if not parsed_paise:
                    st.error("Please enter a valid positive total amount in ₹.")
                    return

                try:
                    res = save_receipt_with_dedup(
                        merchant=merchant_in,
                        receipt_date_iso=date_in.isoformat(),
                        total_paise=parsed_paise,
                        category=cat_in,
                        file_bytes=file_bytes,
                        original_filename=uploaded.name,
                        ocr_raw_text=ocr_state["raw_text"] or None,
                        link_to_tx_id=link_choice,
                        notes=notes_in.strip() or None,
                    )
                    _clear_cache()
                    if res["linked_existing"]:
                        st.success(
                            "Saved receipt and **linked to the existing bank transaction** "
                            "(no duplicate expense added)."
                        )
                    else:
                        st.success("Saved receipt and added new expense transaction.")
                except ReceiptOCRError as exc:
                    st.error(str(exc))


def _render_saved_receipts() -> None:
    st.subheader("Saved Receipts")
    receipts = _cached_receipts(profile_id=get_active_profile_id())
    if not receipts:
        st.info("No receipts saved yet.")
        return

    cols = [
        {"key": "date", "label": "Date", "align": "left", "kind": "mono"},
        {"key": "merchant", "label": "Merchant", "align": "left", "kind": "text"},
        {"key": "category", "label": "Category", "align": "left", "kind": "badge"},
        {"key": "status", "label": "Status", "align": "left", "kind": "pill", "tone_key": "st_tone"},
        {"key": "total", "label": "Total", "align": "right", "kind": "amount"},
    ]
    rows = [
        {
            "date": format_date_display(r["receipt_date"]),
            "merchant": r["merchant"],
            "category": r["category"],
            "status": "Linked to Bank Tx" if r["linked_existing"] else "Standalone Expense",
            "st_tone": "secondary" if r["linked_existing"] else "neutral",
            "total": paise_to_inr(r["total_paise"]),
        }
        for r in receipts
    ]
    st.markdown(render_styled_table_html(cols, rows), unsafe_allow_html=True)
