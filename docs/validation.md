# Validation · WaveDelta 0.1.0

## Reference cases

The three [VCD fixtures](../examples) were generated with Icarus Verilog and vvp from the same 40-transaction stream. The stall-only variant changes both period and timescale and deasserts ready on selected cycles. The fault variant flips known bits, drops one address and repeats one. No waveform values were edited after simulation. The generator removes the VCD date.

| Inputs | Expected | Actual |
|---|---|---|
| reference / stalls | 40 equal | [40 equal](../examples/equal.json) |
| reference / broken | 37 equal, 2 value, 1 missing, 1 extra | [exact match](../examples/report.json) |

The first event compares bit 5 on PC 020E. The regression suite verifies times in femtoseconds and the final changed bit set. Run `python -m unittest discover -s tests`. On Python 3.14 and PyVCD 0.5.3 all 17 tests passed. Tests include alias resolution, gzip, X/Z rules, ambiguous enables, large timestamps, pre/post sampling and 500 seeded randomized stream pairs. For every random pair discarding gap markers reconstructs both inputs exactly, in order. This checks conservation, not optimality of alignment.

## Streaming workload

Linux on WSL, CPython 3.12, PyVCD 0.5.3. Each run uses a fresh process. Data generation is outside elapsed time. The reported RSS is the peak for the entire Python process. Results describe this machine only.

| Command | File pair | Elapsed | Peak RSS |
|---|---:|---:|---:|
| `python -m tests.stress 100000` | 2 × 100,000 positive edges | 3.534 s | 17,480 KiB |
| `python -m tests.stress 1000000` | 2 × 1,000,000 positive edges | 36.257 s | 17,444 KiB |

The test counts errors in the middle and at the last edge while retaining just seven rows. The trace has one clock and one 16-bit data bus. Real designs with many declarations, large keys or wide comparison fields need more memory. The UI reads summary reports, not raw VCD files.

## Offline viewer

Headless Chrome with the network disabled. Tested all four selections, alternate fields, signed and binary display, segment export, invalid JSON, a passing report, and five viewport widths from 360 to 1200 px. Reproduce with `python tests/web.py` after installing Playwright and its Chromium browser. Set `BROWSER_CHANNEL=chrome` to use installed Chrome.
