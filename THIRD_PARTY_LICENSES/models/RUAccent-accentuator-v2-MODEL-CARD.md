---
language: ru
license: mit
library_name: ruaccent
tags:
- russian
- stress
- accentuation
- homograph-disambiguation
- tts
- onnx
inference: false
---

# RUAccent v2 — Model Weights

ONNX CPU weights for [`ruaccent`](https://github.com/Den4ikAI/ruaccent) v2. The inference code lives in the `ruaccent` package (`ruaccent.v2`), which requires only `numpy`, `onnxruntime`, and `razdel` (no PyTorch, `transformers`, or `huggingface_hub`).

```python
from ruaccent import RUAccent

accentizer = RUAccent()
accentizer.load(model="small")  # small | medium | large | cascade
accentizer.process_all("На воротах висел замок.")
# 'На вор+отах вис+ел зам+ок.'
```

## Repository Layout

| Directory | Contents |
|---|---|
| `homograph_small/` | 6-layer homograph model (27.7M params, fp32 ONNX) |
| `homograph_medium/` | 12-layer distilled homograph model (fp32 ONNX) |
| `homograph_large/` | 22-layer teacher homograph model (fp32 ONNX) |
| `stress_small/` | Base character stress/ё model (fp32 ONNX) |
| `stress_big/` | Large character stress/ё model (fp32 ONNX) |
| `dictionary/` | Optional single-reading dictionary (`accents.json.gz`, 3.37M forms, ~20 MB; fetched only when `use_dictionary=True`) |

## Tiers and Speed

| Tier | Homograph Model | Ordinary Words | Download | RAM (RSS) | Latency (1 / 4 threads)* | Homographs |
|---|---|---|---:|---:|---:|---:|
| `small` | 6 layers (27.7M) | base | ~145 MB | ~0.30 GB | **3.7 / 1.8 ms** | 93.2% |
| `medium` | 12 layers (distilled) | base | ~170 MB | ~0.34 GB | 6.4 / 3.1 ms | 94.0% |
| `cascade` | `small` → `large` (`p < 0.9`) | base → large | ~770 MB | ~1.40 GB | 13.6 / 6.8 ms | 94.8% |
| `large` | 22 layers (teacher) | large | ~630 MB | ~1.20 GB | 41.6 / 16.7 ms | **95.0%** |

\* Mean end-to-end `process_all` latency per sentence on book prose (*1984*, 47% homograph-bearing sentences), idle AMD Ryzen 7 5800X, `onnxruntime 1.22.0`, fp32. For reference on the same machine: Silero 1.5 — **2.7 / 2.4 ms**; RUAccent 1.6 `turbo3.1` is ~20× slower than `v2 small`.

## Quality

### Homographs

Main benchmark (51,308 occurrences across 1,903 homographs) and open `inkoziev/HomographResolutionEval` (1,617 sentences); `±` denotes 95% Wilson confidence intervals:

| Model | Accuracy | ё (real) | ё (synth.) | Macro-F1 | Koziev HRE |
|---|---:|---:|---:|---:|---:|
| **v2 `large`** | **95.0 ± 0.2** | **94.0 ± 1.6** | **96.2 ± 0.8** | **92.8** | **95.1 ± 1.1** |
| **v2 `cascade`** (`τ=0.9`) | 94.8 ± 0.2 | 93.2 ± 1.7 | 95.9 ± 0.8 | 92.6 | — |
| **v2 `medium`** | 94.0 ± 0.2 | 93.2 ± 1.7 | 94.5 ± 0.9 | 91.1 | 94.1 ± 1.2 |
| **v2 `small`** | 93.2 ± 0.2 | 91.6 ± 1.9 | 93.2 ± 1.0 | 90.0 | 92.9 ± 1.3 |
| RUAccent 1.6 `turbo3.1` | 91.1 ± 0.2 | 72.1 ± 3.1 | 66.1 ± 1.9 | 84.7 | 90.0 ± 1.5 |
| Silero 1.5 | 86.6 ± 0.3 | 85.1 ± 2.5 | 80.1 ± 1.6 | 81.8 | ~82.0 ± 1.9 |

### Ordinary Words and True OOV

Evaluated on 21,250 lemma-held-out forms and 1,823 true out-of-vocabulary (OOV) forms extracted from audio:

| Model | Stress | «ё» | True OOV |
|---|---:|---:|---:|
| **RUAccent v2 `cascade`** | **97.9 ± 0.2** | — | **93.9 ± 1.1** |
| **RUAccent v2 `large`** | 97.8 ± 0.2 | **99.7** | 93.3 ± 1.2 |
| **RUAccent v2 `small` / `medium`** | 97.1 ± 0.2 | 99.6 | 91.4 ± 1.3 |
| Silero 1.5 | 96.7 ± 0.2 | 98.2 | 77.1 ± 1.9 |
| RUAccent 1.6 | 95.9 ± 0.3 | — | 87.7 ± 1.5 |

### Blind Audiobook Evaluation

Four books, 665 homograph occurrences (417 sentences):

| Model | Homograph Accuracy | Error-Free Sentences |
|---|---:|---:|
| **v2 `large`** | **97.1 ± 1.3%** | **95.9 ± 1.9%** |
| **v2 `small`** | 96.2 ± 1.5% | 94.2 ± 2.3% |
| **v2 `medium`** | 95.5 ± 1.6% | 93.0 ± 2.5% |
| RUAccent 1.6 `turbo3.1` | 94.0 ± 1.8% | 90.6 ± 2.8% |
| Silero 1.5 | 89.9 ± 2.3% | 84.2 ± 3.5% |

**Calibration (15-bin ECE):** homographs — `0.94%` (`small`), `0.78%` (`medium`), `1.23%` (`large`); ordinary words — `0.41%` (`small`) and `0.24%` (`large`).

> Test sets are private and not published.

## Links

- Online demo: [huggingface.co/spaces/ruaccent/ruaccent-demo](https://huggingface.co/spaces/ruaccent/ruaccent-demo)
- Technical report: pending
- Code & documentation: [github.com/Den4ikAI/ruaccent](https://github.com/Den4ikAI/ruaccent)
- Legacy 1.x weights: [huggingface.co/ruaccent/accentuator](https://huggingface.co/ruaccent/accentuator)
- License: MIT
