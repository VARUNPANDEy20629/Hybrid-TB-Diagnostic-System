import io
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}
MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB


def _box_smooth(arr: np.ndarray, radius: int = 4) -> np.ndarray:
    """Fast 2D separable box blur using numpy cumulative sums."""
    if radius <= 0:
        return arr
    k = 2 * radius + 1
    padded_x = np.pad(arr, ((0, 0), (radius, radius)), mode="edge")
    csum_x = np.cumsum(padded_x, axis=1, dtype=np.float64)
    csum_x = np.pad(csum_x, ((0, 0), (1, 0)), mode="constant")
    blur_x = (csum_x[:, k:] - csum_x[:, :-k]) / k

    padded_y = np.pad(blur_x, ((radius, radius), (0, 0)), mode="edge")
    csum_y = np.cumsum(padded_y, axis=0, dtype=np.float64)
    csum_y = np.pad(csum_y, ((1, 0), (0, 0)), mode="constant")
    blur_xy = (csum_y[k:, :] - csum_y[:-k, :]) / k
    return blur_xy


def _build_lung_roi_mask(size: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return masks for inner lung ROI, left/right halves, and upper/lower zones."""
    yy, xx = np.mgrid[0:size, 0:size]
    y_norm = yy / float(size)
    x_norm = xx / float(size)

    in_vertical = (y_norm >= 0.14) & (y_norm <= 0.84)
    right_lung = in_vertical & (x_norm >= 0.15) & (x_norm <= 0.43)
    left_lung = in_vertical & (x_norm >= 0.57) & (x_norm <= 0.85)
    lung_mask = right_lung | left_lung

    upper_zone = lung_mask & (y_norm <= 0.48)
    lower_zone = lung_mask & (y_norm >= 0.50)
    return lung_mask, right_lung, left_lung, upper_zone, lower_zone


def _compute_entropy(gray_unit: np.ndarray, bins: int = 64) -> float:
    hist, _ = np.histogram(gray_unit, bins=bins, range=(0.0, 1.0))
    total = hist.sum()
    if total == 0:
        return 0.0
    probs = hist[hist > 0] / float(total)
    return float(-np.sum(probs * np.log2(probs)))


def process_xray_image(
    image_bytes: bytes,
    filename: str,
    submission_id: str,
    output_dir: Path,
) -> Dict[str, Any]:
    """Validate, enhance, analyze with exposure-invariant lung ROI features, and render lesion heatmap."""
    if not image_bytes:
        raise ValueError("Uploaded image file is empty.")
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds the 15 MB upload limit.")

    ext = Path(filename or "xray.png").suffix.lower()
    if ext and ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError(
            f"Unsupported image format '{ext}'. Please upload PNG, JPG, JPEG, BMP, WEBP, or TIFF."
        )

    try:
        with Image.open(io.BytesIO(image_bytes)) as img_raw:
            img_oriented = ImageOps.exif_transpose(img_raw)
            img_rgb = img_oriented.convert("RGB")
            orig_format = (img_raw.format or ext.lstrip(".") or "PNG").upper()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError(f"Could not decode uploaded X-ray image: {exc}") from exc

    orig_w, orig_h = img_rgb.size
    if orig_w < 32 or orig_h < 32:
        raise ValueError("Uploaded image is too small (minimum 32x32 pixels required).")

    output_dir.mkdir(parents=True, exist_ok=True)
    orig_out_name = f"{submission_id}_orig.png"
    proc_out_name = f"{submission_id}_processed.png"

    # Save standardized original preview (bounded to max 1400px side)
    preview_orig = img_rgb.copy()
    preview_orig.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
    preview_orig.save(output_dir / orig_out_name, format="PNG")

    # Standardized 384x384 grayscale analysis array
    analysis_size = 384
    gray_img = img_rgb.convert("L").resize((analysis_size, analysis_size), Image.Resampling.BICUBIC)
    raw_arr = np.asarray(gray_img, dtype=np.float64) / 255.0

    # Percentile contrast stretch (2% - 98%) for enhanced visual display
    p2, p98 = np.percentile(raw_arr, (2.0, 98.0))
    scale = max(float(p98 - p2), 1e-4)
    norm_arr = np.clip((raw_arr - p2) / scale, 0.0, 1.0)
    local_mean = _box_smooth(norm_arr, radius=10)
    enhanced = np.clip(norm_arr + 0.45 * (norm_arr - local_mean), 0.0, 1.0)

    lung_mask, right_lung, left_lung, upper_zone, lower_zone = _build_lung_roi_mask(analysis_size)

    # Exposure-invariant z-score normalization computed strictly inside lung fields
    lung_raw = raw_arr[lung_mask]
    lung_mu = float(np.mean(lung_raw))
    lung_sd = max(float(np.std(lung_raw)), 1e-4)
    z_arr = (raw_arr - lung_mu) / lung_sd

    # Local high-pass scarring/cavitary heterogeneity & z-scored gradient
    hp_arr = np.abs(z_arr - _box_smooth(z_arr, radius=12))
    gy, gx = np.gradient(z_arr)
    grad_z = np.hypot(gx, gy)

    mean_intensity = float(np.mean(raw_arr))
    contrast_std = float(np.std(raw_arr))
    entropy = _compute_entropy(raw_arr)

    # Raw zone intensities & exposure-invariant zone metrics
    upper_opacity = float(np.mean(norm_arr[upper_zone]))
    lower_opacity = float(np.mean(norm_arr[lower_zone]))
    apical_ratio = float(upper_opacity / max(lower_opacity, 0.08))
    upper_dense_frac = float(np.mean(z_arr[upper_zone] > 0.75))
    lung_dense_frac = float(np.mean(z_arr[lung_mask] > 0.75))

    y1, y2 = int(0.14 * analysis_size), int(0.84 * analysis_size)
    ymid = int(0.48 * analysis_size)
    rx1, rx2 = int(0.15 * analysis_size), int(0.43 * analysis_size)
    lx1, lx2 = int(0.57 * analysis_size), int(0.85 * analysis_size)
    mw = min(rx2 - rx1, lx2 - lx1)

    up_diff_map = np.abs(z_arr[y1:ymid, rx1 : rx1 + mw] - np.fliplr(z_arr[y1:ymid, lx1 : lx1 + mw]))
    lo_diff_map = np.abs(z_arr[ymid:y2, rx1 : rx1 + mw] - np.fliplr(z_arr[ymid:y2, lx1 : lx1 + mw]))
    full_diff_map = np.abs(z_arr[y1:y2, rx1 : rx1 + mw] - np.fliplr(z_arr[y1:y2, lx1 : lx1 + mw]))

    upper_asymmetry = float(np.mean(up_diff_map))
    lower_asymmetry = float(np.mean(lo_diff_map))
    upper_p90_asym = float(np.percentile(up_diff_map, 90))
    bilateral_asymmetry = float(np.mean(full_diff_map))

    upper_heterogeneity = float(np.mean(hp_arr[upper_zone]))
    upper_edge_density = float(np.mean(grad_z[upper_zone]))
    edge_density = float(np.mean(grad_z[lung_mask]))

    # Image quality check
    if contrast_std >= 0.13 and min(orig_w, orig_h) >= 200:
        quality_label = "Good"
    elif contrast_std >= 0.07 and min(orig_w, orig_h) >= 96:
        quality_label = "Fair"
    else:
        quality_label = "Low Contrast / Low Resolution"

    # Exposure-invariant TB radiological pattern score (asymmetry + upper-zone focal scarring/fibrosis)
    asym_norm = float(np.clip((upper_asymmetry - 0.28) / 0.50, 0.0, 1.0))
    p90_norm = float(np.clip((upper_p90_asym - 0.65) / 1.00, 0.0, 1.0))
    hp_norm = float(np.clip((upper_heterogeneity - 0.18) / 0.22, 0.0, 1.0))
    grad_norm = float(np.clip((upper_edge_density - 0.09) / 0.13, 0.0, 1.0))
    lo_asym_norm = float(np.clip((lower_asymmetry - 0.40) / 0.50, 0.0, 1.0))

    raw_score = (
        0.28 * asym_norm
        + 0.24 * p90_norm
        + 0.20 * hp_norm
        + 0.16 * grad_norm
        + 0.12 * lo_asym_norm
    )
    imaging_score = round(max(0.05, min(0.95, raw_score)), 4)
    imaging_score_percent = round(imaging_score * 100.0, 1)

    if imaging_score >= 0.65:
        imaging_band = "Elevated Opacity Pattern"
    elif imaging_score >= 0.40:
        imaging_band = "Moderate / Borderline Opacity"
    else:
        imaging_band = "Low Opacity Pattern"

    # Build exposure-invariant lesion anomaly heatmap inside lung fields
    asym_canvas = np.zeros_like(z_arr)
    asym_canvas[y1:y2, rx1 : rx1 + mw] = full_diff_map
    asym_canvas[y1:y2, lx1 : lx1 + mw] = np.fliplr(full_diff_map)

    smooth_asym = _box_smooth(asym_canvas, radius=6)
    smooth_hp = _box_smooth(hp_arr, radius=6)
    smooth_grad = _box_smooth(grad_z, radius=4)

    anomaly_map = np.clip(
        0.45 * np.clip((smooth_asym - 0.30) / 1.10, 0.0, 1.0)
        + 0.35 * np.clip((smooth_hp - 0.18) / 0.45, 0.0, 1.0)
        + 0.20 * np.clip((smooth_grad - 0.09) / 0.25, 0.0, 1.0),
        0.0,
        1.0,
    )
    heat = np.where(lung_mask, anomaly_map, 0.0)

    base_rgb = np.stack([enhanced, enhanced, enhanced], axis=-1)
    heat_r = np.clip(heat * 1.8 - 0.2, 0.0, 1.0)
    heat_g = np.clip(np.where(heat < 0.55, heat * 1.5, 1.4 - heat * 1.2), 0.0, 1.0)
    heat_b = np.clip(1.0 - heat * 1.4, 0.0, 1.0)
    heat_rgb = np.stack([heat_r, heat_g, heat_b], axis=-1)

    alpha = heat[..., None] * 0.55
    blended = np.clip((1.0 - alpha) * base_rgb + alpha * heat_rgb, 0.0, 1.0)
    proc_img = Image.fromarray((blended * 255).astype(np.uint8), mode="RGB")

    # Draw subtle lung ROI zone boxes for doctor inspection
    draw = ImageDraw.Draw(proc_img)
    s = analysis_size
    draw.rectangle([rx1, y1, rx2, y2], outline=(56, 189, 248), width=2)
    draw.rectangle([lx1, y1, lx2, y2], outline=(56, 189, 248), width=2)
    draw.line([rx1, ymid, rx2, ymid], fill=(251, 191, 36), width=1)
    draw.line([lx1, ymid, lx2, ymid], fill=(251, 191, 36), width=1)

    proc_img.save(output_dir / proc_out_name, format="PNG")

    findings: List[str] = [
        f"Image quality: {quality_label} ({orig_w}×{orig_h} px, {orig_format}, std {contrast_std:.2f})",
        f"Upper-lung bilateral asymmetry (z-norm): {upper_asymmetry:.3f} (90th pct focal {upper_p90_asym:.2f})",
        f"Upper-lung scarring/texture heterogeneity: {upper_heterogeneity:.3f} (gradient {upper_edge_density:.3f})",
        f"Overall bilateral asymmetry: {bilateral_asymmetry:.3f} (focal dense lung coverage {lung_dense_frac * 100:.1f}%)",
    ]

    return {
        "original_image_name": orig_out_name,
        "processed_image_name": proc_out_name,
        "width": int(orig_w),
        "height": int(orig_h),
        "format": orig_format,
        "quality_label": quality_label,
        "mean_intensity": round(mean_intensity, 4),
        "contrast_std": round(contrast_std, 4),
        "entropy": round(entropy, 3),
        "upper_zone_opacity": round(upper_opacity, 4),
        "lower_zone_opacity": round(lower_opacity, 4),
        "apical_ratio": round(apical_ratio, 3),
        "upper_dense_fraction": round(upper_dense_frac, 4),
        "lung_dense_fraction": round(lung_dense_frac, 4),
        "upper_asymmetry": round(upper_asymmetry, 4),
        "upper_p90_asymmetry": round(upper_p90_asym, 4),
        "upper_heterogeneity": round(upper_heterogeneity, 4),
        "upper_edge_density": round(upper_edge_density, 4),
        "bilateral_asymmetry": round(bilateral_asymmetry, 4),
        "edge_density": round(edge_density, 4),
        "imaging_score": imaging_score,
        "imaging_score_percent": imaging_score_percent,
        "imaging_band": imaging_band,
        "findings": findings,
    }
