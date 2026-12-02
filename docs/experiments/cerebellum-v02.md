# Cerebellum v0.2: bounded patch-load redistribution

## Problem and result

The v0.1 supervisor can request a pause, but a pause does not supply missing
joint support. In the retained 195 kg plant, a moderate left-leg hazard can
reduce guarded ankle capacity below the force demanded by the default pressure
distribution. The new controller reallocates normal forces among the existing
eight contact patches while preserving the native global center of pressure
(CoP), total vertical force and contact geometry.

In the declared 0.55 and 0.60, 0.5-second left-knee pulses, v0.2 completes the
12-second horizon with two executed walking touchdowns. Native and v0.1 fail
at 1.15 and 1.05 seconds respectively. All observations below are software-body
measurements, not physiological calibration. The original 0.85 hazard still
fails; the controller does not bypass its protective latch.

Baseline: `a813e2888e203b6215378c11c9bd161da4833cc6`, draft PR #313.
All 70 manifest-pinned retained runtime files remain byte-for-byte unchanged.

## Implemented control

1. Retain the native preparation, swing and protective-reflex decisions.
2. Forecast one complete native tick using the current declared sensory inputs.
   Outcome-only impulses and prescribed slips are excluded. The controller does
   not receive scenario identifiers, future observations or pulse end times.
3. If the native tick is valid, execute it unchanged.
4. In double support, with no swing or protective reflex, solve a bounded
   minimax allocation problem over the original patch normals. Minimize the
   worst requested/guarded joint-force ratio, retaining the native horizontal
   force distribution assumption and exact native preview equations.
5. Execute the candidate through a complete shadow body tick. Apply it only
   if that tick is mechanically valid. If necessary, also assess a stand
   alternative. If none is admissible, execute the native protected result
   and retain any genuine mechanical failure.
6. Stop physical integration on the first invalid frame. Subsequent requests
   return a terminal refusal without changing the saved body or controller.

The optimization uses SciPy SLSQP. Every candidate must independently satisfy
the following constraints; optimizer convergence alone is insufficient:

| Constraint | Bound |
|---|---|
| Sum of normal forces | Native weight, 1912.95 N |
| Global CoP and its two first moments | Exactly the native projected CoP |
| Normal forces | Nonnegative |
| Optimized patch pressure | At most 299.9 kPa |
| Load on each foot during redistribution | At least 5% of weight |
| Executed support fraction | Native threshold, at least 0.999 |
| Native tail resultant torque | Existing 60 Nm limit |
| Resource, gas and physics audits | Pass on every executed frame |

Native frames outside the allocator can reach their existing 300 kPa ceiling.
No foot is removed to evade a support check. Individual patch forces can be
zero as a legitimate constrained solution. No strengths, pain signals,
resource stocks, tail law, body dimensions or failure flags are rewritten.

The returned allocation is a pressure prior reprojected onto the real tick's
native CoP, so an unpredicted disturbance cannot make an old weight vector
silently violate the real force/moment constraints. A full real tick still
determines validity.

## Why the original severe pain fails

The native pain region `knee_L` targets hip_L, knee_L and ankle_L together.
At raw hazard 0.85, all three latch immediately and their guarded capacities
become zero. At time 1.05 seconds, required hip/knee/ankle forces are
60.674849/223.428690/1134.134354 N and all three deliver zero.
Fuel remains 3,999,583.474447 J and reserve 60,000 J; both allocation priority
fractions are 1 and vital shortfall is zero. This onset is a guard-induced
loss of support, not an exhausted energy budget.

The failure frame's positive raw geometric margin is excluded from valid
balance scoring. Its `required_normal_N` records requested contact loads;
the native post-failure normal-force scaling is not an independently solved
right-foot load.

## Measured comparison

Each case/arm has three deterministic repeats. Repeats verify reproducibility;
they do not provide independent statistical samples. Pain pulses below begin
after 20 walking ticks at 0.05 seconds per tick and last ten ticks.

| Core case | Native | v0.1 | v0.2 |
|---|---|---|---|
| Normal walk, 12 s | Complete, 2 touchdowns | Same | Same; no allocation |
| Retained slip, 14 s | Complete, 1 protective touchdown | Same | Same; no allocation |
| Isolated 10 Ns impulse, 3 s | Completes horizon | Same | Same; no allocation |
| Left hazard 0.55 | Fails at 1.15 s | Fails at 1.15 s | 12 s complete, 2 touchdowns; 8 allocation ticks |
| Left hazard 0.60 | Fails at 1.05 s | Fails at 1.05 s | 12 s complete, 2 touchdowns; 10 allocation ticks |
| Left hazard 0.64 | Fails at 1.05 s | Fails at 1.05 s | Fails at 1.40 s; 27 valid ticks |
| Original left hazard 0.85 | Fails at 1.05 s | Same | Same; guard preserved |

The retained slip's two-sample stable-support recovery criterion is reached
1.0 second after its disturbance. The isolated impulse survives its short
horizon; it does not meet that same double-support recovery criterion.

The 0.60 solution has little remaining force headroom at the end of the
pulse: about 997.848 N ankle demand against 1000 N guarded capacity. The 0.64
case's last valid frame has support approximately 0.999413, within the
retained tolerance, before the next tick fails. These are bounded outcomes,
not guarantees of robust recovery.

### Transfer cases kept separate from development cases

These scenario definitions were frozen before their evaluation; they are
authored simulator variations, not an independent external benchmark.

| Variation | Native / v0.1 | v0.2 | Interpretation |
|---|---|---|---|
| 0.57 left pulse starts at tick 26, lasts 7 ticks | Fails at 1.35 s | Fails at 1.65 s | Delays failure; does not recover |
| 0.60 left pulse lasts 20 ticks | Fails at 1.05 s | Fails at 1.55 s | Delays failure; does not recover |
| 0.60 right pulse, original timing | Complete, 2 touchdowns | Same, zero allocations | No improvement needed from that posture |
| Left ankle tendon-integrity input 0.50 | Complete, 2 touchdowns | Same, zero allocations | This variation does not establish added benefit |

### Ablations

For the original 0.60 left pulse, disabling only the allocator restores failure
at 1.05 seconds. With the tail disabled, native still fails at 1.05 seconds,
while v0.2 completes 12 seconds and two touchdowns. The benefit in this case
comes from the new pressure allocation and does not require added tail torque.
This does not negate the native tail's separately measured role in slip recovery.

The three suites comprise 111 trials: 63 core, 36 transfer and 12 ablation;
13,689 executed ticks, 13,635 valid ticks and 54 explicitly invalid terminal
ticks. There are 183 allocated ticks. Selected forecasts match their actual
executed frame hashes in every allocated tick. Raw evidence includes per-joint
requests/capacities/delivery, guard and latch states, every contact force,
pressure, global CoP, tail torque, finite resource/gas stocks and audit receipts.

## Reproduce and inspect

```bash
python -m pip install -r tools/cerebellum-load-requirements.txt
python -B tools/test_cerebellum_load_control.py
python -B tools/nasuraya_cerebellum_v02.py --suite core --output /tmp/cerebellum-core
python -B tools/nasuraya_cerebellum_v02.py --suite transfer --output /tmp/cerebellum-transfer
python -B tools/nasuraya_cerebellum_v02.py --suite ablation --output /tmp/cerebellum-ablation
```

Use fresh output paths. The launcher verifies native manifests and the exact
v0.1, motor-context and original A/B source blobs, then runs an isolated copied
runtime without model credentials. Numerical dependencies are NumPy 2.3.5
and SciPy 1.17.0; Python and dependency versions are recorded in each summary.

The workflow `nasuraya-cerebellum-v02.yml` runs all three suites and acceptance
tests, preserving raw evidence as GitHub Actions artifacts. It is an experiment
branch workflow; it does not deploy the controller to a running host.

Acceptance checks cover dormant-adapter equivalence (541 exact complete
frame/checkpoint pairs), same-tick forecast replay, hidden-disturbance exclusion,
search nonmutation, pressure/force invariants, swing/reflex passthrough, guard
preservation, terminal refusal, allocation ablation and cold subprocess recovery.

`session_checkpoint` and `restore_session` serialize/validate one body/controller
envelope at a **completed tick boundary**. The envelope includes native state,
controller source/dependency identities, configuration, completed tick count
and body clock. Cold continuation crosses pulse removal with the same frame
hashes. It does not provide in-flight transaction replay or an integrated
whole-body host action budget.

## Scope and next decision

This is an external, model-based allocation controller, with authored limits.
It does not train conversational-model weights or implement biological
cerebellar microcircuit learning. It retains the historical 195 kg plant;
the separate 78 kg atlas, active spinal dynamics and CPG are not part of this
comparison. No physical actuator is connected.

The next evidence-driven extension is to address the observed timing/duration
failures with a longer-horizon movement policy and then validate the selected
controller in the complete persisted body host. Changing anatomy at the same
time would obscure the contribution measured here.

Sources: [retained posture controller](../../runtimes/tadash_body/base_v09/tadash_renal_v09/retained_v08/body_v06/posture_step.py),
[body guard and energy allocation](../../runtimes/tadash_body/base_v09/tadash_renal_v09/retained_v08/body_v06/body_loop_v06.py),
[native contact solver](../../runtimes/tadash_body/base_v09/tadash_renal_v09/retained_v08/body_v06/contacts.py),
[v0.1 comparator](../../tools/nasuraya_cerebellum.py),
[v0.2 allocator](../../tools/cerebellum_load_control.py),
[matched experiment](../../tools/nasuraya_cerebellum_v02.py).
