from pathlib import Path

from app.ui.model_order import sort_catalog_models


def test_catalog_uses_one_global_strength_order():
    models = [
        {"id": "unrated", "name": "Unknown", "rating": {"score": None}},
        {"id": "lower", "name": "Lower", "rating": {"score": 61.5}},
        {"id": "higher", "name": "Higher", "rating": {"score": 92.0}},
    ]
    assert [item["id"] for item in sort_catalog_models(models)] == ["higher", "lower", "unrated"]


def test_models_page_does_not_reorder_by_provider_groups():
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "web" / "app.js").read_text(encoding="utf-8")
    assert "data.models.map(m=>" in js
    assert "groups=new Map()" not in js
    assert "model-group" not in js
