"""
Depth estimation — MiDaS v2.1 Small (ONNX) when available,
luminance fallback otherwise. Model downloads in a daemon thread;
frame processing is never blocked.
"""

import threading
import urllib.request
import numpy as np
import cv2
import onnxruntime as ort
from pathlib import Path

_MODEL_URLS = [
    "https://github.com/isl-org/MiDaS/releases/download/v2_1/model-small.onnx",
    "https://github.com/isl-org/MiDaS/releases/download/v2_1/model-f6b98070.onnx",
]
MODEL_PATH = Path(__file__).parent.parent / ".cache" / "midas_v21_small.onnx"

_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_STD  = np.array([0.229, 0.224, 0.225], dtype=np.float32)

_session: ort.InferenceSession | None = None
_input_name: str = ""
_loading = False      # download/load in progress
_gave_up  = False     # all URLs failed — don't retry


def is_model_loaded() -> bool:
    return _session is not None


def _do_download_and_load():
    """Runs in a daemon thread. Sets _session once ready."""
    global _session, _input_name, _loading, _gave_up

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = MODEL_PATH.with_suffix(".tmp")

    if not MODEL_PATH.exists():
        downloaded = False
        for url in _MODEL_URLS:
            try:
                print(f"[depth] Downloading MiDaS from {url} ...")
                opener = urllib.request.build_opener()
                opener.addheaders = [('User-Agent', 'Mozilla/5.0')]
                # 30s connect + read timeout
                with opener.open(url, timeout=30) as resp:
                    with open(tmp, 'wb') as f:
                        while True:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            f.write(chunk)
                tmp.rename(MODEL_PATH)
                print("[depth] Download complete.")
                downloaded = True
                break
            except Exception as e:
                print(f"[depth] Download failed ({type(e).__name__}: {e})")
                if tmp.exists():
                    tmp.unlink(missing_ok=True)

        if not downloaded:
            print("[depth] All URLs failed — using luminance fallback depth.")
            _gave_up = True
            _loading = False
            return

    # Load the ONNX session
    try:
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 2
        opts.intra_op_num_threads = 4
        s = ort.InferenceSession(str(MODEL_PATH), sess_options=opts)
        _input_name = s.get_inputs()[0].name
        _session = s        # atomic assign — readers see either None or ready session
        print("[depth] MiDaS model ready.")
    except Exception as e:
        print(f"[depth] Failed to load ONNX model: {e}")
        _gave_up = True
    finally:
        _loading = False


def _ensure_loading():
    """Kick off background download if not already started."""
    global _loading
    if _session is not None or _gave_up or _loading:
        return
    _loading = True
    t = threading.Thread(target=_do_download_and_load, daemon=True, name="midas-loader")
    t.start()


def _fallback_depth(frame: np.ndarray) -> np.ndarray:
    """Edge + luminance heuristic — works without any ML model."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    # Stronger edges → probably foreground (closer)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Laplacian(blurred, cv2.CV_32F)
    edge_mag = np.abs(edges)
    # Combine: darker pixels tend to be shadows/closer objects; edges indicate depth discontinuity
    depth = 1.0 - np.clip(edge_mag * 4.0 + gray * 0.4, 0.0, 1.0)
    depth = cv2.GaussianBlur(depth, (15, 15), 0)
    d_min, d_max = depth.min(), depth.max()
    if d_max - d_min > 1e-6:
        depth = (depth - d_min) / (d_max - d_min)
    return depth.astype(np.float32)


def estimate_depth(frame: np.ndarray) -> np.ndarray:
    """
    BGR frame → normalised depth map (H×W float32). 0 = near, 1 = far.
    Never blocks: uses MiDaS if loaded, fallback otherwise.
    Safe to call from any thread.
    """
    _ensure_loading()   # start background download if needed

    if _session is not None:
        # MiDaS path
        img = cv2.resize(frame, (256, 256))
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        img = (img - _MEAN) / _STD
        img = img.transpose(2, 0, 1)[np.newaxis]
        raw = _session.run(None, {_input_name: img})[0].squeeze()
        depth = cv2.resize(raw, (frame.shape[1], frame.shape[0]), interpolation=cv2.INTER_LINEAR)
        d_min, d_max = depth.min(), depth.max()
        if d_max - d_min > 1e-6:
            depth = 1.0 - (depth - d_min) / (d_max - d_min)
        else:
            depth = np.zeros_like(depth)
        return depth.astype(np.float32)

    return _fallback_depth(frame)
