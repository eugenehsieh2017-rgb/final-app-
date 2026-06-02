import numpy as np
import logging

logger = logging.getLogger(__name__)

def calculate_ndvi(image_data: np.ndarray) -> dict:
    """
    Calculate Normalized Difference Vegetation Index (NDVI)
    NDVI = (NIR - Red) / (NIR + Red)
    Expects image_data to be a 3D numpy array with shape (H, W, 4) representing (R, G, B, NIR).
    """
    try:
        # Extract bands
        # Shape is (H, W, 4) -> index 0 is R, index 3 is NIR
        red = image_data[:, :, 0].astype(float)
        nir = image_data[:, :, 3].astype(float)
        
        # Calculate NDVI, handling division by zero
        denominator = (nir + red)
        # Avoid zero division
        denominator[denominator == 0] = 0.0001
        
        ndvi = (nir - red) / denominator
        
        # Calculate statistics
        mean_ndvi = np.mean(ndvi)
        vegetation_coverage = np.sum(ndvi > 0.2) / ndvi.size * 100
        
        return {
            "mean_ndvi": float(mean_ndvi),
            "vegetation_coverage_percent": float(vegetation_coverage),
            "status": "success"
        }
    except Exception as e:
        logger.error(f"NDVI calculation failed: {e}")
        return {"error": str(e), "status": "failed"}

def run_kmeans_clustering(image_data: np.ndarray, k=3) -> dict:
    """
    Run lightweight K-Means clustering on the RGB bands for basic landcover segmentation.
    This simulates edge-based rapid classification using pure NumPy.
    """
    try:
        # Reshape to a list of pixels for RGB only
        h, w, _ = image_data.shape
        pixels = image_data[:, :, :3].reshape(-1, 3).astype(float)
        
        # Pure NumPy K-Means implementation
        np.random.seed(42)
        # Initialize centroids randomly from the pixels
        idx = np.random.choice(len(pixels), k, replace=False)
        centroids = pixels[idx]
        
        labels = np.zeros(len(pixels))
        
        # Max 10 iterations for speed
        for _ in range(10):
            # Calculate distances from pixels to centroids
            distances = np.linalg.norm(pixels[:, np.newaxis] - centroids, axis=2)
            # Assign pixels to closest centroid
            new_labels = np.argmin(distances, axis=1)
            
            if np.all(labels == new_labels):
                break
            labels = new_labels
            
            # Update centroids
            for i in range(k):
                if np.sum(labels == i) > 0:
                    centroids[i] = np.mean(pixels[labels == i], axis=0)
        
        # Calculate class distribution
        unique, counts = np.unique(labels, return_counts=True)
        distribution = dict(zip([str(i) for i in unique], [float(c/labels.size*100) for c in counts]))
        
        return {
            "status": "success",
            "cluster_distribution_percent": distribution,
            "k_value": k
        }
    except Exception as e:
        logger.error(f"K-Means clustering failed: {e}")
        return {"error": str(e), "status": "failed"}
