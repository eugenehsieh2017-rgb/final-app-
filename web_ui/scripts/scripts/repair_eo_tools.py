"""
rebuild_eo_tools_local_fns.py
將 eo_tools.py 中 calculate_local_vari 起的損壞函式（中文 f-string 破損）重建。
只重寫第 530 行之後（local 分析工具段），保留前段（EO 連線 + 前 5 個 openEO 函式）不動。
"""
from pathlib import Path

TARGET = Path(r"d:\畢業專題實作\geo-orchestrator\analysis\eo_tools.py")

# 讀取
with open(TARGET, "r", encoding="utf-8-sig", errors="replace") as f:
    lines = f.readlines()

# 找 "# 6. Local RGB VARI" 的位置（前面的都是乾淨的）
cut_marker = "# 6. Local RGB VARI"
cut_idx = None
for i, line in enumerate(lines):
    if cut_marker in line:
        cut_idx = i
        break

if cut_idx is None:
    # 備援：找 calculate_local_vari def
    for i, line in enumerate(lines):
        if "def calculate_local_vari" in line:
            cut_idx = i - 3
            break

print(f"保留前 {cut_idx} 行，重建後段")

# 後段：純英文重建（避免任何中文 f-string 被 PowerShell 破壞）
LOCAL_TOOLS = '''
# ---------------------------------------------------------------------------
# 6. Local RGB VARI Calculation
# ---------------------------------------------------------------------------
def calculate_local_vari(tiff_filename: str) -> str:
    """
    GIS Tool: Calculate VARI (Visible Atmospherically Resistant Index)
    for a local RGB satellite image.
    VARI = (Green - Red) / (Green + Red - Blue)
    Use when NIR band is unavailable.
    """
    try:
        import numpy as np
        import rasterio

        mataan_dir = OUTPUT_DIR / "Mataan_TimeSeries-20260511T185422Z-3-001" / "Mataan_TimeSeries"
        src_path = mataan_dir / tiff_filename

        if not src_path.exists():
            candidates = list(mataan_dir.glob(f"*{tiff_filename}*"))
            candidates = [c for c in candidates if "_VARI" not in c.name and c.suffix == ".tif"]

            if not candidates:
                all_tifs = [f.name for f in mataan_dir.glob("*.tif") if "_VARI" not in f.name][:5]
                return json.dumps({
                    "status": "error",
                    "message": f"Image not found: {tiff_filename}. Please provide a valid filename or date.",
                    "suggestions": all_tifs
                })
            src_path = candidates[0]

        log.info("Calculating VARI for local image: %s", src_path.name)

        with rasterio.open(src_path) as src:
            if src.count < 3:
                return json.dumps({"status": "error", "message": "Not enough bands for VARI (need R,G,B)"})

            red   = src.read(1).astype(np.float32)
            green = src.read(2).astype(np.float32)
            blue  = src.read(3).astype(np.float32)

            vari = (green - red) / (green + red - blue + 1e-8)
            vari = np.clip(vari, -1.0, 1.0)

            results_dir = PROJECT_ROOT / "data" / "analysis_results"
            results_dir.mkdir(parents=True, exist_ok=True)
            out_path = results_dir / (src_path.stem + "_VARI.tif")

            meta = src.meta.copy()
            meta.update(dtype=rasterio.float32, count=1, compress="lzw")

            with rasterio.open(out_path, "w", **meta) as dst:
                dst.write(vari, 1)
                dst.set_band_description(1, "VARI")

        return json.dumps({
            "status": "success",
            "message": f"VARI calculated for {src_path.name}",
            "input_image": src_path.name,
            "file_path": str(out_path)
        }, ensure_ascii=False)

    except Exception as e:
        log.error("calculate_local_vari failed: %s", e)
        return json.dumps({"status": "error", "message": str(e)})


# ---------------------------------------------------------------------------
# 7. Local Time-Series Change Detection
# ---------------------------------------------------------------------------
def detect_local_change(tiff_before: str, tiff_after: str) -> str:
    """
    GIS Tool: Temporal VARI change detection between two dates.
    Negative values indicate vegetation loss (e.g. green -> concrete).
    """
    try:
        import numpy as np
        import rasterio

        mataan_dir = OUTPUT_DIR / "Mataan_TimeSeries-20260511T185422Z-3-001" / "Mataan_TimeSeries"

        def get_valid_path(input_name):
            p = mataan_dir / input_name
            if not p.exists():
                candidates = list(mataan_dir.glob(f"*{input_name}*"))
                candidates = [c for c in candidates if "_VARI" not in c.name and c.suffix == ".tif"]
                if not candidates:
                    raise FileNotFoundError(f"Image not found: {input_name}")
                return candidates[0]
            return p

        p_before = get_valid_path(tiff_before)
        p_after  = get_valid_path(tiff_after)
        log.info("Change detection: %s vs %s", p_before.name, p_after.name)

        def get_vari_array(tiff_path):
            with rasterio.open(tiff_path) as src:
                r = src.read(1).astype(np.float32)
                g = src.read(2).astype(np.float32)
                b = src.read(3).astype(np.float32)
                v = (g - r) / (g + r - b + 1e-8)
                return np.clip(v, -1.0, 1.0), src.meta.copy()

        v_before, meta_before = get_vari_array(p_before)
        v_after,  _           = get_vari_array(p_after)

        if v_before.shape != v_after.shape:
            return json.dumps({
                "status": "error",
                "message": f"Image size mismatch: {v_before.shape} vs {v_after.shape}"
            }, ensure_ascii=False)

        diff = v_after - v_before   # negative = vegetation loss

        results_dir = PROJECT_ROOT / "data" / "analysis_results"
        results_dir.mkdir(parents=True, exist_ok=True)
        out_path = results_dir / f"change_{p_before.stem}_to_{p_after.stem}.tif"

        meta = meta_before
        meta.update(dtype=rasterio.float32, count=1, compress="lzw")
        with rasterio.open(out_path, "w", **meta) as dst:
            dst.write(diff, 1)
            dst.set_band_description(1, "Temporal Change (VARI Diff)")

        loss_pixels = int(np.sum(diff < -0.25))
        gain_pixels = int(np.sum(diff >  0.25))
        total = diff.size

        return json.dumps({
            "status": "success",
            "message": f"Change detection complete: {p_before.name} -> {p_after.name}",
            "stats": {
                "vegetation_loss_pct":   round(loss_pixels / total * 100, 2),
                "vegetation_growth_pct": round(gain_pixels / total * 100, 2),
                "interpretation": (
                    "High vegetation loss ratio may indicate illegal grading, "
                    "deforestation, or concrete paving within the analysis period."
                )
            },
            "file_path": str(out_path)
        }, ensure_ascii=False)

    except Exception as e:
        log.error("detect_local_change failed: %s", e)
        return json.dumps({"status": "error", "message": str(e)})


# ---------------------------------------------------------------------------
# 8. Local Visible Water Feature Extraction
# ---------------------------------------------------------------------------
def extract_local_water_features(tiff_filename: str) -> str:
    """
    GIS Tool: Extract water body index using visible-band ratio (Green-Blue).
    Helps delineate ponds, rivers, or flooding in local imagery.
    """
    try:
        import numpy as np
        import rasterio

        mataan_dir = OUTPUT_DIR / "Mataan_TimeSeries-20260511T185422Z-3-001" / "Mataan_TimeSeries"
        p = mataan_dir / tiff_filename
        if not p.exists():
            candidates = list(mataan_dir.glob(f"*{tiff_filename}*"))
            candidates = [c for c in candidates if "_VARI" not in c.name and c.suffix == ".tif"]
            if not candidates:
                return json.dumps({"status": "error", "message": f"Image not found: {tiff_filename}"})
            p = candidates[0]

        log.info("Extracting water features from: %s", p.name)

        with rasterio.open(p) as src:
            g    = src.read(2).astype(np.float32)
            b    = src.read(3).astype(np.float32)
            meta = src.meta.copy()
            vwi  = (g - b) / (g + b + 1e-8)
            vwi  = np.clip(vwi, -1.0, 1.0)

        results_dir = PROJECT_ROOT / "data" / "analysis_results"
        results_dir.mkdir(parents=True, exist_ok=True)
        out_path = results_dir / f"water_extract_{p.stem}.tif"

        meta.update(dtype=rasterio.float32, count=1, compress="lzw")
        with rasterio.open(out_path, "w", **meta) as dst:
            dst.write(vwi, 1)
            dst.set_band_description(1, "Visible Water Index")

        return json.dumps({
            "status": "success",
            "message": f"Water feature extraction complete for {p.name}",
            "file_path": str(out_path)
        }, ensure_ascii=False)

    except Exception as e:
        log.error("extract_local_water_features failed: %s", e)
        return json.dumps({"status": "error", "message": str(e)})


# ---------------------------------------------------------------------------
# 9. Local Pure NumPy K-Means Unsupervised Landcover Classification
# ---------------------------------------------------------------------------
def classify_local_kmeans(tiff_filename: str, n_clusters: int = 3) -> str:
    """
    GIS Tool: Pure NumPy K-Means pixel clustering (no sklearn dependency).
    Segments RGB imagery into distinct land-cover classes.
    """
    try:
        import numpy as np
        import rasterio

        mataan_dir = OUTPUT_DIR / "Mataan_TimeSeries-20260511T185422Z-3-001" / "Mataan_TimeSeries"
        p = mataan_dir / tiff_filename
        if not p.exists():
            candidates = list(mataan_dir.glob(f"*{tiff_filename}*"))
            candidates = [c for c in candidates if "_VARI" not in c.name and c.suffix == ".tif"]
            if not candidates:
                return json.dumps({"status": "error", "message": f"Image not found: {tiff_filename}"})
            p = candidates[0]

        log.info("K-Means clustering (K=%d): %s", n_clusters, p.name)

        with rasterio.open(p) as src:
            r    = src.read(1)
            g    = src.read(2)
            b    = src.read(3)
            meta = src.meta.copy()

        h, w = r.shape
        pixels = np.stack([r.ravel(), g.ravel(), b.ravel()], axis=1).astype(np.float32)

        np.random.seed(42)
        sample_size = 8000
        sample_idx  = np.random.choice(pixels.shape[0], sample_size, replace=False)
        samples     = pixels[sample_idx]

        init_idx  = np.random.choice(sample_size, n_clusters, replace=False)
        centroids = samples[init_idx]

        for _ in range(12):
            dists  = np.sqrt(((samples[:, np.newaxis, :] - centroids) ** 2).sum(axis=2))
            labels = np.argmin(dists, axis=1)
            new_centroids = np.array([
                samples[labels == i].mean(axis=0) if np.any(labels == i) else centroids[i]
                for i in range(n_clusters)
            ])
            if np.allclose(centroids, new_centroids, atol=0.5):
                break
            centroids = new_centroids

        batch_size  = 250000
        full_labels = []
        for idx in range(0, pixels.shape[0], batch_size):
            batch = pixels[idx: idx + batch_size]
            dists = np.sqrt(((batch[:, np.newaxis, :] - centroids) ** 2).sum(axis=2))
            full_labels.append(np.argmin(dists, axis=1))

        final_grid = np.concatenate(full_labels).reshape(h, w).astype(np.uint8)

        results_dir = PROJECT_ROOT / "data" / "analysis_results"
        results_dir.mkdir(parents=True, exist_ok=True)
        out_path = results_dir / f"kmeans_{n_clusters}class_{p.stem}.tif"

        meta.update(dtype=rasterio.uint8, count=1, compress="lzw")
        with rasterio.open(out_path, "w", **meta) as dst:
            dst.write(final_grid, 1)
            dst.set_band_description(1, f"K-Means Class ({n_clusters} clusters)")

        return json.dumps({
            "status": "success",
            "message": f"K-Means classification complete ({n_clusters} clusters) for {p.name}",
            "clusters": n_clusters,
            "file_path": str(out_path)
        }, ensure_ascii=False)

    except Exception as e:
        log.error("classify_local_kmeans failed: %s", e)
        return json.dumps({"status": "error", "message": str(e)})


# ---------------------------------------------------------------------------
# CLI Test Stub
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("eo_tools module loaded successfully.")
    example_bbox = generate_openeo_bbox(lon=120.5401, lat=23.9897, size_meters=500)
    print("\\n[Example] 500x500 m BBox (WGS84):")
    for k, v in example_bbox.items():
        print(f"  {k}: {v}")
    print("\\n[Usage] datacube.filter_bbox(**example_bbox)")
'''

# 組合新檔案
kept = lines[:cut_idx]
new_content = "".join(kept) + LOCAL_TOOLS

with open(TARGET, "w", encoding="utf-8") as f:
    f.write(new_content)

# 語法驗證
import py_compile, sys
try:
    py_compile.compile(str(TARGET), doraise=True)
    print("Syntax OK! eo_tools.py has been repaired.")
except py_compile.PyCompileError as e:
    print(f"Syntax error remains: {e}")
    sys.exit(1)
