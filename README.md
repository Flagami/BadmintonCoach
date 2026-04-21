[中文版](README.zh.md)

# BadmintonCoach — AI-Powered Badminton Motion Analyzer

> Upload a rally clip. Get a personalized coach report in seconds.

BadmintonCoach uses **YOLOv8-pose** to extract skeleton keypoints from any badminton video, then passes structured biomechanical data to an LLM that writes a bilingual six-dimension performance report — complete with a radar chart you can save as a PNG and share.

---

## Features

### Skeleton-Based Motion Analysis
No wearables required. The system samples your video at regular intervals, locks onto the primary subject via multi-person tracking, and extracts five joint angles (left/right elbow, left/right knee, torso lean) across the entire clip. Statistics like average, range, and standard deviation are computed per frame batch so the coaching feedback is grounded in real movement data, not a single snapshot.

### Six-Dimension Radar Chart
Every analysis produces scores across six athletic dimensions:

| Dimension | What it measures |
|-----------|-----------------|
| **Arm Power** | Elbow extension range × peak angular velocity |
| **Footwork Agility** | Depth of knee bend and centre-of-gravity transfer |
| **Core Stability** | Consistency of torso lean throughout the rally |
| **Strike Precision** | Elbow angle compliance at the moment of impact |
| **Body Coordination** | Left/right joint angular velocity symmetry |
| **Motion Consistency** | Standard deviation of movement patterns across frames |

The radar chart is rendered on a dark card with an overall score headline. One click exports it as a standalone PNG — ready to post in a group chat or training log.

### Witty Bilingual Coach Report
The LLM writes commentary in the voice of a stand-up-coach: direct, a little irreverent, genuinely useful. Every report ships in both **Chinese and English** and switches instantly without re-running the analysis. Strengths, issues, and actionable tips are each broken out as a short list so nothing gets buried in a wall of text.

### Player Snapshot Avatar
The system automatically picks the frame where the subject appears largest and most complete, crops a portrait with padding, and displays it as a circular avatar at the top of the radar card. The avatar is embedded in the PNG export, making the report feel personal rather than generic.

### Any OpenAI-Compatible LLM
Point `.env` at any OpenAI-compatible endpoint — no code changes needed. Tested with GPT-4o, DeepSeek, and local Ollama models.

---

## Screenshot

<!-- Add a UI screenshot here -->
<!-- Suggested: drag the exported radar card PNG, or a full-page screenshot of the results view -->

![BadmintonCoach UI](web/docs/screenshot.png)

---

## Quick Start

### Prerequisites

- Python 3.10+
- [uv](https://github.com/astral-sh/uv) package manager

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### Install and Run

```bash
git clone https://github.com/Flagami/BadmintonCoach.git
cd BadmintonCoach

# Install all dependencies (uv creates a virtual environment automatically)
uv sync

# Configure LLM
cp .env.example .env
# Edit .env — set LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

# Start the service
uv run badminton-analysis

# Open in browser
# http://localhost:8000
```

### GPU Acceleration (optional)

CPU inference works out of the box. To enable CUDA, uncomment the `[tool.uv]` override section in `pyproject.toml` and re-sync:

```bash
uv sync
```

---

## LLM Configuration

Supports any OpenAI-compatible endpoint — switch via `.env` with no code changes:

```bash
# OpenAI (default)
LLM_API_KEY=sk-...
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o

# DeepSeek
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat

# Local Ollama
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen2.5:7b
LLM_API_KEY=ollama
```

---

## Project Structure

```
web/
├── app.py              # FastAPI backend — upload, task polling, result delivery
├── pose_extractor.py   # YOLOv8-pose skeleton extraction + angle aggregation
├── llm_analyzer.py     # LLM call layer — prompt builder and JSON parser
└── static/
    └── index.html      # Single-page frontend — drag-and-drop, radar chart, PNG export
pyproject.toml          # Project metadata and dependency declarations
uv.lock                 # Locked dependency versions
.env.example            # LLM configuration template
```

---

## Analysis Pipeline

```
Video upload
  → YOLOv8-pose samples frames, extracts 17 COCO keypoints per person
  → Multi-person tracking selects the primary subject
  → 5 joint angles computed per sampled frame, aggregated into statistics
  → Angular velocity, symmetry score, and proxy dimension scores calculated
  → Structured prompt sent to LLM (any OpenAI-compatible model)
  → LLM returns bilingual six-dimension scores + coach commentary
  → Frontend renders radar chart + player avatar + coach report
  → One-click PNG export of the radar card
```

---

## Author

Zmore
