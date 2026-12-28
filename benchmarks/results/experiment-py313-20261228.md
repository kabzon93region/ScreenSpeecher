# ScreenSpeecher benchmark: t015-bench-clean

- Date: 2026-12-28T05:47:30
- Python: 3.13.14
- Platform: Windows-10-10.0.19045-SP0
- CPU: AMD64 Family 25 Model 33 Stepping 2, AuthenticAMD (16 logical / 8 physical cores)
- RAM: 31.9 GB
- GPU (nvidia-smi): NVIDIA GeForce RTX 3060, 12288 MiB, 621.40
- Torch: 2.16.0+cpu (see JSON import section for CUDA availability)
- Git commit: 6aa769b
- Log: R:\Temp\ScreenSpeecher-bench\bench-20261228-054730.log

## Results

| Section.metric | Value |
|---|---|
| import.import_screen_speecher_s | 0.1656 |
| import.textproc_import_s | 0.0 |
| import.torch_version | 2.16.0+cpu |
| import.torch_cuda_available | False |
| import.easyocr_version | 1.7.2 |
| import.textproc_module_present | True |
| import.elapsed_s | 2.8634 |
| import.peak_rss_mb | 316.36 |
| import.peak_wset_mb | 316.39 |
| text.processor_init_s | 2.0037 |
| text.fixtures.100.runs | 3 |
| text.fixtures.100.dict_correct.count | 3 |
| text.fixtures.100.dict_correct.min_s | 0.0 |
| text.fixtures.100.dict_correct.median_s | 0.0 |
| text.fixtures.100.dict_correct.p95_s | 0.3502 |
| text.fixtures.100.dict_correct.max_s | 0.3502 |
| text.fixtures.100.process.count | 3 |
| text.fixtures.100.process.min_s | 0.0013 |
| text.fixtures.100.process.median_s | 0.0014 |
| text.fixtures.100.process.p95_s | 0.0182 |
| text.fixtures.100.process.max_s | 0.0182 |
| text.fixtures.100.total.count | 3 |
| text.fixtures.100.total.min_s | 0.0013 |
| text.fixtures.100.total.median_s | 0.0014 |
| text.fixtures.100.total.p95_s | 0.3683 |
| text.fixtures.100.total.max_s | 0.3683 |
| text.fixtures.500.runs | 3 |
| text.fixtures.500.dict_correct.count | 3 |
| text.fixtures.500.dict_correct.min_s | 0.0002 |
| text.fixtures.500.dict_correct.median_s | 0.0002 |
| text.fixtures.500.dict_correct.p95_s | 0.1299 |
| text.fixtures.500.dict_correct.max_s | 0.1299 |
| text.fixtures.500.process.count | 3 |
| text.fixtures.500.process.min_s | 0.0061 |
| text.fixtures.500.process.median_s | 0.0064 |
| text.fixtures.500.process.p95_s | 0.0203 |
| text.fixtures.500.process.max_s | 0.0203 |
| text.fixtures.500.total.count | 3 |
| text.fixtures.500.total.min_s | 0.0064 |
| text.fixtures.500.total.median_s | 0.0066 |
| text.fixtures.500.total.p95_s | 0.1503 |
| text.fixtures.500.total.max_s | 0.1503 |
| text.fixtures.1000.runs | 1 |
| text.fixtures.1000.dict_correct.count | 1 |
| text.fixtures.1000.dict_correct.min_s | 0.0004 |
| text.fixtures.1000.dict_correct.median_s | 0.0004 |
| text.fixtures.1000.dict_correct.p95_s | 0.0004 |
| text.fixtures.1000.dict_correct.max_s | 0.0004 |
| text.fixtures.1000.process.count | 1 |
| text.fixtures.1000.process.min_s | 0.0399 |
| text.fixtures.1000.process.median_s | 0.0399 |
| text.fixtures.1000.process.p95_s | 0.0399 |
| text.fixtures.1000.process.max_s | 0.0399 |
| text.fixtures.1000.total.count | 1 |
| text.fixtures.1000.total.min_s | 0.0404 |
| text.fixtures.1000.total.median_s | 0.0404 |
| text.fixtures.1000.total.p95_s | 0.0404 |
| text.fixtures.1000.total.max_s | 0.0404 |
| text.output_sha256.100 | bd3cf2f5ef0be8947ba8d2e213255452b992b2c8e6aa93dc239392d0bf7fd61d |
| text.output_sha256.500 | 5a3056140923477d3f0e802777c4b485d1bc2d818aaff2dbfefa69377a885052 |
| text.output_sha256.1000 | 10bb58d0e915dae6bcf85ecc55da11e183459157eb86b01bcdb5c90572d94bb4 |
| text.elapsed_s | 2.5994 |
| text.peak_rss_mb | 490.53 |
| text.peak_wset_mb | 502.64 |
| ocr.image | ocr_1000x260.png |
| ocr.reader_init_s | 1.4576 |
| ocr.first_read_s | 0.8724 |
| ocr.warm_read_s | 0.8305 |
| ocr.average_confidence | 0.8447 |
| ocr.elapsed_s | 5.8054 |
| ocr.peak_rss_mb | 839.73 |
| ocr.peak_wset_mb | 851.89 |
| tts.model_load_s | 0.6951 |
| tts.short_first_s | 2.4169 |
| tts.short_warm_s | 2.2645 |
| tts.long_s | 1.0526 |
| tts.short_audio_s | 1.8125 |
| tts.long_audio_s | 40.95 |
| tts.short_chars | 33 |
| tts.long_chars | 610 |
| tts.sample_rate | 48000 |
| tts.speaker | kseniya |
| tts.pipeline_chars | 1021 |
| tts.pipeline_chunks | 3 |
| tts.pipeline_first_audio_s | 1.0545 |
| tts.pipeline_total_s | 2.8895 |
| tts.time_to_first_sound_s | 1.0545 |
| tts.elapsed_s | 11.0369 |
| tts.peak_rss_mb | 735.74 |
| tts.peak_wset_mb | 739.32 |
| sr.model_load_s | 1.5599 |
| sr.model_warmup_s | 0.1961 |
| sr.balanced_sr_max_pixels | 90000 |
| sr.balanced_lanczos_max_pixels | 250000 |
| sr.max_output_mp | 4.0 |
| sr.modes.balanced[0].input[0] | 320 |
| sr.modes.balanced[0].input[1] | 180 |
| sr.modes.balanced[0].output[0] | 2560 |
| sr.modes.balanced[0].output[1] | 1440 |
| sr.modes.balanced[0].seconds | 2.6683 |
| sr.modes.balanced[0].used_sr | True |
| sr.modes.balanced[0].scale | 8 |
| sr.modes.balanced[0].plan | balanced: small area, RealESRGAN x4 + Lanczos x2 |
| sr.modes.balanced[1].input[0] | 640 |
| sr.modes.balanced[1].input[1] | 360 |
| sr.modes.balanced[1].output[0] | 1280 |
| sr.modes.balanced[1].output[1] | 720 |
| sr.modes.balanced[1].seconds | 0.0132 |
| sr.modes.balanced[1].used_sr | False |
| sr.modes.balanced[1].scale | 2 |
| sr.modes.balanced[1].plan | balanced: medium area, Lanczos x2 |
| sr.modes.balanced[2].input[0] | 1280 |
| sr.modes.balanced[2].input[1] | 720 |
| sr.modes.balanced[2].output[0] | 1280 |
| sr.modes.balanced[2].output[1] | 720 |
| sr.modes.balanced[2].seconds | 0.0007 |
| sr.modes.balanced[2].used_sr | False |
| sr.modes.balanced[2].scale | 1 |
| sr.modes.balanced[2].plan | balanced: original resolution |
| sr.modes.quality[0].input[0] | 320 |
| sr.modes.quality[0].input[1] | 180 |
| sr.modes.quality[0].output[0] | 2560 |
| sr.modes.quality[0].output[1] | 1440 |
| sr.modes.quality[0].seconds | 2.7647 |
| sr.modes.quality[0].used_sr | True |
| sr.modes.quality[0].scale | 8 |
| sr.modes.quality[0].plan | quality: RealESRGAN x4 + Lanczos x2 |
| sr.modes.quality[1].input[0] | 640 |
| sr.modes.quality[1].input[1] | 360 |
| sr.modes.quality[1].output[0] | 2560 |
| sr.modes.quality[1].output[1] | 1440 |
| sr.modes.quality[1].seconds | 10.1864 |
| sr.modes.quality[1].used_sr | True |
| sr.modes.quality[1].scale | 4 |
| sr.modes.quality[1].plan | quality: RealESRGAN x4 (output cap) |
| sr.modes.quality[2].input[0] | 1280 |
| sr.modes.quality[2].input[1] | 720 |
| sr.modes.quality[2].output[0] | 2560 |
| sr.modes.quality[2].output[1] | 1440 |
| sr.modes.quality[2].seconds | 0.1662 |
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
| sr.modes.fast[1].seconds | 0.0 |
| sr.modes.fast[1].used_sr | False |
| sr.modes.fast[1].scale | 1 |
| sr.modes.fast[1].plan | fast: no upscaling |
| sr.modes.fast[2].input[0] | 1280 |
| sr.modes.fast[2].input[1] | 720 |
| sr.modes.fast[2].output[0] | 1280 |
| sr.modes.fast[2].output[1] | 720 |
| sr.modes.fast[2].seconds | 0.0007 |
| sr.modes.fast[2].used_sr | False |
| sr.modes.fast[2].scale | 1 |
| sr.modes.fast[2].plan | fast: no upscaling |
| sr.elapsed_s | 17.6344 |
| sr.peak_rss_mb | 3763.38 |
| sr.peak_wset_mb | 3905.33 |
| startup.ready_s | 7.0151 |
| startup.app_peak_wset_mb | 1266.45 |
| startup.terminated_cleanly | True |
| startup.elapsed_s | 7.0934 |
| startup.peak_rss_mb | 25.54 |
| startup.peak_wset_mb | 25.77 |

Each section runs in its own process; peak_rss_mb/peak_wset_mb are process-wide peaks for that section.
