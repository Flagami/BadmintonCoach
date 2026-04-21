[English](README.md)

# BadmintonCoach — AI 羽毛球动作分析系统

> 上传一段对打视频，几秒钟后收到专属教练报告。

BadmintonCoach 使用 **YOLOv8-pose** 从羽毛球视频中提取骨骼关键点，将结构化的生物力学数据发送给 LLM，生成一份中英双语的六维表现报告——附带可保存分享的雷达图战绩卡。

---

## 功能特色

### 基于骨骼的动作分析
无需穿戴设备。系统对视频按固定间隔采样，通过多人追踪锁定主目标，在整段视频中提取五个关节角度（左/右肘、左/右膝、躯干倾斜）。每个角度都会统计均值、范围和标准差，让教练反馈有真实运动数据支撑，而不是某一帧的孤立快照。

### 六维雷达图战绩卡
每次分析都会输出六个运动维度的评分：

| 维度 | 评估内容 |
|------|---------|
| **手臂爆发力** | 肘关节伸展幅度 × 峰值角速度 |
| **步法灵活度** | 膝关节弯曲深度与重心转移 |
| **躯干稳定性** | 整段挥拍过程中躯干倾斜的稳定程度 |
| **击球精准度** | 击球瞬间肘关节角度达标率 |
| **身体协调性** | 左右关节角速度对称比 |
| **动作一致性** | 多帧间运动模式的标准差 |

雷达图以深色卡片呈现，顶部显示综合评分。一键导出独立 PNG——随手发群聊或存入训练日志。

### 幽默双语教练点评
LLM 以"毒舌脱口秀教练"的口吻输出点评：直接、有趣、实用。每份报告同时提供**中文和英文**版本，无需重新分析即可一键切换语言。优点、问题、建议均以短列表呈现，重点不会被大段文字淹没。

### 运动员头像快照
系统自动挑选主目标出现最完整、体型最大的帧，裁剪带留白的人像，以圆形头像形式展示在雷达卡顶部。头像同步内嵌到 PNG 导出中，让战报更有代入感。

### 兼容任意 OpenAI 接口
将 `.env` 指向任意 OpenAI 兼容端点即可切换，无需改动代码。已验证 GPT-4o、DeepSeek 及本地 Ollama 模型。

---

## 页面截图

<!-- 在此处添加 UI 截图 -->
<!-- 建议：拖入导出的雷达图 PNG，或完整页面的结果视图截图 -->

![BadmintonCoach UI](web/docs/screenshot.png)

---

## 快速开始

### 环境要求

- Python 3.10+
- [uv](https://github.com/astral-sh/uv) 包管理器

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### 安装并启动

```bash
git clone https://github.com/Flagami/BadmintonCoach.git
cd BadmintonCoach

# 安装所有依赖（uv 自动创建虚拟环境）
uv sync

# 配置 LLM
cp .env.example .env
# 编辑 .env，填入 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL

# 启动服务
uv run badminton-analysis

# 浏览器访问
# http://localhost:8000
```

### GPU 加速（可选）

默认使用 CPU 推理，开箱即用。如需 CUDA 加速，取消 `pyproject.toml` 中 `[tool.uv]` 覆盖段的注释后重新 sync：

```bash
uv sync
```

---

## LLM 配置

支持任意 OpenAI 兼容接口，通过 `.env` 切换，无需改代码：

```bash
# OpenAI（默认）
LLM_API_KEY=sk-...
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o

# DeepSeek
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat

# 本地 Ollama
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen2.5:7b
LLM_API_KEY=ollama
```

---

## 项目结构

```
web/
├── app.py              # FastAPI 后端——视频上传、任务轮询、结果返回
├── pose_extractor.py   # YOLOv8-pose 骨骼提取 + 关节角度聚合
├── llm_analyzer.py     # LLM 调用层——构建 Prompt 并解析 JSON 结果
└── static/
    └── index.html      # 单页前端——拖拽上传、雷达图、PNG 导出
pyproject.toml          # 项目元信息与依赖声明
uv.lock                 # 锁定依赖版本
.env.example            # LLM 配置模板
```

---

## 分析流程

```
视频上传
  → YOLOv8-pose 按帧采样，提取每人 17 个 COCO 关键点
  → 多人追踪选定主目标
  → 每采样帧计算 5 个关节角度，聚合为统计数据
  → 计算角速度、对称分及六维参考分
  → 结构化 Prompt 发送至 LLM（任意 OpenAI 兼容模型）
  → LLM 返回中英双语六维评分 + 教练点评
  → 前端渲染雷达图 + 运动员头像 + 教练报告
  → 一键导出雷达卡 PNG
```

---

## 作者

Zmore
