import numpy as np
import cv2
from typing import List, Dict

MAX_POINTS = 50_000
POINTS_PER_FRAME = 500

# Intrinsics approximation for a typical phone camera (normalised focal length)
FX = 0.8
FY = 0.8
CX = 0.5
CY = 0.5
DEPTH_SCALE = 5.0  # metres range for scene

_all_points: List[Dict] = []
_frame_index: int = 0


def build_points(
    depth_map: np.ndarray,
    frame: np.ndarray,
    position: Dict | None = None,
) -> List[Dict]:
    """
    Convert depth map + colour frame into 3D points and accumulate them.
    Returns the latest batch of POINTS_PER_FRAME points added this call.
    position: dict with keys x, y, z, rx, ry, rz (degrees) — optional phone pose.
    """
    global _all_points, _frame_index

    h, w = depth_map.shape
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    # Sample pixel grid sparsely
    step = max(1, int(np.sqrt((h * w) / POINTS_PER_FRAME)))
    ys, xs = np.mgrid[0:h:step, 0:w:step]
    ys = ys.flatten()
    xs = xs.flatten()

    # Back-project
    z = depth_map[ys, xs] * DEPTH_SCALE + 0.1  # avoid z=0
    x = (xs / w - CX) / FX * z
    y = -(ys / h - CY) / FY * z  # flip Y so up is up

    # Slight offset per frame so accumulated cloud spreads (simulates camera movement)
    offset_x = (_frame_index % 10) * 0.01
    offset_z = (_frame_index // 10) * 0.02

    colors = rgb[ys, xs]  # (N, 3)

    batch: List[Dict] = []
    for i in range(len(xs)):
        if z[i] < 0.15 or z[i] > DEPTH_SCALE:
            continue
        batch.append({
            "x": float(x[i] + offset_x),
            "y": float(y[i]),
            "z": float(z[i] + offset_z),
            "r": int(colors[i, 0]),
            "g": int(colors[i, 1]),
            "b": int(colors[i, 2]),
        })

    _all_points.extend(batch)

    # Downsample total if over limit
    if len(_all_points) > MAX_POINTS:
        keep_every = len(_all_points) // MAX_POINTS + 1
        _all_points = _all_points[::keep_every]

    _frame_index += 1
    return batch[:POINTS_PER_FRAME]


def get_all_points() -> List[Dict]:
    return _all_points


def total_points() -> int:
    return len(_all_points)


def reset():
    global _all_points, _frame_index
    _all_points = []
    _frame_index = 0
    print("[pointcloud] Reset.")


def build_photo_points(
    depth_map: np.ndarray,
    frame: np.ndarray,
    step: int = 2,
) -> list:
    """
    Dense 3D point cloud from a single photo for the '3D Visualizer' effect.
    Returns a flat list [x,y,z,r,g,b, x,y,z,r,g,b, ...] for fast JS transfer.
    step=2 on 320×240 → ~38 K points; step=3 → ~17 K points.
    """
    h, w = depth_map.shape
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    ys, xs = np.mgrid[0:h:step, 0:w:step]
    ys = ys.flatten()
    xs = xs.flatten()

    z = depth_map[ys, xs] * DEPTH_SCALE + 0.1
    mask = (z >= 0.15) & (z <= DEPTH_SCALE)
    ys, xs, z = ys[mask], xs[mask], z[mask]

    x = (xs / w - CX) / FX * z
    y = -(ys / h - CY) / FY * z

    colors = rgb[ys, xs]  # (N, 3) uint8

    # Interleave into flat list [x,y,z,r,g,b, ...]
    data = np.empty(len(xs) * 6, dtype=np.float32)
    data[0::6] = x.astype(np.float32)
    data[1::6] = y.astype(np.float32)
    data[2::6] = z.astype(np.float32)
    data[3::6] = colors[:, 0].astype(np.float32)
    data[4::6] = colors[:, 1].astype(np.float32)
    data[5::6] = colors[:, 2].astype(np.float32)

    return [round(float(v), 4) for v in data]


def build_mesh_data(
    depth_map: np.ndarray,
    frame: np.ndarray,
    cols: int = 256,
    rows: int = 192,
):
    import base64 as _b64
    rgb_small   = cv2.resize(frame,     (cols, rows), interpolation=cv2.INTER_AREA)
    depth_small = cv2.resize(depth_map, (cols, rows), interpolation=cv2.INTER_AREA)

    # Smooth the depth slightly to reduce noise before encoding
    depth_small = cv2.GaussianBlur(depth_small, (3, 3), 0)

    _, buf = cv2.imencode('.jpg', rgb_small, [cv2.IMWRITE_JPEG_QUALITY, 88])
    img_b64 = 'data:image/jpeg;base64,' + _b64.b64encode(buf.tobytes()).decode()

    d = depth_small.astype(np.float32)
    d_min, d_max = float(d.min()), float(d.max())
    if d_max - d_min > 1e-6:
        d = (d - d_min) / (d_max - d_min)
    depth_b64 = _b64.b64encode((d * 255).clip(0, 255).astype(np.uint8).tobytes()).decode()

    return img_b64, depth_b64, cols, rows
