# Adapted from axjing/stockaskill; Apache-2.0; see accompanying license and modifications.
from typing import List
import numpy as np

def equal_weights(n: int) -> List[float]:
    """Equal weight allocation."""
    if n <= 0:
        return []
    return [1.0 / n] * n

def signal_weighted(
    scores: List[float],
    min_weight: float = 0.02,
    max_weight: float = 0.30,
) -> List[float]:
    """Weight assets proportional to strategy scores.

    Args:
        scores: List of scores (0-100).
        min_weight: Minimum weight.
        max_weight: Maximum weight.

    Returns:
        Weight list summing to 1.
    """
    if not scores:
        return []
    # Use softmax-like weighting
    scores_arr = np.array(scores, dtype=float)
    # Shift to positive
    scores_arr = np.maximum(scores_arr, 0)
    total = scores_arr.sum()
    if total <= 0:
        return equal_weights(len(scores))

    weights = scores_arr / total
    # Clip
    weights = np.clip(weights, min_weight, max_weight)
    weights = weights / weights.sum()
    return weights.tolist()
