# 羽毛球动作智能分析系统

上传羽毛球视频，AI 自动提取骨骼关键点，调用 LLM 生成六维态势评分和教练建议。

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置 LLM
cp .env.example .env
# 编辑 .env，填入 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL

# 3. 启动
python -m uvicorn web.app:app --host 0.0.0.0 --port 8000

# 4. 浏览器访问
# http://localhost:8000
```

## 项目结构

```
web/
├── app.py              # FastAPI 后端（视频上传、任务轮询、结果返回）
├── pose_extractor.py   # YOLOv8-pose 骨骼提取 + 关节角度聚合
├── llm_analyzer.py     # LLM 调用层，构建 Prompt 并解析 JSON 结果
└── static/
    └── index.html      # 单页前端（拖拽上传、进度条、六维雷达图）
requirements.txt        # 所有依赖
.env.example            # LLM 配置模板
```

## 分析流程

```
视频上传
  → YOLOv8-pose 按帧采样，提取 17 个 COCO 关键点
  → 计算 5 个角度指标（左右肘、左右膝、躯干倾斜）聚合统计
  → 格式化为结构化 Prompt，调用 LLM
  → 返回六维评分 + 教练文字点评
  → 前端渲染雷达图，支持一键保存战绩图
```

## 六个评估维度

| 维度 | 说明 |
|------|------|
| 手臂爆发力 | 肘关节伸展幅度与爆发性 |
| 步法灵活度 | 膝关节弯曲与重心转移 |
| 躯干稳定性 | 躯干倾斜角度的稳定程度 |
| 击球精准度 | 击球瞬间手腕与身体的配合 |
| 身体协调性 | 上下肢联动的整体协调 |
| 动作一致性 | 多帧之间动作的稳定复现 |

## LLM 配置

支持任意 OpenAI 兼容接口，通过 `.env` 切换：

```bash
# OpenAI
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
