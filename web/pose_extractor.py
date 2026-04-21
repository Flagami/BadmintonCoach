# -*- coding: utf-8 -*-
"""
视频关键点提取模块
使用 YOLOv8-pose + 目标追踪，对视频帧采样，锁定出现帧数最多的主目标，
提取骨骼角度、角速度、代理指标并聚合统计。
"""

import cv2
import numpy as np
from pathlib import Path
from typing import Optional, Callable
import statistics

try:
    from ultralytics import YOLO
except ImportError as e:
    raise RuntimeError("需要安装 ultralytics：pip install ultralytics") from e

# COCO 17 关键点索引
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
    """计算 p1-p2-p3 三点夹角（以 p2 为顶点），返回度数。"""
    v1 = p1 - p2
    v2 = p3 - p2
    norm = np.linalg.norm(v1) * np.linalg.norm(v2)
    if norm < 1e-6:
        return 0.0
    cos_a = np.dot(v1, v2) / norm
    return float(np.degrees(np.arccos(np.clip(cos_a, -1.0, 1.0))))


def _extract_angles(kp: np.ndarray, conf: np.ndarray) -> dict:
    """
    从单人 17 关键点提取五个关键角度。
    参与计算的关节置信度须均 > 0.5，否则该角度记为缺失。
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

    # 躯干倾斜：肩中点→髋中点向量与竖直方向的夹角，向右倾为正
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
    """左右对称分（0-100），角度差 0° 满分，≥ 45° 为 0 分。"""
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
    计算主目标各角度的角速度（°/秒）。
    相邻两帧有效角度之差除以实际时间差。
    返回每个角度键的 {mean, max}。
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
    按动作显著性选取最多 5 个代表性关键帧：
      最大挥臂 / 最深蹲姿 / 最大躯干偏转 / 最不对称 / 数据最完整
    每类只取一个最极端帧，按帧号去重后排序。
    """
    if not frames:
        return []

    candidates: dict[str, dict] = {}

    c = [f for f in frames if "right_elbow" in f["angles"]]
    if c:
        candidates["最大挥臂"] = min(c, key=lambda f: f["angles"]["right_elbow"])

    c = [f for f in frames if "right_knee" in f["angles"] or "left_knee" in f["angles"]]
    if c:
        candidates["最深蹲姿"] = min(
            c,
            key=lambda f: min(
                f["angles"].get("right_knee", 180),
                f["angles"].get("left_knee", 180),
            ),
        )

    c = [f for f in frames if "torso_lean" in f["angles"]]
    if c:
        candidates["最大躯干偏转"] = max(c, key=lambda f: abs(f["angles"]["torso_lean"]))

    c = [f for f in frames if "left_elbow" in f["angles"] and "right_elbow" in f["angles"]]
    if c:
        candidates["最不对称"] = max(
            c,
            key=lambda f: abs(f["angles"]["left_elbow"] - f["angles"]["right_elbow"]),
        )

    candidates["数据最完整"] = max(frames, key=lambda f: len(f["angles"]))

    seen: dict[int, dict] = {}
    for label, fr in candidates.items():
        fid = fr["frame_id"]
        if fid not in seen:
            seen[fid] = {**fr, "label": label}

    return sorted(seen.values(), key=lambda f: f["frame_id"])[:5]


def _compute_proxies(angle_series: dict, angular_velocity: dict, stats: dict) -> dict:
    """
    预计算六维参考分（0-100），为 LLM 评分提供客观锚点。

    手臂爆发力  = 右肘在最优区间(90-150°)占比 × 峰值角速度归一化均值
    步法灵活度  = 最深膝关节弯曲程度（角度越小越好）
    躯干稳定性  = 躯干倾斜标准差的倒数映射
    击球精准度  = 右肘在击球区间(100-160°)帧占比
    动作一致性  = 所有角度标准差均值的倒数映射
    身体协调性  = 左右对应关节角速度的对称比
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

    # 手臂爆发力
    elbow_range = in_range_ratio("right_elbow", 90, 150)
    peak_vel = angular_velocity.get("right_elbow", {}).get("max")
    arm_power = None
    if elbow_range is not None:
        if peak_vel is not None:
            vel_score = min(100.0, round(peak_vel / 3.0, 1))  # 300°/s → 满分
            arm_power = round((elbow_range + vel_score) / 2.0, 1)
        else:
            arm_power = elbow_range

    # 步法灵活度：最深膝弯 90° → 100分，170° → 0分
    knee_vals = angle_series.get("right_knee", []) + angle_series.get("left_knee", [])
    footwork = None
    if knee_vals:
        min_knee = min(knee_vals)
        footwork = round(max(0.0, min(100.0, (170.0 - min_knee) / 80.0 * 100.0)), 1)

    # 躯干稳定性：标准差 0→100，20°以上→0
    torso_s = stats.get("torso_lean")
    core_stability = std_to_score(torso_s["std"] if torso_s else None, max_std=20.0)

    # 击球精准度
    strike_precision = in_range_ratio("right_elbow", 100, 160)

    # 动作一致性：各角度 std 均值 0→100，25°以上→0
    all_stds = [s["std"] for s in stats.values() if s and s.get("std") is not None]
    consistency = std_to_score(
        statistics.mean(all_stds) if all_stds else None, max_std=25.0
    )

    # 身体协调性：左右关节角速度均值的对称比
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


def process_video(
    video_path: str,
    model_name: str = "yolov8n-pose.pt",
    sample_interval: int = 10,
    progress_callback: Optional[Callable[[int, str], None]] = None,
) -> dict:
    """
    对视频按 sample_interval 帧间隔采样：
      1. 用 model.track() 追踪所有人，按 person_id 分别收集帧数据
      2. 选出现帧数最多（同帧数取边界框最大）的人作为主分析目标
      3. 基于主目标数据聚合角度统计、角速度、关键帧、代理指标

    Returns:
        结构化统计字典，供 llm_analyzer 格式化成 Prompt
    """
    path = Path(video_path)
    if not path.exists():
        raise FileNotFoundError(f"视频文件不存在: {video_path}")

    def report(pct, msg):
        if progress_callback:
            progress_callback(pct, msg)

    report(2, "加载姿态识别模型...")
    model = _get_model(model_name)

    # 重置追踪器，避免上一个视频的 ID 状态污染
    try:
        if hasattr(model, "predictor") and model.predictor is not None:
            model.predictor.trackers = None
    except Exception:
        pass

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"无法打开视频: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total_frames / fps

    report(5, f"视频信息：共 {total_frames} 帧，时长 {duration:.1f}s，FPS {fps:.1f}")

    # person_id → [{frame_id, timestamp, angles, conf_avg, bbox_area}]
    person_frames: dict[int, list] = {}
    person_counts: list[int] = []
    _synthetic_counter = 0  # 追踪 ID 缺失时的回退计数器

    frame_idx = 0
    sampled = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        if frame_idx % sample_interval == 0:
            # 优先使用追踪模式；失败时降级为普通检测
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

                    # 获取追踪 ID，无 ID 时分配合成 ID（无法跨帧追踪，但不影响聚合）
                    if has_ids:
                        person_id = int(result.boxes.id[i].item())
                    else:
                        person_id = _synthetic_counter
                        _synthetic_counter += 1

                    bbox_area = 0.0
                    if has_boxes and i < len(result.boxes.xyxy):
                        bbox_area = _bbox_area(result.boxes.xyxy[i].cpu().numpy())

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
                    })

            person_counts.append(n_persons)
            sampled += 1

            if total_frames > 0:
                pct = 5 + int((frame_idx / total_frames) * 60)
                report(pct, f"提取骨骼数据（已追踪 {len(person_frames)} 人）... {frame_idx}/{total_frames} 帧")

        frame_idx += 1

    cap.release()
    report(67, "聚合角度统计数据...")

    if not person_frames:
        return {
            "total_frames": total_frames, "sampled_frames": sampled,
            "duration_seconds": round(duration, 1), "fps": round(fps, 1),
            "detected_persons_avg": 0.0, "tracked_persons": 0,
            "analyzed_person_id": None,
            "angle_stats": {}, "angular_velocity": {},
            "symmetry_score": 50.0, "keyframes": [], "proxies": {},
        }

    # 主目标选择：出现帧数最多；帧数相同时取边界框均值最大的人
    main_id = max(
        person_frames,
        key=lambda pid: (
            len(person_frames[pid]),
            statistics.mean(f["bbox_area"] for f in person_frames[pid]),
        ),
    )
    main_frames = sorted(person_frames[main_id], key=lambda f: f["frame_id"])
    report(68, f"主目标 ID={main_id}，共追踪到 {len(main_frames)} 帧有效数据")

    # 从主目标构建角度序列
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

    report(70, "骨骼数据提取完成，准备 AI 分析...")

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
    }
