from __future__ import annotations

import logging
import os
import time

from aquant.live_api import _bars_frame_from_payload, bars_payload
from aquant.research.jobs import backfill_signal_outcomes
from aquant.research.signal_store import ResearchStore
from aquant.research.training import train_candidate_model


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def _fetch(symbol: str, start: str, end: str):
    return _bars_frame_from_payload(bars_payload(symbol, start, end, "ths_api", market="cn"))


def run() -> None:
    interval = max(300, int(os.getenv("AQUANT_LEARNING_INTERVAL", "900")))
    store = ResearchStore()
    while True:
        try:
            updated = backfill_signal_outcomes(store, _fetch)
            logging.info("outcome backfill completed: %s signals updated", updated)
            result = train_candidate_model(store, min_samples=int(os.getenv("AQUANT_MIN_TRAIN_SAMPLES", "200")))
            logging.info("candidate training status: %s, samples=%s", result["status"], result.get("sample_count", 0))
        except Exception:
            logging.exception("outcome backfill failed; retrying later")
        time.sleep(interval)


if __name__ == "__main__":
    run()
