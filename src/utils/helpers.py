def severity_label(value):
    return {0: "None", 1: "Mild", 2: "Moderate", 3: "Severe"}.get(int(value), "Unknown")
