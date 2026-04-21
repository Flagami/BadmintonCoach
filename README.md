[中文版](README.zh.md)

# Badminton Motion Intelligent Analysis System

Upload a badminton video and AI automatically extracts skeleton keypoints, calls an LLM to generate a six-dimension performance score and coaching feedback.

## Quick Start

### Install uv (run once if not already installed)

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### Clone and Launch

```bash
git clone <repo-url>
cd badminton_training

# Install all dependencies (uv automatically creates a virtual environment and locks versions)
uv sync

# Configure LLM
cp .env .env
# Edit .env and fill in LLM_API_KEY / LLM_BASE_URL / LLM_MODEL

# Start the service
uv run badminton-analysis

# Open in browser
# http://localhost:8000
```

### GPU PyTorch (optional)

The CPU version of torch is installed by default. For CUDA acceleration, uncomment the `[tool.uv]` section in `pyproject.toml` and re-sync:

```bash
uv sync
```

## Project Structure

```
web/
├── app.py              # FastAPI backend (video upload, task polling, result delivery)
├── pose_extractor.py   # YOLOv8-pose skeleton extraction + joint angle aggregation
├── llm_analyzer.py     # LLM call layer — builds prompt and parses JSON result
└── static/
    └── index.html      # Single-page frontend (drag-and-drop upload, progress bar, six-dimension radar chart)
pyproject.toml          # Project metadata and dependency declarations
uv.lock                 # Locked dependency versions (committed to repository)
.env.example            # LLM configuration template
```

## Analysis Pipeline

```
Video upload
  → YOLOv8-pose samples frames, extracts 17 COCO keypoints
  → Computes 5 angle metrics (left/right elbow, left/right knee, torso lean) with aggregate stats
  → Formats into a structured prompt and calls the LLM
  → Returns six-dimension scores + coach text feedback
  → Frontend renders radar chart with one-click PNG export
```

## Six Evaluation Dimensions

| Dimension | Description |
|-----------|-------------|
| Arm Power | Elbow extension range and explosiveness |
| Footwork Agility | Knee bend and center-of-gravity transfer |
| Core Stability | Stability of torso lean angle |
| Strike Precision | Wrist and body coordination at the moment of impact |
| Body Coordination | Overall coordination between upper and lower limbs |
| Motion Consistency | Stable reproduction of movement across multiple frames |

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

## Author

Zmore
