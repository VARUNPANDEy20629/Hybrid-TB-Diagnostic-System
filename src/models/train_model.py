import json
import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score, f1_score,
    confusion_matrix, classification_report, roc_auc_score
)
from config import MODEL_DIR, MODEL_PATH, METADATA_PATH, REPORT_DIR, PROCESSED_DATA_PATH, TARGET
from src.data.load_data import load_dataset
from src.data.preprocessing import clean_dataset, split_dataset

def main():
    df = clean_dataset(load_dataset())
    if df[TARGET].value_counts().min() < 2:
        raise ValueError("Need at least two examples in each class for stratified train/test splitting.")
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(PROCESSED_DATA_PATH, index=False)

    X_train, X_test, y_train, y_test = split_dataset(df)
    model = RandomForestClassifier(
        n_estimators=300, random_state=42, class_weight="balanced",
        min_samples_leaf=2, n_jobs=-1
    )
    model.fit(X_train, y_train)
    pred = model.predict(X_test)
    metrics = {
        "accuracy": float(accuracy_score(y_test, pred)),
        "precision": float(precision_score(y_test, pred, zero_division=0)),
        "recall": float(recall_score(y_test, pred, zero_division=0)),
        "f1": float(f1_score(y_test, pred, zero_division=0)),
        "confusion_matrix": confusion_matrix(y_test, pred).tolist(),
        "classification_report": classification_report(y_test, pred, zero_division=0, output_dict=True),
        "test_rows": int(len(y_test)),
        "class_counts": {str(k): int(v) for k, v in df[TARGET].value_counts().items()},
    }
    if hasattr(model, "predict_proba") and len(set(y_test)) == 2:
        metrics["roc_auc"] = float(roc_auc_score(y_test, model.predict_proba(X_test)[:, 1]))

    joblib.dump(model, MODEL_PATH)
    metadata = {"feature_columns": list(X_train.columns), "target": TARGET,
                "training_rows": int(len(X_train)), "metrics": metrics}
    METADATA_PATH.write_text(json.dumps(metadata, indent=2))
    (REPORT_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print(json.dumps(metrics, indent=2))
    print(f"Saved model to {MODEL_PATH}")

if __name__ == "__main__":
    main()
