# Home Hub ML Specification

> Machine learning capabilities for anticipatory ambient intelligence.
> This document specifies how ML integrates into the Home Hub system to replace
> hardcoded rules with learned behavior, add new sensing capabilities (camera,
> audio classification), and evolve toward autonomous operation.
>
> **Parent document:** `docs/PROJECT_SPEC.md` (system architecture, schema, API)
> **Status:** Phase 1 complete, Phase 2 complete, Phase 3 started (ConfidenceFusion shipped as shadow-only observability)
> **Last updated:** August 30, 2026 (YOLO/Desktop authority + Brio runtime reconciliation; implementation history retained)
>
> **Canonical policy note:** This document owns ML subsystem design and implementation history. The [Product Experience Contract](PROJECT_SPEC.md#product-experience-contract--august-14-2026) owns cross-system product policy. Fixed 95% auto-apply, 70% suggestion, and related thresholds below describe the committed confidence-fusion mechanism; they are not a universal target autonomy policy and do not prove that production is healthy. The decided target graduates each action according to consequence, evidence quality, accepted/dismissed suggestions, reversals, overrides, and operational health. Product-facing “Personality” direction is now temporary **Mood Context**; the older subsystem/code names remain for traceability.

---

## Table of Contents

1. [Vision & Goals](#1-vision--goals)
2. [Architecture](#2-architecture)
3. [Feature Specifications](#3-feature-specifications)
   - 3.1 [Audio Intelligence](#31-audio-intelligence)
   - 3.2 [Behavioral Prediction](#32-behavioral-prediction)
   - 3.3 [Adaptive Lighting Preferences](#33-adaptive-lighting-preferences)
   - 3.4 [Camera Presence & Posture](#34-camera-presence--posture)
   - 3.5 [Smart Screen Sync](#35-smart-screen-sync)
   - 3.6 [Music Selection](#36-music-selection)
4. [Data Pipeline](#4-data-pipeline)
5. [Model Selection & Rationale](#5-model-selection--rationale)
6. [Integration Architecture](#6-integration-architecture)
7. [Decision Explainability](#7-decision-explainability)
8. [Privacy & Security](#8-privacy--security)
9. [Performance Budget](#9-performance-budget)
10. [Cold Start & Bootstrapping](#10-cold-start--bootstrapping)
11. [Training & Retraining](#11-training--retraining)
12. [Frontend Integration](#12-frontend-integration)
13. [Testing Strategy](#13-testing-strategy)
14. [Deployment](#14-deployment)
15. [Phased Rollout](#15-phased-rollout)
16. [Metrics & Monitoring](#16-metrics--monitoring)
17. [Hardcoded Thresholds Reference](#17-hardcoded-thresholds-reference)

---

## 1. Vision & Goals

Home Hub today is a **reactive** system. It detects what you're doing via process
names and RMS volume, matches it to hardcoded rules, and applies lighting. Every
threshold is hand-tuned, every mode transition is rule-based, and the system has
no memory of what worked and what didn't.

The goal of ML is to transform Home Hub from reactive rule-following into
**anticipatory ambient intelligence** — a system that learns your patterns,
predicts what you need, and adapts over time until manual intervention becomes
rare.

### Phase Roadmap

| Phase | Timeline | Focus | Success Metric |
|-------|----------|-------|----------------|
| **Phase 1: Lightweight Classifiers** | ✓ Complete (April 2026) | Behavioral prediction (LightGBM, shadow mode), adaptive lighting (EMA), ML decision logging, model manager + nightly retraining, feature builder, full REST API | Collecting data; predictor needs 500+ events to train |
| **Phase 2: Computer Vision & Learning** | ✓ Complete (April 2026; sensing authority promoted 2026-08-30) | ✓ Smart screen sync (K-means), ✓ music bandit, ✓ YAMNet audio classification on the Windows Blue Yeti, ✓ Latitude YOLO26n-pose/OpenVINO real-person authority with MediaPipe supporting localization, ✓ Desktop Desk/Bed localization. | Latitude presence is tri-state (`present`/`absent`/`unknown`); YOLO blocks furniture-only authority and Bed comes only from calibrated Desktop evidence. Away/Home remains `AwayManager`-owned. Post-deploy real Couch/Bed acceptance remains tracked by #198/#201. |
| **Phase 3: Confidence fusion** (historical name: Autonomous Operation) | In progress (April 2026+) | ✓ Confidence fusion (4-signal weighted ensemble in v3 — process / camera / audio_ml / rule_engine; `auto_apply` and `can_override` remain diagnostic outputs, but fusion is strictly shadow-only and cannot actuate modes). ✓ Live analytics constellation (force-directed SVG with voter inner ring + context outer ring). ✓ Accuracy-driven weight learning (nightly `fusion_weight_tuning` cron). ✓ Shadow-logged fusion decisions + windowed `actual_mode` backfill. ✓ Override-rate metric (`/api/learning/override-rate`) + A/B comparison (`/api/learning/compare`). Remaining: production/autonomy evidence audit and action-specific graduation | Evidence quality and intervention outcomes by action; aggregate override rate remains supporting evidence |
| **Phase 4 (sibling track): AI Personality Layer** | Phase A and VibeRouter C v1 committed; Phase B gated; passive suggestions/Alexa and D remain | Mood-vector inference (V/A/F) from face blendshapes (Phase A shadow log), proposed mood-ring accent light (Phase B, gated on Spearman ρ > 0.4), constrained VibeRouter (Phase C v1), and remaining suggestion/Alexa/cost hardening | The detector’s Spearman gate applies only to its proposed experiment. Full subsystem history: `docs/PERSONALITY_LAYER.md`; current product policy: temporary Mood Context in `docs/PROJECT_SPEC.md`. No fusion-math contribution in v1. |

### Design Principles

1. **Every ML feature has a non-ML fallback.** ML never makes things worse — it
   either improves on the baseline or stays silent. The fallback is always the
   current production behavior.

2. **Local-only processing.** No cloud ML service is required for inference. Models run on HomeHub-controlled local hosts: Latitude for backend camera authority and applicable backend ML, Windows desktop for desktop camera/audio/screen agents.

3. **Current shadow authority; target consequence-based autonomy.** Committed
   confidence-fusion code computes `auto_apply` at 95%+ and `can_override` at
   92%+ confidence with 80%+ agreement, but those are diagnostic flags only:
   fusion cannot actuate a mode. Any future authority requires a separate,
   explicitly approved gate and must consider reversibility, evidence quality,
   feedback, and operational health.

4. **Shadow before promote.** Every ML feature runs in shadow mode for 1-2 weeks
   (predicting without acting, logging accuracy) before being promoted to active.

5. **Privacy by architecture.** Camera frames never leave memory. Audio is
   reduced to mel-spectrograms immediately. Only derived labels persist.

### Non-Goals

- Gesture control (hand wave, swipe) — deferred until camera basics are validated
- Cloud ML / external inference APIs — everything stays local
- Multi-user / collaborative filtering — single-user system by design
- Real-time voice commands — the authenticated Alexa Custom Skill handles voice; ML handles sensing

---

## 2. Architecture

### Service Model: Embedded, Not Microservice

ML services follow the same pattern as every other Home Hub service: Python
classes constructed through `backend/bootstrap.py`'s composition/lifecycle path,
attached to `app.state`, with async methods called from the automation loop or
on schedule.

**Why not a separate process?** The Latitude 7420 has 2-4 cores and 8-16GB RAM
shared with Pi-hole (Docker), Firefox kiosk, and the ambient monitor. A separate
ML process would waste RAM on duplicate imports and complicate deployment. The
existing single-process async architecture handles 23 services already — ML adds
a few more with minimal overhead.

### New Package Structure

```
backend/services/ml/
    __init__.py
    audio_classifier.py      # Phase 2: YAMNet audio scene classification (desktop, shadow or active)
    behavioral_predictor.py  # Phase 1: LightGBM mode prediction (shadow mode)
    confidence_fusion.py     # Phase 3: Weighted ensemble of all signal sources
    lighting_learner.py      # Phase 1: Adaptive per-light preferences
    music_bandit.py          # Phase 2: Thompson sampling playlist selection
    feature_builder.py       # Shared: Feature engineering from event tables
    model_manager.py         # Shared: Model loading, versioning, health checks
    ml_logger.py             # Shared: Decision logging with explainability
```

### Model Storage

```
data/models/                           # gitignored learned/legacy model store
    yamnet.tflite                      # YAMNet audio classifier (16MB, auto-downloaded)
    yamnet_class_map.csv               # YAMNet 521 class names (auto-downloaded)
    blaze_face_short_range.tflite      # MediaPipe face detection asset
    mode_predictor.lgb                 # LightGBM trained from activity_events
    lighting_prefs.json                # Learned per-light brightness/color preferences
    music_bandit.json                  # Thompson sampling Beta parameters
    model_meta.json                    # Version, last trained, accuracy metrics
```

The promoted Latitude YOLO/OpenVINO IR is **not** assumed to live in `data/models/`; its external artifact path is configured through `CAMERA_YOLO_AUTHORITY_MODEL_PATH` so deployment/runtime ownership is explicit.

### Fallback Chain

When the automation engine needs to determine what mode to apply, it consults
sources in priority order. Each layer only fires if the layer above has no
confident prediction:

```
1. Manual override          → Always wins (4h timeout)
2. Confidence fusion        → Weighted ensemble of 4 signals: process, camera,
                              audio_ml, rule_engine (Phase 3)
   - Observational only: records `auto_apply` at 95%+ as a diagnostic flag
   - Records `can_override` at 92%+ with 80%+ agreement as a diagnostic flag
   - Never actuates a production mode
3. Activity detection       → Process-based (gaming, working, watching)
   + Camera presence        → Absent/present (Phase 2)
   + Audio classification   → Speech, music, silence (Phase 2)
4. Rule engine              → Frequency-based day+hour rules
5. Time-based rules         → Hardcoded schedule defaults

(Behavioral prediction runs alongside as a shadow service — see §3.2 — and
logs to ml_decisions but does not vote in fusion or the live fallback chain.)
```

**Confidence fusion** (Phase 3, `confidence_fusion.py`) combines 4 signal sources
into a weighted ensemble: process detection (wt 0.438), camera presence (0.250),
audio classifier (0.187), rule engine (0.125). Weights start at these defaults
(see `DEFAULT_WEIGHTS` in `confidence_fusion.py`) and update nightly from
measured per-signal accuracy.
Stale signals (>5 min) are excluded and their weight redistributed. The
phone-WiFi presence lane was retired and the LightGBM behavioral lane was
stripped from the ensemble on 2026-04-27 — see the v3 entry under §15 below
for context. The behavioral predictor still runs as a standalone service
(`/api/learning/predictor`); it just no longer votes in fusion.

### Data Flow Diagram

```
Sensing Layer                    ML Layer                     Action Layer
=============                    ========                     ============

PC Agent ─────────┐
  (psutil, 5s)    │
                  ├──> /api/automation/activity
Camera Service ───┤        │
  (YOLO + MediaPipe, ~2s) │        ├──> AutomationEngine
                  │        │       │
Ambient Monitor ──┘        │       ├──> MLService.predict_mode()
  (active YAMNet           │       │       │ features from FeatureBuilder
   mode signals)           │       │       │ model from data/models/
                           │       │       └──> prediction + confidence
                           │       │
                           ├──> RuleEngine.check_rules()
                                   │       └──> frequency-based fallback
                                   │
                                   ├──> time_rules (hardcoded fallback)
                                   │
                                   ├──────> Fusion diagnostics (shadow-only)
                                   │        >=95%: auto_apply flag
                                   │        >=92% + 80% agreement:
                                   │          can_override flag
                                   │        all results: non-applied evidence
                                   │
                                   ├──> HueService.set_light()
                                   ├──> MusicMapper.on_mode_change()
                                   ├──> MLLogger.log_decision()
                                   └──> WebSocket.broadcast()

YAMNet (shadow or active) ──> /api/learning/audio-decision
                               (source trust and telemetry only)

Training Loop (nightly at 4 AM)
================================
EventQueryService ──> FeatureBuilder ──> train models ──> data/models/
  (activity_events,     (pandas DF)       (LightGBM,      (versioned
   light_adjustments,                      EMA stats)       with timestamp)
   sonos_events)
```

---

## 3. Feature Specifications

### 3.1 Audio Intelligence

**Phase:** 1 (Priority 1 — highest ROI, lowest risk)

**Current canonical position:** Generic RMS and generic speech activity are not
reliable Social detectors, and audio-only Social inference is insufficient.
The decided target is hybrid multi-person evidence that distinguishes guests
from phone calls, microphone use, and gaming chat; speaker diarization is not
currently implemented. Social remains manual-override only unless and until
that target earns promotion.

**Historical problem (superseded by the 2026-05-09 abandonment):** The ambient monitor (`ambient_monitor.py`) used binary RMS volume
thresholds to detect social mode. It cannot distinguish conversation from TV
audio, music, or game sounds. The 2-minute sustained noise requirement causes
delayed detection, and the 800 RMS threshold is environment-dependent.

**Historical proposed solution (superseded):** Replace RMS-only analysis with a pretrained audio scene classifier
that identifies what kind of sound is occurring.

| Attribute | Value |
|-----------|-------|
| **Input** | 16kHz mono PCM from Blue Yeti (existing PyAudio pipeline in `ambient_monitor.py`) |
| **Preprocessing** | Log-mel spectrogram: 128 mel bins, 25ms window, 10ms hop. Computed via `scipy.signal` or `librosa`. Produces a 2D feature map from each 0.96s audio clip. |
| **Model** | YAMNet (Google AudioSet, TensorFlow Lite) or custom ONNX classifier. YAMNet covers 521 AudioSet classes; we collapse to 9 relevant classes. |
| **Output classes** | `silence`, `speech_single`, `speech_multiple`, `music`, `tv_dialog`, `game_audio`, `doorbell`, `cooking`, `mechanical_noise` |
| **Inference frequency** | Every 2-3 seconds (aggregate 2-3 chunks of existing 1s reads) |
| **Integration point** | Replace `AmbientMonitor.check()` return. Emit classified scene + confidence to `AutomationEngine.report_activity(source="audio_ml")` |
| **Cold start** | Ship with pretrained YAMNet weights. No user data needed. Optional fine-tuning after 2+ weeks of labeled corrections. |
| **Expected accuracy** | 85%+ on silence/speech/music distinction (pretrained). Social detection improves from "sustained RMS >800 for 2 min" to "multiple voices for 30s". |
| **CPU cost** | 15-30ms per inference |
| **RAM** | 50-200MB (model dependent) |
| **Privacy** | See [Microphone](#microphone) for the implemented buffer and the data HomeHub can retain. |

**Historical proposed mode mapping from audio classes:**

| Audio Class | Mode Signal | Confidence Required |
|-------------|------------|---------------------|
| `speech_multiple` | ~~social~~ — gate **abandoned 2026-05-09** (structurally unreachable, see below) | — |
| `speech_single` (sustained 60s+) | (no mode change, informational) | — |
| `game_audio` + no game process | watching (likely streaming) | 75% |
| `music` (loud, sustained) | (could be social if combined with speech) | — |
| `silence` (sustained 60s+) | idle (exit social) | 70% |

**Rollout plan:**
- Phase 1a: Run classifier alongside RMS in shadow mode. Log both outputs, compare.
- Phase 1b: When classifier agrees with RMS >90% of the time AND catches cases RMS misses, switch automation to classifier.
- ~~Phase 1c: Shorten social detection window from 2 minutes to 30 seconds using `speech_multiple` confidence.~~ — superseded by the 2026-05-09 abandonment decision.

**2026-05-03 Checkpoint 1 (36h shadow data) — gate is structurally unreachable.**
Class distribution from 90,978 rows over 36h *including* the 5/02 18:00–23:00 ET guest-visit ground-truth window: silence 83.5%, **speech_single 16.0%**, music 0.3%, mechanical_noise/doorbell/game_audio <0.1% combined. **`speech_multiple` fired 0 times — even during the real two-person guest conversation.** During the guest window, `speech_single` peaked at conf 0.999 (avg 0.838 across 4,027 samples), so YAMNet detected speech but never classified it as multi-speaker. On this hardware/mic geometry, no `mode_signal='social'` would fire even if `--active` were flipped (60,905 `quiet` / 30,072 null / 0 `social`).

**2026-05-09 Decision: ABANDONED (option C).** The 14-day re-evaluation across 838,629 production rows confirmed the 36h finding — `speech_multiple` MAX observed 0.088, never close to the 0.80 threshold. YAMNet is fundamentally a scene classifier, not a speaker-count diarizer; the `speech_multiple` keyword set conflates 2-person conversation with solo speech. Option A (`speech_single` + RMS floor) was rejected — `speech_single ≥ 0.80` fires 98,650 times in 14 days (~7,000/day) with 3.4% overlap into solo working-mode windows; RMS during conversation ≈ RMS during solo speech, so RMS doesn't disambiguate. Option B (retrain YAMNet) was rejected — wrong tool architecturally. The `speech_multiple` entry was removed from `MODE_THRESHOLDS` in `audio_classifier.py`; social-mode is now manual-override only. The score is still emitted into `all_scores` for analytics. Replacement direction (camera multi-face detection + SpeechBrain fallback) is tracked in [#35](https://github.com/agatte/home-hub/issues/35). See `project_audio_classifier_shadow_followup.md`.

**Files touched:**
- `backend/services/pc_agent/ambient_monitor.py` — Major refactor: add spectrogram pipeline, load TFLite YAMNet model, emit classified results
- New `backend/services/ml/audio_classifier.py` — Model loading, inference, class collapsing
- New model files: `data/models/yamnet.tflite` (16MB, auto-downloaded) + `data/models/yamnet_class_map.csv` (521 class names, auto-downloaded). Implementation is TFLite YAMNet, not ONNX.

---

### 3.2 Behavioral Prediction

**Phase:** 1 (Priority 2)

> **Live status (2026-04-29):** Predictor remains in **shadow mode**. The
> design described below — "called from `run_loop`, replaces rule engine"
> — was the original Phase 1 intent. Current reality: the predictor lane
> was stripped from `ConfidenceFusion` on 2026-04-27 after a single-class
> collapse audit (898/898 → one class at 0.64% real accuracy). It still
> trains nightly and exposes shadow predictions at
> `/api/learning/predictor`, but it does **not** vote in fusion or the
> live fallback chain. Promotion is gated on a diversity check
> (`abe6343`). Auto-demote (counterpart for promoted-then-degenerate
> models) shipped 2026-05-04 (`predictor_auto_demote_check` ScheduledTask at 03:45 ET daily — see §15 Phase 3 changelog). The output class set is 7 (gaming,
> working, watching, relax, social, cooking, idle).

**Problem:** The existing `RuleEngineService` uses frequency counting on
(day_of_week, hour) slots over 30 days of `activity_events`. It produces rules
like "Friday 8pm = gaming (85% confidence, 7 samples)." This is effective for
strong patterns but cannot incorporate richer context: weather, mode duration,
sequences, or cross-feature interactions.

**Solution:** Replace the frequency counter with a gradient boosting classifier
that learns from richer features.

| Attribute | Value |
|-----------|-------|
| **Input** | `activity_events` table (now enriched with camera + audio context — see schema in PROJECT_SPEC.md) + time features |
| **Feature engineering** | 15 columns. Temporal: `hour`, `minute_bucket` (15-min), `day_of_week`, `is_weekend`, `season_enc`. Behavioral: `previous_mode`, `previous_mode_duration_min`, `minutes_since_wake` (first non-idle event), `mode_transitions_today`, `manual_override_count_7d`. Context (added 2026-05-04): `zone_enc`, `posture_enc`, `audio_class_enc` (categoricals → stable hard-coded indices, unknown values route to a sentinel bucket), `lux` (continuous, NaN passthrough so LightGBM's native missing-value handling routes it). Motion context (added 2026-05-26, commit `7bbd885`): `previous_zone_enc` — zone from the prior activity event, enabling leaving-desk→kitchen→cooking and late-night brightness-rescue transitions. |
| **Model** | LightGBM `Booster` with `multiclass` objective. Trains in seconds on CPU. Model file <1MB. |
| **Output** | Multi-class probabilities: gaming, working, watching, relax, social, cooking. Top class + confidence score. |
| **Inference frequency** | Every 60 seconds (piggyback on automation loop). Only consulted when current mode is idle. |
| **Integration point** | `BehavioralPredictor` called from `AutomationEngine.run_loop()`. Returns `Optional[dict]` with `predicted_mode`, `confidence`, `factors` (features + full softmax distribution). The engine passes camera context through `_fresh_camera_attr` so a stale committed value can't poison inference. |
| **Training schedule** | Nightly at 4 AM via the scheduler. Scans all activity_events within a 60-day rolling window. Training completes in <5 seconds. |
| **Stale-model gate** | `_load_existing()` refuses any saved model whose `num_feature()` doesn't match `len(FEATURE_COLUMNS)` — graceful no-op until the next nightly retrain rebuilds against the current shape. Mirrors the existing stale-encoder gate (which catches retired modes in the saved label encoder, e.g. `away`). |
| **Promote / auto-demote** | Manual promote via `POST /api/learning/predictor/promote`, gated on `compute_prediction_diversity` over the last 7d (≥50 samples, top mode <95%). The opposite direction is automatic: a daily 03:45 ET ScheduledTask (`predictor_auto_demote_check`) calls the same helper and demotes a promoted predictor whose recent shadow outputs collapse to a single class. Anti-flap: only `single_class` / `near_single_class` reasons trigger demotion — `insufficient_samples` / `query_failed` are treated as "don't know yet". |
| **Cold start** | Rule engine runs alone until enough activity_events accumulate. Predictor begins training in shadow mode and stays there until manually promoted. |
| **Minimum data** | 500+ activity events (~1 week of normal use). |
| **Expected accuracy** | 75-85% on active modes; rule-engine baseline 60-70%. The predictor lane was stripped from `ConfidenceFusion` 2026-04-27 after the first model collapsed to single-class output (see §15 v3 changelog). It still trains nightly and writes shadow rows. **Blocked as of 2026-06-01:** the 2026-05-27 camera relocation introduced a spurious lux distribution shift (lux≈49.5 always post-move); `watching`-class accuracy dropped to 0%. Fix is to drop `lux` from `FEATURE_COLUMNS` and retrain on post-5/27 data before re-evaluating for fusion promotion. See `project_predictor_lux_distribution_shift.md`. |

**Feature engineering details:**

```python
# Temporal features (from timestamp)
features = {
    "hour": 20,                        # 0-23
    "minute_bucket": 2,                # 0-3 (15-min bins within hour)
    "day_of_week": 4,                  # 0=Monday, 6=Sunday
    "is_weekend": False,
    "season": "spring",                # Derived from month
    "minutes_since_wake": 900,         # Since first non-away event today
}

# Behavioral features (from recent activity_events)
features.update({
    "previous_mode": "working",        # Categorical (encoded via MODE_ENCODING)
    "previous_mode_duration_min": 120, # How long in previous mode
    "mode_transitions_today": 4,       # Number of transitions so far
    "manual_override_count_7d": 3,     # Overrides in last week
})

# Camera + audio context (from EventLogger enrichment — added 2026-05-04)
features.update({
    "zone_enc": 0,        # ZONE_ENCODING: desk=0, bed=1, couch=2, unknown=3
    "posture_enc": 0,     # POSTURE_ENCODING: upright=0, reclined=1, unknown=2
    "audio_class_enc": 1, # AUDIO_CLASS_ENCODING: silence=0, speech_single=1,
                          #   speech_multiple=2, music=3, mechanical_noise=4,
                          #   doorbell=5, game_audio=6, other=7
    "lux": 165.0,         # EMA lux from camera_service.ema_lux; float("nan")
                          #   when missing (LightGBM handles natively).
                          #   NOTE (2026-06-01): the 2026-05-27 camera relocation baked a
                          #   spurious lux≈49.5→watching correlation; `lux` is BLOCKED for
                          #   removal from FEATURE_COLUMNS pending a post-5/27 retrain —
                          #   see project_predictor_lux_distribution_shift.md.
    "previous_zone_enc": 0,  # Zone from the prior activity_event; same ZONE_ENCODING.
                             #   Added 2026-05-26 (commit 7bbd885) for leaving-desk
                             #   → kitchen/cooking and late-night rescue transitions.
})
```

**Files touched:**
- `backend/services/ml/behavioral_predictor.py` — `BehavioralPredictor` class, `FEATURE_COLUMNS`, stale-model gate, `predict()` kwargs, `check_and_demote_if_degenerate()`.
- `backend/services/ml/feature_builder.py` — Shared feature engineering. `MODE_ENCODING`, `SEASON_ENCODING`, `ZONE_ENCODING`, `POSTURE_ENCODING`, `AUDIO_CLASS_ENCODING`, `build_training_data`, `build_runtime_features`, `latest_audio_class()` helper.
- `backend/services/event_logger.py` — Captures zone/posture/audio_class/lux at write time so each new `activity_events` row carries the same context the model trains on.
- `backend/services/automation_engine.py` — Calls `predictor.predict()` in `run_loop()`, passing camera context via `_fresh_camera_attr`.
- `backend/bootstrap.py` — Registers `predictor_auto_demote_check` ScheduledTask at 03:45 ET daily.

---

### 3.3 Adaptive Lighting Preferences

**Phase:** 1 (Priority 3)

**Problem:** `ACTIVITY_LIGHT_STATES` in `automation_engine.py` contains 
hand-tuned brightness/color values for every (light, mode, time_period) 
combination. When the user manually adjusts a light, that preference is lost on
the next mode change. The `light_adjustments` table captures every manual tweak
but the data is never used to improve future automation.

**Solution:** Learn per-light preferred values from manual adjustment history and
apply them as an overlay on the hardcoded defaults.

| Attribute | Value |
|-----------|-------|
| **Input** | `light_adjustments` table: `bri_after`, `hue_after`, `sat_after`, `ct_after`, `mode_at_time`, timestamp. Only rows where `trigger IN ('ws', 'rest', 'all_lights')` — user-initiated changes only. |
| **Model** | Exponential moving average (EMA) per `(light_id, mode, time_period, weather_class)` combination. Two parallel bucket sets: (1) **weather-agnostic** `mode:period:any` from ALL rows — threshold 5+ (`MIN_ADJUSTMENTS`). (2) **weather-specific** `mode:period:<weather>` from rows with a non-NULL `weather_class` — threshold 3+ (`MIN_ADJUSTMENTS_WEATHER`). `get_overlay(mode, period, weather)` merges them at read time: weather-specific overrides per-light, `any` is the floor. No ML library needed — pure math. |
| **Output** | Adjusted light state values that overlay `ACTIVITY_LIGHT_STATES`. Example: if the user consistently sets bedroom lamp to bri=180 during working/night on rainy days (vs hardcoded 150), the learner outputs `{"2": {"bri": 180}}` for that `working:night:rain` bucket. |
| **Inference frequency** | Recalculated daily at 4 AM. Applied on every mode change via the existing `_resolve_activity_state()` path. |
| **Integration point** | New `LightingPreferenceLearner` produces an overlay dict matching the `ACTIVITY_LIGHT_STATES` structure. `AutomationEngine._apply_mode()` checks for learned preferences first, falls back to hardcoded values for any missing slots. The weather dimension is fed by `light_adjustments.weather_class` (auto-resolved at log time by `EventLogger`). **Colorspace safety:** if a mode's hardcoded state uses `ct`, any learner-overlayed `hue`/`sat` is silently dropped at the `hue_service.set_light` layer (CT and HSB are mutually exclusive on the Hue bridge). This was the root cause of the April 2026 "greenish bedroom" bug — a learner that had seen the user set warm amber values during relax was re-applying `hue`/`sat` to working-mode CT commands, and the bridge was merging them into tinted "white". The fix lives in the set_light layer, so learner output never needs to know about colorspace. |
| **Suggestion pipeline (2026-05-18)** | `LightingPreferenceLearner.scan_for_suggestions` runs hourly via `RuleEngineService.brightness_scan_loop`. It looks for `(light, mode, period, weather)` buckets with ≥3 user-triggered rows in the last 14 days whose `bri_after` values land within ±20% of their mean, dedupes against existing weather-specific learned prefs, and emits a `rule_suggestions` row with `kind="brightness"`. The row fans out via WS `brightness_suggestion` + `NotifierService.emit_suggestion` (Accept/Dismiss action buttons on desktop toast + ntfy.sh iPhone push). User accept calls `write_learned_pref` which transitions the bucket from heuristic-driven to learned; the Layer-5 fade-out gate (`has_weather_pref`) then suppresses the heuristic for that bucket. |
| **Cold start** | Hardcoded `ACTIVITY_LIGHT_STATES` remain the defaults. Learned values only override when 5+ manual changes exist for a given `(light, mode, period)` cross-weather bucket; weather-specific overrides require 3+. |
| **Storage** | `data/models/lighting_prefs.json` — simple JSON dict of learned values |
| **Expected improvement** | Fewer manual corrections over time. Measurable as: manual light adjustments per day trending downward. |

**EMA formula:**

```python
# For each (light_id, mode, time_period) with 5+ adjustments:
alpha = 0.3  # Recent adjustments weighted ~3x more than older ones
for adjustment in sorted_by_timestamp:
    learned_bri = learned_bri * (1 - alpha) + adjustment.bri_after * alpha
```

**Files touched:**
- New `backend/services/ml/lighting_learner.py`
- `backend/services/automation_engine.py` — `_apply_mode()` merges the learner overlay on top of `ACTIVITY_LIGHT_STATES`; `_functional_weather_brightness` shim threads `has_weather_pref` set through for the Layer-5 fade-out gate (2026-05-18)
- `backend/services/hue_service.py` — `set_light` enforces CT/HSB exclusivity so learner-overlayed hue/sat never contaminates a CT command (prevents the "greenish bedroom" tint)
- `backend/services/event_logger.py` — `log_light_adjustment` now auto-resolves `weather_class` via injected `WeatherService` (2026-05-18)
- `backend/services/light_state_calculator.py` — `LUX_WEATHER_BASELINE_SHIFT` (Layer 2) + `apply_lux_multiplier` accepts `weather_class`; `FUNCTIONAL_WEATHER_BRIGHTNESS` restructured to 3-axis `(mode, period, condition)` grid (Layer 1); `get_functional_weather_multiplier` helper shared with `screen_sync.py` (2026-05-18)
- `backend/services/rule_engine_service.py` — `brightness_scan_loop` hourly background task; `scan_and_emit_brightness_suggestions`, `emit_brightness_suggestion`, `accept_brightness_suggestion`, `dismiss_brightness_suggestion`, `set_brightness_suggestion_deps` late-bind (2026-05-18)
- `backend/services/notifier_service.py` — `emit_suggestion` method + `Actions` header for ntfy.sh push action buttons + WS `actions` payload field (2026-05-18)
- `backend/services/pc_agent/desktop_notifier.py` — `QPushButton` row in toast when `payload.actions` non-empty; threaded HTTP POST on click (2026-05-18)
- `backend/api/routes/rules.py` — `POST /brightness-suggestion/accept/{sid}` + `POST /brightness-suggestion/dismiss/{sid}` (2026-05-18)
- `backend/models.py` + `backend/database.py` — `light_adjustments.weather_class` migration; `rule_suggestions.kind`+`payload` migration + `rule_id` NOT NULL relaxation via table-rebuild (2026-05-18)
- `frontend-svelte/src/lib/components/BrightnessSuggestionCard.svelte` + `stores/brightnessSuggestion.js` + WS handlers in `stores/init.js` + mount on `routes/+page.svelte` (2026-05-18)

---

### 3.4 Camera Presence & Posture

**Phase:** 2 (Priority 4)

**Historical problem (retired):** An early proposal treated camera absence as a
faster form of "Away" detection than the Windows input-idle path. Current
camera behavior is room-presence sensing only: 15 consecutive absent frames at
an approximately two-second cadence yield approximately 30 seconds of sustained
absence before the camera reports `idle`. Explicit away/home state is owned by
`AwayManager` and the current presence/away-management path, not camera absence.

**Current solution:** Latitude person authority is YOLO26n-pose/OpenVINO. MediaPipe remains supporting face/pose localization and emotion evidence after YOLO grants person authority; Latitude Couch posture is currently suppressed upstream.

**Current Desktop desk-posture status (2026-08-27):** The Latitude path below is
not the current desk-posture authority. `zone=desk` and desk posture come from
the Windows desktop `pc_agent` in `backend/services/pc_agent/emotion_capture.py`.
Issue #56 remains open after bounded live calibration: current Desktop framing
used the shoulder fallback on every usable labeled frame, and deliberate upright
produced lower shoulder ratios than deliberate slouch. A reviewed candidate that
reversed that direction with `<=0.34` upright / `>=0.40` slouched passed focused
tests but failed live normal-posture stability, committing back to `slouched`
while normal posture was held. Production code was rolled back unchanged. Before
future threshold tuning, collect a longer raw-ratio normal-posture window around
any false transition; do not infer a safe replacement threshold from the failed
candidate. Bed-zone posture remains out of scope for #56.

**Deployed #198 authority promotion (2026-08-30; `b49c687`).**
The validated YOLO26n-pose/OpenVINO challenger is live as the Latitude
**person-authority gate**. `CameraService` still owns the webcam, lux,
lifecycle/watchdog, and MediaPipe supporting diagnostics.

- YOLO decides whether a real person is authoritative: threshold `0.25` with a three-frame positive dwell.
- Confidence `<=0.01`, model unavailability, or inference failure is **unknown/blinded**, never explicit absence and never silent MediaPipe fallback.
- YOLO absence blocks furniture-only MediaPipe face/pose from manufacturing physical presence.
- After YOLO confirms a person, strong face or valid MediaPipe pose evidence may add conservative `couch` localization; the old recent-face anchor is not required after YOLO establishes person authority. If supporting localization is unavailable, the person remains present with `zone=None`; YOLO presence alone never means Couch.
- Latitude Couch posture remains suppressed because there is no approved consumer.
- Desktop is the separate bedroom locator: accepted close face -> Desk; calibrated distant-pose geometry -> Bed after three frames; ambiguity abstains. Bed localization does not infer Bed posture or Sleeping.
- Strong physical-source conflicts resolve by freshness in `PresenceFusion`.
- Person count remains diagnostic until explicit multi-person validation.

Calibration evidence from 2026-08-28 remains the promotion basis: 120 empty/furniture frames had zero detections >=0.10; normal couch was 88/88 detected (0.308-0.894); natural couch/lean and lying sequences were fully detected; at two exact MediaPipe furniture-pose 0.99 failures, YOLO was only 0.134/0.169. Near-closed-lid testing produced 59/59 abstentions, max 0.00413. Timed inference was ~38.9 ms median / 49.1 ms p95. Post-deploy real Couch acceptance is tracked in #198; post-deploy real Bed acceptance is tracked in #201.

The Ultralytics checkpoint/export metadata records AGPL-3.0. Keep that licensing constraint explicit in any future distribution/commercialization review even though HomeHub's current use is local runtime inference.


| Attribute | Value |
|-----------|-------|
| **Input** | 720p webcam frames from Dell Latitude built-in camera via OpenCV `VideoCapture`. Captured at 640×480 for inference (bumped from 320×240 on 2026-04-19 after observing marginal face-detection gains and better future-feature headroom — requires lux recalibration on any change). |
| **Preprocessing** | Capture one frame every 2 seconds (not continuous video). `cv2.resize()` downsample is a safety no-op when the webcam honors the capture-resolution hint. No image enhancement. |
| **Model** | YOLO26n-pose OpenVINO IR (FP32, 640 input) gates real-person presence. MediaPipe BlazeFace/BlazePose remain supporting localization/emotion evidence after authority. |
| **Output classes** | Latitude presence: `present` / `absent` / `unknown`, with `detection_source=yolo` when authority is enabled. Supporting Latitude zone is `couch` / `None`; Couch requires YOLO person authority plus trusted MediaPipe localization. Latitude Couch posture is suppressed. Desktop observations independently provide `desk` / `bed` / `None`; Bed is pose-localized and does not imply posture. |
| **Inference frequency** | Latitude approximately every 2 seconds. YOLO present requires 3 consecutive qualifying frames; explicit absence retains CameraService downstream debounce/consumer safeguards. Unknown authority does not advance absence. |
| **Integration point** | `CameraService` publishes Latitude observations to `PresenceFusion`; Desktop `emotion_capture.py` posts source-qualified observations through `/api/camera/observation`. Physical consumers should use fused strong-zone/freshness APIs, not raw process guesses. |
| **CPU cost** | Latitude YOLO calibration measured ~38.9 ms median / 49.1 ms p95; MediaPipe supporting passes remain inside the two-second poll budget. |
| **RAM** | OpenVINO/YOLO + MediaPipe/OpenCV; verify live RSS rather than relying on the old MediaPipe-only estimate. |
| **Cold start** | YOLO and MediaPipe use pretrained artifacts. Authority initialization failure abstains rather than silently falling back to MediaPipe person authority. |

**Posture classification logic (shipped 2026-04-19, commit `1afb41a` + `4ad373a`):**

```python
# From MediaPipe BlazePose landmarks (normalized 0–1 coords, Y=0 top)
shoulder_y = mean(left_shoulder.y, right_shoulder.y)  # visible only
hip_y      = mean(left_hip.y,      right_hip.y)       # visible only
delta      = hip_y - shoulder_y   # positive when hips below shoulders

if delta >= POSTURE_UPRIGHT_MIN_DELTA:   # 0.12 — midpoint of observed 0.20 / 0.05
    posture = "upright"    # Working at desk, standing, sitting up
else:
    posture = "reclined"   # Lying down; torso axis horizontal on-screen

# When shoulders or hips aren't visible (face-only detection, pose miss):
# posture = None. The hysteresis layer preserves the last committed value
# through these blanks rather than treating None as a reset — pose at
# Anthony's 2–3m corner distance only fires on ~1 in ~10 polls, so
# resetting on None would prevent any commit from ever happening.
```

**Mode disambiguation from posture:**

| Current Detection | + Posture | Refined Mode |
|-------------------|-----------|-------------|
| gaming (process) | upright | gaming (confirmed) |
| watching (process) | reclined | watching (confirmed) |
| idle (no process) | upright at desk *(desktop pc_agent)* | likely working (browser) |
| idle (no process) | reclined at couch *(Latitude)* | likely watching/relaxing |
| any | 15 consecutive absent frames at an approximately two-second cadence | approximately 30 seconds of sustained absence before reporting `idle` (engine signals `signal_presence("camera")` on return; away/home remains `AwayManager`-owned) |

*Note: post 2026-05-27 Latitude relocation, `zone=desk` is sourced from the desktop pc_agent (not the Latitude camera). The Latitude sees only the couch.*

**Ambient light measurement — adaptive brightness (shipped April 18 2026):**

The same webcam frame used for face detection produces a grayscale-mean
reading for the standard camera-lux brightness multiplier, which currently
applies to `relax` only. Gaming and watching have a separate bedroom-lux,
screen-sync envelope; working has no standard camera-lux multiplier.
Implementation details:

```python
# Per-frame in camera_service.py
gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
raw_lux = gray.mean()                          # 0-255 scale
self._ema_lux = α*raw + (1-α)*self._ema_lux    # α = 0.3, 2s polling → ~20s to 95%

# Per-tick in automation_engine.py
effective = ema_lux - baseline_lux + 90        # shift curve by calibrated baseline
multiplier = piecewise_linear(                 # LUX_CURVE anchors:
    effective,                                 #   20  → 1.30 (pitch dark, max lift)
    [(20, 1.30), (40, 1.20),                   #   40  → 1.20 (dim room)
     (90, 1.00), (180, 0.85)]                  #   90  → 1.00 (at calibrated baseline)
)                                              #   180 → 0.85 (bright room, dim)
state[light]["bri"] *= multiplier              # per-light, post mode_brightness_config
```

**Calibration:** auto-exposure must be off — otherwise the sensor
compensates and `gray.mean()` becomes a constant. `POST /api/camera/calibrate`
iteratively picks a fixed exposure in `[-12, 0]` whose steady-state
reading lands in `[60, 180]`, then records that reading as `baseline_lux`.
The measurement cadence intentionally mirrors `poll_loop` (sleep, single
frame) so auto-gain control (AGC) reaches its idle state — a prior
burst-mode binary search inflated readings by ~5× because AGC wound up
high during rapid frame reads but settled down between sparse live polls.

**Guardrails:**
- `LUX_MODES = {relax}` for the standard camera-lux multiplier. `gaming` and
  `watching` use the separate bedroom-lux screen-sync envelope where supported;
  `working`, `cooking`, and `social` have no standard camera-lux multiplier.
- Mode-scene overrides (`activate_scene` path) bypass the multiplier
  entirely — explicit intent wins over adaptation.
- Manual light overrides (4h timeout) are filtered downstream of the
  multiplier, so hand-set lamps aren't re-modulated.
- Hysteresis: skip re-apply if multiplier change < 3%.
- Stale readings (> 30s old) ignored — protects against paused camera.
- Kitchen-pair rule preserved (multiplier is a scalar, scales both L3/L4
  identically).
- Post-sunset CT cutoff (`ct ≥ 333`) untouched — multiplier only affects
  `bri`, never color.

**Config:** `lux_calibration_config` in `app_settings` —
`{exposure_value, target_lux, baseline_lux, calibrated_at}`. Missing
`baseline_lux` (legacy configs from before Apr 18) falls back to the
default curve center of 90, preserving old behavior until recalibration.

**Privacy (critical):**
- Frames are `numpy.ndarray` objects in the camera thread. Never serialized to
  disk, network, or log. Never exposed via any API or WebSocket endpoint.
- Only derived labels (`present_upright`, `absent`, etc.) and ambient lux values
  are stored in the database.
- Explicit opt-in toggle required in Settings. Camera is disabled by default.
- Dell Latitude hardware camera LED activates when capturing — provides physical
  indicator that cannot be bypassed by software.
- A `CAMERA_ENABLED` env var / app_setting controls the feature. The service
  does not initialize if disabled.

**Files (shipped Phase 2a + Adaptive Lux):**
- `backend/services/camera_service.py` — face detection, calibration, EMA lux, poll loop
- `backend/api/routes/camera.py` — status, enable, calibrate endpoints (no image streaming)
- `backend/services/automation_engine.py` — `_apply_lux_multiplier`, `lux_to_multiplier`, camera activity reports
- `frontend-svelte/src/routes/settings/+page.svelte` — Camera toggle + Calibrate button + live lux/baseline/multiplier readout
- `frontend-svelte/src/lib/stores/camera.js` + `init.js` — camera store, WS handler
- `tests/test_camera_service.py` + `tests/test_lux_multiplier.py` — 55 tests

#### 3.4.1 Shipped: bedroom lux channel (D4, 2026-06-01/02)

**Status:** Shipped — `LuxChannel` (`backend/services/lux_channel.py`) + desktop lux API routes + `emotion_capture.py` fixed-exposure lux sampler with bounded auto-exposure recovery. The pre-ship design described below ("fuse at `_read_fresh_camera_lux`") was revised during implementation; the actual shipping architecture differs in several key ways but the original rationale (two baselines required, zone-weighting stays Latitude-only, no cross-room contamination) still holds and is documented in `screen_sync.py`.

**What shipped.**
- New `backend/services/lux_channel.py` — `LuxChannel` class: `ema_lux` / `baseline_lux` / `last_lux_update`, `update()` (EMA + stale-reset semantics matching `CameraService`), `is_fresh()`, `set_baseline()`, `status()`. Property names are duck-typed against `CameraService` so a consumer can read either source identically.
- `app.state.bedroom_lux` wired in `backend/bootstrap.py` as `LuxChannel("bedroom")`, seeded from `desktop_lux_calibration_config` at boot.
- `backend/api/routes/camera.py` — 5 new `/api/camera/desktop/lux*` endpoints: `POST /desktop/lux` (ingest sample), `GET /desktop/lux` (snapshot), `POST /desktop/lux/calibrate/request` (flag calibration for agent), `GET /desktop/lux/calibrate/pending` (agent poll), `GET/POST /desktop/lux/calibration` (load/persist `{exposure, baseline_lux, target_lux, calibrated_at}`). App_settings keys: `desktop_lux_calibration_config` + `desktop_lux_calibrate_requested`.
- `backend/services/pc_agent/emotion_capture.py` — every ~25s briefly switches from auto to the calibrated fixed exposure, averages `gray.mean()`, restores auto on the same CAP_DSHOW handle, probes recovery frames, and keeps the handle open when recovery is healthy. Commit `7107bda` recycles the handle only when auto restore fails or the post-auto image collapses toward black, preventing Brio LED/reopen churn while retaining recovery from the real manual-dark failure. A post-reopen trust gate requires two consecutive actual inference frames to recover to at least 40% of the pre-sample brightness (floor 8 gray-mean); dark frames abstain, at most one additional handle recycle is allowed after 6s, and persistent darkness then keeps the handle open but non-authoritative until recovery or lifecycle reset. Samples POST to `/api/camera/desktop/lux`; self-calibration still uses `search_exposure` + `_run_lux_calibration`.
- `backend/services/screen_sync.py` — the bedroom channel is consumed HERE (NOT fused at `_read_fresh_camera_lux`). The screen-sync route (`receive_screen_color` in `automation.py`) reads `app.state.bedroom_lux` directly and passes the multiplier into `ScreenSyncService.get_cap` / `get_floor` via `_scale_for_ambient`. Gaming + watching across all time periods; L5 excluded (glare source). `_AMBIENT_LIFT_MODES = frozenset({"gaming", "watching"})`, `_AMBIENT_LIFT_EXCLUDE_LIGHTS = frozenset({"5"})`, ceiling 1.40×.
- Zone / posture for the watching-desk L2 cap is now sourced from `app.state.presence` (PresenceFusion) in the screen-color route, not the raw Latitude camera — fixes the silent regression where the watching-at-desk L2 cap (180) stopped firing for screen-sync after the 2026-05-27 camera relocation.

**How implementation diverged from the pre-ship plan.**
- The store is `LuxChannel` (not a separate `desktop_lux_service.py`).
- Endpoints are `/api/camera/desktop/lux*` (not `/api/desktop_camera/*`).
- The bedroom channel is NOT fused at `_read_fresh_camera_lux`; the standard automation lux path (Latitude camera only) is unchanged. The desktop channel feeds screen-sync only — the scoped consumer for the room the lamps live in.
- The app_setting is `desktop_lux_calibration_config` (not `desktop_camera_baseline_lux`).
- No separate `desktop_camera_lux_enabled` toggle; the sampler piggybacks on the existing `emotion_capture.py` capture cadence.
- D1 path lighting (`PATH_LIGHT_CURVE` + `path_light_brightness` in `light_state_calculator.py`) also shipped in this wave — `desk_exit_kitchen_service.py` and `transit_lighting_service.py` now measure-then-hold lux before boosting corridor/kitchen brightness so the boosted fixtures don't feed back into the reading.

**Original design rationale (still valid).** The cross-room contamination argument that motivated this work (a bright living room must not dim bedroom lamps during gaming) is confirmed by the live bug it closed on 2026-06-02: the living-room Latitude mult of 0.897 was throttling the bedroom gaming floors before Part E switched screen-sync to the bedroom channel. Zone-weighting stays Latitude-only (the desktop's face-filling viewport can't be meaningfully zone-weighted). Two baselines are required (`lux_calibration_config` for the Latitude, `desktop_lux_calibration_config` for the bedroom Brio).

**Why this lives here and not in a separate ADR.** This project doesn't use formal ADRs — architectural decisions live alongside the spec they extend. The decision is a natural successor to §3.4's single-source camera model, and the trade-offs (Latitude vs desktop, zone vs whole-frame, baseline divergence) compose with the existing camera service. Carving it into a separate doc would fragment the read path.

---

### 3.5 Smart Screen Sync

**Phase:** 2 (Priority 5)

**Problem:** `screen_sync_agent.py` averages all pixels in the center 60% of the
screen. This produces washed-out colors — a game with a bright UI bar and dark
gameplay area averages to muddy brown instead of picking the dominant mood color.

**Solution:** Use K-means clustering to find the dominant aesthetic color rather
than the arithmetic mean.

| Attribute | Value |
|-----------|-------|
| **Input** | Screen capture frames from `mss` (existing pipeline). Already downsampled to ~100x60 pixel grid, center 60% cropped. |
| **Algorithm** | `MiniBatchKMeans(n_clusters=5)` from scikit-learn. Cluster the pixel colors, then select the cluster with highest saturation and reasonable luminance (0.15-0.85 range). Falls back to largest cluster if no saturated cluster found. |
| **Inference frequency** | Every 2.5 seconds (existing `CAPTURE_INTERVAL`) |
| **Integration point** | Replace `capture_dominant_color()` in `screen_sync_agent.py` |
| **CPU cost** | <10ms for MiniBatchKMeans on 6000-pixel grid (negligible increase over current average) |
| **RAM** | <1MB additional |

**Color selection logic:**

```python
from sklearn.cluster import MiniBatchKMeans

kmeans = MiniBatchKMeans(n_clusters=5, batch_size=100)
kmeans.fit(pixels)  # pixels: Nx3 RGB array

# Score each cluster: prefer saturated, reasonably bright colors
best_score = -1
for center in kmeans.cluster_centers_:
    h, s, v = colorsys.rgb_to_hsv(*(center / 255.0))
    if 0.15 < v < 0.85 and s > 0.2:
        score = s * 0.7 + (1.0 - abs(v - 0.5)) * 0.3
        if score > best_score:
            best_score = score
            dominant_color = center

# Fall back to largest cluster if no good candidate
if best_score < 0:
    largest = np.argmax(np.bincount(kmeans.labels_))
    dominant_color = kmeans.cluster_centers_[largest]
```

**Files touched:**
- `backend/services/pc_agent/screen_sync_agent.py` — Replace average-RGB with K-means

---

### 3.6 Music Selection

**Phase:** 2 (Priority 6)

**Problem:** `MusicMapper.pick_playlist()` uses a hardcoded time-of-day vibe
preference to choose between playlists mapped to each mode. It doesn't learn
from the user's actual play/skip behavior.

**Solution:** Multi-armed bandit with Thompson sampling. Each (mode, time_period,
weather_class, favorite_title) is an "arm." Plays and accepted suggestions are rewards; skips
and dismissed suggestions are penalties. The bandit explores naturally while
exploiting known preferences.

Phase B (2026-05-12): `weather_class` added as the third dimension of the arm key so the
bandit learns context-aware playlist preferences (e.g. "thunderstorm relax evening" vs "clear
relax evening"). Legacy 3-tuple arms (`mode|period|title`) auto-migrate to 4-tuple
(`mode|period|any|title`) on load — idempotent, no history is lost. New weather-specific arms
warm-start from the corresponding `any` arm's accumulated priors.

| Attribute | Value |
|-----------|-------|
| **Input** | `sonos_playback_events` (event_type, favorite_title, mode_at_time, triggered_by, weather_class), `mode_playlists` (mode-to-favorite mappings with vibe tags) |
| **Algorithm** | Thompson sampling with Beta distribution priors. Each arm has parameters (alpha, beta). Reward increments alpha; penalty increments beta. Sample from Beta(alpha, beta) to rank arms. |
| **Inference frequency** | On every mode change that triggers auto-play |
| **Integration point** | Replace `_TIME_VIBE_PREFERENCE` heuristic in `MusicMapper.pick_playlist()` |
| **CPU cost** | <1ms (sampling from Beta distributions) |
| **RAM** | <1KB (Beta parameters per arm) |
| **Cold start** | Beta(3,1) for vibes matching the time-of-day heuristic, Beta(1,1) for all others. New weather-specific arms inherit the corresponding `any` arm's priors (warm-start). |
| **Storage** | `data/models/music_bandit.json` — dict of `{"{mode}|{period}|{weather}|{title}": [alpha, beta]}`. Legacy 3-pipe keys auto-migrate to 4-pipe on load. |

**Reward/penalty mapping:**

| Event | Effect |
|-------|--------|
| Auto-play → user keeps playing (no skip for 60s+) | alpha += 1 |
| User manually plays this favorite during this mode | alpha += 2 |
| Suggestion accepted | alpha += 1 |
| Auto-play → user skips within 30s | beta += 1 |
| Suggestion dismissed | beta += 0.5 |

**Exploration:** 10% permanent exploration rate (sample uniformly instead of
from Beta) to prevent premature convergence and discover new preferences.

**Files touched:**
- New `backend/services/ml/music_bandit.py`
- `backend/services/music_mapper.py` — Replace vibe heuristic with bandit selection

---

## 4. Data Pipeline

### Training Data Sources

All training data comes from SQLite event tables already being populated by
`EventLogger`. No new data collection is needed for Phase 1.

| Table | Records Per Day | Training Use | Retention |
|-------|-----------------|-------------|-----------|
| `activity_events` | 5-20 (mode transitions) | Behavioral predictor, rule engine | 90 days |
| `light_adjustments` | 10-50 (manual changes) | Lighting preference learner | 90 days |
| `sonos_playback_events` | 10-50 (play/skip/volume) | Music bandit rewards | 90 days |
| `scene_activations` | 2-10 | Scene preference analysis | 90 days |

### Feature Engineering

A shared `FeatureBuilder` class queries SQLite and produces pandas DataFrames:

```python
class FeatureBuilder:
    """Builds feature matrices from event tables for ML training."""

    async def build_mode_features(self, days: int = 60) -> pd.DataFrame:
        """Build features for behavioral predictor training."""
        # Queries activity_events, joins weather cache, computes temporal features
        # Returns DataFrame with columns: hour, day_of_week, is_weekend,
        #   previous_mode, previous_duration, weather, season, etc.
        # Target column: mode

    async def build_lighting_features(self, days: int = 90) -> pd.DataFrame:
        """Build features for lighting preference learning."""
        # Queries light_adjustments where trigger IN ('ws', 'rest', 'all_lights')
        # Returns DataFrame: light_id, mode, time_period, bri_after, ct_after, etc.

    async def build_music_features(self, days: int = 90) -> pd.DataFrame:
        """Build reward/penalty signals for music bandit."""
        # Queries sonos_playback_events with event timing analysis
        # Returns DataFrame: mode, time_period, favorite_title, reward (0 or 1)
```

### Model Versioning

`validation_accuracy` measures raw booster accuracy on the last 15% of rows in
chronological order. Older metadata calls the same score `accuracy_7d`. The
predictor status retains that legacy key as null. The separate
`/api/learning/accuracy?days=7` endpoint measures labeled, applied decisions
across sources.

The predictor rejects a model whose saved binding conflicts with its file or
ordered labels. Missing or unverified calibration limits predictions to shadow
logging, even when the stored preference is active. Only a matching fit can
supply actionable confidence. Filtering new quarantined audio labels cannot
recover the source trust of older labels already copied into activity history.

Models are stored in `data/models/` with a metadata file:

```json
// data/models/model_meta.json
{
    "mode_predictor": {
        "version": "2026-04-20T04:00:00",
        "validation_accuracy": 0.82,
        "training_rows": 1847,
        "training_window_days": 60,
        "status": "active"  // or "shadow", "demoted"
    },
    "lighting_prefs": {
        "version": "2026-04-20T04:00:00",
        "lights_with_learned_values": 3,
        "total_adjustments_used": 234,
        "status": "active"
    },
    "audio_classifier": {
        "version": "pretrained-yamnet-v1",
        "status": "active"
    }
}
```

### No External Data

All training data comes from the system itself. The only optional external
augmentation is weather conditions from the cached OpenWeatherMap response
(already fetched every 10 minutes by `WeatherService`).

---

## 5. Model Selection & Rationale

| Feature | Model | Size | Inference (CPU) | Why This Model | Why Not Alternatives |
|---------|-------|------|-----------------|----------------|----------------------|
| Audio classification | YAMNet (TFLite/ONNX) | 50-200MB | 15-30ms | Pretrained on AudioSet (2M+ clips, 521 classes). Covers all needed audio types. No user data needed for cold start. | Whisper: 1.5GB+, 1-2s inference, designed for speech-to-text not classification. Custom CNN: needs labeled training data we don't have. |
| Mode prediction | LightGBM | <1MB | <1ms | Handles tabular data with mixed types (categorical + numeric). Trains in seconds. Natively handles missing features. | Neural nets: overfit on small tabular data (<10K rows). Random forest: works but slower training and larger model. |
| Lighting preferences | EMA (not ML) | <1KB | <1ms | The signal is simple: "user keeps setting this light to X." A weighted average is the mathematically correct estimator for a slowly-drifting preference. | Any ML model is overkill. Linear regression works but EMA adapts to drift naturally. |
| Presence / localization | YOLO26n-pose OpenVINO + MediaPipe | YOLO IR ~12MB + MediaPipe assets | YOLO ~39ms median on Latitude calibration | YOLO is empirically robust against the apartment furniture false-positive that defeated MediaPipe-only authority; MediaPipe remains useful for supporting localization after person authority. | YOLO alone does not establish Couch location or multi-person semantics; MediaPipe alone is not trustworthy person authority in the Latitude view. |
| Screen sync | MiniBatchKMeans | <1MB | <10ms | Finds color clusters in pixel data. Picks the most visually dominant saturated color. Algorithmic, not statistical. | Deep saliency models: 100MB+, need GPU for real-time. Histogram peak detection: simpler but misses multi-modal distributions. |
| Music selection | Thompson sampling | <1KB | <1ms | Natural exploration/exploitation balance for single-user preference learning. Converges quickly with ~20 plays per arm. No training step needed. | Collaborative filtering: impossible (single user). Content-based: needs audio features we don't have. |

### Total Resource Overhead

| Resource | Budget | Breakdown |
|----------|--------|-----------|
| CPU (sustained) | <10% | Audio 5% + Camera 2% + others <1% each |
| RAM (peak) | ~200-500MB working estimate | Audio model + OpenVINO/YOLO + MediaPipe/OpenCV + other ML services; verify live RSS before tightening the budget. |
| Disk | <250MB | Model files + metadata |

---

## 6. Integration Architecture

### Integration Patterns

ML components integrate with the existing codebase using five patterns that
match the established service conventions:

**Pattern 1: Activity Source**
ML components that detect what the user is doing report to the automation engine
via the existing activity report interface:

```python
# Camera uses this pattern
await automation.report_activity(mode="idle", source="camera")  # away mode retired 2026-04-28
```

The existing `MODE_PRIORITY` dict arbitrates between sources. Camera "absent"
produces a faster `idle` report; it does not report `away`. Activity reports also feed into
`ConfidenceFusion` as signal inputs (Pattern 5).

With `--classifier` alone, YAMNet runs in shadow mode. Both shadow and
active modes send decision reports to `POST /api/learning/audio-decision`.
This endpoint updates source trust and logs decisions. It submits no signal to fusion.

With `--classifier --active`, qualifying YAMNet signals also request a mode
through `POST /api/automation/activity` with `source=audio_ml`. Sustained
silence requests `idle` and game audio requests `watching`. The engine can
submit a signal to fusion even if it declines the mode change. The RMS
quiet signal alone makes no mode request.

The repository launcher `scripts/start-supervisor.ps1` passes both flags.
Setup copies the launcher, so an installed copy can have different flags.

**Pattern 2: Prediction Replacement**
The behavioral predictor replaces the rule engine's `check_rules()` with a
richer prediction:

```python
# In AutomationEngine.run_loop(), where check_rules() is called today:
prediction = await ml_predictor.predict_mode(context)
if prediction and prediction["confidence"] >= 0.70:
    # Suggest or auto-apply based on confidence threshold
    ...
elif rule_prediction := await rule_engine.check_rules():
    # Fallback to frequency-based rules
    ...
```

**Pattern 3: Overlay**
The lighting learner produces values that override hardcoded defaults without
replacing the entire system:

```python
# In AutomationEngine._resolve_activity_state():
hardcoded = ACTIVITY_LIGHT_STATES[mode][period]
learned = lighting_learner.get_preferences(mode, period)
# Merge: learned values override hardcoded, missing slots keep defaults
final = {**hardcoded}
for light_id, prefs in learned.items():
    if light_id in final:
        final[light_id] = {**final[light_id], **prefs}
```

**Pattern 4: Callback**
ML services register for mode changes to capture training signals:

```python
# In backend/bootstrap.py's composition/lifecycle path:
automation.register_on_mode_change(ml_logger.on_mode_change)
automation.register_on_mode_change(music_bandit.on_mode_change)
```

**Pattern 5: Fusion Signal Reporting**
Signal sources that produce mode predictions with confidence scores report to
the confidence fusion service, which computes a weighted ensemble across all
active signals:

```python
# In AutomationEngine.report_activity() — any activity source:
fusion.report_signal("process", mode, confidence=1.0)
fusion.report_signal("camera", mode, confidence=0.9)
fusion.report_signal("audio_ml", mode, confidence=0.8)

# Rule engine reports matched rules:
fusion.report_signal("rule_engine", rule.predicted_mode, rule.confidence)
```

Every fusion voter also writes a per-arrival shadow row to `ml_decisions`
(`applied=False, broadcast=False`) so per-source accuracy is queryable
directly without reconstructing it from `factors.signal_details` on fusion
rows. Rule engine got this on 2026-04-28 (`7b64644`); process lane on
2026-04-29 (`86aa880`); camera and audio_ml have written from their own
service code since their respective ship dates.

The 4 fusion sources are defined in `confidence_fusion.SIGNAL_SOURCES`. The
behavioral predictor was stripped from fusion on 2026-04-27 (see v3 changelog
in §15) — it still runs in shadow mode and logs to `ml_decisions`, but does
not vote.

During 22:00–06:00 local, `LATE_NIGHT_PROCESS_WEIGHT_FACTOR = 0.6` decays the
process lane so stale dev tools don't lock the fused mode to "working" against
clear camera/audio evidence (`confidence_fusion.py:23-29, 206-214`).

Each cycle, `fusion.compute_fusion()` returns a `FusionResult` with fused mode,
fused confidence, per-signal breakdown, and action flags (`auto_apply`,
`can_override`). These are diagnostic flags only: the automation engine logs
each result as non-applied shadow evidence and broadcasts the full result in
every pipeline state update so the dashboard can render signal gauges in
real-time.

### WebSocket Events

New event types for ML status and predictions:

| Type | Trigger | Data |
|------|---------|------|
| `ml_prediction` | On prediction (auto-applied or suggested) | `{predicted_mode, confidence, source, factors, applied}` |
| `ml_status` | On model health change | `{model_name, status, last_trained, accuracy}` |
| `ml_decision` | On any mode switch | `{mode, decision_chain, factors}` (see Explainability) |
| `pipeline_state` | On state change (throttled to 1s) | Now includes a `fusion` field with `{fused_mode, fused_confidence, agreement, auto_apply, can_override, signals: {process, camera, audio_ml, rule_engine}}` for each active signal |

### Fusion Diagnostic Thresholds (Current Mechanism)

This section documents the committed, shadow-only confidence-fusion mechanism.
It is not the canonical target trust ladder for lighting, music, notifications,
projector control, guest actions, or other consequences.

Applies only to the fused ensemble score:

```
>=92% fused confidence + 80% agreement
                         →  `can_override=True` diagnostic flag
>=95% fused confidence  →  `auto_apply=True` diagnostic flag
all confidence levels   →  Log non-applied shadow evidence; do not actuate
```

---

## 7. Decision Explainability

Every mode switch — whether from ML, rule engine, time rules, or manual
override — gets a decision log entry explaining why.

### Decision Log Schema

New SQLAlchemy model in `backend/models.py`:

```python
class MLDecision(Base):
    """Records every mode decision with reasoning chain."""

    __tablename__ = "ml_decisions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime(timezone=True), default=utcnow, index=True)
    predicted_mode = Column(String(50), nullable=False)
    actual_mode = Column(String(50), nullable=True)  # Filled on next transition
    applied = Column(Boolean, nullable=False)         # Was the prediction acted on?
    confidence = Column(Float, nullable=True)
    decision_source = Column(String(30), nullable=False)  # fusion / ml / rule_engine / process / camera / audio_ml / lighting_learner / zone_posture_rule (dormant since 2026-05-27) / manual
    factors = Column(JSON, nullable=True)             # Reasoning chain
```

### Factors Structure

```json
{
    "factors": [
        {
            "source": "process_detection",
            "signal": "LeagueofLegends.exe detected",
            "weight": 0.95
        },
        {
            "source": "behavioral_model",
            "signal": "Friday 8pm: gaming 82% (47 historical Fridays)",
            "weight": 0.82
        },
        {
            "source": "camera_posture",
            "signal": "present_upright (desk posture)",
            "weight": 0.70
        },
        {
            "source": "audio_classifier",
            "signal": "game_audio detected",
            "weight": 0.75
        }
    ],
    "final_confidence": 0.95,
    "decision": "auto_applied",
    "fallback_used": false
}
```

### Frontend Display

- **Analytics page:** Timeline of decisions with expandable reasoning per entry.
  Each entry shows: timestamp, mode, source, confidence, and a collapsible
  list of contributing factors.
- **ModeSuggestionToast:** Enhanced with a brief reason string:
  "Gaming suggested: League detected + Friday 8pm pattern" (truncated to 
  most significant 2 factors).
- **Settings page:** "Recent Decisions" card showing last 10 decisions with
  accuracy (predicted vs actual).

---

## 8. Privacy & Security

### Camera

| Guarantee | Implementation |
|-----------|---------------|
| Frames never touch disk | `numpy.ndarray` in camera thread, overwritten each cycle |
| Frames never leave process | No API endpoint, no WebSocket stream, no network I/O with frame data |
| Only labels persist | `"present_upright"`, `"absent"`, `ambient_lux=47` stored in DB |
| Explicit opt-in required | `CAMERA_ENABLED` in `app_settings` table, default `false`. Toggle in Settings UI. |
| Physical indicator | Dell Latitude hardware camera LED activates on capture (hardware-enforced) |
| Service gating | `CameraService.__init__()` checks setting; does not open `VideoCapture` if disabled |

### Microphone

| Data | How the monitor handles it |
|------|----------------------------|
| Raw audio | The monitor and classifier process samples in memory. They do not write the waveform to disk or include it in logs or network reports. |
| Classifier input | YAMNet takes 15,600 mono samples at 16 kHz. That is 0.975 seconds of audio. Sample age depends on the capture schedule and when the buffer is cleared. |
| Derived data | HomeHub can log or store average volume (RMS), scene labels, confidence scores, mode signals and inference times. |

When classification is enabled and the model is loaded, the monitor
drains the reported backlog and reads 16 consecutive blocks of 1,024
samples. Only the last 15,600 samples enter inference. The next poll
starts a new window. With classification off the monitor reads a single
block for RMS.

The five-second limit is a freshness check. A slow read or inference
can hold samples in memory for longer. The monitor rejects stale input
and late results once control returns. The monitor records submission to
fusion separately from acceptance of the requested mode. Only a matching
mode acceptance receipt marks an audio decision as applied.

The [earlier rolling buffer in #756](https://github.com/agatte/home-hub/blob/4c44ffb85b65c8404ab8cc651949a6b97280df72/backend/services/pc_agent/ambient_monitor.py)
receives 1,024 samples per successful poll while the classifier is loaded.
Filling the window takes 16 reads. With a one-second wait between polls,
the oldest samples can be at least 15 seconds old. The five-second check
before inference applies to the **newest** successful read. It does not
expire older samples in the window.

### Model Data

- Trained models contain aggregate statistical patterns (e.g., "Friday 8pm is
  usually gaming"), not individual data points or PII.
- LightGBM model weights are split thresholds on numerical features — no
  reconstructable personal information.
- Music bandit stores Beta distribution parameters per playlist — no listening
  history in the model itself.

### Data Retention

- Event tables pruned by the nightly `retention_sweep` (03:00), per-table: `activity_events` / `light_adjustments` / `sonos_playback_events` / `scene_activations` → **90 days**.
- `ml_decisions` → **21 days** (logs ~75k rows/day at one shadow row per fusion lane per poll; 21d still covers the 14-day fusion weight-tuning window).
- User can trigger full ML data wipe from Settings page:
  - Deletes all models in `data/models/`
  - Clears `ml_decisions` and `ml_metrics` tables
  - Resets music bandit to uniform priors
  - Resets lighting learner to hardcoded defaults
  - Does NOT delete event tables (those are system data, not ML-specific)

### No Cloud Processing

All inference runs locally on the Latitude 7420. No model weights, training
data, predictions, or telemetry are ever transmitted to external services. The
system operates identically with no internet connection (except weather features
degrade gracefully without NWS API access).

---

## 9. Performance Budget

### Per-Component CPU and RAM

| Component | CPU Budget | RAM Budget | Frequency | Notes |
|-----------|-----------|-----------|-----------|-------|
| Audio classifier | <30ms, ~5% sustained | 50-200MB (model) | Every 2-3s | Runs on Windows Blue Yeti agent; Latitude microphone path is disabled |
| Behavioral predictor | <5ms, negligible | <10MB | Every 60s | Piggybacks automation loop |
| Lighting learner | <1ms | <1MB | On mode change | Simple dict lookup |
| Camera service | <80ms target per poll | OpenVINO/YOLO + MediaPipe/OpenCV | Approximately every 2 seconds | Latitude YOLO calibration: ~38.9ms median / 49.1ms p95; only when enabled |
| Screen sync (K-means) | <10ms | <1MB | Every 2.5s | Runs on Windows dev machine |
| Music bandit | <1ms | <1KB | On mode change | Beta sampling |
| ML logger | <5ms | <1MB | On every decision | Async DB write |
| Feature builder | <2s burst | <50MB | Nightly at 4 AM | Pandas DataFrame ops |
| **Total ML overhead** | **<10% sustained target** | **~200-500MB working estimate** | | Verify live RSS before tightening the budget |

### System Total with ML

| Component | RAM Estimate |
|-----------|-------------|
| Ubuntu 24.04 + desktop | ~1-2GB |
| FastAPI backend + services | ~100-200MB |
| Firefox kiosk (full dashboard) | ~400-600MB |
| Pi-hole Docker container | ~100MB |
| ML / sensing services | ~200-500MB working estimate |
| **Total** | **~2-3.5GB of 8-16GB** |

### Latency Targets

| Metric | Current | With ML | Improvement |
|--------|---------|---------|-------------|
| Mode change reaction | ~5s (process poll) | ~5s (no change) | — |
| Absent detection | 10 minutes (PC idle timer) | 15 consecutive absent frames at an approximately two-second cadence, yielding approximately 30 seconds of sustained absence before camera reports `idle` | **~20x faster** |
| Social auto-detection latency | No current SLO | Social is manual-only; the audio-only `speech_multiple` gate was abandoned. Hybrid multi-person evidence is a future research target. | — |
| Lighting preference application | 0 (no learning) | <1ms on mode change | New capability |
| Music selection | Instant (heuristic) | Instant (bandit) | Better choices over time |

---

## 10. Cold Start & Bootstrapping

The system must work perfectly on Day 1 with zero training data. ML features
activate gradually as data accumulates.

### Timeline (historical original rollout plan)

The camera entries below describe the original Phase 2 rollout plan. Current Latitude authority was promoted later under #198; current Desktop Desk/Bed localization is tracked by #201.


| Week | Audio Classifier | Behavioral Predictor | Lighting Learner | Camera | Music Bandit |
|------|-----------------|---------------------|------------------|--------|-------------|
| 0 | Shadow mode (pretrained) | Off (collecting data) | Off (<5 adjustments) | Off (opt-in) | Off (uniform priors) |
| 1 | Shadow mode, logging | Collecting events | Collecting adjustments | Opt-in available | Collecting plays/skips |
| 2 | Promote if >90% agreement with RMS | Begin shadow training | Still collecting | Shadow mode | Begin exploring |
| 3 | Active | Shadow predictions logged | Activate (if 5+ per combo) | Active (if opted in) | Active with high exploration |
| 4 | Active | Evaluate vs rule engine | Active | Active | Normal exploration (10%) |
| 5+ | Active | Promote if better than rules | Active, improving | Active | Converging on preferences |

### Bootstrapping Principles

1. **Pretrained models work immediately.** Audio classifier (YAMNet) and camera
   models (YOLO/OpenVINO + MediaPipe) use pretrained artifacts. No user training data is required; the YOLO authority path still abstains if its configured runtime/model artifact is unavailable.

2. **Learned models need data first.** Behavioral predictor needs 500+ events
   (~1 week). Lighting learner needs 5+ adjustments per combo (~2-3 weeks for
   common combos). Music bandit needs ~20 plays per arm (~2-4 weeks).

3. **Shadow mode validates before promotion.** Every learned model runs in
   shadow mode first (predicting without acting, comparing to ground truth).
   Only promoted when it demonstrably outperforms the baseline.

4. **Graceful degradation.** If an ML model crashes, throws an exception, or
   returns invalid output, the fallback chain catches it and uses the next
   layer (rule engine → time rules → hardcoded defaults). ML failures are
   logged but never block the automation loop.

---

## 11. Training & Retraining

### Schedule

| Model | Schedule | Data Window | Duration | Trigger |
|-------|----------|-------------|----------|---------|
| Audio classifier | Not retrained (pretrained) | N/A | N/A | Optional monthly fine-tune if labeled corrections accumulate |
| Behavioral predictor | Nightly at 4 AM | 60-day rolling | <5 seconds | `AsyncScheduler` task |
| Lighting preferences | Daily at 4 AM | 90-day decay-weighted | <1 second | `AsyncScheduler` task |
| Music bandit | Online (continuous) | All history | N/A | Updated on each play/skip event via callback |
| Camera (YOLO/OpenVINO + MediaPipe) | Not retrained | N/A | N/A | Pretrained artifacts; authority/runtime availability is health-gated |

### Concept Drift Detection

User behavior changes over time (new job schedule, seasonal patterns, new
hobbies). The system must detect and adapt.

**Behavioral predictor:**
- After each nightly retrain, evaluate on the most recent 7 days (held out from
  training).
- Compare accuracy to the rule engine's predictions on the same window.
- If ML accuracy < rule engine accuracy for 3 consecutive nights:
  - Auto-demote predictor to shadow mode
  - Log warning: `"Behavioral predictor demoted: accuracy {ml_acc} < baseline {rule_acc}"`
  - Broadcast `ml_status` WebSocket event
  - Rule engine resumes as primary

**Lighting preferences:**
- Track manual adjustment rate per week.
- If adjustments are trending upward (user is correcting ML more), flag for
  review and widen the learning window.

**Music bandit:**
- Natural drift handling via Thompson sampling: recent rewards/penalties shift
  the Beta distribution. Old preferences naturally decay as new data accumulates.
- Permanent 10% exploration rate ensures the bandit doesn't get stuck.

### Training Implementation

All training runs as `AsyncScheduler` tasks using the existing scheduler
pattern (`backend/services/scheduler.py`):

```python
training_task = ScheduledTask(
    name="ml_nightly_training",
    hour=4, minute=0,
    weekdays=[0, 1, 2, 3, 4, 5, 6],  # Every day
    callback=ml_service.retrain_all,
    enabled=True,
)
scheduler.add_task(training_task)
```

Training uses `asyncio.to_thread()` to run synchronous ML library calls
(LightGBM, pandas) without blocking the event loop.

### Nightly Fusion Weight Tuning

Separate from model retraining, fusion runs its own nightly weight-tuning
job at 3:30 AM (30 min before `ml_nightly_training`):

```python
fusion_weight_tuning = ScheduledTask(
    name="fusion_weight_tuning",
    schedule_at="03:30",
    callback=fusion_weight_tuning,
    ...
)
```

The job (`backend/bootstrap.py:493-515`) calls
`MLDecisionLogger.compute_accuracy_by_source(days=14)` — a thin wrapper over
`compute_per_source_metrics(days=14)` — which walks 14 days of fusion rows
where `factors.signal_details` is present and computes per-source accuracy
against backfilled `actual_mode`. The result feeds
`ConfidenceFusion.update_weights_from_accuracy()`, which renormalizes the
4 lane weights so `sum(weights) == 1.0`.

Per-source metrics are then persisted to the `ml_metrics` table via
`MLDecisionLogger.persist_accuracy_metrics()` — one row per source per UTC
day with `metric_name="accuracy_<source>"`, `value=accuracy`, and an `extra`
JSON payload of `{samples, correct, window_days}`. Idempotent via
delete-then-insert on the (date, metric_name) key. Manual trigger:
`POST /api/learning/retune-weights`.

---

## 12. Frontend Integration

### New WebSocket Messages

| Type | Data | Consumer |
|------|------|----------|
| `ml_prediction` | `{predicted_mode, confidence, source, factors, applied}` | `modeSuggestion` store (enhanced) |
| `ml_status` | `{model_name, status, last_trained, accuracy}` | New `mlStatus` store |
| `ml_decision` | `{mode, decision_chain, factors}` | Analytics page |

### Enhanced ModeSuggestionToast

Current toast: "Friday 8pm? Gaming mode? (93% confidence)"

Enhanced toast: "Gaming suggested: League detected + Friday 8pm pattern (93%)"

The toast now includes a brief natural-language summary of the top 2 factors
that contributed to the prediction, built from the `factors` array in the
decision log.

### Settings Page — ML Section

New card in Settings with:
- **Per-feature toggles:** Audio classification (on/off), camera (on/off with
  first-time consent dialog), behavioral prediction (on/off), lighting learning
  (on/off), music learning (on/off)
- **Camera calibration:** "Calibrate Posture" button → 30-second flow: "Sit
  normally... now recline..." to set thresholds
- **Model health:** Per-model status card showing: status (active/shadow/demoted),
  last trained timestamp, accuracy metric, data points used
- **Data wipe:** "Reset ML Data" button with confirmation dialog

### Analytics Page — ML Metrics

New section showing:
- **Decision timeline:** Chronological list of mode decisions with source
  (ML/rules/time/manual) and expandable factors
- **Accuracy chart:** 7-day rolling accuracy of ML predictions vs actual outcomes
  (line chart, ML accuracy vs rule engine baseline)
- **Override analysis:** How often ML predictions were manually overridden
  (percentage over time, trending down = ML improving)
- **Feature importance:** Which factors matter most for mode predictions
  (from LightGBM feature importance, updated nightly)

### Mode Confidence Indicator

Subtle visual indicator on mode cards showing prediction confidence:
- Manual override: solid ring (100%)
- ML auto-applied (95%+): nearly-full ring
- ML suggested: partial ring matching confidence
- Time-based default: no ring (rule-based, no confidence score)

---

## 13. Testing Strategy

### Shadow Mode Testing

Every ML feature runs alongside the existing system for 1-2 weeks before
promotion. During shadow mode:

1. ML makes predictions but doesn't act on them
2. Predictions are logged to `ml_decisions` with `applied=false`
3. Actual outcomes (what mode the user actually used) are captured
4. Shadow accuracy is computed nightly and stored in `ml_metrics`

### Historical Primary Metric

**Manual overrides per day** — tracked via `activity_events` where
`source='manual'` — is a useful legacy aggregate. It is not sufficient as a
North Star by itself: actor attribution and event completeness must be audited,
and the target evaluates outcomes by action using suggestions, accepts,
dismissals, reversals, overrides, confidence calibration, and capability health.

Establish baseline in Week 0 (before any ML features are active). Track
weekly average. Target: 30% reduction by end of Phase 1.

### Unit Tests

```python
# test_feature_builder.py
async def test_temporal_features():
    """Feature builder produces correct time features."""
    events = [make_event(hour=20, day=4, mode="gaming")]
    features = await builder.build_mode_features(events)
    assert features["hour"].iloc[0] == 20
    assert features["day_of_week"].iloc[0] == 4
    assert features["is_weekend"].iloc[0] is False

# test_behavioral_predictor.py
def test_prediction_output_format():
    """Predictor returns mode + confidence dict."""
    predictor = BehavioralPredictor()
    predictor.load_model("tests/fixtures/test_model.lgb")
    result = predictor.predict(test_features)
    assert "predicted_mode" in result
    assert 0.0 <= result["confidence"] <= 1.0

# test_audio_classifier.py
def test_silence_classification():
    """Silent audio correctly classified."""
    classifier = AudioClassifier()
    spectrogram = make_silent_spectrogram()
    result = classifier.classify(spectrogram)
    assert result["class"] == "silence"
    assert result["confidence"] > 0.8
```

### Integration Tests

```python
async def test_ml_prediction_in_automation_loop():
    """ML prediction flows through automation engine correctly."""
    # 1. Insert synthetic activity_events
    # 2. Trigger model training
    # 3. Set mode to idle
    # 4. Run one automation loop tick
    # 5. Verify ML prediction was generated
    # 6. Verify confidence gate was applied
    # 7. Verify decision was logged to ml_decisions
```

### Regression Tests

After each nightly retrain:
1. Run the new model against a frozen test set (last 30 days, sampled).
2. Compute accuracy and compare to previous model.
3. If accuracy drops >5%, log warning.

Auto-demote of a *promoted* predictor is now diversity-driven rather than
accuracy-driven — see the §3.2 "Promote / auto-demote" row. Diversity is
the metric the original 4/27 incident actually surfaced (single-class
collapse ≠ low accuracy because a constant-output model could in principle
beat baseline). The accuracy-drop monitor remains as a logging check; the
demote action is gated on `compute_prediction_diversity` returning
`single_class` / `near_single_class` reasons over a 7d window.

### A/B Comparison

During shadow mode, log both ML prediction and rule engine prediction for
every time slot. Compare:
- How often ML agrees with rules (baseline alignment)
- How often ML predicts correctly when rules are wrong (ML advantage)
- How often ML predicts wrong when rules are correct (ML regression)

Promotion requires: ML advantage > ML regression over the evaluation window.

---

## 14. Deployment

### Dependencies

**Phase 1 additions to `requirements.txt`:**
```
# ML — Phase 1
onnxruntime>=1.17.0        # Audio classifier inference
lightgbm>=4.0.0            # Behavioral predictor
scipy>=1.12.0              # Mel-spectrogram computation (lighter than librosa)
numpy>=1.26.0              # Array operations (implicit dep of many packages)
pandas>=2.2.0              # Feature engineering DataFrames
```

**Phase 2 additions:**
```
# ML — Phase 2
mediapipe>=0.10.0           # Camera pose estimation
opencv-python-headless>=4.9 # Camera capture (headless = no GUI deps)
scikit-learn>=1.4.0         # MiniBatchKMeans for screen sync
```

The promoted Latitude authority additionally uses the pinned OpenVINO runtime in `requirements-camera-shadow.txt`. The filename is historical from the bakeoff phase; on the Latitude it now supplies the production YOLO authority runtime, while the base requirements remain lean for hosts that do not run that path.

### Deployment Workflow

Same `scripts/deploy.sh` workflow for code. Learned models remain outside git under `data/models/`. The promoted YOLO/OpenVINO artifact is also outside git but is configured by explicit model path rather than regenerated by scheduled training. Deployment must verify the runtime dependency/model artifact before enabling authority; failure degrades to unknown rather than MediaPipe fallback.

```bash
# Standard deploy (code changes)
ssh anthony@192.168.86.210 "cd ~/home-hub && ./scripts/deploy.sh"

# First-time ML setup (downloads pretrained models)
ssh anthony@192.168.86.210 "cd ~/home-hub && python -m backend.services.ml.model_manager --setup"
```

### Startup Sequence

```python
# In backend/bootstrap.py's composition/lifecycle path, after existing services:

# ML services (Phase 1)
from backend.services.ml.model_manager import ModelManager
from backend.services.ml.behavioral_predictor import BehavioralPredictor
from backend.services.ml.lighting_learner import LightingPreferenceLearner
from backend.services.ml.ml_logger import MLDecisionLogger

model_manager = ModelManager(data_dir="data/models")
await model_manager.load_all()  # Loads available models, logs warnings for missing

behavioral_predictor = BehavioralPredictor(model_manager)
lighting_learner = LightingPreferenceLearner(model_manager)
ml_logger = MLDecisionLogger(ws_manager)

app.state.model_manager = model_manager
app.state.behavioral_predictor = behavioral_predictor
app.state.lighting_learner = lighting_learner
app.state.ml_logger = ml_logger

# Register callbacks
automation.register_on_mode_change(ml_logger.on_mode_change)

# ML services (Phase 2, conditional)
camera_enabled = await load_setting("camera_enabled")
if camera_enabled:
    from backend.services.ml.camera_service import CameraService
    camera = CameraService(model_manager)
    await camera.start()
    app.state.camera_service = camera
    automation.register_on_mode_change(camera.on_mode_change)

# Add ML training to scheduler
scheduler.add_task(ScheduledTask(
    name="ml_nightly_training",
    hour=4, minute=0,
    callback=model_manager.retrain_all,
    enabled=True,
))
```

### Graceful Degradation

If ML dependencies fail to import (e.g., `onnxruntime` not installed), the
system logs a warning and continues without ML features. The fallback chain
(rule engine → time rules → hardcoded defaults) handles everything.

```python
try:
    from backend.services.ml.behavioral_predictor import BehavioralPredictor
    behavioral_predictor = BehavioralPredictor(model_manager)
except ImportError:
    logger.warning("ML dependencies not installed — behavioral predictor disabled")
    behavioral_predictor = None
```

---

## 15. Phased Rollout

### Phase 1: Lightweight Classifiers (✓ Complete — April 14, 2026)

**Implemented:**
- ✓ `MLDecisionLogger` — logs every mode decision (ML, rule, time, manual) with reasoning chain to `ml_decisions` table. Backfills actual_mode on next transition for accuracy tracking.
- ✓ `BehavioralPredictor` — LightGBM model, starts in shadow mode. Predicts mode from temporal + behavioral features. Auto-apply at 95%+ confidence, suggest at 70-95%, silent below. Needs 500+ activity events to train (collecting now).
- ✓ `LightingPreferenceLearner` — EMA-based (α=0.3) learned per-light preferences from manual adjustments. Overlays on top of hardcoded `ACTIVITY_LIGHT_STATES`. Needs 5+ adjustments per (light, mode, period) combo.
- ✓ `FeatureBuilder` — temporal features (hour, day, season, time period) + behavioral features (mode transitions, wake time) for both training and real-time prediction.
- ✓ `ModelManager` — model persistence to `data/models/`, metadata versioning, nightly retraining at 4 AM via scheduler.
- ✓ Full `/api/learning/` REST API — status, decisions, accuracy, lighting prefs, predictor promote/demote, retrain, reset.
- ✓ `ml_decisions` + `ml_metrics` database tables with indexes.
- ✓ Automation engine integration — lighting learner overlay applied during mode transitions, predictor consulted during idle, ML logger registered as mode-change callback. Explicit away/home state is managed separately by `AwayManager`.

**Historical checkpoint (captured 2026-05-04; retained for rollout history):**
- **Behavioral predictor — shadow mode, stripped from fusion.** `lightgbm` installed on the Latitude, model trains nightly at 04:00. The April 27 audit removed the predictor lane from `ConfidenceFusion` after the first model collapsed to single-class output (898/898 → `away`); the predictor still writes shadow rows to `ml_decisions` so future retrains can be evaluated. Step 4 (May 4) extended `FEATURE_COLUMNS` from 10 → 14 columns to include `zone_enc` / `posture_enc` / `audio_class_enc` / `lux`. Step 5 (2026-05-26, commit `7bbd885`) added `previous_zone_enc` as the 15th feature. Promotion is gated by `compute_prediction_diversity`; auto-demote is the symmetric counterpart shipped May 4 — see Phase 3 changelog entry and `project_step5_predictor_validation.md` for current promotion gate status.
- **Lighting learner**: active on production. Overlay applications are now logged to `ml_decisions` with `decision_source="lighting_learner"`.
- **Audio classifier (YAMNet)**: shadow mode on Windows desktop (Blue Yeti mic). 17,922 predictions logged to date. Of the 81 rows with `actual_mode` backfilled, only **2 are correct (2.5%)** — the classifier is predicting "idle" for "silence" almost every cycle and missing mode transitions. The 521→9 → user-mode mapping needs rework before promotion is meaningful. Kept in shadow.
- **Camera presence (MediaPipe)**: active on Latitude webcam with a 15-frame
  ~30-second absence threshold that reports `idle`, not `away`.

**Phase 1 exit criteria:** ~~Audio classifier active,~~ behavioral predictor
outperforming rules (blocked on lightgbm install), lighting learner active for 2+ lights. Manual overrides
down 30% from baseline.

### Phase 2: Computer Vision & Learning (✓ Complete)

**Implemented (April 14, 2026):**
- ✓ **Smart Screen Sync** — K-means color clustering (`MiniBatchKMeans(n_clusters=5)`) replaces naive pixel averaging in `screen_sync_agent.py` and `screen_sync.py`. Scores clusters by saturation (0.7 weight) and luminance balance (0.3 weight) to pick the most visually dominant color. ~50x30 pixel grid, ~80ms per capture at 2.5s intervals. Falls back to averaging if scikit-learn not installed. Screen sync agent added to Windows Task Scheduler for auto-start.
- ✓ **Music Bandit** — Thompson sampling playlist selection (`backend/services/ml/music_bandit.py`). Each (mode, time_period, weather_class, favorite_title) arm has Beta(α, β) parameters. 10% forced uniform exploration. Cold start: Beta(3,1) for preferred vibes, Beta(1,1) for others; weather-specific arms warm-start from the matching `any` arm's priors. Rewards from play/skip behavior in `sonos_playback_events` (with `weather_class` column captured at log time). Nightly retrain at 4 AM. API: `GET /api/learning/bandit`, `DELETE /api/learning/bandit/reset`, `GET /api/music/bandit-status` (Phase B, top arms grouped by mode × weather). Integrated into `MusicMapper.pick_playlist()` — falls back to time-of-day heuristic when bandit has no data or only one candidate. Phase B (2026-05-12): weather_class added; legacy 3-tuple arms auto-migrate.
- ✓ **Audio Scene Classification (YAMNet)** — TFLite-based YAMNet classifier (`backend/services/ml/audio_classifier.py`) maps 521 AudioSet classes to 9 Home Hub scene classes (silence, speech_single, speech_multiple, music, tv_dialog, game_audio, doorbell, cooking, mechanical_noise). The documented shadow configuration runs alongside the desktop RMS detector using the Blue Yeti mic via `ambient_monitor.py --classifier --shadow`. Auto-downloads model (~16MB) from Google's audioset GCS bucket. 521→9 class mapping built dynamically from `yamnet_class_map.csv` at load time. Temporal smoothing (10-frame EMA). Sustained-detection gating: `silence` ≥70% for 60s → exit social/quiet, `game_audio` ≥75% → watching. The `speech_multiple` ≥80% for 30s → social gate was abandoned 2026-05-09 (structurally unreachable in production; the score is still emitted into `all_scores` for analytics — see §3.1). Shadow logs throttled to class changes or every 30s. API: `POST /api/learning/audio-decision`. Registered as Task Scheduler job on desktop (`pythonw.exe`, auto-start on logon).
- ✓ **Camera person authority + supporting localization** — `CameraService` captures the Latitude frame approximately every 2 seconds. As of `b49c687`, YOLO26n-pose/OpenVINO gates real-person authority; MediaPipe may add conservative Couch localization only after YOLO confirms a person. Authority can be `unknown/blinded`; furniture-only MediaPipe detections cannot create presence. The camera remains opt-in, pauses during Sleeping, and exposes `/api/camera/status` plus `camera_update` diagnostics.
- ✓ **Adaptive Lux Brightness (shipped April 18, 2026)** — Same camera frames feed a per-poll grayscale mean (`ambient_lux`), EMA-smoothed (α=0.3, 2s poll → ~20s to 95% response), that drives a piecewise-linear standard camera-lux multiplier for `relax` only. `POST /api/camera/calibrate` picks a fixed exposure in `[-12, 0]` and records steady-state `baseline_lux` (typical value 80–150). The multiplier curve is anchored at the calibrated baseline: `(baseline−50 → 1.15×, baseline → 1.00×, baseline+90 → 0.85×)`, clamped outside. The separate bedroom-lux screen-sync envelope handles gaming/watching where supported; working has no standard camera-lux multiplier. Kitchen-pair and post-sunset CT rules remain distinct.

**Remaining (Phase 2b, deferred):**
```
Historical audio classifier promotion plan (see Pattern 1 for launcher flags)
  - After 7+ days of shadow data, compare ML vs RMS accuracy
  - If ML > RMS + 10pp, switch ambient_monitor to --active
  - Deferred pending more label balance — silence/working dominate the
    current shadow stream

Posture as a separate fusion lane
  - BlazePose posture detection shipped historically, but current Latitude
    Couch posture is suppressed because there is no approved Couch-posture
    consumer.
  - Desktop can now emit source-qualified `zone=bed`, but the deployed Bed
    classifier intentionally does not infer Bed posture. Therefore the old
    bed+reclined zone/posture automation remains dormant even though Bed
    location itself is current.
  - #80 owns reconciliation/removal of those Latitude-era bed+posture
    assumptions; #56 owns Desktop Desk posture calibration. Predictor work
    remains evidence-gated/shadow-oriented under #116/#117.

Zone+posture rule — social-supersede extension (shipped 2026-05-03)
  - Original rule (2026-04-27) ELIGIBLE_MODES = {idle, working};
    silently bailed under any manual override per Gate 1
  - 30-day audit (5/03): 6 occurrences of social override outliving
    its context (guest left → host stayed in social → went to bed →
    manual relax press 38min–7h later)
  - Fix: ELIGIBLE_MODES = {idle, working, social}; Gate 1 bypassed
    for social override only when override age >= 30 min
    (ZONE_POSTURE_RULE_SOCIAL_MIN_AGE_SECONDS); dwell extended to
    180s (ZONE_POSTURE_RULE_DWELL_SOCIAL_SECONDS) for social path
  - factors dict gains effective_mode + dwell_required so rule
    fires that came via the social path are visible in ml_decisions
```

**Phase 2 exit criteria (historical framing):** camera sensing is opt-in and current Latitude person authority is YOLO-gated; explicit absence retains downstream debounce while unknown/blinded evidence does not advance absence. The old zone+posture rule remains dormant under the source-qualified Bed contract. Audio promotion and any future posture-fusion authority remain separately evidence-gated.

### Phase 3: Confidence Fusion (Historical Name: Autonomous Operation; In Progress — April 2026+)

**Shipped (April 15, 2026):**
- ✓ `ConfidenceFusion` service — weighted ensemble. Lane-count evolution: **v1** 5-signal (April 15). **v2** 6-signal after phone-WiFi presence joined as the 6th voter (April 21). **v3** 4-signal after presence + behavioral lanes were both removed (April 27) — current shape is process / camera / audio_ml / rule_engine.
- ✓ Fusion integrated into automation loop — computes every 60s cycle
- ⊘ Auto-apply at 95%+ confidence when idle — historical actuation path; current code retains only the `auto_apply` diagnostic flag and shadow candidate logging
- ⊘ Stale-process override at 92%+ confidence with 80%+ signal agreement — historical actuation path; current code retains only the `can_override` diagnostic flag and shadow candidate logging
- ✓ Live pipeline dashboard — replaced with the force-directed signal constellation in v2
- ✓ Decision logging with `decision_source="fusion"`; every result is `applied=False` and fusion has no `set_manual_override` call path

**Shipped (April 21, 2026) — v2:**
- ⊘ **Presence joined as 6th voter** (weight 0.18). Prior voter weights scaled by 0.82. Votes `away` at conf 0.95 when phone is off home WiFi; abstaining-ish `idle` at 0.30 when home. *Retired 2026-04-27 (v3)* — phone-WiFi was too noisy on its own; the camera tuning below is the part that stayed.
- ✓ **Per-lane sub-factors** — every fusion signal now carries a `factors: [{key, label, value, display, impact, stale}, ...]` list so the analytics constellation can expose the concrete data each lane is considering (foreground app, YAMNet scores, zone/posture/lux, top behavioral features, matching rule slot, presence state/last-seen).
- ✓ **Camera low-light tuning (historical April 2026):** `MIN_FACE_CONFIDENCE` 0.2→0.15 and `ABSENT_THRESHOLD` 7→15 frames. Current behavior is 15 consecutive absent frames at an approximately two-second cadence, yielding approximately 30 seconds of sustained absence before reporting `idle`; camera absence does not produce `away`.

**Shipped (April 27, 2026) — v3:**
- ✓ **`presence_service` retired (`b8fdbfe`)** — fusion drops the phone-WiFi lane; `/api/automation/presence/*` routes removed; weights renormalized so the four remaining lanes sum to 1.0 (process 0.438, camera 0.250, audio_ml 0.187, rule_engine 0.125). At that April 27 snapshot, home/away was fully Hue-native because iOS Shortcut + ARP probing was too unreliable on its own. A later `AwayManager` restored explicit away/home state from authenticated iOS geofence webhooks outside the fusion voter set.
- ✓ **Behavioral predictor lane stripped from fusion (`c0b50ad`)** — single-class collapse audit found 898/898 → one class at 0.64% real accuracy, so the LightGBM lane no longer feeds the ensemble. The predictor still trains nightly and is exposed standalone at `/api/learning/predictor`, gated behind a diversity check before promotion (`abe6343`).
- ✓ **Train/serve feature parity (`82c72ed`)** — predictor inference now builds features through the same code path as training, closing a divergence that was masking real prediction quality and forcing the diversity gate to do extra work.

**Shipped (April 28, 2026) — fusion lane wiring + ml_metrics persistence:**
- ✓ **rule_engine fusion lane wired (`7b64644`).** Closes the audit `[H]` "rule_engine never fires" finding. Four layers in `backend/services/rule_engine_service.py`: (a) `regenerate_rules` drops rows whose `mode not in VALID_MODES` so retired modes (e.g. `away`) can't seed rules whose votes fusion would silently reject; (b) new `ml_logger=None` kwarg on `RuleEngineService.__init__`, with a `log_decision(decision_source="rule_engine", ...)` call (`applied=False, broadcast=False`) on every `check_rules` match so the lane writes per-vote `ml_decisions` rows; (c) defensive `VALID_MODES` guard at vote time; (d) `_BLACKOUT_SLOTS` constant covering M-F 8am-4:59pm — Anthony is at the office, his home PC isn't producing meaningful at-home activity, and any rules formed in those slots from sparse WFH data would mislead fusion. Skipped in both `regenerate_rules` qualification and `check_rules` early-return.
- ✓ **Per-source accuracy persisted to `ml_metrics` (`561d4f1`).** Closes the audit `[H]` "ml_metrics never written" finding. New `MLDecisionLogger.compute_per_source_metrics(days=14)` returns `{src: {accuracy, samples, correct}}` (richer shape needed for the analytics dashboard); `compute_accuracy_by_source` is now a thin wrapper preserving the flat-dict contract for `update_weights_from_accuracy` and `/retune-weights`. New `persist_accuracy_metrics(metrics, window_days)` writes one `MLMetric` row per source per UTC day (`metric_name="accuracy_<source>"`, `extra={samples, correct, window_days}`), idempotent via delete-then-insert. Wired into the 3:30 AM `fusion_weight_tuning` cron in `bootstrap.py`.
- ✓ **MCP server presence cleanup (`dcb3e30`).** Dead-code deletion of the standalone `get_presence_status` MCP tool and the 404'ing presence call in `get_live_state`'s aggregator. Was leftover from `b8fdbfe`.

**Shipped (April 18, 2026):**
- ✓ **Accuracy-driven weight learning** — `fusion_weight_tuning` ScheduledTask at 3:30 AM daily. `MLDecisionLogger.compute_accuracy_by_source(days=14)` (now a thin wrapper over `compute_per_source_metrics`, see 2026-04-28 entry below) walks fusion rows with `factors.signal_details`, derives per-source accuracy, hands it to `ConfidenceFusion.update_weights_from_accuracy()`. Manual trigger at `POST /api/learning/retune-weights`. Full `signals` dict now persisted in `MLDecision.factors` so historical decisions carry the per-source vote context.

**Shipped (April 19, 2026):**
- ✓ **Fusion shadow logging** — every 60s tick writes an `applied=False, broadcast=False` row to `ml_decisions` with full `signal_details`. Previously only acting decisions were logged (1 row ever), so weight tuning had nothing to learn from. Shadow rows persist to SQLite but don't broadcast — keeps the pipeline WebSocket quiet.
- ✓ **Windowed `actual_mode` backfill** — `MLDecisionLogger.on_mode_change` tracks `_last_mode` and `_last_transition_at` and bulk-UPDATEs every row in the just-ended session window. Capped at 2h so system-start / overnight gaps can't mislabel. Was single-row before, which left 99%+ of shadow rows without ground truth.
- ✓ **Override-rate metric** — `GET /api/learning/override-rate` returns 7d + 30d rates. An "override" is a `source='manual'` event whose mode differs from the nearest prior `activity_events` row within `window_minutes` (default 5). Cold manual switches (no differing prior event) don't count. Primary Phase 3 autonomy gate metric.
- ✓ **A/B comparison endpoint** — `GET /api/learning/compare` computes fusion vs rule-engine-only vs process-priority accuracy on the same fusion-decision row set (where `actual_mode` is backfilled). Baseline strategies skip missing, stale or untrusted votes; sample counts can differ, so accuracy is descriptive rather than a matched-cohort comparison.
- Both read-only diagnostics return HTTP 503 when computation fails, rather than presenting an error as a successful empty comparison or zero override rate. Successful empty observations retain their normal zero-count response; a failure in either override-rate window makes the whole response unavailable.

**Shipped (May 4, 2026) — predictor enrichment + auto-demote:**
- ✓ **`activity_events` enriched with camera + audio context.** New columns `zone`, `posture`, `audio_class`, `lux` populated by `EventLogger` at write time from `camera_service` + the most recent `audio_ml` `ml_decisions` row within ±60s. A one-shot backfill walked the historical 21d window: 96% audio_class / 74% lux / 31% zone / 25% posture coverage (camera fields limited by visibility patterns — off-frame, mobile, away from home — not bugs). Schema migration in `_run_migrations()`; backfill script at `scripts/migrations/2026-05-04-backfill-activity-event-context.py`.
- ✓ **Predictor extended to 14 features.** `FEATURE_COLUMNS` appended (no reorder, so existing feature_importance positional indexing stays valid) with `zone_enc`, `posture_enc`, `audio_class_enc`, `lux`. `_load_existing()` gains a stale-feature-count gate that refuses any saved model whose `num_feature()` doesn't match — graceful no-op until the next 04:00 retrain rebuilds. `predict()` takes the four context kwargs and forwards them through `build_runtime_features`; the engine call site passes camera values via `_fresh_camera_attr` so a stale committed value can't poison inference.
- ✓ **Auto-demote — counterpart to the diversity gate.** New `BehavioralPredictor.check_and_demote_if_degenerate(ml_logger)` calls `compute_prediction_diversity()` and demotes a promoted predictor when shadow outputs collapse. Anti-flap: only `single_class` / `near_single_class` reasons fire — `insufficient_samples` / `query_failed` are treated as "don't know yet" so a freshly-promoted predictor with <50 logged predictions can't get auto-demoted prematurely. Wired as the `predictor_auto_demote_check` ScheduledTask at 03:45 ET daily, between `fusion_weight_tuning` (3:30) and `ml_nightly_training` (4:00) so the upcoming retrain has a chance to fix the underlying issue. Closes the autonomy-gate loop opened by the 4/27 promote-side diversity gate.

**Remaining:**
- Re-adding the predictor lane to fusion — gated on diversity + per-class accuracy of the 15-feature retrain. 14-feature plumbing landed 2026-05-11 (commit 411b39c); `previous_zone_enc` (15th feature) shipped 2026-05-26 (commit `7bbd885`). As of the 2026-05-25 weekly evaluator, promotion gate is **WAIT** — watching-class accuracy 10/93 (10.8%) and override rate 4.07/day vs the 3.0/day gate. Gaming class weight ×2.0 shipped 2026-05-19 for the 04:00 ET retrain; `previous_zone_enc` is the next structural lever per `project_step5_predictor_validation.md`. Next gate: re-evaluate after the 15-feature model accumulates a week of shadow observations (~2026-06-01).
- Analytics-page dashboard UI (frontend Svelte card) surfacing `/override-rate` and `/compare`.
- Threshold tuning based on observed false positive rate once ≥30 days of shadow+backfill data accrues.

```
Current:    Shadow logging + backfill now live. By 2026-04-22 cron,
            expect hundreds of fusion rows with actual_mode filled.
            /override-rate and /compare answer immediately. Fusion mode
            actuation is disabled by architecture, not by threshold.

Next:       Audit production evidence quality, actor attribution, and live lane
            health before changing thresholds. Any future fusion authority
            requires a separate, explicitly approved gate. Graduate actions
            individually; do not lower a universal threshold from aggregate
            false positives.

Target:     Fewer than 2 manual overrides per day, sustained
            over 30 days.
```

**Phase 3 exit criteria:** Fewer than 2 manual overrides per day, sustained
over 30 days.

### Dependencies Between Features

```
Audio Classifier ──────────────────────── (independent, start immediately)
Behavioral Predictor ──────────────────── (needs 1-2 weeks of event data)
Lighting Learner ──────────────────────── (needs manual adjustment history)
Camera Presence ───────────────────────── (independent of Phase 1)
Camera Posture ────── depends on ──────── Camera Presence
Smart Screen Sync ─────────────────────── ✓ SHIPPED (K-means, April 2026)
Music Bandit ──────────────────────────── ✓ SHIPPED (Thompson sampling, April 2026)
Decision Explainability ── depends on ─── Any ML prediction source
Action-specific autonomy ─ depends on ──── Evidence quality + consequence + feedback + health
```

---

## 16. Metrics & Monitoring

### Legacy Aggregate Metric

**Manual overrides per day** — tracked via `activity_events` where
`source='manual'`. Treat it as supporting evidence pending the production and
attribution audit, not as the sole product metric or a universal promotion gate.

The historical rollout called for a Week 0 baseline and a 7-day rolling
average. Retain that series, but interpret it alongside action-specific and
capability-health evidence.

### Secondary Metrics

| Metric | Source | Purpose |
|--------|--------|---------|
| Mode prediction accuracy | `ml_decisions` (predicted vs actual) | Model quality |
| Time-to-correct-mode | `activity_events` timestamps | Reaction speed |
| Manual light adjustments/day | `light_adjustments` where trigger='ws'/'rest' | Lighting learner effectiveness |
| Music skip rate after auto-play | `sonos_playback_events` | Music bandit effectiveness |
| Away state-change latency | Geofence webhook → `AwayManager` state transition | Explicit away-management value; camera absence is not an away signal |
| Social auto-detection latency | No current SLO | Social is manual-only; hybrid multi-person detection remains a target |

### New Database Tables

```python
class MLMetric(Base):
    """Daily aggregate ML performance metrics."""

    __tablename__ = "ml_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(Date, nullable=False, index=True)
    metric_name = Column(String(50), nullable=False)  # e.g., "manual_overrides"
    value = Column(Float, nullable=False)
    metadata = Column(JSON, nullable=True)  # Additional context
```

### Auto-Demote Mechanism

If ML predictions lead to more manual overrides than the rule engine baseline
for 3 consecutive daily evaluations:

1. Demote the offending model to shadow mode
2. Log warning with details
3. Broadcast `ml_status` WebSocket event (frontend shows alert)
4. Rule engine resumes as primary predictor
5. Continue shadow logging for diagnosis
6. Re-promote only after manual review or if shadow accuracy recovers

### Dashboard Widget

New card on the Analytics page:

```
ML Health
─────────
Audio Classifier:      Shadow   (YAMNet, gating on label balance)
Behavioral Predictor:  Shadow   (LightGBM, gated by diversity check)
Lighting Learner:      Active   (3 lights learned)
Camera:                Active   (YOLO person authority + MediaPipe support)
Music Bandit:          Active   (exploring 10%)
Confidence Fusion:     Shadow   (4-lane observability; no production mode actuation)

Overrides this week: 8  (baseline: 14, ↓43%)
```

---

## 17. Hardcoded Thresholds Reference

These are all the hardcoded values across the codebase that ML can learn or
replace dynamically. Each entry includes the current value, file location, and
which ML feature addresses it.

### Activity Detector (`backend/services/pc_agent/activity_detector.py`)

| Threshold | Current Value | Line | ML Feature |
|-----------|--------------|------|------------|
| Poll interval | 5 seconds | 67 | — (keep as-is, good balance) |
| PC input idle threshold | 600 seconds (10 min) | 70 | Camera: 15 consecutive absent frames at an approximately two-second cadence, yielding approximately 30 seconds of sustained absence before reporting `idle`; away/home remains `AwayManager`-owned |
| Late night working cutoff | 21:00 (9 PM) | 73 | Behavioral predictor (learns actual patterns) |
| Sleep detection hour | 22:30 (10:30 PM) | 76-77 | Historical mechanism; it does not establish sleep quality or authorize bed-zone inference. #25 owns session observability and #80 removes dormant bed paths. |
| Sleep idle threshold | 900 seconds (15 min) | 78 | Historical mechanism; Sleeping remains a separate later state, not an automatic bed-posture conclusion. |

### Ambient Monitor (`backend/services/pc_agent/ambient_monitor.py`)

| Threshold | Current Value | Line | ML Feature |
|-----------|--------------|------|------------|
| RMS noise threshold | 800 | 61 | Audio classifier (RMS scoped to quiet path only) |
| Sustained noise for social | n/a | n/a | Social-mode is manual-only — YAMNet `speech_multiple` gate abandoned 2026-05-09 |
| Quiet signal | 60 seconds, confidence ≥0.70 | `MODE_THRESHOLDS` | Active YAMNet can request `idle` through `/api/automation/activity`. Shadow mode sends no mode request. |
| Calibration formula | floor x 2 | ~214 | Audio classifier (pretrained, no calibration needed) |
| RMS averaging window | 5 seconds | 42 | Audio classifier (2-3s inference window) |

### Automation Engine (`backend/services/automation_engine.py`)

| Threshold | Current Value | Line | ML Feature |
|-----------|--------------|------|------------|
| Mode priority mapping | Fixed 0-5 scale | 92-99 | — (keep, but ML confidence modulates) |
| Time period: day | 8:00-18:00 | 433 | Behavioral predictor (learns actual transitions) |
| Time period: evening | 18:00-21:00 | 435 | Behavioral predictor |
| Time period: night | 21:00-8:00 | 437 | Behavioral predictor |
| Winddown ramp duration | 30 minutes | 111 | Behavioral predictor (learns preferred ramp) |
| Manual override timeout | 4 hours | 519 | Behavioral predictor (learns override duration patterns) |
| Scene drift interval | 30 minutes | 531 | Adaptive (could learn acceptable drift frequency from overrides) |
| Per-light brightness values | Hardcoded per mode/period | 170-296 | Lighting preference learner |
| Mode brightness multipliers | Static per-mode | 526 | Lighting preference learner (per time-of-day too) |
| EMA smoothing alpha | 0.3 | screen_sync.py:53 | Smart screen sync (adaptive alpha) |

### Screen Sync (`backend/services/screen_sync.py`)

| Threshold | Current Value | Line | ML Feature |
|-----------|--------------|------|------------|
| Max brightness: gaming | 200 | 30 | Lighting preference learner |
| Max brightness: watching | 80 | 31 | Lighting preference learner |
| Default max brightness | 80 | 33 | Lighting preference learner |
| Min brightness | 15 | 35 | — (keep as safety floor) |
| Smoothing alpha | 0.3 | 53 | — (could adapt based on content type) |

### Rule Engine (`backend/services/rule_engine_service.py`)

| Threshold | Current Value | Source | ML Feature |
|-----------|--------------|--------|------------|
| Minimum confidence | 70% | `_min_confidence` ctor arg | Behavioral predictor (replaces entire engine) |
| Minimum samples | 3 | `_min_samples` ctor arg | Behavioral predictor (uses richer features) |
| Generation interval | 6 hours | `GENERATION_INTERVAL_HOURS` | Behavioral predictor (retrains nightly) |
| Data window | 30 days | `regenerate_rules` since-cutoff | Behavioral predictor (60-day window) |
| Source weights (ambient/audio_ml=0.5, camera=0.8, rest=1.0) | `_SOURCE_WEIGHTS` | module constant | Behavioral predictor (learns per-source reliability directly) |
| Office-hours blackout (M-F 8am-4:59pm, 45 slots) | `_BLACKOUT_SLOTS` | module constant | Hardcoded for Anthony's TQL schedule; skipped in both `regenerate_rules` qualification and `check_rules` voting. Adjust the constant if the schedule changes. |

---

## Appendix: New Database Tables Summary

| Table | Purpose | Key Columns |
|-------|---------|-------------|
| `ml_decisions` | Decision log with reasoning | timestamp, predicted_mode, actual_mode, applied, confidence, decision_source, factors (JSON) |
| `ml_metrics` | Daily aggregate performance | date, metric_name, value, extra (JSON) |

`ml_metrics` is written by `MLDecisionLogger.persist_accuracy_metrics()` from
the 3:30 AM `fusion_weight_tuning` cron. One row per source per UTC day with
`metric_name="accuracy_<source>"` (e.g. `accuracy_process`,
`accuracy_camera`, `accuracy_audio_ml`, `accuracy_rule_engine`); the `extra`
payload carries `{samples, correct, window_days}`. Idempotent on
(date, metric_name).

These tables follow the existing pattern in `backend/models.py` and use the same
`async_session` factory for database access.
