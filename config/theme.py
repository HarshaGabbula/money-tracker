"""Centralized Stitch design system: colors, emojis, CSS, badges, cards, and responsive tables."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

CATEGORY_STYLE: dict[str, dict[str, str]] = {
    "Food": {"emoji": "🍔", "color": "#FF6B4A", "bg": "#FFF0EC", "text": "#9A2B11"},
    "Groceries": {"emoji": "🛒", "color": "#10B981", "bg": "#ECFDF5", "text": "#065F46"},
    "Transport": {"emoji": "🚕", "color": "#F59E0B", "bg": "#FFFBEB", "text": "#92400E"},
    "Rent": {"emoji": "🏠", "color": "#6366F1", "bg": "#EEF2FF", "text": "#3730A3"},
    "Bills": {"emoji": "💡", "color": "#0EA5E9", "bg": "#F0F9FF", "text": "#075985"},
    "Shopping": {"emoji": "👕", "color": "#EC4899", "bg": "#FDF2F8", "text": "#9D174D"},
    "Entertainment": {"emoji": "🎬", "color": "#8B5CF6", "bg": "#F5F3FF", "text": "#5B21B6"},
    "Health": {"emoji": "💊", "color": "#EF4444", "bg": "#FEF2F2", "text": "#991B1B"},
    "Education": {"emoji": "📚", "color": "#14B8A6", "bg": "#F0FDFA", "text": "#115E59"},
    "Subscriptions": {"emoji": "🔁", "color": "#A855F7", "bg": "#FAF5FF", "text": "#6B21A8"},
    "Income": {"emoji": "💰", "color": "#22C55E", "bg": "#F0FDF4", "text": "#166534"},
    "Transfers": {"emoji": "💸", "color": "#64748B", "bg": "#F8FAFC", "text": "#334155"},
    "Other": {"emoji": "✨", "color": "#D946EF", "bg": "#FDF4FF", "text": "#86198F"},
}


def category_emoji(category: str) -> str:
    return CATEGORY_STYLE.get(category, CATEGORY_STYLE["Other"])["emoji"]


def category_color(category: str) -> str:
    return CATEGORY_STYLE.get(category, CATEGORY_STYLE["Other"])["color"]


def category_label(category: str) -> str:
    """Return '🍔 Food' style label for dropdowns and charts."""
    return f"{category_emoji(category)} {category}"


def category_color_map() -> dict[str, str]:
    """Map both plain category names and emoji-prefixed labels to fixed Stitch colors."""
    mapping: dict[str, str] = {}
    for cat, style in CATEGORY_STYLE.items():
        mapping[cat] = style["color"]
        mapping[f"{style['emoji']} {cat}"] = style["color"]
    return mapping


def category_badge_html(category: str) -> str:
    """Return an HTML-safe colored pill badge with emoji for a category."""
    style = CATEGORY_STYLE.get(category, CATEGORY_STYLE["Other"])
    safe_cat = html.escape(category)
    return (
        f"<span style='display:inline-flex;align-items:center;gap:6px;white-space:nowrap;"
        f"background:{style['bg']};color:{style['text']};"
        f"border:1px solid {style['color']}33;border-radius:9999px;"
        f"padding:4px 11px;font-size:0.80rem;font-weight:600;line-height:1.2;'>"
        f"{style['emoji']} {safe_cat}</span>"
    )


def status_pill_html(text: str, tone: str = "neutral") -> str:
    """Render a small pill badge (success, warning, danger, primary, secondary, neutral)."""
    tones = {
        "success": ("#DCFCE7", "#166534"),
        "warning": ("#FEF9C3", "#854D0E"),
        "danger": ("#FEE2E2", "#991B1B"),
        "primary": ("#EDE9FE", "#5300B7"),
        "secondary": ("#86F2E4", "#006A61"),
        "neutral": ("#F3EBF9", "#4A4455"),
    }
    bg, fg = tones.get(tone, tones["neutral"])
    return (
        f"<span style='display:inline-flex;align-items:center;white-space:nowrap;"
        f"background:{bg};color:{fg};border-radius:9999px;padding:3px 10px;"
        f"font-size:0.76rem;font-weight:600;'>{html.escape(text)}</span>"
    )


def budget_bar_color(pct: float) -> str:
    """Green < 70%, Yellow 70%-100%, Red > 100%."""
    if pct < 70.0:
        return "#16A34A"
    if pct <= 100.0:
        return "#EAB308"
    return "#DC2626"


def render_kpi_grid_html(cards: list[dict[str, str]]) -> str:
    """Render a responsive auto-fit KPI card grid (adapts cleanly to phone, tablet, laptop)."""
    items = []
    for c in cards:
        pill = status_pill_html(c["pill_text"], tone=c.get("pill_tone", "neutral")) if c.get("pill_text") else ""
        items.append(
            "<div class='mt-card' style='height:100%;'>"
            "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;flex-wrap:wrap;'>"
            f"<div class='mt-kpi-label' style='margin:0;'>{html.escape(c['title'])}</div>"
            f"{pill}"
            "</div>"
            f"<div class='mt-kpi-value'>{html.escape(c['value'])}</div>"
            "</div>"
        )
    return "<div class='mt-kpi-grid'>" + "".join(items) + "</div>"


def render_progress_bar_html(
    label_html: str,
    right_text: str,
    pct: float,
    bar_color: str,
    pill_html: str = "",
    margin_bottom: str = "12px",
) -> str:
    """Render a Stitch-styled rounded progress bar card with uniform row layout."""
    clamped = max(0.0, min(pct, 100.0))
    return (
        f"<div class='mt-card' style='padding:16px 18px;margin-bottom:{margin_bottom};'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;'>"
        f"<div style='display:flex;align-items:center;gap:8px;font-weight:600;color:#1D1A24;'>{label_html}</div>"
        f"<div>{pill_html}</div>"
        "</div>"
        "<div style='width:100%;height:10px;background:#E8E0EE;border-radius:9999px;overflow:hidden;margin-bottom:8px;'>"
        f"<div style='width:{clamped:.1f}%;height:100%;background:{bar_color};border-radius:9999px;"
        "transition:width 0.3s ease;'></div>"
        "</div>"
        f"<div class='mt-num' style='font-size:0.86rem;font-weight:600;color:#4A4455;'>{html.escape(right_text)}</div>"
        "</div>"
    )


def render_empty_state_html(emoji: str, title: str, subtitle: str) -> str:
    """Render a clean centered empty-state card."""
    return (
        "<div class='mt-card' style='text-align:center;padding:28px 20px;'>"
        f"<div style='font-size:2rem;margin-bottom:8px;'>{emoji}</div>"
        f"<div style='font-family:Alata,sans-serif;font-size:1.15rem;color:#1D1A24;margin-bottom:4px;'>{html.escape(title)}</div>"
        f"<div style='font-size:0.90rem;color:#4A4455;'>{html.escape(subtitle)}</div>"
        "</div>"
    )


def render_styled_table_html(
    columns: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    empty_message: str = "No records found.",
) -> str:
    """Render an HTML-safe responsive Stitch table with colored badges & right-aligned ₹."""
    if not rows:
        return render_empty_state_html("✨", "Nothing here yet", empty_message)

    th_parts = []
    for col in columns:
        align = col.get("align", "left")
        th_parts.append(
            f"<th style='text-align:{align};padding:12px 14px;font-size:0.78rem;font-weight:600;"
            f"color:#4A4455;border-bottom:1px solid rgba(204,195,215,0.6);white-space:nowrap;'>"
            f"{html.escape(col['label'])}</th>"
        )
    thead = "<thead><tr style='background:rgba(249,241,255,0.75);'>" + "".join(th_parts) + "</tr></thead>"

    tr_parts = []
    for r in rows:
        td_parts = []
        for col in columns:
            key = col["key"]
            align = col.get("align", "left")
            kind = col.get("kind", "text")
            val = r.get(key, "")
            safe_label = html.escape(col["label"])

            if kind == "badge":
                cell_html = category_badge_html(str(val))
            elif kind == "pill":
                tone_key = col.get("tone_key")
                tone = str(r.get(tone_key, "neutral")) if tone_key else "neutral"
                cell_html = status_pill_html(str(val), tone=tone)
            elif kind == "amount":
                tone_key = col.get("tone_key")
                tone = str(r.get(tone_key, "")) if tone_key else ""
                color_css = (
                    "#166534" if tone == "credit" else ("#991B1B" if tone == "debit_neg" else "#1D1A24")
                )
                cell_html = (
                    f"<span class='mt-num' style='font-weight:600;color:{color_css};white-space:nowrap;'>"
                    f"{html.escape(str(val))}</span>"
                )
            elif kind == "mono":
                cell_html = (
                    f"<span style='font-family:\"Source Code Pro\",monospace;font-size:0.82rem;"
                    f"color:#1D1A24;white-space:nowrap;'>{html.escape(str(val))}</span>"
                )
            else:
                cell_html = f"<span style='color:#1D1A24;white-space:normal;word-break:break-word;'>{html.escape(str(val))}</span>"

            td_parts.append(
                f"<td data-label='{safe_label}' style='text-align:{align};padding:12px 14px;font-size:0.88rem;"
                f"border-bottom:1px solid rgba(204,195,215,0.35);vertical-align:middle;'>{cell_html}</td>"
            )
        tr_parts.append("<tr class='mt-table-row'>" + "".join(td_parts) + "</tr>")

    tbody = "<tbody>" + "".join(tr_parts) + "</tbody>"
    return (
        "<div class='mt-table-wrap'>"
        "<table class='mt-responsive-table' style='width:100%;border-collapse:collapse;'>"
        f"{thead}{tbody}"
        "</table>"
        "</div>"
    )


def inject_theme_css() -> None:
    """Inject Stitch Design System CSS + full phone, tablet/iPad, and laptop responsiveness."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Alata&family=Instrument+Sans:wght@400;500;600;700&family=Source+Code+Pro:wght@500&display=swap');

        html, body, [class*="css"], .stApp {
            font-family: 'Instrument Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
            color: #1D1A24;
            -webkit-font-smoothing: antialiased;
        }

        /* Soft futuristic lavender -> off-white -> mint pastel gradient */
        .stApp {
            background: linear-gradient(135deg, #EBDDFF 0%, #FEF7FF 48%, #FFEDEC 78%, #B3FFF3 100%) !important;
            background-attachment: fixed !important;
        }

        /* Blend the top Streamlit header bar seamlessly into the gradient */
        header[data-testid="stHeader"] {
            background: transparent !important;
            border-bottom: none !important;
            box-shadow: none !important;
            pointer-events: none;
        }

        header[data-testid="stHeader"] button,
        [data-testid="stExpandSidebarButton"],
        [data-testid="stSidebarCollapseButton"] {
            pointer-events: auto !important;
        }

        [data-testid="stExpandSidebarButton"] {
            background: rgba(255, 255, 255, 0.88) !important;
            backdrop-filter: blur(8px);
            border: 1px solid rgba(204, 195, 215, 0.7) !important;
            border-radius: 9999px !important;
            box-shadow: 0 4px 12px rgba(83, 0, 183, 0.14) !important;
        }

        [data-testid="stAppDeployButton"],
        [data-testid="stDecoration"] {
            display: none !important;
        }

        /* Matching translucent sidebar */
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, rgba(235, 221, 255, 0.88) 0%, rgba(254, 247, 255, 0.84) 55%, rgba(179, 255, 243, 0.74) 100%) !important;
            backdrop-filter: blur(14px);
            border-right: 1px solid rgba(204, 195, 215, 0.55) !important;
        }

        [data-testid="stSidebar"] * {
            color: #1D1A24;
        }

        /* Sidebar icon navigation buttons (touch-friendly 44px height) */
        [data-testid="stSidebar"] .stButton > button {
            width: 100%;
            min-height: 44px !important;
            justify-content: flex-start !important;
            text-align: left !important;
            border-radius: 14px !important;
            padding: 10px 14px !important;
            font-weight: 600 !important;
            font-size: 0.90rem !important;
            border: 1px solid transparent !important;
            background: transparent !important;
            color: #4A4455 !important;
            box-shadow: none !important;
            transition: all 0.15s ease-out !important;
        }

        [data-testid="stSidebar"] .stButton > button:hover {
            background: rgba(255, 255, 255, 0.78) !important;
            color: #1D1A24 !important;
            transform: translateX(2px);
        }

        [data-testid="stSidebar"] .stButton > button[kind="primary"] {
            background: linear-gradient(90deg, #5300B7 0%, #6D28D9 100%) !important;
            color: #FFFFFF !important;
            box-shadow: 0 6px 18px rgba(83, 0, 183, 0.25) !important;
        }

        [data-testid="stSidebar"] .stButton > button[kind="primary"] p,
        [data-testid="stSidebar"] .stButton > button[kind="primary"] span {
            color: #FFFFFF !important;
        }

        /* Display typography */
        h1, h2, h3, h4, .mt-headline {
            font-family: 'Alata', 'Instrument Sans', sans-serif !important;
            color: #1D1A24 !important;
            letter-spacing: -0.02em;
        }

        .mt-num {
            font-variant-numeric: tabular-nums !important;
        }

        /* Responsive CSS Grids for KPIs & Budgets (auto-adapts phone/tablet/laptop) */
        .mt-kpi-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(215px, 1fr));
            gap: 16px;
            width: 100%;
            margin-bottom: 14px;
        }

        .mt-budget-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 14px;
            width: 100%;
        }

        /* Translucent rounded cards */
        .mt-card {
            background: rgba(255, 255, 255, 0.88);
            backdrop-filter: blur(12px);
            border: 1px solid rgba(204, 195, 215, 0.55);
            border-radius: 20px;
            padding: 18px 20px;
            box-shadow: 0 8px 24px rgba(83, 0, 183, 0.06);
            transition: transform 0.18s ease, box-shadow 0.18s ease;
        }

        .mt-card:hover {
            transform: translateY(-2px);
            box-shadow: 0 12px 28px rgba(83, 0, 183, 0.11);
        }

        .mt-kpi-label {
            font-size: 0.88rem;
            font-weight: 600;
            color: #4A4455;
            margin-bottom: 6px;
            white-space: nowrap;
        }

        .mt-kpi-value {
            font-family: 'Alata', sans-serif !important;
            font-size: clamp(1.30rem, 2.0vw, 1.85rem);
            font-weight: 400;
            color: #1D1A24;
            font-variant-numeric: tabular-nums;
            line-height: 1.2;
            white-space: nowrap;
        }

        /* Styled HTML Tables */
        .mt-table-wrap {
            width: 100%;
            overflow-x: auto;
            background: rgba(255, 255, 255, 0.90);
            backdrop-filter: blur(12px);
            border: 1px solid rgba(204, 195, 215, 0.60);
            border-radius: 20px;
            box-shadow: 0 8px 24px rgba(83, 0, 183, 0.06);
        }

        .mt-table-row:hover {
            background: rgba(243, 235, 249, 0.55);
        }

        /* Native metrics & bordered containers */
        [data-testid="stMetric"] {
            background: rgba(255, 255, 255, 0.88);
            border-radius: 18px;
            padding: 14px 18px;
            border: 1px solid rgba(204, 195, 215, 0.6);
            box-shadow: 0 8px 20px rgba(83, 0, 183, 0.06);
        }

        [data-testid="stVerticalBlockBorderWrapper"] {
            background: rgba(255, 255, 255, 0.86) !important;
            border-radius: 20px !important;
            border: 1px solid rgba(204, 195, 215, 0.55) !important;
            box-shadow: 0 8px 24px rgba(83, 0, 183, 0.06) !important;
        }

        /* Touch-friendly Buttons (min-height 44px) */
        .stButton > button[kind="primary"],
        .stFormSubmitButton > button[kind="primary"] {
            background: linear-gradient(90deg, #5300B7 0%, #6D28D9 100%) !important;
            color: #FFFFFF !important;
            border: none !important;
            border-radius: 9999px !important;
            padding: 0.55rem 1.25rem !important;
            font-weight: 600 !important;
            box-shadow: 0 6px 16px rgba(83, 0, 183, 0.22) !important;
        }

        .stButton > button[kind="primary"] p,
        .stFormSubmitButton > button[kind="primary"] p {
            color: #FFFFFF !important;
        }

        .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
            min-height: 44px !important;
            border-radius: 9999px !important;
            font-weight: 600 !important;
            transition: transform 0.15s ease, box-shadow 0.15s ease !important;
        }

        .stButton > button:hover, .stDownloadButton > button:hover {
            transform: translateY(-1px);
        }

        /* Gradient Pill Tabs (React Aria in Streamlit 1.69+) */
        [data-testid="stTabs"] [role="tablist"] {
            gap: 10px !important;
            background: transparent !important;
            border: none !important;
            border-bottom: none !important;
            box-shadow: none !important;
            padding: 4px 0 12px 0 !important;
            flex-wrap: wrap !important;
        }

        [data-testid="stTabs"] [role="tablist"]::before,
        [data-testid="stTabs"] [role="tablist"]::after,
        [data-testid="stTabs"] .react-aria-SelectionIndicator,
        [data-testid="stTabs"] [data-baseweb="tab-border"],
        [data-testid="stTabs"] [data-baseweb="tab-highlight"] {
            display: none !important;
            height: 0 !important;
            background: transparent !important;
        }

        [data-testid="stTabs"] [data-testid="stTab"],
        [data-testid="stTabs"] [role="tab"] {
            background: rgba(255, 255, 255, 0.84) !important;
            border: 1px solid rgba(204, 195, 215, 0.75) !important;
            border-radius: 9999px !important;
            color: #1D1A24 !important;
            font-weight: 600 !important;
            padding: 8px 18px !important;
            min-height: 40px !important;
            height: auto !important;
            margin: 0 !important;
            box-shadow: 0 3px 10px rgba(83, 0, 183, 0.06) !important;
            transition: all 0.15s ease !important;
            cursor: pointer !important;
        }

        [data-testid="stTabs"] [data-testid="stTab"]:hover,
        [data-testid="stTabs"] [role="tab"]:hover {
            background: rgba(255, 255, 255, 0.98) !important;
            transform: translateY(-1px);
        }

        [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"],
        [data-testid="stTabs"] [role="tab"][aria-selected="true"],
        [data-testid="stTabs"] [data-testid="stTab"][data-selected="true"] {
            background: linear-gradient(90deg, #5300B7 0%, #6D28D9 100%) !important;
            border-color: transparent !important;
            color: #FFFFFF !important;
            box-shadow: 0 6px 16px rgba(83, 0, 183, 0.25) !important;
        }

        [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"] *,
        [data-testid="stTabs"] [role="tab"][aria-selected="true"] *,
        [data-testid="stTabs"] [data-testid="stTab"][data-selected="true"] * {
            color: #FFFFFF !important;
            background: transparent !important;
        }

        [data-testid="stFileUploaderDropzone"] {
            background: rgba(255, 255, 255, 0.85) !important;
            border: 2px dashed rgba(83, 0, 183, 0.35) !important;
            border-radius: 20px !important;
        }

        .mt-footer {
            margin-top: 28px;
            padding: 14px 4px 6px 4px;
            text-align: center;
            font-size: 0.78rem;
            font-weight: 500;
            color: #4A4455;
            border-top: 1px solid rgba(204, 195, 215, 0.45);
        }

        /* iPad & Tablet (<= 1024px): stack multi-column blocks cleanly when narrow */
        @media (max-width: 1024px) {
            .block-container {
                padding-top: 3.4rem !important;
                padding-left: 1.25rem !important;
                padding-right: 1.25rem !important;
            }
        }

        @media (max-width: 900px) {
            [data-testid="stHorizontalBlock"] {
                flex-direction: column !important;
                gap: 0.75rem !important;
            }
            [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
                width: 100% !important;
                flex: 1 1 100% !important;
                min-width: 0 !important;
            }
        }

        /* Mobile & Portrait Tablet (<= 820px): zero horizontal scroll on tables, clean stacked cards */
        @media (max-width: 820px) {
            .block-container {
                padding-top: 3.6rem !important;
                padding-left: 0.95rem !important;
                padding-right: 0.95rem !important;
            }
            .mt-kpi-grid {
                grid-template-columns: 1fr;
                gap: 10px;
            }
            .mt-budget-grid {
                grid-template-columns: 1fr;
                gap: 10px;
            }
            .mt-kpi-value {
                font-size: 1.50rem;
            }
            .mt-card {
                padding: 14px 16px;
                border-radius: 16px;
            }
            [data-testid="stTabs"] [data-testid="stTab"],
            [data-testid="stTabs"] [role="tab"] {
                padding: 6px 13px !important;
                font-size: 0.82rem !important;
            }
            .mt-table-wrap {
                background: transparent !important;
                border: none !important;
                box-shadow: none !important;
                overflow-x: visible !important;
            }
            .mt-responsive-table thead {
                display: none !important;
            }
            .mt-responsive-table,
            .mt-responsive-table tbody,
            .mt-responsive-table tr,
            .mt-responsive-table td {
                display: block !important;
                width: 100% !important;
            }
            .mt-responsive-table tr.mt-table-row {
                background: rgba(255, 255, 255, 0.90) !important;
                border: 1px solid rgba(204, 195, 215, 0.6) !important;
                border-radius: 16px !important;
                padding: 10px 14px !important;
                margin-bottom: 10px !important;
                box-shadow: 0 4px 12px rgba(83, 0, 183, 0.05) !important;
            }
            .mt-responsive-table td {
                display: flex !important;
                justify-content: space-between !important;
                align-items: center !important;
                gap: 12px !important;
                padding: 5px 0 !important;
                border-bottom: 1px dashed rgba(204, 195, 215, 0.35) !important;
                text-align: right !important;
            }
            .mt-responsive-table td:last-child {
                border-bottom: none !important;
            }
            .mt-responsive-table td::before {
                content: attr(data-label);
                font-size: 0.74rem;
                font-weight: 600;
                color: #4A4455;
                text-align: left;
                flex-shrink: 0;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
