# Authoritative engine — pp-core-1

This document records the concrete version-1 implementation contract. [README.md](../README.md) defines the wider game design and future roadmap; [RESEARCH.md](RESEARCH.md) provides the research basis. The legacy HTML is not the authoritative implementation and has no claimed conformance.

## State and lifecycle

A parsed scenario is frozen in a GameState with canonical relay, trunk, faction and event ordering. No file reads, randomness, time, external inference or mutable caches occur inside resolution. Configuration is read through the shared SLAI ConfigBinding before mission creation.

- `new_game(scenario)` constructs initial state and prepares planning round 1.
- `begin_round(state)` matures repairs, reserve income and expirations before publishing the next planning snapshot. Calling it while planning returns the same state; terminal states reject it.
- `observe(state)` constructs public fields explicitly. `legal_intents(observation)` enumerates affordable public single-operation intents, not a guarantee of combined affordability.
- `commit_batch(state, actions)` canonicalizes and validates a batch, returns immutable actions, public observation token, round and total cost. Empty batches are valid.
- `resolve_round(state, batch)` revalidates the lock, runs the shared dynamics kernel, checks invariants and produces a review or terminal successor. `step(state, actions)` is a trusted convenience.
- `begin_round` must be called after a nonterminal review. Review and terminal states retain the completed round index, so there is no phantom final round.

The host owns the authoritative state, match and participant authorization and accepted successor. A pure engine does not mutate an old snapshot or forbid a trusted caller from deliberately exploring it twice. MissionSession guards in-process mutation with a lock, a revision and a public observation token. It rejects stale requests. The ordinary replay checkpoint API continues to prohibit unresolved commitments. The trusted durable host uses the separate SessionCheckpoint contract to store the current verified replay, canonical pending actions (including an empty batch), identity and revision together. See [API.md](API.md) for the SQLite transaction and local authentication boundary; remote/multi-user deployment is not supported.

## Concrete operation and event semantics

Action kinds are `stabilize`, `hard_reset`, `overhaul`, `repair`, `reroute`, `shed`, `quarantine`, `audit`, `negotiate`, `reserve`. The cost catalogue is owned by core/actions.py and uses the frozen tuning fields; the player submits only kind/target/destination. Reserve has no target; reroute has two explicit adjacent endpoints. No controller can set costs, amounts, outcome flags or private state.

Accepted operations consume their full declared cost, including a failed/partial reroute caused by hidden capacity or a post-commit trunk event. Load feasibility is tested only with visible information before commitment. A reported load is a lower bound; a zero report does not necessarily mean zero true load. Public full destinations, offline targets and invalid links are rejected. At most one outgoing load operation per source per round is permitted. Reroutes use actual pre-transfer source availability and destination headroom after trunk events, before overhaul. Proportional integer floors and residual units by canonical action key allocate competing requests. Debits and credits are identical. An outgoing operation cannot manufacture destination headroom for another operation in the same batch.

Operation effects aggregate from a common snapshot. Overhaul selects the weakest incident trunk in the post-event snapshot, with a canonical tie break; it can repair a destroyed trunk. Two overhauls on the same trunk aggregate and clamp once. Newly chosen and already active quarantine suppresses outgoing reset splash and halves incoming coupling once. A failed relay retains its quarantine until the scheduled expiry, so the physical containment remains relevant. All audit readings, including review of the last audited round, remain exact through r+2. Audit does not directly disclose the compromise flag. Pending repairs compete for the actual unserved pool in relay-ID order; a repaired relay may carry zero load if the pool is empty. The minimum retained source load applies to shed/reroute, not to recovered idle relays.

Events execute on the declared round. Same-round post-commit surprises are not disclosed in planning. Trunk deltas aggregate and clamp once before interventions; strain deltas aggregate and clamp once after interventions, before simultaneous propagation. EventResult.amount records the requested strain/trunk delta (the target's final value reflects aggregate clipping); workload events record the actual amount added or withdrawn. Workload arrivals credit the unserved pool before withdrawals; withdrawals remove only available unserved workload in canonical event-ID order. Demand itself never creates or removes workload.

The strain kernel uses the post-intervention snapshot, including the previous authoritative compromise flags. Hysteresis/failure transitions are finalized after simultaneous growth. Failure sets strain to 100 and load to zero, moves assigned load to the unserved pool and clears compromise. Offline relays still exert pressure over intact trunks. Edge thermal wear and conditional agreements are not supported in this rules version; no configuration flags pretend to enable them.

## Public information and factions

Observation is an explicit immutable allowlist: visible relay readings, integrity/capacity/offline state, timed effects, trunks, public tuning, resources, faction trust and leverage, disclosed events, assigned/delivered meters, workload pool, shed ledger, and public history. True stability, compromise flags, exact hidden strain/load, undisclosed events and private digests are absent. An observation token is derived only from this public contract. Authority and forecast code must never pass the full scenario or GameState to a controller.

Helios drift: public offline count times the configured penalty; stable public estimate bonus when no relays are offline; separate reset penalty. Verdant drift: capped service-shortfall penalty; no duplicate shedding penalty. Meridian drift: discrepancy penalty and one audit-evidence bonus when an audit was accepted. Shed and Reserve Draw apply their explicit common trust penalties per accepted operation. Negotiation uses the faction's public preference after propagation and the pre-drift trust gap. Verified Briefing adds the declared Meridian bonus for a batch containing an audit and Meridian negotiation. Trust changes aggregate and clamp. Leverage is evaluated from resulting trust before end-of-round income. Resource ledgers record actual capped income, actual next-round reserve credit, spending and restored workload. Slot bonus uses exact average trust and disappears when any faction is hostile; base slots remain available.

Exact authoritative stability and the longest stability objective streak are trusted data. Terminal ranking uses the lexicographic criteria in README; means are compared by exact sums for identical scenarios. The stability component of the terminal ranking tuple is the sum of relay stability contributions (0–100 per relay, zero for offline relays), not the rounded 0–100 mean shown in the debrief. This correction affects ranking output, not the round transition kernel or saved state digests. The live observation does not expose private objective progress or terminal debrief. A terminal mission may reveal historical hidden states only through authorized review.

## Forecasting and replay

`services.forecast.forecast(observation, actions, horizon=5, max_hypotheses=64, node_budget=100000)` enumerates a bounded deterministic set of feasible current snapshots. It reconciles visible readings, hysteresis, assigned load and delivered service, then applies the same `core.rules.resolve_dynamics` kernel as authoritative resolution. It does not attempt exhaustive history reconciliation in v1. The proposal executes once, then future rounds pass; only disclosed events are projected. It reports evaluated-sample ranges, search budget consumption and early termination, not a probability, guaranteed global range or oracle. An exhausted budget with no hypothesis is an explicit error. Forecasting is not available on review or terminal observations.

Private replay checkpoints contain full frozen scenario and tuning, version IDs, canonical accepted batches, per-round authoritative digests and checkpoint phase/digest. Restoration parses the exact schema, re-executes each round, checks each digest and rejects corrupted/incompatible data. A trusted terminal debrief replays the accepted history to reconstruct actual and observed planning/resolution frames. Hashes establish deterministic consistency with trusted metadata, not signatures or authenticity. No raw replay bytes or private hashes may be disclosed during active competition. The local application supplies transactional SQLite storage and shared SLAI loopback authentication; remote/multi-user access control remains outside this implementation.

## Validation and release gates

Run the Python tests with a compatible real SLAI checkout on PYTHONPATH. The reference dependency is SLAI-v.2.5 at commit c8c30da9754040e9a6edb1dbb3fc9e6b0a3e319e; use the repository's declared dependency setup.

```bash
python -m compileall -q core services utils
python -m unittest discover -s tests -p 'test_*.py' -v
```

Fixtures exercise the actual configuration, scenario schema, public batch rejection, permutation independence, all three combinations, capacity competition, hidden full destination, conservation, timed effects, surprise disclosure, observation noninterference, shared forecast kernel, terminal ranking, replay corruption and revision guards.

These are correctness gates, not numerical balance certification. The candidate Sector Kappa profile must still be evaluated against observation-only strategies and distinct human players. Larger graphs and scenarios require scaling experiments; Python/TypeScript conformance, network authorization, persistence across crashes, controller training and competitive orchestration are separate integration gates. Do not report those capabilities as implemented until their actual interfaces and tests exist.
