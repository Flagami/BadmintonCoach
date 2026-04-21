# CLAUDE.md

This file provides guidance to Claude Code when working with code in this repository.

## Project Overview

Badminton video analysis tool with a web interface. Users upload a video, the system extracts skeleton keypoints via YOLOv8-pose, sends structured angle statistics to an LLM, and returns a six-dimension radar chart plus coaching feedback.

## Architecture

```
web/
├── app.py              # FastAPI — 3 endpoints: POST /api/analyze, GET /api/status/{id}, GET /
├── pose_extractor.py   # YOLOv8-pose video sampling → angle stats dict
├── llm_analyzer.py     # OpenAI-compatible LLM call → structured JSON result
└── static/
    └── index.html      # Vanilla JS single-page app with Chart.js radar chart
requirements.txt        # All dependencies (vision + web + LLM)
.env.example            # LLM_API_KEY / LLM_BASE_URL / LLM_MODEL config template
```

## Data Flow

```
UploadFile → save tmp → pose_extractor.process_video() → angle_stats dict
  → llm_analyzer.analyze(angle_stats) → {overall_score, dimensions{6}, summary, ...}
  → tasks[task_id]["result"] → polled by frontend → rendered as radar chart
```

## LLM Configuration

Configured via `.env` (never commit this file). Three variables:
- `LLM_API_KEY` — required
- `LLM_BASE_URL` — default `https://api.openai.com/v1`; any OpenAI-compatible endpoint works
- `LLM_MODEL` — default `gpt-4o`

## Key Design Decisions

- **No auth**: local tool, single-user, no login needed
- **In-memory task store**: `tasks` dict in `app.py`; sufficient for local use
- **Thread pool for YOLO**: `pose_extractor.process_video` runs in `ThreadPoolExecutor` to avoid blocking the async event loop
- **YOLO model cache**: `_model_cache` in `pose_extractor.py` avoids reloading the model on every request
- **Sample interval**: every 8 frames (configurable); balances coverage vs. speed
- **Confidence threshold**: 0.5 per joint to filter low-quality keypoints before angle calculation

## Running Locally

```bash
uv sync                # installs all deps into .venv, reads uv.lock
cp .env .env   # fill in API key
uv run badminton-analysis   # starts uvicorn on :8000 with --reload
```

## Six Evaluation Dimensions

Returned by LLM as `dimensions` dict (scores 0-100):
- `arm_power` — Arm Power
- `footwork` — Footwork Agility
- `core_stability` — Core Stability
- `strike_precision` — Strike Precision
- `coordination` — Body Coordination
- `consistency` — Motion Consistency

## Angle Metrics Extracted

Five angles aggregated (avg/min/max/std) across sampled frames:
- `right_elbow` / `left_elbow` — shoulder-elbow-wrist, optimal 90-150°
- `right_knee` / `left_knee` — hip-knee-ankle, optimal 120-170°
- `torso_lean` — angle from vertical, optimal -15~15°
- `symmetry_score` — 0-100, derived from left/right angle difference

## No Test Suite

Manual testing workflow:
1. Start server
2. Upload a badminton video
3. Confirm progress polling works (0% → 70% → 100%)
4. Confirm radar chart renders with all 6 dimensions
5. Confirm "📸 Save Card" downloads a PNG
6. Change `.env` model/URL and re-test
