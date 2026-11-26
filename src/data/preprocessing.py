import pandas as pd
from sklearn.model_selection import train_test_split
from config import NUMERIC_FEATURES, TARGET, PROCESSED_DATA_PATH
from src.fuzzy.fuzzy_engine import add_fuzzy_features

def clean_dataset(df):
    df = df.copy()
    required = NUMERIC_FEATURES + [TARGET]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"Missing columns: {missing}")
    df = df[required].drop_duplicates()
    for col in NUMERIC_FEATURES + [TARGET]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=required)
    for col in [c for c in NUMERIC_FEATURES if c != "cough_duration_weeks"]:
        if not df[col].between(0, 3).all():
            raise ValueError(f"{col} must be in the documented 0–3 range.")
    if (df["cough_duration_weeks"] < 0).any():
        raise ValueError("cough_duration_weeks cannot be negative.")
    if not set(df[TARGET].unique()).issubset({0, 1}):
        raise ValueError("tb_label must contain only 0 and 1.")
    df[TARGET] = df[TARGET].astype(int)
    if df[TARGET].nunique() != 2:
        raise ValueError("Training requires both classes (0 and 1).")
    return df.reset_index(drop=True)

def prepare_features(df):
    X = df[NUMERIC_FEATURES].copy()
    return add_fuzzy_features(X)

def split_dataset(df, test_size=0.2, random_state=42):
    X = prepare_features(df)
    y = df[TARGET]
    return train_test_split(X, y, test_size=test_size, random_state=random_state, stratify=y)
