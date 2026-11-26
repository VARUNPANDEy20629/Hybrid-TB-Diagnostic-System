import pandas as pd
from src.fuzzy.fuzzy_engine import add_fuzzy_features

def test_fuzzy_features_added():
    row = pd.DataFrame([{
        "cough_severity": 0, "fever": 1, "night_sweats": 2,
        "weight_loss": 3, "blood_in_sputum": 0, "fatigue": 1
    }])
    out = add_fuzzy_features(row)
    assert "fever_medium" in out.columns
    assert 0 <= out.loc[0, "weight_loss_high"] <= 1
