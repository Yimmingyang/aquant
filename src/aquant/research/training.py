from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from aquant.research.signal_store import ResearchStore


FEATURE_NAMES = (
    "momentum_5",
    "momentum_10",
    "momentum_20",
    "breakout_distance",
    "volume_ratio",
    "ma20_gap",
    "ma60_gap",
    "ma20_slope",
    "ma60_slope",
    "trend_quality",
    "annualized_volatility",
    "drawdown_loss",
    "stop_distance",
    "liquidity_risk",
)


def _training_rows(store: ResearchStore, horizon_days: int) -> list[tuple[list[float], float]]:
    rows: list[tuple[list[float], float]] = []
    for signal in store.list_signal_snapshots(limit=2000):
        outcome = next((item for item in signal["outcomes"] if item["horizon_days"] == horizon_days), None)
        if outcome is None or outcome["future_return"] is None:
            continue
        features = signal.get("features") or {}
        vector = [float(features.get(name, 0.0) or 0.0) for name in FEATURE_NAMES]
        if not all(np.isfinite(vector)):
            continue
        target = float(outcome["future_return"])
        if np.isfinite(target):
            rows.append((vector, target))
    return rows


def train_candidate_model(
    store: ResearchStore,
    *,
    horizon_days: int = 5,
    min_samples: int = 200,
    output_path: str | Path = "data/models/a_share_candidate.json",
) -> dict[str, Any]:
    """Train an offline candidate only; it is never promoted automatically."""
    rows = _training_rows(store, horizon_days)
    if len(rows) < min_samples:
        return {
            "status": "insufficient_data",
            "sample_count": len(rows),
            "required_samples": min_samples,
            "horizon_days": horizon_days,
        }

    x = np.asarray([row[0] for row in rows], dtype=float)
    y = np.asarray([row[1] for row in rows], dtype=float)
    mean = x.mean(axis=0)
    scale = x.std(axis=0)
    scale[scale < 1e-9] = 1.0
    x_scaled = (x - mean) / scale
    design = np.column_stack([np.ones(len(x_scaled)), x_scaled])
    ridge = np.eye(design.shape[1]) * 1.0
    ridge[0, 0] = 0.0
    coefficients = np.linalg.solve(design.T @ design + ridge, design.T @ y)
    predictions = design @ coefficients
    mse = float(np.mean((predictions - y) ** 2))
    direction_accuracy = float(np.mean((predictions >= 0) == (y >= 0)))
    payload = {
        "model_status": "candidate",
        "model_type": "ridge_return_v1",
        "horizon_days": horizon_days,
        "feature_names": list(FEATURE_NAMES),
        "feature_mean": mean.tolist(),
        "feature_scale": scale.tolist(),
        "coefficients": coefficients.tolist(),
        "sample_count": len(rows),
        "metrics": {"mse": mse, "direction_accuracy": direction_accuracy},
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "promotion_status": "pending_review",
    }
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "candidate_ready", "sample_count": len(rows), "metrics": payload["metrics"], "path": str(path)}


def model_status(path: str | Path = "data/models/a_share_candidate.json") -> dict[str, Any]:
    candidate = Path(path)
    if not candidate.exists():
        return {"status": "not_trained", "sample_count": 0}
    return json.loads(candidate.read_text(encoding="utf-8"))
