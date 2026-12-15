"""DfT Value for Money framework: legacy 2014-style ratings and the 2024 bands."""

import math

# 2024 bands in order.  The upper bound is exclusive at 1, 1.5 and 2 (so 1.0
# is Low, matching the legacy thresholds); Very Poor is <= 0 and High is
# <= 4, following DfT's "Very High: greater than 4".
VFM_2024_BANDS: tuple[tuple[str, float], ...] = (
    ("Very Poor", 0.0),
    ("Poor", 1.0),
    ("Low", 1.5),
    ("Medium", 2.0),
    ("High", 4.0),
    ("Very High", math.inf),
)


def vfm_rating(bcr: float | None, framework: str = "legacy") -> str:
    """Rate a BCR under the requested VfM framework ("legacy" or "2024")."""
    if framework == "legacy":
        if bcr is None or not math.isfinite(bcr):
            return "Very High" if bcr == math.inf else "Poor"
        if bcr < 1.0:
            return "Poor"
        if bcr < 1.5:
            return "Low"
        if bcr < 2.0:
            return "Medium"
        if bcr < 2.5:
            return "High"
        return "Very High"
    if framework == "2024":
        if bcr is None or math.isnan(bcr) or bcr <= 0.0:
            return "Very Poor"
        if bcr < 1.0:
            return "Poor"
        if bcr < 1.5:
            return "Low"
        if bcr < 2.0:
            return "Medium"
        if bcr <= 4.0:
            return "High"
        return "Very High"
    raise ValueError(f"Unknown VfM framework: {framework!r}")


def vfm_summary(initial_bcr: float | None, adjusted_bcr: float | None = None,
                indicative_bcr: float | None = None, framework: str = "2024") -> dict:
    """Summarise BCR levels, showing the most refined one available."""
    levels = (("indicative", indicative_bcr), ("adjusted", adjusted_bcr),
              ("initial", initial_bcr))
    level_used, single_bcr = next(
        ((name, value) for name, value in levels if value is not None),
        ("initial", initial_bcr),
    )
    return {
        "framework": framework,
        "initial_bcr": initial_bcr,
        "adjusted_bcr": adjusted_bcr,
        "indicative_bcr": indicative_bcr,
        "level_used": level_used,
        "category": vfm_rating(single_bcr, framework),
        "presentation": {
            "single_bcr": single_bcr,
            "note": (f"Showing the {level_used} BCR as the single monetised figure; "
                     "non-monetised impacts are still assessed in the final VfM decision."),
        },
    }
