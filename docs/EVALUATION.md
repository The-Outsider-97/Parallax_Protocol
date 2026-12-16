# Offline evaluation and performance qualification

This guide describes the implemented `services/evaluation.py` harness for the
authoritative Python engine. It does not claim that a reference policy wins
Sector Kappa or that any performance target has passed. Use the actual pinned
SLAI foundation specified in the root README, on the Python import path; no
substitute configuration loader, storage backend or game implementation exists.

## Run

From the repository root, using the same interpreter and dependency setup as
the test suite:

```sh
python -m services.evaluation --help
python -m services.evaluation --stress --repeat 2
python -m services.evaluation --scenario kappa-01 --qualify --repeat 2
python -m services.evaluation --scenario kappa-02 --qualify --repeat 2
python -m services.evaluation --policy lookahead --repeat 3 --profile
python -m services.evaluation --stress --repeat 3 --profile --memory --storage --output evaluation-run
python -m unittest discover -s tests -p 'test_*.py' -v
```

The authoritative-engine workflow runs both tutorial and advanced scenario qualification gates
on Ubuntu/Python 3.12 for routine push/PR runs after real-dependency regression
and launcher checks. Manual dispatch adds profiling, memory and storage tests.
It retains the JSON qualification report (no private replay bytes) when the step
runs. A failure remains a failed gate. Browser acceptance and qualification are
separate evidence, neither implies the other.

By default, the harness evaluates the nine regular policies (including idle and the naive baseline) on the shipped
`kappa-01` scenario twice. `--scenario ID` and `--config PATH` select another
validated scenario. Use separate runs for distinct configurations; scenario
digests distinguish them even if their human-readable ID is unchanged.
`--repeat` accepts 1–20. Repetition compares complete deterministic results and
byte-identical private replays. A single repetition cannot establish repeatability.
A policy exception, invalid batch, forecast failure, inconsistent replay or
storage mismatch fails the run; it is not replaced with a pass or fabricated score.

`--output` must identify a new directory under an existing parent. The harness
writes one private replay per selected policy and a report after all evaluations
succeed. Report creation is not a transactional archive operation; a filesystem
failure may leave a partial directory. Do not treat a directory without a complete
report as a completed run. Replays contain the entire frozen scenario, including
hidden information. Protect the directory, particularly Windows ACLs, and never
serve it through the public gameplay interface.

## Policies

All policies are deterministic, versioned heuristics. They receive only the
immutable public Observation; decisions are canonicalized and validated using
the same action catalogue and batch validator as a player. These are trusted
in-process Python callables, not a sandbox for arbitrary third-party code or a
live NPC/SLAI orchestration implementation. They are intentionally transparent
and independently measurable, not calibrated expert agents.

| Policy | Diagnostic purpose |
| --- | --- |
| idle | Unmanaged deterioration; submit a valid empty batch |
| reactive | Visible strain and repair response |
| preventive | Public pressure, workload, hardware and disclosed event risk |
| workload | Recovery, reroute and limited containment |
| diplomacy | Trust, faction leverage and reserve decisions |
| combined | Mixed maintenance, audit, workload and diplomatic priorities |
| lookahead | Rank a bounded set of legal heuristic batches and single intents by selected-hypothesis outcomes |
| highest-strain | Pure stabilization in descending reported strain, deterministic tie break and real affordability checks |
| investigative | Reactive maintenance with targeted audit/stabilize pairs and urgent public trust recovery |
| reserve-only | Stress repeated free reserve draws and trust penalties |
| negotiate-only | Stress repeated negotiation, leverage and resource effects |
| shed-only | Stress free shedding, conservation, service and trust effects |

The three last policies are included with `--stress`, or individually with
`--policy NAME`. A stress policy winning would warrant review, not automatically
prove an exploit. A stress policy collapsing does not prove that no exploit exists.

The lookahead policy compares an empty batch, five heuristic batches and up to
four single intents, deduplicated and sorted canonically. Each candidate uses
horizon 2, at most 8 selected hypotheses and a 100,000-node search budget. It
prefers fewer sampled collapses (including at the deadline), more sampled
victories, lower worst sampled offline count and service shortfall, then
greater sampled stability and lower weighted cost. The corrected ranking was introduced in reference-2. Reference-3 diversifies
truncated forecast samples across feasible compromised/load patterns. Results
from different policy versions must not be treated as identical policies. Reference-4 uses pp-core-2 telemetry and adds the naive and investigative policies to the portfolio.
These priorities and budgets are reference-policy design choices, not
calibrated game rewards. The ranges are not guaranteed global bounds or
probability intervals. Budget exhaustion before finding a consistent hypothesis
fails explicitly. No private state, future undisclosed event or oracle is used.
The policy registry and policy version must be updated together when behavior changes.

The forecast quality regression tests measure one-round empirical stability
and offline-count coverage on the fixed Sector Kappa reference trajectories.
The gate requires at least 90% observed coverage on that specific portfolio;
it is not a calibrated confidence interval or generalization claim. A separate
test checks deterministic diversity, public readings and aggregate consistency.

## Result contract

Evaluation report format version 2 records the scenario digest, qualification profile, rules/schema versions,
policy identity/version, terminal state digest and SHA-256 of exact replay bytes.
The evaluator reconstructs the replay and compares the entire terminal state.
The report additionally records objective status, authoritative ranking, final
stability, completed rounds, scheduled and completed demand, delivered and
capped cumulative service, final and peak offline counts, shortfall rounds,
faction trust, final balances, spending, actual regeneration and reserve credits,
action and action-result frequencies, pass count and workload ledger.

The summary ranks only runs with the same frozen scenario identity, identifies
ties, observed victorious/collapsed policies, and accepted action counts.
No observed victory is evidence about the tested policies only, not a proof of
scenario impossibility. A victory is evidence of one reproducible policy trace,
not proof of fairness, robustness, or adequate human playability. The policy
version is a declared identifier, not a cryptographic signature of policy code.
Archive the actual repository revision and environment alongside any published results.

## Performance methodology

- `--profile`: wall-clock nanoseconds measured by a monotonic timer. Per-mission
  stage totals cover initialization, observation, policy decision, commitment,
  resolution, advancement, replay creation and replay restoration. The report
  retains individual repeated-run samples and their median per stage. Timings
  are separate from deterministic identity.
- Initial snapshot microbenchmarks measure observation generation, canonical
  serialization, legal-intent enumeration and bounded forecasting independently
  after one warm-up call. Forecast reports include actual search-node count,
  hypothesis count and exhaustiveness flag. These are initial-state samples,
  not worst-case mission or large-graph measurements.
- `--memory` requires `--profile` and measures peak traced Python allocations in
  a separate invocation of each initial-snapshot primitive, outside the
  timing samples. This is not process RSS or native allocation measurement.
- `--storage`: opens a real fresh private SQLite application, creates the same
  mission, reads observations, profiles a bounded application forecast, commits
  legal actions, closes/reopens the application after the first commit, checks
  the exact restored lock and observation, finishes the mission, exports the
  replay, audits storage and compares its bytes to the headless replay.
  Measurements are per-stage totals for a single persistent run per policy,
  not HTTP latency, throughput under concurrency, or crash/power-loss testing.

Report the interpreter, OS, machine architecture, graph size and mission horizon
with measurements. Run on representative hardware, several graph sizes and
different scenario conditions. Do not combine machine-specific durations with
deterministic policy results. No latency or memory acceptance threshold is
imposed until an actual baseline has been collected.

## Explicit scenario qualification

Use `--qualify` to require all twelve policies, at least two identical runs per
policy (including exact replay bytes), a victory by at least one non-idle,
non-naive reference policy, matching current rules/schema, a recognized frozen
qualification profile, and no idle or single-mechanic stress victory.
For advanced scenarios, pure highest-strain stabilization must also fail to win,
and at least one non-naive reference winner must have an applied audit or a
successful (applied/partial) reroute. This is observed strategy usage, not proof
of causal necessity or resistance to every alternative simple heuristic.
The advanced candidate kappa-02 deliberately preserves the tutorial physical
network and events while Meridian begins hostile; increased resources and base
slots permit other interventions. Pure stabilization cannot raise Meridian trust.
A victory by the investigative policy or another qualifying policy remains a
runtime acceptance requirement, not a precomputed outcome. The CLI
automatically includes stress policies, refuses partial portfolios and
reports each check plus a pass/fail status. Gate failure exits 2 after
writing/printing the evidence; execution or integrity failures remain errors.
A stress victory requires investigation, not automatic proof of an exploit.
These are provisional conservative acceptance criteria chosen for the current
standard scenario, not a universal definition of balanced gameplay. Apply
with the selected configuration frozen; adjust tuning only after reviewing
actual traces. Routine CI and manual profiling use this gate. Repetition evidence
is captured by evaluate_repeated only after actual execution and exact result/replay
comparison; each report contains a fingerprint pair per repetition. The gate checks
the stored pairs, count and replay-byte digest. It also restores each first replay and reconstructs the complete terminal report through the same projection used by evaluation; mismatched outcome, action counts or other metrics fail the gate. These are trusted in-process records,
not external signatures or independent replication.

## Release interpretation

The harness provides a repeatable mechanism for collecting evidence. It does
not certify a winning policy, optimal strategy, balanced configuration,
independent security sandbox, full graphical gameplay or agent integration.
Before SLAI integration, run the full real dependency matrix, collect benchmark
reports from the shipped profile, investigate any observed collapse or exploit,
evaluate controlled configuration variants and held-out scenarios, and complete
human playtesting. Keep the candidate configuration frozen until measured
evidence justifies a documented adjustment.

## Headless SLAI controller qualification

The existing evaluator calls every controller through the same observation-only Policy contract. The SLAI worker uses the actual shared AgentHub, Reasoning forward-chaining and Planning task decomposition; no mock agent or fallback NPC can satisfy the acceptance gate. The host generates and validates legal batches and uses shared forecast hypotheses for both the forecast-only and SLAI-directed arms. Protocol `pp-controller-3` binds startup success or failure to the requested reviewed revision and mode, and binds decision responses to the original request, observation token and feature digest. Separate subprocess staging and a restricted environment are not an OS security sandbox. Use a dedicated trusted SLAI checkout and environment; do not grant the worker access to private mission storage in an untrusted deployment.

Run against a clean dedicated SLAI checkout at the reviewed main commit `c0205ede00679b7b19180d26098ee0f8b27a8b7e` with that checkout's real dependencies installed, outside the Parallax tree. Set the host PYTHONPATH to the compatible SLAI foundation as described in README. With a supported Python runtime, the following single command runs real-agent acceptance, then all benchmark arms twice on both shipped scenarios and three predeclared advanced variants. It returns nonzero on acceptance or qualification failure and does not replace failed results with NPC scores.

```sh
python -m tests.controller_slai --slai-checkout /path/to/clean/SLAI --slai-python /path/to/slai/python --qualify --output step3-evidence
```

The evidence directory is private: it contains real replay bytes, agent traces, timings and diagnostics. The explicit real acceptance suite verifies complete missions, worker termination, POSIX worker suspension/deadline failure and observation-equivalence; Windows transport deadline tests remain separate. The benchmark reports paired ranking comparisons against the naive, reference and shared forecast-only policies. Stronger performance than forecast-only is an independent optional gate (`services.controller_evaluation --require-improvement`), not inferred from agent calls. See VERIFICATION.md for results actually executed. No training, competitive UI or remote multiplayer is part of this gate.

## Competitive and generated-scenario acceptance

The competitive generator uses a separate domain `pp-competitive-seed-1` and
private 128-bit seeds. Existing held-out benchmark identities and perturbations
remain in `pp-holdout-1`; competitive variants also vary event disclosure/execution
rounds. Generated matches are symmetric but not guaranteed solvable or balanced.
Do not treat random matches as independent training evidence or train on the
three predeclared holdouts. Learning remains gated on a separately versioned
training corpus, provenance and measured superiority over the frozen untrained
controller. There is no trained checkpoint in this implementation.

```sh
python -m unittest tests.test_competition tests.test_application -v
npm test
python -m tests.browser_competition
python -m tests.competition_slai --slai-checkout PATH --slai-python PATH
python -m tests.browser_competition --slai-checkout PATH --slai-python PATH
```

The ordinary competition tests use the real deterministic NPC as both the
human test policy and opponent to assert an exact tie and byte-identical
replays, plus storage recovery, sealed disclosures and conflict handling. The
explicit SLAI gate runs PvS/NvS/SvS with actual agent calls and verified replays.
No test doubles count as successful agent execution. Browser acceptance drops
a real successful mutation response and retries the exact receipt after reload.
