# -*- coding: utf-8 -*-
"""
LLM 分析层
将骨骼角度统计数据格式化为提示词，调用 LLM 返回结构化分析结果。
支持任意 OpenAI 兼容格式的 API（通过 .env 配置）。
"""

import os
import json
import re
from typing import Optional
from dotenv import load_dotenv

try:
    from openai import AsyncOpenAI
except ImportError as e:
    raise RuntimeError("需要安装 openai SDK：pip install openai") from e

load_dotenv()

ANGLE_OPTIMAL = {
    "right_elbow": (90, 150),
    "left_elbow":  (90, 150),
    "right_knee":  (120, 170),
    "left_knee":   (120, 170),
    "torso_lean":  (-15, 15),
}

ANGLE_LABELS = {
    "right_elbow": "右肘角度",
    "left_elbow":  "左肘角度",
    "right_knee":  "右膝角度",
    "left_knee":   "左膝角度",
    "torso_lean":  "躯干倾斜",
}

_VEL_LABELS = {
    "right_elbow": "右肘",
    "left_elbow":  "左肘",
    "right_knee":  "右膝",
    "left_knee":   "左膝",
    "torso_lean":  "躯干",
}

_PROXY_LABELS = {
    "arm_power":        "手臂爆发力",
    "footwork":         "步法灵活度",
    "core_stability":   "躯干稳定性",
    "strike_precision": "击球精准度",
    "consistency":      "动作一致性",
    "coordination":     "身体协调性",
}

_PROXY_EXPLAIN = {
    "arm_power":        "右肘在最优区间占比 × 峰值角速度归一化",
    "footwork":         "最深膝关节弯曲程度",
    "core_stability":   "躯干倾斜标准差倒数映射",
    "strike_precision": "击球区间右肘角度达标率",
    "consistency":      "各角度标准差均值倒数映射",
    "coordination":     "左右关节角速度对称比",
}


def _get_client() -> AsyncOpenAI:
    api_key = os.getenv("LLM_API_KEY", "")
    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    if not api_key:
        raise ValueError(
            "未配置 LLM_API_KEY，请复制 .env 为 .env 并填写 API 密钥"
        )
    return AsyncOpenAI(api_key=api_key, base_url=base_url)


def _build_prompt(pose_stats: dict) -> str:
    duration     = pose_stats.get("duration_seconds", 0)
    sampled      = pose_stats.get("sampled_frames", 0)
    persons_avg  = pose_stats.get("detected_persons_avg", 0)
    tracked      = pose_stats.get("tracked_persons", 1)
    analyzed_id  = pose_stats.get("analyzed_person_id")
    symmetry     = pose_stats.get("symmetry_score", 50)
    angle_stats  = pose_stats.get("angle_stats", {})
    ang_vel      = pose_stats.get("angular_velocity", {})
    keyframes    = pose_stats.get("keyframes", [])
    proxies      = pose_stats.get("proxies", {})

    lines = [
        "你是一位专业的羽毛球技术教练AI，请根据以下运动员骨骼关键点统计数据进行动作分析。",
        "",
        "【视频概况】",
        f"- 采样帧数: {sampled} 帧 / 视频时长: {duration} 秒",
        f"- 视频中共检测到 {tracked} 人，本次分析对象为出现帧数最多的主目标（追踪ID={analyzed_id}）",
        f"- 平均每帧检测到人数: {persons_avg} 人",
        "",
        "【关键角度统计（平均值 / 最小值 / 最大值 / 标准差）】",
    ]

    for key, label in ANGLE_LABELS.items():
        s = angle_stats.get(key)
        optimal = ANGLE_OPTIMAL[key]
        opt_str = f"{optimal[0]}~{optimal[1]}°"
        if s:
            lines.append(
                f"- {label}: {s['avg']}° / {s['min']}° / {s['max']}° / ±{s['std']}°  "
                f"[最佳范围: {opt_str}]"
            )
        else:
            lines.append(f"- {label}: 数据不足（关键点置信度低）  [最佳范围: {opt_str}]")

    lines.append(f"- 左右身体对称分: {symmetry}/100（100为完美对称）")

    # 角速度——反映动作的爆发性与流畅程度
    if ang_vel:
        lines += ["", "【角速度统计（°/秒，反映动作爆发性与流畅性）】"]
        for key, label in _VEL_LABELS.items():
            v = ang_vel.get(key)
            if v:
                lines.append(
                    f"- {label}角速度: 均值 {v['mean']}°/s / 峰值 {v['max']}°/s"
                )

    # 维度参考分——算法预计算的客观锚点，提供给 LLM 校准用
    valid_proxies = {k: v for k, v in proxies.items() if v is not None}
    if valid_proxies:
        lines += [
            "",
            "【维度参考分（基于客观指标的算法估算，供评分校准参考）】",
        ]
        for key, label in _PROXY_LABELS.items():
            v = valid_proxies.get(key)
            if v is not None:
                explain = _PROXY_EXPLAIN.get(key, "")
                lines.append(f"- {label}参考分: {v}/100  （{explain}）")
        lines.append("（参考分偏差 ±15 分属正常范围，请结合整体数据综合评判，不要直接照抄）")

    # 关键帧——按动作类型标注，比原先"数据最完整"更有参考价值
    if keyframes:
        lines += ["", "【关键帧详情（按动作类型标注）】"]
        for kf in keyframes:
            ts    = kf.get("timestamp", 0)
            label = kf.get("label", "")
            angs  = kf.get("angles", {})
            ang_str = "  ".join(
                f"{ANGLE_LABELS.get(k, k)}: {v:.0f}°"
                for k, v in angs.items()
            )
            label_str = f"[{label}] " if label else ""
            lines.append(
                f"- 第 {kf['frame_id']} 帧（{ts}s）{label_str}: {ang_str or '无有效数据'}"
            )

    lines += [
        "",
        "请**只返回**以下 JSON，不要包含任何额外文字、markdown 代码块或解释：",
        "{",
        '  "overall_score": <综合评分 0-100，整数>,',
        '  "dimensions": {',
        '    "arm_power":        <手臂爆发力 0-100>,',
        '    "footwork":         <步法灵活度 0-100>,',
        '    "core_stability":   <躯干稳定性 0-100>,',
        '    "strike_precision": <击球精准度 0-100>,',
        '    "coordination":     <身体协调性 0-100>,',
        '    "consistency":      <动作一致性 0-100>',
        '  },',
        '  "summary": "<整体分析，150-250字，口语化，指出亮点和不足>",',
        '  "strengths":   ["<优点1>", "<优点2>", "<优点3>"],',
        '  "issues":      ["<问题1>", "<问题2>", "<问题3>"],',
        '  "suggestions": ["<针对性建议1>", "<针对性建议2>", "<针对性建议3>"]',
        "}",
    ]

    return "\n".join(lines)


def _parse_response(text: str) -> dict:
    """从 LLM 返回文本中提取 JSON，容错处理 markdown 包裹等情况。"""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]+\}", text)
        if match:
            return json.loads(match.group())
        raise ValueError(f"LLM 返回内容无法解析为 JSON：{text[:300]}")


async def analyze(pose_stats: dict) -> dict:
    """
    调用 LLM 分析骨骼统计数据，返回结构化分析结果。

    Returns:
        {
          overall_score: int,
          dimensions: {arm_power, footwork, core_stability,
                       strike_precision, coordination, consistency},
          summary: str,
          strengths: list[str],
          issues: list[str],
          suggestions: list[str],
        }
    """
    client = _get_client()
    model  = os.getenv("LLM_MODEL", "gpt-4o")
    prompt = _build_prompt(pose_stats)

    # 优先用 json_object 模式（更稳定），不支持时降级
    try:
        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.3,
        )
    except Exception:
        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )

    raw    = response.choices[0].message.content or ""
    result = _parse_response(raw)

    result.setdefault("overall_score", 60)
    result.setdefault("dimensions", {})
    dims = result["dimensions"]
    for key in ("arm_power", "footwork", "core_stability",
                "strike_precision", "coordination", "consistency"):
        dims.setdefault(key, 60)
    result.setdefault("summary", "分析完成。")
    result.setdefault("strengths", [])
    result.setdefault("issues", [])
    result.setdefault("suggestions", [])

    return result
