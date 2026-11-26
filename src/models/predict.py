import json
import joblib
import pandas as pd
from config import MODEL_PATH, METADATA_PATH, NUMERIC_FEATURES
from src.fuzzy.fuzzy_engine import add_fuzzy_features

def load_model():
    if not MODEL_PATH.exists() or not METADATA_PATH.exists():
        raise FileNotFoundError("Train a model first: python -m src.models.train_model")
    model = joblib.load(MODEL_PATH)
    metadata = json.loads(METADATA_PATH.read_text())
    return model, metadata

def predict_one(model, values, metadata):
    row = pd.DataFrame([values], columns=NUMERIC_FEATURES)
    if row.isna().any().any():
        raise ValueError("All input fields must be numeric.")
    features = add_fuzzy_features(row)
    features = features.reindex(columns=metadata["feature_columns"], fill_value=0)
    prediction = int(model.predict(features)[0])
    probability = None
    if hasattr(model, "predict_proba"):
        classes = list(model.classes_)
        if 1 in classes:
            probability = float(model.predict_proba(features)[0][classes.index(1)])
    return {"prediction": prediction, "probability": probability, "features": features}
