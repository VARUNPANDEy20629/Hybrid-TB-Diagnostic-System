import json
from pathlib import Path
from config import REPORT_DIR

def print_saved_metrics():
    path = REPORT_DIR / "metrics.json"
    if not path.exists():
        raise FileNotFoundError("No metrics yet. Train the model first.")
    print(json.dumps(json.loads(path.read_text()), indent=2))

if __name__ == "__main__":
    print_saved_metrics()
