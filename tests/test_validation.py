from src.utils.validation import validate_patient_input

def test_valid_input():
    values = {
        "cough_duration_weeks": 2, "cough_severity": 1, "fever": 0,
        "night_sweats": 1, "weight_loss": 0, "blood_in_sputum": 0, "fatigue": 2
    }
    assert validate_patient_input(values) == []
