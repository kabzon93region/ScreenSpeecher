# ScreenSpeecher benchmark: after-20261228

- Date: 2026-12-28T05:13:14
- Python: 3.10.11
- Platform: Windows-10-10.0.19045-SP0
- CPU: AMD64 Family 25 Model 33 Stepping 2, AuthenticAMD (16 logical / 8 physical cores)
- RAM: 31.9 GB
- GPU (nvidia-smi): NVIDIA GeForce RTX 3060, 12288 MiB, 621.40
- Torch: 2.1.2+cpu (see JSON import section for CUDA availability)
- Git commit: f221065
- Log: R:\Temp\ScreenSpeecher-bench\bench-20261228-051314.log

## Results

| Section.metric | Value |
|---|---|
| import.import_screen_speecher_s | 0.2064 |
| import.textproc_import_s | 0.0 |
| import.torch_version | 2.1.2+cpu |
| import.torch_cuda_available | False |
| import.easyocr_version | 1.7.2 |
| import.textproc_module_present | True |
| import.elapsed_s | 2.7444 |
| import.peak_rss_mb | 231.35 |
| import.peak_wset_mb | 232.68 |
| text.processor_init_s | 5.586 |
| text.fixtures.100.runs | 3 |
| text.fixtures.100.dict_correct.count | 3 |
| text.fixtures.100.dict_correct.min_s | 0.0 |
| text.fixtures.100.dict_correct.median_s | 0.0002 |
| text.fixtures.100.dict_correct.p95_s | 0.5573 |
| text.fixtures.100.dict_correct.max_s | 0.5573 |
| text.fixtures.100.process.count | 3 |
| text.fixtures.100.process.min_s | 0.0204 |
| text.fixtures.100.process.median_s | 0.0249 |
| text.fixtures.100.process.p95_s | 0.0291 |
| text.fixtures.100.process.max_s | 0.0291 |
| text.fixtures.100.total.count | 3 |
| text.fixtures.100.total.min_s | 0.0204 |
| text.fixtures.100.total.median_s | 0.0251 |
| text.fixtures.100.total.p95_s | 0.5865 |
| text.fixtures.100.total.max_s | 0.5865 |
| text.fixtures.500.runs | 3 |
| text.fixtures.500.dict_correct.count | 3 |
| text.fixtures.500.dict_correct.min_s | 0.0002 |
| text.fixtures.500.dict_correct.median_s | 0.0003 |
| text.fixtures.500.dict_correct.p95_s | 0.2427 |
| text.fixtures.500.dict_correct.max_s | 0.2427 |
| text.fixtures.500.process.count | 3 |
| text.fixtures.500.process.min_s | 0.0839 |
| text.fixtures.500.process.median_s | 0.0888 |
| text.fixtures.500.process.p95_s | 0.0996 |
| text.fixtures.500.process.max_s | 0.0996 |
| text.fixtures.500.total.count | 3 |
| text.fixtures.500.total.min_s | 0.0842 |
| text.fixtures.500.total.median_s | 0.0998 |
| text.fixtures.500.total.p95_s | 0.3316 |
| text.fixtures.500.total.max_s | 0.3316 |
| text.fixtures.1000.runs | 1 |
| text.fixtures.1000.dict_correct.count | 1 |
| text.fixtures.1000.dict_correct.min_s | 0.0005 |
| text.fixtures.1000.dict_correct.median_s | 0.0005 |
| text.fixtures.1000.dict_correct.p95_s | 0.0005 |
| text.fixtures.1000.dict_correct.max_s | 0.0005 |
| text.fixtures.1000.process.count | 1 |
| text.fixtures.1000.process.min_s | 0.2193 |
| text.fixtures.1000.process.median_s | 0.2193 |
| text.fixtures.1000.process.p95_s | 0.2193 |
| text.fixtures.1000.process.max_s | 0.2193 |
| text.fixtures.1000.total.count | 1 |
| text.fixtures.1000.total.min_s | 0.2198 |
| text.fixtures.1000.total.median_s | 0.2198 |
| text.fixtures.1000.total.p95_s | 0.2198 |
| text.fixtures.1000.total.max_s | 0.2198 |
| text.output_sha256.100 | 1b547cb7aed6424c346f109bae2a82015b146e81a457951c731a8387b6d35070 |
| text.output_sha256.500 | 840e79a6d2488ef55225620dbdb540cda0ebcd19fb2aa6ee5be7a1311cba59a7 |
| text.output_sha256.1000 | 088a9f6b44d6bdd852d9299ce4edb5fb4361ec1779470db6d9ab6a32aff400a3 |
| text.elapsed_s | 6.973 |
| text.peak_rss_mb | 595.15 |
| text.peak_wset_mb | 644.68 |
| ocr.image | ocr_1000x260.png |
| ocr.reader_init_s | 1.8925 |
| ocr.first_read_s | 1.356 |
| ocr.warm_read_s | 1.2125 |
| ocr.average_confidence | 0.8902 |
| ocr.elapsed_s | 7.1763 |
| ocr.peak_rss_mb | 757.43 |
| ocr.peak_wset_mb | 757.73 |
| tts.model_load_s | 0.985 |
| tts.short_first_s | 7.605 |
| tts.short_warm_s | 13.3156 |
| tts.long_s | 1.2745 |
| tts.short_audio_s | 1.8125 |
| tts.long_audio_s | 40.95 |
| tts.short_chars | 33 |
| tts.long_chars | 610 |
| tts.sample_rate | 48000 |
| tts.speaker | kseniya |
| tts.pipeline_chars | 1021 |
| tts.pipeline_chunks | 3 |
| tts.pipeline_first_audio_s | 0.8417 |
| tts.pipeline_total_s | 2.3698 |
| tts.time_to_first_sound_s | 0.8417 |
| tts.elapsed_s | 27.311 |
| tts.peak_rss_mb | 730.64 |
| tts.peak_wset_mb | 730.65 |
| sr.model_load_s | 3.0152 |
| sr.model_warmup_s | 0.2586 |
| sr.balanced_sr_max_pixels | 90000 |
| sr.balanced_lanczos_max_pixels | 250000 |
| sr.max_output_mp | 4.0 |
| sr.modes.balanced[0].input[0] | 320 |
| sr.modes.balanced[0].input[1] | 180 |
| sr.modes.balanced[0].output[0] | 2560 |
| sr.modes.balanced[0].output[1] | 1440 |
| sr.modes.balanced[0].seconds | 3.7189 |
| sr.modes.balanced[0].used_sr | True |
| sr.modes.balanced[0].scale | 8 |
| sr.modes.balanced[0].plan | balanced: small area, RealESRGAN x4 + Lanczos x2 |
| sr.modes.balanced[1].input[0] | 640 |
| sr.modes.balanced[1].input[1] | 360 |
| sr.modes.balanced[1].output[0] | 1280 |
| sr.modes.balanced[1].output[1] | 720 |
| sr.modes.balanced[1].seconds | 0.0108 |
| sr.modes.balanced[1].used_sr | False |
| sr.modes.balanced[1].scale | 2 |
| sr.modes.balanced[1].plan | balanced: medium area, Lanczos x2 |
| sr.modes.balanced[2].input[0] | 1280 |
| sr.modes.balanced[2].input[1] | 720 |
| sr.modes.balanced[2].output[0] | 1280 |
| sr.modes.balanced[2].output[1] | 720 |
| sr.modes.balanced[2].seconds | 0.0021 |
| sr.modes.balanced[2].used_sr | False |
| sr.modes.balanced[2].scale | 1 |
| sr.modes.balanced[2].plan | balanced: original resolution |
| sr.modes.quality[0].input[0] | 320 |
| sr.modes.quality[0].input[1] | 180 |
| sr.modes.quality[0].output[0] | 2560 |
| sr.modes.quality[0].output[1] | 1440 |
| sr.modes.quality[0].seconds | 3.925 |
| sr.modes.quality[0].used_sr | True |
| sr.modes.quality[0].scale | 8 |
| sr.modes.quality[0].plan | quality: RealESRGAN x4 + Lanczos x2 |
| sr.modes.quality[1].input[0] | 640 |
| sr.modes.quality[1].input[1] | 360 |
| sr.modes.quality[1].output[0] | 2560 |
| sr.modes.quality[1].output[1] | 1440 |
| sr.modes.quality[1].seconds | 14.8661 |
| sr.modes.quality[1].used_sr | True |
| sr.modes.quality[1].scale | 4 |
| sr.modes.quality[1].plan | quality: RealESRGAN x4 (output cap) |
| sr.modes.quality[2].input[0] | 1280 |
| sr.modes.quality[2].input[1] | 720 |
| sr.modes.quality[2].output[0] | 2560 |
| sr.modes.quality[2].output[1] | 1440 |
| sr.modes.quality[2].seconds | 0.2089 |
| sr.modes.quality[2].used_sr | False |
| sr.modes.quality[2].scale | 2 |
| sr.modes.quality[2].plan | quality: Lanczos x2 (output cap) |
| sr.modes.fast[0].input[0] | 320 |
| sr.modes.fast[0].input[1] | 180 |
| sr.modes.fast[0].output[0] | 320 |
| sr.modes.fast[0].output[1] | 180 |
| sr.modes.fast[0].seconds | 0.0 |
| sr.modes.fast[0].used_sr | False |
| sr.modes.fast[0].scale | 1 |
| sr.modes.fast[0].plan | fast: no upscaling |
| sr.modes.fast[1].input[0] | 640 |
| sr.modes.fast[1].input[1] | 360 |
| sr.modes.fast[1].output[0] | 640 |
| sr.modes.fast[1].output[1] | 360 |
| sr.modes.fast[1].seconds | 0.0001 |
| sr.modes.fast[1].used_sr | False |
| sr.modes.fast[1].scale | 1 |
| sr.modes.fast[1].plan | fast: no upscaling |
| sr.modes.fast[2].input[0] | 1280 |
| sr.modes.fast[2].input[1] | 720 |
| sr.modes.fast[2].output[0] | 1280 |
| sr.modes.fast[2].output[1] | 720 |
| sr.modes.fast[2].seconds | 0.0018 |
| sr.modes.fast[2].used_sr | False |
| sr.modes.fast[2].scale | 1 |
| sr.modes.fast[2].plan | fast: no upscaling |
| sr.elapsed_s | 26.0912 |
| sr.peak_rss_mb | 3916.26 |
| sr.peak_wset_mb | 3966.27 |
| startup.ready_s | 10.2359 |
| startup.app_peak_wset_mb | 1173.76 |
| startup.terminated_cleanly | True |
| startup.elapsed_s | 10.3386 |
| startup.peak_rss_mb | 20.61 |
| startup.peak_wset_mb | 21.3 |

Each section runs in its own process; peak_rss_mb/peak_wset_mb are process-wide peaks for that section.
