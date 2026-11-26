import pandas as pd
from config import FUZZY_FEATURES

def _low(x):
    # Linear membership: fully low at 0, fades to 0 at 2.
    return max(0.0, min(1.0, (2.0 - x) / 2.0))

def _medium(x):
    # Triangular membership with peak at 1.5.
    return max(0.0, min((x - 0.0) / 1.5, (3.0 - x) / 1.5))

def _high(x):
    # Linear membership: begins at 1 and reaches full membership at 3.
    return max(0.0, min(1.0, (x - 1.0) / 2.0))

def add_fuzzy_features(frame):
    """Append low/medium/high membership features for 0–3 severity inputs."""
    result = frame.copy()
    for feature in FUZZY_FEATURES:
        if feature not in result:
            raise ValueError(f"Missing fuzzy input: {feature}")
        values = pd.to_numeric(result[feature], errors="coerce")
        if values.isna().any() or not values.between(0, 3).all():
            raise ValueError(f"{feature} must contain numeric values from 0 to 3.")
        result[f"{feature}_low"] = values.map(_low)
        result[f"{feature}_medium"] = values.map(_medium)
        result[f"{feature}_high"] = values.map(_high)
    return result
