# Four-stage critical-review implementation register

Baseline: Parallax main `e95d2497a46e294054315c848a70e78cbbd861b65f032a14b0746c85afa7d187`.
Independent review dated 2026-12-16, against SLAI pin
`c8c30da9754040e9a6edb1dbb3fc9e6b0a3e319e`. The external review reported
73 Python tests, 82 client assertions, 6/6 qualification checks, Chrome Solo
acceptance, full UI win/loss, abrupt-restart recovery, and byte-identical
UI/headless replays. These are baseline observations from the reviewer, not
new execution evidence for this branch.

## Stage 1 — Non-breaking correctness and usability

- Upgrade all three checkout steps to v7.0.1; billing/runner availability is
  independent of the SHA-256 checkout defect.
- Preserve exhaustive forecast search; diversify truncated hypotheses across
  feasible compromised/load patterns, account for the remaining original
  search budget, retain unique consistent states and deterministic public-token
  sampling. Advance policy identity to reference-3; leave core rules unchanged.
- Add fixed-tutorial empirical coverage and diversity tests. The reviewer's
  62/63 stability coverage is not an observed result for this implementation.
  The new 90% threshold is a portfolio-specific regression gate, not a
  probabilistic calibration or proof of generalization.
- Display scenario-specific victory conditions separately from named ranking
  objectives; explain action effects and costs; provide a conditional recovery
  warning and optional combined resolve/advance. The latter preserves separate
  authoritative receipts and stops on uncertain responses.
- Add dependency manifests, correct the tests package name, refresh documentation.
  Do not remove reserved controller/client modules or relocate legacy sources
  until their references and intended use are reviewed. Verify redistribution
  rights for research PDFs before deleting or moving them.
- Executed: 90 pure client-contract assertions in V8 against the exact
  committed served JavaScript and test function (not a Node process or browser).
  No full Python or browser execution in this session: direct Git clone failed
  DNS resolution; archive retrieval was unavailable. The new tests are committed,
  not reported as passing. No claim of save compatibility testing or release
  readiness is made. The branch must remain unmerged until gates pass.

### Gate 1
Use Python 3.11/3.12 and the actual pinned SLAI foundation on PYTHONPATH:
```sh
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -W error::SyntaxWarning -m compileall -q -f app api core services utils tests
python -m unittest discover -s tests -p 'test_*.py' -v
node --check app/web/api-console.js
node tests/client_contracts.cjs
python -m app --check
python -m services.evaluation --qualify --repeat 2
python -m tests.browser_solo
```
Also reproduce full UI victory and loss, compare actual replay bytes with
headless execution, interrupt/restart a committed mission, restore an existing
pp-core-1 save, and play 3–4 Windows missions for usability feedback.
Record exact revisions and results. Hosted CI must not be reported passing
while billing or checkout execution remains unresolved.

## Stage 2 — Rules, versioning and strategic qualification

- Consolidate observation/rule changes into pp-core-2, with explicit archive
  handling for pp-core-1 saves and replays. Do not silently reinterpret, delete,
  or call old saves corrupt; keep an export/read path and test old/new stores.
  Version the public schema if incompatible. Test action/observation/replay
  digests and version-bound identity end to end.
- Fix deterministic compromise-count leakage. Prefer varying under-reporting
  across hidden relay states, subject to observation-equivalence tests. Merely
  banding assigned_meter is insufficient if delivered is exact when no relay
  is quarantined or other conservation fields reconstruct assigned workload.
  Audit all public fields, histories, action legality, forecast constraints,
  errors and tokens together. Demonstrate feasible observationally equivalent
  states with different hidden compromise counts; no authoritative truth in
  the worker or browser. Preserve audited readings and deterministic replay.
- Prevent repairs that cannot mature by the deadline in the authoritative
  validator and legal-intent enumeration. Test final legal boundary and pending
  repairs; decide any comeback mechanics only from playtest/qualification.
- Keep Sector Kappa as tutorial; add a harder independently tested scenario.
  Add explicit stabilize-highest-visible-strain baseline. Require it to lose
  on non-tutorial challenge while at least one observation-only mixed policy
  wins using meaningful operations. Test deterministic repetitions, resource
  conservation, solvability and alternate initial states; report actual results
  and distinguish a portfolio gate from proof of optimality.

Gate 2: all Gate 1 regression/compatibility checks adapted to pp-core-2,
non-oracle leakage tests, old-save archival behavior, and harder-scenario
qualification. No strategy-strength conclusion based only on Kappa.

## Stage 3 — Controller integration and SLAI intelligence

- Reuse Policy = Callable[[Observation], tuple[Action, ...]] and existing
  authoritative evaluator. Implement base/NPC wrappers without duplicating
  game rules; reference identity and replay evidence unchanged for same policies.
- Add a dedicated SLAI worker in its own compatible Python environment and
  checkout, pinned to a verified SLAI revision and actual loader contracts.
  Use bounded versioned framed stdin/stdout messages, request identity,
  observation digest, deadlines, size limits, strict schema validation,
  shutdown/restart and explicit failure diagnostics; never silently use NPC.
  A separate process is not itself a security sandbox: restrict filesystem
  access to private scenario/save/replay data and do not give the worker
  authoritative state or future hidden events. Logs must not pollute protocol.
- First execute actual Reasoning Agent headless, then Planning Agent for
  intent selection. Reuse legal_intents and corrected forecast for bounded
  candidate generation/ranking. Validate returned actions with the engine.
  Offline Evaluation Agent is useful only with measured added value.
- Record actual agent calls and timing; compare naive, reference NPC, plain
  forecast/search, Reasoning-only and Reasoning+Planning on same held-out
  scenarios. Report failures, win/ranking comparisons, latency and resource
  usage; no claim of intelligence improvement without incremental evidence.
  Prediction follows only if outperforms forecast; Learning waits for Stage 4.
  Do not add Simulation or Negotiation agents merely for agent count.

Gate 3: full real SLAI match and verified replay; kill/hang/malformed/stale
worker response tests; no hidden-data access; nontrivial held-out improvement
over naive policy and explicit ablations. If the SLAI layer does not improve
on plain search, report it rather than changing the benchmark.

## Stage 4 — Competitive modes and production qualification

- PvS Parallel Operations through existing match/API/app: separate missions
  with identical frozen scenario and rules; compare_missions is authoritative.
  No opponent decisions or terminal private details before both finish.
  Preserve local authorization, receipt recovery and restart consistency.
- Reuse the same harness for PvN, NvS and SvS; headless first for AI-only modes.
  Define comparable outcomes, ties, failures, deadlines and cancellation.
- Generate reproducible scenarios from versioned seeds, retain private seeds
  and event schedules until permitted debrief, partition train/validation/test
  seeds by design. Add Learning Agent only when trained checkpoints can be
  evaluated against frozen untrained baselines on held-out seeds. Preserve
  checkpoint provenance, replay integrity and rollback.
- Full browser/Windows human playtests, multiplayer-mode fairness, adversarial
  protocol/authorization and crash tests, resource/latency measurement, and
  documentation. Remote human PvP is not an implied deliverable of this stage.

Gate 4: actual full PvS UI playthrough, valid terminal comparison and replay
for both participants, no pre-terminal leakage, headless PvN/NvS/SvS evidence,
and verified seeded evaluation. Learning is qualified separately; failure to
prove improvement is not a successful learning release.

No stage is complete solely because its files exist. All later stage work is
gated on the relevant earlier evidence.

### Stage 4 implementation register (candidate)

Parallel Operations modes, independent frozen scenario copies, atomic paired
rounds, durable receipts and terminal disclosure, private advanced seeds,
actual controller-call evidence, autonomous headless CLI and the populated
TypeScript client are implemented on the Step 4 branch. The client compiles
and its three Node contract test groups passed. The full actual host/browser
and genuine SLAI gates remain open; see VERIFICATION.md. Learning is not
declared implemented: no independently qualified trained checkpoint exists.
Do not confuse local Parallel Operations with remote multiplayer or a security
sandbox.
