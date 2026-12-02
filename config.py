from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
RAW_DATA_PATH = PROJECT_ROOT / "data" / "raw" / "tb_dataset.csv"
TEMPLATE_DATA_PATH = PROJECT_ROOT / "data" / "raw" / "tb_dataset_template.csv"
PROCESSED_DATA_PATH = PROJECT_ROOT / "data" / "processed" / "cleaned_tb_dataset.csv"
MODEL_DIR = PROJECT_ROOT / "models"
MODEL_PATH = MODEL_DIR / "random_forest.joblib"
METADATA_PATH = MODEL_DIR / "metadata.json"
REPORT_DIR = PROJECT_ROOT / "reports"
XRAY_UPLOAD_DIR = PROJECT_ROOT / "data" / "uploads" / "xrays"

# Values are expected to be severity scores from 0 (none) to 3 (severe).
SEVERITY_FEATURES = [
    "cough_severity", "fever", "night_sweats",
    "weight_loss", "blood_in_sputum", "fatigue"
]
NUMERIC_FEATURES = ["cough_duration_weeks"] + SEVERITY_FEATURES
TARGET = "tb_label"
FUZZY_FEATURES = SEVERITY_FEATURES
