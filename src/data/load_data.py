import pandas as pd
from config import RAW_DATA_PATH, NUMERIC_FEATURES, TARGET

def load_dataset(path=RAW_DATA_PATH):
    if not path.exists():
        raise FileNotFoundError(
            f"Dataset not found at {path}. Copy a verified dataset to this location."
        )
    df = pd.read_csv(path)
    required = NUMERIC_FEATURES + [TARGET]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"Dataset is missing required columns: {missing}")
    return df[required].copy()
