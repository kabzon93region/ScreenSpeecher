# ScreenSpeecher benchmark: baseline-extra

- Date: 2026-12-28T05:09:52
- Python: 3.10.11
- Platform: Windows-10-10.0.19045-SP0
- CPU: AMD64 Family 25 Model 33 Stepping 2, AuthenticAMD (16 logical / 8 physical cores)
- RAM: 31.9 GB
- GPU (nvidia-smi): NVIDIA GeForce RTX 3060, 12288 MiB, 621.40
- Torch: 2.1.2+cpu (see JSON import section for CUDA availability)
- Git commit: cf0616d
- Log: R:\Temp\ScreenSpeecher-bench\bench-20261228-050952.log

## Results

| Section.metric | Value |
|---|---|
| tts.model_load_s | 1.2 |
| tts.short_first_s | 8.6741 |
| tts.short_warm_s | 14.8447 |
| tts.long_s | 1.2413 |
| tts.short_audio_s | 1.8125 |
| tts.long_audio_s | 40.95 |
| tts.short_chars | 33 |
| tts.long_chars | 610 |
| tts.sample_rate | 48000 |
| tts.speaker | kseniya |
| tts.time_to_first_sound_s | 1.2413 |
| tts.elapsed_s | 27.7247 |
| tts.peak_rss_mb | 722.0 |
| tts.peak_wset_mb | 722.0 |
| startup.ready_s | 10.103 |
| startup.app_peak_wset_mb | 1165.88 |
| startup.terminated_cleanly | True |
| startup.elapsed_s | 10.204 |
| startup.peak_rss_mb | 20.64 |
| startup.peak_wset_mb | 21.35 |

Each section runs in its own process; peak_rss_mb/peak_wset_mb are process-wide peaks for that section.
