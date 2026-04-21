# -*- coding: utf-8 -*-
"""
Video keypoint extraction module.
Uses YOLOv8-pose + object tracking to sample video frames, lock onto the primary
subject with the most appearances, and extract skeleton angles, angular velocity,
proxy metrics, and aggregate statistics.
"""

import base64
import cv2
import numpy as np
from pathlib import Path
from typing import Optional, Callable
import statistics

try:
    from ultralytics import YOLO
except ImportError as e:
    raise RuntimeError("ultralytics required: pip install ultralytics") from e

# COCO 17 keypoint indices
KP = {
    "nose": 0,
    "left_eye": 1,  "right_eye": 2,
    "left_ear": 3,  "right_ear": 4,
    "left_shoulder": 5,  "right_shoulder": 6,
    "left_elbow": 7,     "right_elbow": 8,
    "left_wrist": 9,     "right_wrist": 10,
    "left_hip": 11,      "right_hip": 12,
    "left_knee": 13,     "right_knee": 14,
    "left_ankle": 15,    "right_ankle": 16,
}

ANGLE_KEYS = ("right_elbow", "left_elbow", "right_knee", "left_knee", "torso_lean")

_model_cache: dict = {}


def _get_model(model_name: str = "yolov8n-pose.pt") -> "YOLO":
    if model_name not in _model_cache:
        _model_cache[model_name] = YOLO(model_name)
    return _model_cache[model_name]


def _calc_angle(p1: np.ndarray, p2: np.ndarray, p3: np.ndarray) -> float:
    """Compute the angle formed by p1-p2-p3 (vertex at p2), returning degrees."""
    v1 = p1 - p2
    v2 = p3 - p2
    norm = np.linalg.norm(v1) * np.linalg.norm(v2)
    if norm < 1e-6:
        return 0.0
    cos_a = np.dot(v1, v2) / norm
    return float(np.degrees(np.arccos(np.clip(cos_a, -1.0, 1.0))))


def _extract_angles(kp: np.ndarray, conf: np.ndarray) -> dict:
    """
    Extract five key angles from a single person's 17 keypoints.
    All joints involved in each calculation must have confidence > 0.5;
    otherwise that angle is recorded as missing.
    """
    def pts(*names):
        indices = [KP[n] for n in names]
        if all(conf[i] > 0.5 for i in indices):
            return [kp[i] for i in indices]
        return None

    angles = {}

    p = pts("right_shoulder", "right_elbow", "right_wrist")
    if p:
        angles["right_elbow"] = _calc_angle(*p)

    p = pts("left_shoulder", "left_elbow", "left_wrist")
    if p:
        angles["left_elbow"] = _calc_angle(*p)

    p = pts("right_hip", "right_knee", "right_ankle")
    if p:
        angles["right_knee"] = _calc_angle(*p)

    p = pts("left_hip", "left_knee", "left_ankle")
    if p:
        angles["left_knee"] = _calc_angle(*p)

    # Torso lean: angle between shoulder-midpoint→hip-midpoint vector and vertical; positive = leaning right
    ls_i, rs_i = KP["left_shoulder"], KP["right_shoulder"]
    lh_i, rh_i = KP["left_hip"], KP["right_hip"]
    if all(conf[i] > 0.5 for i in [ls_i, rs_i, lh_i, rh_i]):
        shoulder_mid = (kp[ls_i] + kp[rs_i]) / 2
        hip_mid = (kp[lh_i] + kp[rh_i]) / 2
        torso_vec = shoulder_mid - hip_mid
        norm = np.linalg.norm(torso_vec)
        if norm > 1e-6:
            cos_a = np.dot(torso_vec / norm, np.array([0.0, -1.0]))
            lean = float(np.degrees(np.arccos(np.clip(cos_a, -1.0, 1.0))))
            if torso_vec[0] > 0:
                lean = -lean
            angles["torso_lean"] = lean

    return angles


def _bbox_area(xyxy) -> float:
    x1, y1, x2, y2 = xyxy
    return float((x2 - x1) * (y2 - y1))


def _angle_stats(values: list) -> Optional[dict]:
    if not values:
        return None
    return {
        "avg": round(statistics.mean(values), 1),
        "min": round(min(values), 1),
        "max": round(max(values), 1),
        "std": round(statistics.stdev(values) if len(values) > 1 else 0.0, 1),
    }


def _symmetry_score(angle_series: dict) -> float:
    """Left-right symmetry score (0-100): 0° difference = full score, ≥ 45° = 0."""
    pairs = [("left_elbow", "right_elbow"), ("left_knee", "right_knee")]
    diffs = []
    for lk, rk in pairs:
        l_vals = angle_series.get(lk, [])
        r_vals = angle_series.get(rk, [])
        if l_vals and r_vals:
            diffs.append(abs(statistics.mean(l_vals) - statistics.mean(r_vals)))
    if not diffs:
        return 50.0
    return round(max(0.0, 100.0 - (statistics.mean(diffs) / 45.0) * 100.0), 1)


def _compute_angular_velocity(frames: list, fps: float) -> dict:
    """
    Compute angular velocity (degrees/second) for each angle of the primary subject.
    Calculated as the difference in valid angles between adjacent frames divided by
    the actual time delta. Returns {mean, max} per angle key.
    """
    vel_series: dict[str, list] = {k: [] for k in ANGLE_KEYS}
    for i in range(1, len(frames)):
        prev, curr = frames[i - 1], frames[i]
        dt = (curr["frame_id"] - prev["frame_id"]) / fps
        if dt <= 0:
            continue
        for key in ANGLE_KEYS:
            v0 = prev["angles"].get(key)
            v1 = curr["angles"].get(key)
            if v0 is not None and v1 is not None:
                vel_series[key].append(abs(v1 - v0) / dt)

    result = {}
    for key, vels in vel_series.items():
        if vels:
            result[key] = {
                "mean": round(statistics.mean(vels), 1),
                "max":  round(max(vels), 1),
            }
    return result


def _select_keyframes(frames: list) -> list:
    """
    Select up to 5 representative keyframes by motion salience:
      max arm swing / deepest squat / max torso deviation / most asymmetric / most complete data
    One extreme frame per category; deduplicated and sorted by frame number.
    """
    if not frames:
        return []

    candidates: dict[str, dict] = {}

    c = [f for f in frames if "right_elbow" in f["angles"]]
    if c:
        candidates["max_arm_swing"] = min(c, key=lambda f: f["angles"]["right_elbow"])

    c = [f for f in frames if "right_knee" in f["angles"] or "left_knee" in f["angles"]]
    if c:
        candidates["deepest_squat"] = min(
            c,
            key=lambda f: min(
                f["angles"].get("right_knee", 180),
                f["angles"].get("left_knee", 180),
            ),
        )

    c = [f for f in frames if "torso_lean" in f["angles"]]
    if c:
        candidates["max_torso_deviation"] = max(c, key=lambda f: abs(f["angles"]["torso_lean"]))

    c = [f for f in frames if "left_elbow" in f["angles"] and "right_elbow" in f["angles"]]
    if c:
        candidates["most_asymmetric"] = max(
            c,
            key=lambda f: abs(f["angles"]["left_elbow"] - f["angles"]["right_elbow"]),
        )

    candidates["most_complete_data"] = max(frames, key=lambda f: len(f["angles"]))

    seen: dict[int, dict] = {}
    for label, fr in candidates.items():
        fid = fr["frame_id"]
        if fid not in seen:
            seen[fid] = {**fr, "label": label}

    return sorted(seen.values(), key=lambda f: f["frame_id"])[:5]


def _compute_proxies(angle_series: dict, angular_velocity: dict, stats: dict) -> dict:
    """
    Pre-compute six-dimension reference scores (0-100) to provide objective anchors for LLM scoring.

    arm_power       = fraction of right-elbow frames in optimal range (90-150°) × normalized peak angular velocity
    footwork        = deepest knee-bend depth (lower angle = better)
    core_stability  = inverse mapping of torso-lean standard deviation
    strike_precision= fraction of right-elbow frames in strike range (100-160°)
    consistency     = inverse mapping of mean standard deviation across all angles
    coordination    = symmetry ratio of left/right joint angular velocities
    """
    def in_range_ratio(key, lo, hi) -> Optional[float]:
        vals = angle_series.get(key, [])
        if not vals:
            return None
        return round(100.0 * sum(lo <= v <= hi for v in vals) / len(vals), 1)

    def std_to_score(std, max_std) -> Optional[float]:
        if std is None:
            return None
        return round(max(0.0, 100.0 - (std / max_std) * 100.0), 1)

    # Arm power
    elbow_range = in_range_ratio("right_elbow", 90, 150)
    peak_vel = angular_velocity.get("right_elbow", {}).get("max")
    arm_power = None
    if elbow_range is not None:
        if peak_vel is not None:
            vel_score = min(100.0, round(peak_vel / 3.0, 1))  # 300°/s → full score
            arm_power = round((elbow_range + vel_score) / 2.0, 1)
        else:
            arm_power = elbow_range

    # Footwork: deepest knee bend — 90° → 100 points, 170° → 0 points
    knee_vals = angle_series.get("right_knee", []) + angle_series.get("left_knee", [])
    footwork = None
    if knee_vals:
        min_knee = min(knee_vals)
        footwork = round(max(0.0, min(100.0, (170.0 - min_knee) / 80.0 * 100.0)), 1)

    # Core stability: std dev 0 → 100, ≥ 20° → 0
    torso_s = stats.get("torso_lean")
    core_stability = std_to_score(torso_s["std"] if torso_s else None, max_std=20.0)

    # Strike precision
    strike_precision = in_range_ratio("right_elbow", 100, 160)

    # Consistency: mean std dev across all angles 0 → 100, ≥ 25° → 0
    all_stds = [s["std"] for s in stats.values() if s and s.get("std") is not None]
    consistency = std_to_score(
        statistics.mean(all_stds) if all_stds else None, max_std=25.0
    )

    # Coordination: symmetry ratio of mean angular velocities for left/right joints
    coord_scores = []
    for lk, rk in [("left_elbow", "right_elbow"), ("left_knee", "right_knee")]:
        l_mean = angular_velocity.get(lk, {}).get("mean")
        r_mean = angular_velocity.get(rk, {}).get("mean")
        if l_mean is not None and r_mean is not None and max(l_mean, r_mean) > 0:
            ratio = min(l_mean, r_mean) / max(l_mean, r_mean)
            coord_scores.append(round(ratio * 100, 1))
    coordination = round(statistics.mean(coord_scores), 1) if coord_scores else None

    return {
        "arm_power":       arm_power,
        "footwork":        footwork,
        "core_stability":  core_stability,
        "strike_precision": strike_precision,
        "consistency":     consistency,
        "coordination":    coordination,
    }


def _extract_avatar(video_path: str, frame_id: int, bbox_xyxy: list) -> Optional[str]:
    """
    Seek to frame_id in the video, crop the person's bounding box with padding,
    and return a base64-encoded JPEG data URL suitable for use as an avatar image.
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_id)
        ret, frame = cap.read()
        if not ret or frame is None:
            return None

        h, w = frame.shape[:2]
        x1, y1, x2, y2 = [float(v) for v in bbox_xyxy]

        # 12% padding so shoulders and head are clearly visible
        pad_x = (x2 - x1) * 0.12
        pad_y = (y2 - y1) * 0.12
        x1 = max(0, int(x1 - pad_x))
        y1 = max(0, int(y1 - pad_y))
        x2 = min(w, int(x2 + pad_x))
        y2 = min(h, int(y2 + pad_y))

        if x2 <= x1 or y2 <= y1:
            return None

        crop = frame[y1:y2, x1:x2]

        # Resize so the longer edge is at most 320 px
        ch, cw = crop.shape[:2]
        scale = min(320 / max(cw, ch), 1.0)
        if scale < 1.0:
            crop = cv2.resize(
                crop, (int(cw * scale), int(ch * scale)),
                interpolation=cv2.INTER_AREA,
            )

        _, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return "data:image/jpeg;base64," + base64.b64encode(bytes(buf)).decode()
    finally:
        cap.release()


def process_video(
    video_path: str,
    model_name: str = "yolov8n-pose.pt",
    sample_interval: int = 10,
    progress_callback: Optional[Callable[[int, str], None]] = None,
) -> dict:
    """
    Sample the video at every sample_interval frames:
      1. Track all persons with model.track(), collecting frame data per person_id
      2. Select the person with the most tracked frames (ties broken by largest bounding box) as the primary subject
      3. Aggregate angle statistics, angular velocity, keyframes, and proxy metrics from the primary subject

    Returns:
        Structured statistics dict for llm_analyzer to format into a prompt
    """
    path = Path(video_path)
    if not path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    def report(pct, msg):
        if progress_callback:
            progress_callback(pct, msg)

    report(2, "Loading pose estimation model...")
    model = _get_model(model_name)

    # Reset predictor entirely so YOLO rebuilds fresh tracker state for each video.
    # Setting only predictor.trackers = None leaves the predictor half-initialized,
    # causing 'NoneType' object is not subscriptable on the second run.
    try:
        if hasattr(model, "predictor") and model.predictor is not None:
            model.predictor = None
    except Exception:
        pass

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total_frames / fps

    report(5, f"Video info: {total_frames} frames, duration {duration:.1f}s, FPS {fps:.1f}")

    # person_id → [{frame_id, timestamp, angles, conf_avg, bbox_area}]
    person_frames: dict[int, list] = {}
    person_counts: list[int] = []
    _synthetic_counter = 0  # Fallback counter when tracking ID is unavailable

    frame_idx = 0
    sampled = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        if frame_idx % sample_interval == 0:
            # Prefer tracking mode; fall back to plain detection on failure
            try:
                results = model.track(frame, persist=True, conf=0.25, verbose=False)
            except Exception:
                results = model(frame, conf=0.25, verbose=False)

            n_persons = 0
            for result in results:
                if result.keypoints is None or result.keypoints.data is None:
                    continue

                has_ids = (
                    result.boxes is not None
                    and result.boxes.id is not None
                    and len(result.boxes.id) == len(result.keypoints.data)
                )
                has_boxes = (
                    result.boxes is not None
                    and result.boxes.xyxy is not None
                )

                for i, kp_data in enumerate(result.keypoints.data):
                    kp   = kp_data[:, :2].cpu().numpy()
                    conf = kp_data[:, 2].cpu().numpy()
                    ang  = _extract_angles(kp, conf)
                    if not ang:
                        continue

                    # Get tracking ID; assign a synthetic ID when unavailable (cannot track across frames, but aggregation is unaffected)
                    if has_ids:
                        person_id = int(result.boxes.id[i].item())
                    else:
                        person_id = _synthetic_counter
                        _synthetic_counter += 1

                    bbox_area = 0.0
                    bbox_xyxy = None
                    if has_boxes and i < len(result.boxes.xyxy):
                        bbox_arr  = result.boxes.xyxy[i].cpu().numpy()
                        bbox_area = _bbox_area(bbox_arr)
                        bbox_xyxy = bbox_arr.tolist()

                    conf_avg = float(conf[conf > 0.5].mean()) if (conf > 0.5).any() else 0.0
                    n_persons += 1

                    if person_id not in person_frames:
                        person_frames[person_id] = []
                    person_frames[person_id].append({
                        "frame_id":  frame_idx,
                        "timestamp": round(frame_idx / fps, 2),
                        "angles":    ang,
                        "conf_avg":  conf_avg,
                        "bbox_area": bbox_area,
                        "bbox_xyxy": bbox_xyxy,
                    })

            person_counts.append(n_persons)
            sampled += 1

            if total_frames > 0:
                pct = 5 + int((frame_idx / total_frames) * 60)
                report(pct, f"Extracting skeleton data (tracked {len(person_frames)} persons)... {frame_idx}/{total_frames} frames")

        frame_idx += 1

    cap.release()
    report(67, "Aggregating angle statistics...")

    if not person_frames:
        return {
            "total_frames": total_frames, "sampled_frames": sampled,
            "duration_seconds": round(duration, 1), "fps": round(fps, 1),
            "detected_persons_avg": 0.0, "tracked_persons": 0,
            "analyzed_person_id": None,
            "angle_stats": {}, "angular_velocity": {},
            "symmetry_score": 50.0, "keyframes": [], "proxies": {},
            "avatar_image": None,
        }

    # Primary subject selection: most tracked frames; ties broken by largest mean bounding box
    main_id = max(
        person_frames,
        key=lambda pid: (
            len(person_frames[pid]),
            statistics.mean(f["bbox_area"] for f in person_frames[pid]),
        ),
    )
    main_frames = sorted(person_frames[main_id], key=lambda f: f["frame_id"])
    report(68, f"Primary subject ID={main_id}, tracked {len(main_frames)} valid frames")

    # Build angle series from the primary subject
    angle_series: dict[str, list] = {k: [] for k in ANGLE_KEYS}
    for fr in main_frames:
        for k, v in fr["angles"].items():
            if k in angle_series:
                angle_series[k].append(v)

    stats      = {k: _angle_stats(v) for k, v in angle_series.items()}
    ang_vel    = _compute_angular_velocity(main_frames, fps)
    symmetry   = _symmetry_score(angle_series)
    keyframes  = _select_keyframes(main_frames)
    proxies    = _compute_proxies(angle_series, ang_vel, stats)
    persons_avg = round(statistics.mean(person_counts), 1) if person_counts else 0.0

    # Pick the frame with largest bbox × most angles as the avatar source
    avatar_candidates = [f for f in main_frames if f.get("bbox_xyxy") is not None]
    avatar_image: Optional[str] = None
    if avatar_candidates:
        best = max(avatar_candidates, key=lambda f: f["bbox_area"] * len(f["angles"]))
        report(69, "Extracting player snapshot...")
        avatar_image = _extract_avatar(str(path), best["frame_id"], best["bbox_xyxy"])

    report(70, "Skeleton data extraction complete, preparing for AI analysis...")

    return {
        "total_frames":        total_frames,
        "sampled_frames":      sampled,
        "duration_seconds":    round(duration, 1),
        "fps":                 round(fps, 1),
        "detected_persons_avg": persons_avg,
        "tracked_persons":     len(person_frames),
        "analyzed_person_id":  main_id,
        "angle_stats":         stats,
        "angular_velocity":    ang_vel,
        "symmetry_score":      symmetry,
        "keyframes":           keyframes,
        "proxies":             proxies,
        "avatar_image":        avatar_image,
    }
