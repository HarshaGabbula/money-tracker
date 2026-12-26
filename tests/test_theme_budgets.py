"""Automated tests for theme metadata, budget thresholds, and savings goal persistence."""

from __future__ import annotations

from pathlib import Path

from config.defaults import CATEGORIES
from config.theme import (
    CATEGORY_STYLE,
    budget_bar_color,
    category_label,
    render_empty_state_html,
    render_kpi_grid_html,
    render_styled_table_html,
)
from db.database import init_db
from db.repositories import (
    get_category_budgets,
    get_savings_goal_paise,
    set_category_budget,
    set_savings_goal_paise,
)
from services.analytics import get_latest_month_spending_badge


def test_all_categories_have_emojis_and_fixed_colors() -> None:
    for cat in CATEGORIES:
        assert cat in CATEGORY_STYLE
        assert CATEGORY_STYLE[cat]["emoji"]
        assert CATEGORY_STYLE[cat]["color"].startswith("#")
        assert CATEGORY_STYLE[cat]["emoji"] in category_label(cat)


def test_budget_bar_color_thresholds() -> None:
    assert budget_bar_color(0.0) == "#16A34A"
    assert budget_bar_color(69.9) == "#16A34A"
    assert budget_bar_color(70.0) == "#EAB308"
    assert budget_bar_color(100.0) == "#EAB308"
    assert budget_bar_color(100.1) == "#DC2626"


def test_budgets_and_savings_goal_persistence(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)

    budgets = get_category_budgets(db_path=db_path)
    assert budgets["Food"] > 0

    set_category_budget("Food", 550_000, db_path=db_path)
    assert get_category_budgets(db_path=db_path)["Food"] == 550_000

    assert get_savings_goal_paise(db_path=db_path) == 2_000_000
    set_savings_goal_paise(3_500_000, db_path=db_path)
    assert get_savings_goal_paise(db_path=db_path) == 3_500_000


def test_styled_table_escaping_and_sidebar_badge(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    init_db(db_path)
    badge = get_latest_month_spending_badge(db_path=db_path)
    assert badge["spending_paise"] == 0

    html_out = render_styled_table_html(
        columns=[
            {"key": "desc", "label": "Description", "align": "left", "kind": "text"},
            {"key": "cat", "label": "Category", "align": "left", "kind": "badge"},
            {"key": "amt", "label": "Amount", "align": "right", "kind": "amount"},
        ],
        rows=[{"desc": "<script>alert(1)</script> Swiggy", "cat": "Food", "amt": "-₹340.00"}],
    )
    assert "<script>" not in html_out
    assert "&lt;script&gt;" in html_out
    assert "🍔 Food" in html_out
    assert "text-align:right" in html_out
    assert "data-label='Description'" in html_out

    kpi_html = render_kpi_grid_html([{"title": "💰 Income", "value": "₹65,000.00", "pill_text": "+5%", "pill_tone": "success"}])
    assert "mt-kpi-grid" in kpi_html
    assert "₹65,000.00" in kpi_html

    empty_html = render_empty_state_html("✨", "Empty", "Nothing yet")
    assert "Nothing yet" in empty_html
