"""Stable global ordering for the visible model catalog."""

from __future__ import annotations

from math import isfinite


def sort_catalog_models(models: list[dict]) -> list[dict]:
    """Sort rated models by score descending; keep unrated entries last by name.

    No score is inferred for an unrated model. Provider grouping must not
    override this catalog-wide ordering.
    """
    def key(model: dict) -> tuple[int, float, str]:
        rating = model.get("rating") or {}
        try:
            score = float(rating.get("score"))
        except (TypeError, ValueError):
            score = float("nan")
        name = str(model.get("name") or model.get("id") or "").casefold()
        if isfinite(score):
            return (0, -score, name)
        return (1, 0.0, name)

    return sorted(models, key=key)
