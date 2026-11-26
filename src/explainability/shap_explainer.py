import matplotlib.pyplot as plt
import shap

def explain_one(model, features):
    """Return a SHAP waterfall plot for one row; supports common binary RF outputs."""
    explainer = shap.TreeExplainer(model)
    explanation = explainer(features)
    # SHAP output shapes vary by SHAP version and classifier.
    values = explanation.values
    if getattr(values, "ndim", 0) == 3:
        class_index = 1 if values.shape[-1] > 1 else 0
        explanation = shap.Explanation(
            values=values[0, :, class_index],
            base_values=explanation.base_values[0, class_index],
            data=explanation.data[0],
            feature_names=features.columns.tolist(),
        )
    elif getattr(values, "ndim", 0) == 2:
        explanation = explanation[0]
    plt.figure()
    shap.plots.waterfall(explanation, show=False, max_display=12)
    fig = plt.gcf()
    fig.tight_layout()
    return fig
