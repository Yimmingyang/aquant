from __future__ import annotations

from typing import Protocol

import pandas as pd

from aquant.models import Signal


class Strategy(Protocol):
    name: str

    def generate(self, bars: pd.DataFrame) -> list[Signal]:
        ...
