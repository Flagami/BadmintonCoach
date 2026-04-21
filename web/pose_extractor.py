# -*- coding: utf-8 -*-
"""
视频关键点提取模块
使用 YOLOv8-pose 对视频帧采样，聚合骨骼角度统计数据供 LLM 分析。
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
    "left_eye": 1, "right_eye": 2,
    "left_ear": 3, "right_ear": 4,
    "left_shoulder": 5, "right_shoulder": 6,
    "left_elbow": 7, "right_elbow": 8,
    "left_wrist": 9, "right_wrist": 10,
    "left_hip": 11, "right_hip": 12,
    "left_knee": 13, "right_knee": 14,
    "left_ankle": 15, "right_ankle": 16,
}

_model_cache: dict = {}


def _get_model(model_name: str = "yolov8n-pose.pt") -> "YOLO":
    if model_name not in _model_cache:
        _model_cache[model_name] = YOLO(model_name)
    return _model_cache[model_name]


def _calc_angle(p1: np.ndarray, p2: np.ndarray, p3: np.ndarray) -> float:
    """计算 p1-p2-p3 三点的夹角（以 p2 为顶点），返回度数。"""
    v1 = p1 - p2
    v2 = p3 - p2
    norm = np.linalg.norm(v1) * np.linalg.norm(v2)
    if norm < 1e-6:
        return 0.0
    cos_a = np.dot(v1, v2) / norm
    return float(np.degrees(np.arccos(np.clip(cos_a, -1.0, 1.0))))


def _extract_angles(kp: np.ndarray, conf: np.ndarray) -> dict:
    """
    从单人 17 关键点提取关键角度。
    只有参与关节置信度均 > 0.5 才计算，否则返回 None。
    """
    def pts(*names):
        indices = [KP[n] for n in names]
        if all(conf[i] > 0.5 for i in indices):
            return [kp[i] for i in indices]
        return None

    angles = {}

    # 右肘（右肩-右肘-右腕）
    p = pts("right_shoulder", "right_elbow", "right_wrist")
    if p:
        angles["right_elbow"] = _calc_angle(*p)

    # 左肘（左肩-左肘-左腕）
    p = pts("left_shoulder", "left_elbow", "left_wrist")
    if p:
        angles["left_elbow"] = _calc_angle(*p)

    # 右膝（右髋-右膝-右踝）
    p = pts("right_hip", "right_knee", "right_ankle")
    if p:
        angles["right_knee"] = _calc_angle(*p)

    # 左膝（左髋-左膝-左踝）
    p = pts("left_hip", "left_knee", "left_ankle")
    if p:
        angles["left_knee"] = _calc_angle(*p)

    # 躯干倾斜角（肩中点-髋中点方向与竖直方向的夹角）
    ls_i, rs_i = KP["left_shoulder"], KP["right_shoulder"]
    lh_i, rh_i = KP["left_hip"], KP["right_hip"]
    if all(conf[i] > 0.5 for i in [ls_i, rs_i, lh_i, rh_i]):
        shoulder_mid = (kp[ls_i] + kp[rs_i]) / 2
        hip_mid = (kp[lh_i] + kp[rh_i]) / 2
        torso_vec = shoulder_mid - hip_mid
        vertical = np.array([0.0, -1.0])
        norm = np.linalg.norm(torso_vec)
        if norm > 1e-6:
            torso_vec_n = torso_vec / norm
            cos_a = np.dot(torso_vec_n, vertical)
            lean = float(np.degrees(np.arccos(np.clip(cos_a, -1.0, 1.0))))
            # 正负号：向右倾为正
            if torso_vec[0] > 0:
                lean = -lean
            angles["torso_lean"] = lean

    return angles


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
    """
    计算左右对称分（0-100）。
    比较同名角度（elbow/knee）的左右差异，差异越小分数越高。
    """
    pairs = [
        ("left_elbow", "right_elbow"),
        ("left_knee", "right_knee"),
    ]
    diffs = []
    for left_key, right_key in pairs:
        l_vals = angle_series.get(left_key, [])
        r_vals = angle_series.get(right_key, [])
        if l_vals and r_vals:
            l_avg = statistics.mean(l_vals)
            r_avg = statistics.mean(r_vals)
            diffs.append(abs(l_avg - r_avg))

    if not diffs:
        return 50.0
    avg_diff = statistics.mean(diffs)
    # 差异 0° → 100分，差异 ≥ 45° → 0分
    score = max(0.0, 100.0 - (avg_diff / 45.0) * 100.0)
    return round(score, 1)


def process_video(
    video_path: str,
    model_name: str = "yolov8n-pose.pt",
    sample_interval: int = 10,
    progress_callback: Optional[Callable[[int, str], None]] = None,
) -> dict:
    """
    对视频按 sample_interval 帧间隔采样，提取骨骼关键点并聚合角度统计。

    Args:
        video_path: 视频文件路径
        model_name: YOLO 模型名称
        sample_interval: 每隔多少帧采样一次
        progress_callback: (percent 0-100, message) 回调

    Returns:
        结构化统计字典，可直接序列化为 LLM prompt
    """
    path = Path(video_path)
    if not path.exists():
        raise FileNotFoundError(f"视频文件不存在: {video_path}")

    def report(pct, msg):
        if progress_callback:
            progress_callback(pct, msg)

    report(2, "加载姿态识别模型...")
    model = _get_model(model_name)

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"无法打开视频: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total_frames / fps

    report(5, f"视频信息：共 {total_frames} 帧，时长 {duration:.1f}s，FPS {fps:.1f}")

    # 按角度名称收集每帧值
    angle_series: dict[str, list] = {
        "right_elbow": [], "left_elbow": [],
        "right_knee": [], "left_knee": [],
        "torso_lean": [],
    }
    person_counts: list[int] = []
    frame_records: list[dict] = []  # 记录每个采样帧（用于挑关键帧）

    frame_idx = 0
    sampled = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        if frame_idx % sample_interval == 0:
            results = model(frame, conf=0.25, verbose=False)
            frame_angles_all = []
            n_persons = 0

            for result in results:
                if result.keypoints is None or result.keypoints.data is None:
                    continue
                for kp_data in result.keypoints.data:
                    kp = kp_data[:, :2].cpu().numpy()
                    conf = kp_data[:, 2].cpu().numpy()
                    ang = _extract_angles(kp, conf)
                    if ang:
                        n_persons += 1
                        frame_angles_all.append(ang)
                        for k, v in ang.items():
                            if k in angle_series:
                                angle_series[k].append(v)

            person_counts.append(n_persons)

            if frame_angles_all:
                # 取第一个人的角度作为帧记录
                frame_records.append({
                    "frame_id": frame_idx,
                    "timestamp": round(frame_idx / fps, 2),
                    "angles": frame_angles_all[0],
                })

            sampled += 1
            if total_frames > 0:
                pct = 5 + int((frame_idx / total_frames) * 60)
                report(pct, f"提取骨骼数据... {frame_idx}/{total_frames} 帧")

        frame_idx += 1

    cap.release()
    report(67, "聚合角度统计数据...")

    # 聚合统计
    stats = {}
    for key, vals in angle_series.items():
        stats[key] = _angle_stats(vals)

    symmetry = _symmetry_score(angle_series)
    persons_avg = round(statistics.mean(person_counts), 1) if person_counts else 0.0

    # 挑选"最丰富"的 5 帧：angle 数量最多（即有效关键点最多）的帧
    frame_records.sort(key=lambda r: len(r["angles"]), reverse=True)
    keyframes = frame_records[:5]
    keyframes.sort(key=lambda r: r["frame_id"])

    report(70, "骨骼数据提取完成，准备 AI 分析...")

    return {
        "total_frames": total_frames,
        "sampled_frames": sampled,
        "duration_seconds": round(duration, 1),
        "fps": round(fps, 1),
        "detected_persons_avg": persons_avg,
        "angle_stats": stats,
        "symmetry_score": symmetry,
        "keyframes": keyframes,
    }
