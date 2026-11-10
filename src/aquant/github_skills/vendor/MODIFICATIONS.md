# Adaptation notices

Upstream commits and original archive hashes are in ../sources.json. Apache-2.0 and MIT license texts are retained.

- Namespaced imports and immutable factor defaults avoid ambient configuration/network code.
- LowVolFactor returns are computed chronologically, while its input remains newest-first.
- Short/missing/non-finite inputs are rejected by the adapter rather than accepting upstream neutral defaults.
- Flat-series RSI is 50; MACD uses corrected recursive EMA(12,26,9). The original incorrect MACD is excluded.
- Portfolio scores use upstream signal_weighted with no internal caps; the adapter applies authoritative exposure and single-position caps afterward and keeps residual cash.
- Only observed technical components are used from screener. PE/PB, quality, growth and value are unavailable without point-in-time financial inputs.
- Market trend is explicitly scoped to the validated selected liquid basket; it is not represented as complete market sentiment or news analysis.
- Trade review consumes ledger-derived closed FIFO episodes with actual fees; it does not invent slippage or count buys as closed trades.
