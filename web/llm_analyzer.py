# -*- coding: utf-8 -*-
"""
LLM analysis layer.
Formats skeleton angle statistics into a prompt, calls the LLM, and returns a
structured analysis result. Supports any OpenAI-compatible API (configured via .env).
"""

import os
import json
import logging
import re
from typing import Optional
from dotenv import load_dotenv

logger = logging.getLogger("llm_analyzer")

try:
    from openai import AsyncOpenAI
except ImportError as e:
    raise RuntimeError("openai SDK required: pip install openai") from e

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
            "LLM_API_KEY not configured — copy .env.example to .env and set your API key"
        )
    return AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=90.0)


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
        "你是一位既专业又毒舌的羽毛球教练AI，说话风格像体育解说员串了脱口秀——能用一句玩笑让人记住问题，也能用一句肯定让人燃起斗志。请根据以下运动员骨骼关键点统计数据进行动作分析。",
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

    # Angular velocity — reflects the explosiveness and fluidity of movements
    if ang_vel:
        lines += ["", "【角速度统计（°/秒，反映动作爆发性与流畅性）】"]
        for key, label in _VEL_LABELS.items():
            v = ang_vel.get(key)
            if v:
                lines.append(
                    f"- {label}角速度: 均值 {v['mean']}°/s / 峰值 {v['max']}°/s"
                )

    # Dimension reference scores — algorithm-precomputed objective anchors provided for LLM calibration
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

    # Keyframes — annotated by motion type; more informative than the original "most complete data" label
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
                f"- 视频第 {ts}s 处 {label_str}: {ang_str or '无有效数据'}"
            )

    lines += [
        "",
        "[Output constraints — strictly enforced]",
        "- Never mention frame numbers, frame IDs, or the word 'frame' in any field; users have no way to locate a frame.",
        "- To reference a specific moment, use the timestamp in seconds only (e.g. 'around 12s into the video').",
        "- Prefer describing movement patterns over single-snapshot observations whenever possible.",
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
        '  "summary_zh": "<中文整体点评，150-250字。像脱口秀教练一样说话：用一两个接地气的比喻或玩笑点出最突出的问题，再用一句鼓励收尾。禁止使用"总体来说""综合评估"等官方套话，要让人读完想笑又想继续练>",',
        '  "summary_en": "<English overall commentary, 150-250 words. Write like a witty coach doing stand-up: use a vivid metaphor or playful jab to call out the biggest issue, then close with genuine encouragement. Avoid stiff phrases like \'overall performance\' or \'in summary\'. Make it fun to read>",',
        '  "strengths_zh":   ["<中文优点1>", "<中文优点2>", "<中文优点3>"],',
        '  "strengths_en":   ["<English strength 1>", "<English strength 2>", "<English strength 3>"],',
        '  "issues_zh":      ["<中文问题1>", "<中文问题2>", "<中文问题3>"],',
        '  "issues_en":      ["<English issue 1>", "<English issue 2>", "<English issue 3>"],',
        '  "suggestions_zh": ["<中文针对性建议1>", "<中文针对性建议2>", "<中文针对性建议3>"],',
        '  "suggestions_en": ["<English actionable tip 1>", "<English actionable tip 2>", "<English actionable tip 3>"]',
        "}",
    ]

    return "\n".join(lines)


def _parse_response(text: str) -> dict:
    """Extract JSON from LLM response text, tolerating markdown code-block wrappers and similar."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]+\}", text)
        if match:
            return json.loads(match.group())
        raise ValueError(f"LLM response is not valid JSON: {text[:300]}")


async def analyze(pose_stats: dict) -> dict:
    """
    Call the LLM to analyze skeleton statistics and return a bilingual structured result.

    Returns:
        {
          overall_score: int,
          dimensions: {arm_power, footwork, core_stability,
                       strike_precision, coordination, consistency},
          summary_zh: str, summary_en: str,
          strengths_zh: list[str], strengths_en: list[str],
          issues_zh: list[str], issues_en: list[str],
          suggestions_zh: list[str], suggestions_en: list[str],
        }
    """
    client = _get_client()
    model  = os.getenv("LLM_MODEL", "gpt-4o")
    prompt = _build_prompt(pose_stats)

    logger.info("=" * 60)
    logger.info("[LLM] Model: %s  |  Prompt length: %d chars", model, len(prompt))
    logger.info("[LLM] ── PROMPT ──────────────────────────────────────────")
    for line in prompt.splitlines():
        logger.info("[LLM] %s", line)
    logger.info("[LLM] ── END PROMPT ──────────────────────────────────────")

    # Prefer json_object response format (more reliable); fall back if unsupported
    try:
        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.3,
        )
    except Exception as e:
        logger.warning("[LLM] json_object format failed (%s), retrying without it", e)
        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )

    raw    = response.choices[0].message.content or ""
    usage  = response.usage
    logger.info("[LLM] ── RESPONSE ─────────────────────────────────────────")
    for line in raw.splitlines():
        logger.info("[LLM] %s", line)
    logger.info(
        "[LLM] ── END RESPONSE  (tokens: prompt=%s completion=%s total=%s) ──",
        usage.prompt_tokens if usage else "?",
        usage.completion_tokens if usage else "?",
        usage.total_tokens if usage else "?",
    )
    logger.info("=" * 60)

    result = _parse_response(raw)

    result.setdefault("overall_score", 60)
    result.setdefault("dimensions", {})
    dims = result["dimensions"]
    for key in ("arm_power", "footwork", "core_stability",
                "strike_precision", "coordination", "consistency"):
        dims.setdefault(key, 60)
    result.setdefault("summary_zh", "分析完成。")
    result.setdefault("summary_en", "Analysis complete.")
    result.setdefault("strengths_zh", [])
    result.setdefault("strengths_en", [])
    result.setdefault("issues_zh", [])
    result.setdefault("issues_en", [])
    result.setdefault("suggestions_zh", [])
    result.setdefault("suggestions_en", [])

    return result
