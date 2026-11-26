from config import NUMERIC_FEATURES

def validate_patient_input(values):
    errors = []
    for name in NUMERIC_FEATURES:
        if name not in values:
            errors.append(f"Missing {name}")
            continue
        try:
            value = float(values[name])
        except (TypeError, ValueError):
            errors.append(f"{name} must be numeric")
            continue
        if name == "cough_duration_weeks" and value < 0:
            errors.append("Cough duration cannot be negative")
        if name != "cough_duration_weeks" and not 0 <= value <= 3:
            errors.append(f"{name} must be between 0 and 3")
    return errors
