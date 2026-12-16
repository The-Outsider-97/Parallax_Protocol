# Parallax Protocol
![LOGO](assets/logo.png)
**Deterministic systemic strategy · Partial observability · Competitive operations · SLAI intelligence**

Parallax Protocol is a turn-based science-fiction strategy game for the R-Games ecosystem. Players command a deteriorating orbital relay network, allocate scarce resources, interpret incomplete telemetry, negotiate faction support and prevent cascading infrastructure failure.

The game is designed to be easy to learn and difficult to master. Its strategic complexity emerges from the interaction of network topology, information uncertainty, resource scarcity, diplomatic commitments and delayed consequences—not from random outcomes or an unnecessarily large collection of rules.

> **Simple actions. Complex interactions. Incomplete information. Deterministic consequences.**

Parallax Protocol complements Chronos as an environment for developing and evaluating SLAI. Chronos emphasizes positional and tactical intelligence; Parallax emphasizes systems thinking, causal reasoning, prediction, operational planning, negotiation and adaptation.

**Official repository:** [The-Outsider-97/Parallax_Protocol](https://github.com/The-Outsider-97/Parallax_Protocol). **Development status:** experimental browser prototype at [`src/client/legacy.html`](src/client/legacy.html) and an authoritative Python core (`pp-core-2`, schema 2) with strict scenario loading, observation-only forecasts, deterministic replay, durable local mission sessions and a versioned loopback API. Offline reference-policy evaluation, replay-linked profiling and an API-connected Solo graphical client are implemented; an independent review of main at e95d2497 reported successful Linux engine and browser execution, including a full UI win and loss, crash recovery and matching headless replays. The pp-core-2 candidate separates legacy saves, varies telemetry distortion, rejects late recovery, and adds a controlled advanced scenario and strategic qualification gates. These changes require fresh qualification; Windows human playtesting, headless SLAI runtime qualification, competitive runtime qualification, remote/multi-user transport, TypeScript migration and release-certified balance remain outstanding. Numeric tuning remains provisional.

**Documentation:** [Research foundations and evidence register](docs/RESEARCH.md) · [License](LICENSE). [Solo operator guide](docs/USER_GUIDE.md) · [Evaluation guide](docs/EVALUATION.md) · [Verification register](docs/VERIFICATION.md).

## Contents

- [1. Design principles](#1-design-principles)
- [2. Setting and objective](#2-setting-and-objective)
- [3. Game modes](#3-game-modes)
- [4. Match and round structure](#4-match-and-round-structure)
- [5. Network and scenario design](#5-network-and-scenario-design)
- [6. Resources and action economy](#6-resources-and-action-economy)
- [7. Operations and action combinations](#7-operations-and-action-combinations)
- [8. Information and forecasting](#8-information-and-forecasting)
- [9. Factions and diplomacy](#9-factions-and-diplomacy)
- [10. Events and delayed effects](#10-events-and-delayed-effects)
- [11. Mission outcomes and scoring](#11-mission-outcomes-and-scoring)
- [12. Difficulty and replayability](#12-difficulty-and-replayability)
- [13. Interface and onboarding](#13-interface-and-onboarding)
- [14. SLAI intelligence and learning](#14-slai-intelligence-and-learning)
- [15. Technical architecture](#15-technical-architecture)
- [16. Determinism and integrity contract](#16-determinism-and-integrity-contract)
- [17. Verification and balance](#17-verification-and-balance)
- [18. Development status and roadmap](#18-development-status-and-roadmap)
- [19. Running the prototype](#19-running-the-prototype)
- [20. Contributing and licensing](#20-contributing-and-licensing)

## 1. Design principles

1. **Deterministic resolution.** Identical canonical initial conditions and committed actions under the same rules version produce identical authoritative outcomes. No runtime random draws influence gameplay.
2. **Partial observability.** Uncertainty comes primarily from hidden conditions, incomplete telemetry and unannounced events. Deterministic does not mean that all information is visible.
3. **Strategic depth over mechanical complexity.** Prefer meaningful interactions among existing mechanics over additional resources, actions, factions or special cases.
4. **Accessible rules.** Players must understand what an action does, what it costs and what risks it creates without learning the entire simulation formula.
5. **Meaningful tradeoffs.** Powerful interventions have economic, temporal, operational or diplomatic consequences. There must be credible alternatives to emergency maintenance.
6. **Fair competition.** Human players, NPCs and SLAI obey the same rules, observation permissions and action constraints.
7. **Recoverability.** A mistake should matter, but standard scenarios must offer realistic opportunities to recover. Avoid uncontrolled resource and trust death spirals.
8. **Single source of truth.** Every controller, forecast, replay and match format uses the same authoritative rules engine.
9. **Evidence-driven evolution.** Balance, intelligence and performance improvements require reproducible tests; proposed capabilities must not be presented as implemented.

## 2. Setting and objective

The Parallax Array is a legacy orbital infrastructure network sustaining distributed habitats in a fragmented near-future system. Its relays share operational load and transmit systemic pressure through interconnected trunks. Degradation is accelerating, telemetry is becoming unreliable, and political factions offer assistance in exchange for protection of their interests.

The operator must keep the array functional while balancing four immediately understandable priorities:

| Priority | Question |
| --- | --- |
| Stability | Is the network under control? |
| Service continuity | Is sufficient operational load being delivered? |
| Information quality | Can the available telemetry be trusted? |
| Faction trust | Will the factions continue supporting operations? |

The central challenge is not simply to reduce strain. It is to decide which problems to address, which information to verify, which risks to tolerate and which resources to preserve for future rounds.

## 3. Game modes

The controller conventions follow Chronos:

- **P** — Human Player
- **N** — Built-in non-player controller (NPC)
- **S** — SLAI controller

| Mode | Participants | Purpose | Target availability |
| --- | --- | --- | --- |
| Solo | P | Tutorials, campaigns and scenario challenges | Initial release |
| PvN | P vs N | Practice and competition against deterministic reference policies | Initial release |
| PvS | P vs S | Competition against SLAI | Initial release |
| NvS | N vs S | Automated comparative intelligence evaluation | Initial release |
| SvS | S vs S | Self-play, frozen-policy comparison and training | Initial release |
| PvP | P vs P | Human multiplayer | Later release |

These are controller configurations, not separate gameplay engines. The match service selects the participants and match format while reusing the same rules, action schema and observation interface. NvS and SvS must support headless execution and optional visual spectating.

### 3.1 Parallel Operations — primary competitive format

Two controllers independently manage equivalent copies of the same scenario. Starting networks, resources, hidden conditions, event schedules and rules are matched. Each participant plans and commits without access to the other's private information or uncommitted actions.

```mermaid
flowchart TD
    SC[Identical versioned scenario] --> A[Operator A network]
    SC --> B[Operator B network]
    A --> CA[Independent observation and action batch]
    B --> CB[Independent observation and action batch]
    CA --> RA[Resolve with authoritative rules]
    CB --> RB[Resolve with authoritative rules]
    RA --> M[Compare final mission outcomes]
    RB --> M
```

The match compares outcomes using the ranking defined in Section 11. A collapsed participant stops submitting actions; the surviving participant may continue to the scenario deadline. A player does not gain access to hidden information simply because the other participant has finished. Public opponent progress may be shown only under an explicit match disclosure policy, equally for both participants.

Parallel Operations is performance-based competition, not direct combat. It is the preferred initial format because it preserves the single-network gameplay and supports reproducible evaluation without requiring sabotage or extra rules.

### 3.2 Contested Network — advanced format (planned)

Two operators manage separate sectors within a shared infrastructure graph. Their sectors interact through shared trunks, hubs and limited support. Both must maintain sufficient common infrastructure to avoid global collapse, while individual operational performance determines the winner if the mission survives.

Shared-resource allocation, ownership, cross-sector authority, conflict resolution and global versus local mission objectives must be specified and tested before this format is released. Simultaneous commitments must not be resolved by arbitrary submission order. Direct sabotage is excluded from the initial design; destructive strategies that make mutual defeat trivial must not become dominant.

### 3.3 Additional mission formats

- **Campaign:** curated, progressively more complex missions. Any persistent campaign modifier is included in the next scenario's initial state.
- **Operations Challenge:** a fixed or reproducibly generated scenario with a version-specific leaderboard.
- **Co-op Command (future):** two participants pursue a common mission with clearly defined responsibilities and information permissions.

Campaign, challenge and co-op are scenario or match formats, not alternative rule implementations. PvP, co-op and Contested Network are separate future capabilities; none is a prerequisite for the initial controller modes.

## 4. Match and round structure

A match consists of a finite number of rounds determined by its scenario. Each round has four phases.

| Phase | Responsibilities |
| --- | --- |
| 1. Observe & Forecast | Apply due start-of-round effects; disclose scheduled alerts; publish observations and available resources; inspect projections. |
| 2. Plan & Commit | Choose operations and targets; reserve costs and slots; review warnings; submit a locked action batch, including an empty batch if desired. |
| 3. Resolve | Validate the locked batch, apply events and simultaneous operations, propagate strain, update state and evaluate outcomes. |
| 4. Review & Adapt | Show the observable consequences and forecast discrepancies; update history; proceed to the next round or final debrief. |

The review phase must be skippable. A full mission debrief is available at termination. No player is required to answer reflection questions to continue gameplay.

### 4.1 Authoritative resolution order

Use one documented sequence for every controller and supported match format:

1. Apply pending completions and expire effects that end before this round. Refresh observations and disclose pre-commit events.
2. Freeze the planning snapshot, available action slots, resource balances and public event information.
3. Collect and lock each authorized action batch. Validate its schema, public legality, ownership, budget and internal consistency atomically.
4. Apply scheduled pre-intervention edge effects and disclose any post-commit surprises due in this round. Determine effective action targets and capacity constraints.
5. Derive action effects from a common resolution snapshot, including batch interactions and deterministic load allocation. Apply aggregated effects once; incorporate scheduled strain events at the documented pre-propagation point.
6. Schedule delayed operations and activate timed effects.
7. Calculate strain growth for all online relays from the same post-intervention snapshot, then apply growth simultaneously.
8. Evaluate relay transitions and any enabled edge degradation. Account explicitly for load displaced by failures.
9. Calculate faction drift and completed or breached agreements from the resulting state and its fresh public telemetry. Regenerate resources using the resulting leverage state; cap resource balances.
10. Update reported telemetry, mission objectives, service counters, outcome and event records. Advance the round exactly once if the mission remains active.

Start-of-round processing must be idempotent and completed before any controller plans. The last completed round and the next planning round must be distinct fields or unambiguous derived values; the final UI must never display a phantom extra round.

Action order inside a simultaneous batch has no semantic significance. An interaction between actions is represented explicitly as a batch rule, not as one action mutating the state before another is evaluated.

The exact ordering above is the target contract. It intentionally supersedes the older prototype ordering; migration requires a rules-version change and updated conformance fixtures.

## 5. Network and scenario design

### 5.1 Relay state

The array is a graph of relays connected by trunks. Each relay has an immutable identifier and scenario-defined capacity, together with a small set of dynamic fields.

| Field | Domain | Meaning |
| --- | --- | --- |
| `strain` | integer 0–100 | Operational stress; drives degradation and failure. |
| `load` | integer 0–capacity | Assigned operational load; offline relays carry zero. |
| `integrity` | integer 0–100 | Hardware condition; low integrity increases stress growth. |
| `offline` | boolean | Whether the relay is unavailable. |
| `compromised` | boolean | Hidden telemetry-compromise condition. |
| `repair_due` | round or null | Scheduled return to service. |
| `audit_until` | round or null | Last planning round with verified readings. |
| `quarantine_until` | round or null | Last resolution round with active containment. |
| `reported` | observation record | Quantized or distorted measurements. |

Pending deadlines are the source of truth for timed operations; UI countdowns are derived rather than maintained as independent counters.

### 5.2 Relay states and hysteresis

The inherited candidate thresholds are:

| Condition | Threshold / transition |
| --- | --- |
| Stable | Strain below 30, if not compromised or offline |
| Degrading | Strain 30 or above, if not compromised or offline |
| Compromised entry | Strain at least 55 |
| Compromised recovery | Strain at most 45 |
| Offline entry | Strain at least 85 |

Offline status takes precedence over all other states. A compromised relay remains compromised until the recovery threshold is met; it is not classified purely from its current displayed strain. Offline relays return only through an authorized recovery operation. These are authoritative conditions; an unaudited player's visible labels must describe reported or inferred status, not secretly expose the true classification.

### 5.3 Trunks and topology

Each undirected trunk connects two distinct relays and has integer integrity from 0 to 100. Duplicate edges, dangling endpoints and self-loops are invalid. A zero-integrity trunk is disconnected. Trunk integrity affects coupling and reroute eligibility; it does not itself constitute a relay's load capacity.

Supported target topology families are ring, hub, mesh, chain, clustered and hybrid networks. A decorative central orb is not a functional hub unless it exists in the authoritative graph.

| Topology | Strategic character |
| --- | --- |
| Ring | Local containment and neighboring pressure |
| Hub | Critical central infrastructure |
| Mesh | Multiple propagation and rerouting paths |
| Chain | Bottlenecks and endpoint vulnerability |
| Clustered | Sector containment and inter-cluster dependencies |
| Hybrid | Mixed structural vulnerabilities |

Every rendered connection must correspond to an actual edge. Graph topology must be data-driven rather than dependent on hard-coded relay identifiers or fixed screen positions.

### 5.4 Propagation model

Maintain a deterministic, integer-based propagation model derived from the prototype. For online relay `r`, using the frozen post-intervention snapshot:

```text
pressure(r) = sum(floor(neighbor_stress(n) * effective_coupling(r,n) / 100))

neighbor_stress(n) = 100 if n is offline, otherwise n.strain

base(round) = base_start + floor(round / base_ramp_every)

growth(r) = base(round)
          + floor(pressure(r) * pressure_gain / 100)
          + floor(r.load / load_divisor)
          + compromised_penalty(r)
          + min(damage_cap, floor((100 - r.integrity) / damage_divisor))

next_strain(r) = clamp(r.strain + growth(r), 0, 100)
```

An active quarantine halves effective coupling across incident trunks, once per trunk, using integer rounding. Physical trunk integrity remains unchanged by quarantine. Offline relays do not grow, but exert pressure through intact connections. Optional edge arc heating is excluded from the initial release model.

Compromised status used by growth must come from the snapshot's authoritative hysteresis state, not be independently reconstructed by the UI. State transitions are finalized after propagation, as specified by the rules version.

The formula is a gameplay abstraction, not a validated physical simulation of orbital infrastructure. Coefficients must be calibrated for the network's size and density. Increasing node degree or raw pressure without corresponding calibration can produce uncontrollable cascades.

### 5.5 Load and service accounting

The scenario defines starting workload, relay capacities and a separate service-demand schedule. Demand is a service target, not a command that silently creates physical load.

- Rerouting transfers assigned load between online relays without creating or destroying it.
- Shedding permanently removes assigned workload and records it in a shed ledger. It does not reduce the mission's service target.
- Relay failure moves assigned load to an unserved-workload pool and sets the offline relay's load to zero.
- Recovery can restore workload from that pool, within available capacity and the configured restoration limit. It must not mint new load or silently resurrect permanently shed workload.
- Any scenario-defined arrival or withdrawal of workload is an explicit, recorded event.
- Quarantine reduces delivered service while active but does not destroy assigned workload.

For each resolution, reconcile total assigned load, unserved workload and cumulatively shed workload against the initial workload plus explicit additions and withdrawals. The service metric is calculated separately from assigned workload, taking offline status and quarantine penalties into account.

### 5.6 Network profiles

| Profile | Relays | Candidate rounds | Candidate action slots |
| --- | ---: | ---: | ---: |
| Training | 4 | 8 | 2 |
| Standard | 6 | 12 | 2–3 |
| Advanced | 8 | 16 | 3–4 |
| Expert | 12 | 20 | 4–5 |

These are proposed scenario profiles, not mandatory fixed board sizes or validated difficulty settings. Network size, density, pressure, energy, bandwidth, credits, demand, events and slot limits must be tuned together. Standard missions start with six relays; larger networks are not required for the initial release.

## 6. Resources and action economy

Parallax uses three primary resources. No additional universal currencies are required.

| Resource | Purpose | Prototype start | Prototype income / round | Prototype cap |
| --- | --- | ---: | ---: | ---: |
| Energy (E) | Physical intervention and recovery | 50 | 18 | 100 |
| Bandwidth (B) | Telemetry and network control | 18 | 9 | 30 |
| Credits (C) | Diplomacy and long-term maintenance | 12 | 4 | 40 |

The numerical values above are inherited starting points, not release-certified tuning. Regeneration is capped; faction leverage may supplement it. Every resource change must be attributable to a cost, income, delayed effect or explicit scenario event.

### 6.1 Action slots

Slots limit the number of operations a controller may commit per round, independently of affordability. Each primary operation occupies one slot. Standard difficulty guarantees at least two slots and may grant a third through faction trust (candidate threshold: average trust of at least 60). Advanced profiles define their own base and maximum slots. Hostility may remove bonus slots, but cannot reduce standard play below its guaranteed floor. A one-slot crisis is reserved for explicitly configured challenge scenarios.

A controller may leave slots unused or pass entirely. An empty batch is a legal strategic choice, not a special engine bypass.

All costs and slots are reserved against the published planning snapshot. A player cannot spend future income or obtain additional slots midway through a locked batch.

## 7. Operations and action combinations

The target initial game contains ten primary operations in four understandable categories. Costs and numerical effects below are the proposed initial tuning profile; the operations' semantics are the design contract. Quarantine, Overhaul and batch combinations are not present in the supplied runnable HTML.

| Category | Operation | Target | Candidate cost | Candidate effect and tradeoff |
| --- | --- | --- | --- | --- |
| Maintenance | Stabilize | Online relay | 12 E | −18 strain, −2 integrity. Routine maintenance with cumulative wear. |
| Maintenance | Hard Reset | Online relay, integrity ≥ 40 | 22 E | −36 strain, −18 integrity; outgoing neighbor splash of `floor(9 × coupling / 100)`. Helios trust penalty. |
| Maintenance | Overhaul | Online relay | 10 C + 6 E | +16 relay integrity, +10 integrity to its weakest incident trunk, +6 strain. Restores long-term resilience at a short-term cost. |
| Maintenance | Bring Online | Offline relay not under repair; recovery can finish by deadline | 30 E | Recover after two rounds to strain 50 and integrity 70; restore up to 2 load from unserved workload. |
| Network control | Reroute | Source and adjacent destination | 6 B | Transfer up to 3 load, subject to source minimum, destination capacity and trunk eligibility. |
| Network control | Shed | Online relay | No resource cost | Permanently shed up to 4 load, retaining the configured minimum; −2 trust for each faction. |
| Network control | Quarantine | Online relay | 6 B | Halve incident coupling for the current and next resolution; suppress outgoing reset splash; lose up to 2 delivered GW per active round. |
| Intelligence | Signal Audit | Online relay | 5 B | Verify post-resolution readings and the next two planning rounds; supports evidence-based interactions. |
| Support | Negotiate | Faction | 10 C | Seek support through deterministic faction interests and available agreements. |
| Support | Reserve Draw | Self | No resource cost | +16 energy at the beginning of the next round; −4 trust for each faction. |

A displayed zero-resource-cost operation still consumes a slot. All damage, strain, integrity and resource changes obey their respective bounds. A relay at full integrity can only benefit from Overhaul if an eligible incident trunk needs repair. Repeated identical operations against the same target in the same batch are disallowed unless a future version explicitly defines otherwise.

### 7.1 Capacity-aware rerouting

The player chooses the source and destination; an optional recommendation may select a route using observable information only. A candidate minimum trunk integrity of 40 is used for testing. The minimum retained online source load is initially 1 when shedding or rerouting; a relay restored without available workload may carry zero.

Reroute and Shed share the source's available-load budget. For the initial release, allow at most one outgoing load operation per source per round. Destination capacity is reserved across the entire batch, not independently per action. A destination cannot receive more than its capacity, even if several sources route into it.

To keep simultaneous allocation teachable, the initial allocator uses pre-transfer source availability and destination headroom, without relying on another operation's outgoing transfer to create room. If several transfers compete for the same headroom, allocate available capacity proportionally to their feasible requests with integer rounding; distribute any residual units by a documented canonical action identifier. Actual transfers debit and credit the same amount. This is a proposed deterministic conflict policy; it must be conformance-tested and may be changed only through versioned rules.

Hidden constraints must not become pre-commit information oracles. An apparently legal action may resolve partially or have no effect when hidden conditions or surprises prevent execution. Costs of accepted attempts remain reserved and spent according to the published rule, with an observable explanation afterward. Publicly invalid batches are rejected atomically before commitment; a hidden condition never causes an unexplained pre-commit rejection.

### 7.2 Batch combinations

| Combination | Candidate effect |
| --- | --- |
| **Calibrated Stabilize:** Signal Audit + Stabilize on the same relay | Stabilize removes 22 strain instead of 18 and causes no stabilization wear. |
| **Contained Reset:** active Quarantine + Hard Reset on the same relay | Suppresses outgoing Hard Reset splash; local reset damage and costs remain. |
| **Verified Briefing:** Signal Audit + Negotiate with Meridian | Adds 4 trust to the negotiation result when valid evidence is supplied. |

Both newly selected operations in a combination consume their normal slots and resources. A previously active quarantine can support a reset without paying for a second quarantine. Signal Audit does not reveal authoritative state before commitment merely because it was placed in a draft batch. The calibrated effect represents a predefined coordinated intervention, not an extra sequential turn.

The three combinations must use one interaction registry or equivalent centralized batch logic. They must be documented, forecastable and tested for permutation independence. Do not introduce hidden combination recipes or a separate collection of combo action cards.

## 8. Information and forecasting

Information management is Parallax's defining strategic mechanic. Players must infer the state of the network rather than receive omniscient access to it.

### 8.1 State separation

```mermaid
flowchart TD
    T[Authoritative state] --> O[Allowlisted observation builder]
    O --> P[Player / NPC / SLAI observation]
    P --> B[Belief construction and inference]
    B --> F[Hypothetical simulation using shared rules]
    F --> A[Candidate action batch]
    A --> V[Authoritative validation and resolution]
    T --> V
    V --> T2[Next authoritative state]
```

| Layer | Contents | Access |
| --- | --- | --- |
| Authoritative state | True strain and load, compromise flags, unrevealed events, private faction conditions | Trusted simulation and authorized evaluation only |
| Observable state | Public meters, reported telemetry, active audits, disclosed events, legal action descriptions, permitted history | All controllers under the same disclosure policy |
| Belief state | Feasible hypotheses, estimated ranges, inferred compromise and possible outcomes | Constructed by each controller from its permitted observations |

Never construct an observation or belief by cloning authoritative state and removing a handful of fields. Build an explicit allowlisted observation, then construct hypotheses from that observation and the published rules. Forecast interfaces must accept hypothetical states, not expose a query oracle for the real hidden state.

### 8.2 Telemetry and compromise

The candidate observation model uses integer quantization to the nearest 10 strain points, with half-up rounding. A compromised online relay reports a maximum of 50 strain and underreports assigned load by a relay-specific amount. For pp-core-2, the nominal configured drop of 2 yields a public deterministic per-relay drop of 1, 2 or 3 (clipped at zero load); see core/observation.py for the versioned hash derivation. An offline relay publicly reports strain 100 and load 0. Active audits provide exact current strain and assigned load.

```text
reported_strain = 100                              if offline
                  min(round_to_10(strain), 50)     if compromised
                  round_to_10(strain)              otherwise

reported_load = 0                                  if offline
                max(0, load - drop(relay_id))      if compromised
                load                               otherwise
```

The controller receives verified readings instead of distorted readings while an audit is active. The observation model must preserve hysteresis when estimating feasible hidden states: an apparently degrading relay may remain compromised after its strain has fallen below the entry threshold.

A question-mark icon, warning badge, target highlight, tooltip, action preview or legal-options response must never directly encode an undisclosed compromise flag. Suspicion must be derived solely from available evidence. Any deliberately public aggregate measurement is specified as part of the observation contract and tested for unintended inference shortcuts.

### 8.3 Grid discrepancy and anomaly history

The game supplies an aggregate assigned-load meter independent of per-relay reports. The unexplained discrepancy is calculated from the same observation snapshot:

```text
unexplained_load = metered_assigned_load - sum(visible_assigned_load)
```

`visible_assigned_load` uses exact audited readings where available and reported values elsewhere. Delivered service is a separate meter and must not be substituted for assigned load when quarantine is active. A discrepancy identifies inconsistency, not automatically the location or exact number of compromised relays. Under the shipped pp-core-2 nominal drop of 2, `ceil(unexplained_load / 3)` is a lower bound on the number of unaudited misreporting relays when discrepancy is positive. One relay with drop 3 and two relays with drops 1 and 2 can produce the same complete public observation. Particular snapshots may nevertheless permit exact inference; the aggregate no longer supplies a universal compromised-count formula. A zero discrepancy is not proof of truthful strain reporting.

A second deduction channel records expected versus observed behavior. At commitment, preserve the observation, forecast assumptions, predicted observation ranges and selected actions. After resolution, compare the actual disclosed readings with predictions in the same measurement domain. Account for quantization, audit coverage, scheduled events, resolved transfers and hysteresis.

An anomaly is evidence of model disagreement, not proof of deception. Hidden events, incomplete hypotheses or model simplifications may also explain an unexpected reading. Historical observations remain available throughout a mission.

### 8.4 Forecasting and risk presentation

All forecasts use the authoritative transition rules on explicitly constructed hypothetical states. No parallel approximation may be presented as the exact resolver outcome.

The initial interface should present:

| Indicator | Interpretation |
| --- | --- |
| Estimated stability or stability range | State estimate derived from the available telemetry and feasible hypotheses |
| Projected offline relays | Expected count or range over a stated horizon, under stated assumptions |
| Delivered service projection | Projected service against the scenario's demand schedule |
| Telemetry reliability | Clearly explained evidence-quality indicator, not an uncalibrated probability |
| Anomaly warnings | Observable disagreements with previous forecasts |
| Scheduled alerts | Disclosed upcoming events and deadlines |

A no-intervention forecast is conditional, not a probability that the system will collapse. A five-round projection ending with four of six relays offline must be labeled as such, rather than as a 67% probability of collapse. Forecasts must indicate early termination if a hypothetical mission collapses before the requested horizon.

A forecast interval must specify whether it is a mathematically sound bound over all feasible states or an estimate over selected hypotheses. Do not label heuristic ranges as statistical confidence intervals. If future SLAI policies use probabilistic inference, any probability shown to a player requires a stated model and validation of calibration.

If a forecast cannot distinguish among possible faction conditions or future shocks, it must preserve that uncertainty rather than use the hidden answer. Forecasts, target previews and growth tooltips use the same forecast service and observation contract. Exact true stability is reserved for authorized review unless a scenario explicitly defines it as a public sensor measurement.

## 9. Factions and diplomacy

Diplomacy should create competing operational priorities, not a binary honest-versus-dishonest puzzle whose solution can be memorized after one mission.

### 9.1 Initial factions

| Faction | Primary interest | Typical trust drivers | Candidate leverage |
| --- | --- | --- | --- |
| Helios | Infrastructure preservation | Stability, hardware resilience, offline relays, destructive resets | +5 E at trust ≥ 70 |
| Verdant | Service continuity | Demand fulfillment, surplus capacity, permanent shedding | +2 B at trust ≥ 65 |
| Meridian | Information integrity | Verified evidence, unresolved discrepancies, accurate reporting | +4 C at trust ≥ 75 |

Trust is an integer from 0 to 100. The inherited hostility threshold is 15. Leverage is conditional on the resulting trust state and must be applied at the documented economy phase. Faction preferences are understandable; any private conditions are authored in the scenario and revealed through permitted evidence or negotiation.

### 9.2 Deterministic behavior

Replace permanent sincerity flags with scenario-defined interests, explicit negotiation outcomes and, in later iterations, conditional commitments. The same faction should respond consistently to the same relevant conditions under the same rules version. An offered agreement cannot change arbitrarily after acceptance.

For initial diplomacy, a faction's public offer eligibility and visible conditions determine the available support. Negotiation should provide diminishing benefits as trust increases. The inherited sincere negotiation gain of `floor((100 - trust) × 35 / 100)` is a candidate upper-profile adjustment, not a mandatory outcome for every faction. Exact response tables must be calibrated and versioned before release.

Verdant must not become honest merely because a load threshold is crossed. Surplus can improve trust or qualify the player for a service-related agreement without changing the faction's identity. Avoid overlapping direct penalties and drift penalties for the same action unless both are intentional, independently explained effects. The initial Shed penalty is −2 trust for every faction; Verdant may additionally respond to resulting service conditions, not to a duplicate shed-count penalty.

Helios should respond to destructive resets and loss of infrastructure. Meridian should respond to evidence quality rather than reward low reported strain that may actually be false. Drift calculations must use the correct round's documented measurements, not stale telemetry. If a private condition affects a public trust change, that disclosure must be intentional and explainable under the information rules.

### 9.3 Conditional agreements (planned expansion)

| Faction | Example commitment | Example reward |
| --- | --- | --- |
| Helios | Avoid Hard Reset for the next two rounds | Energy assistance |
| Verdant | Maintain delivered service at or above demand for three rounds | Bandwidth assistance |
| Meridian | Verify designated relays before a deadline | Credits or additional disclosed intelligence |

An agreement specifies its identifier, parties, eligibility, acceptance round, deadline, completion predicate, reward and breach consequence. Only the authoritative engine evaluates these fields. Language-model dialogue may explain or suggest an agreement; it must never invent executable terms, silently modify commitments or apply arbitrary trust changes.

Do not add a separate diplomacy currency or expansive dialogue tree to the initial game. Begin with predictable interests and basic support, then introduce commitments once their strategic value and balance are established.

## 10. Events and delayed effects

Scenarios define deterministic events with stable IDs, an execution round, a disclosure round, a disclosure phase and validated effect payloads. An event is revealed at most once and executed at most once.

| Example | Execution | Disclosure |
| --- | --- | --- |
| Solar flare on E2, +14 strain | Round 5 | Pre-commit, round 3 |
| B1–C4 trunk degradation, −25 integrity | Round 8 | Pre-commit, round 6 |
| Cascade pulse on D3, +20 strain | Round 11 | Post-commit, round 11 |

These are inherited Sector Kappa examples, not mandatory events for every mission. A same-round pre-commit alert and a same-round post-commit surprise are explicitly different. Neither the real event schedule nor unrevealed event metadata may enter a controller's observations or its forecast. The engine may simulate public hypothetical shocks as long as they are clearly identified as assumptions.

Alerts persist in a scheduled-events panel until execution, cancellation under an explicit rule, or mission termination. The mission feed is not the only source of information about future events.

Repair, Reserve Draw, audit expiry and quarantine expiry use round-indexed deadlines. For an action committed in round `r`:

| Effect | Candidate timing |
| --- | --- |
| Reserve Draw | Available at the beginning of `r + 1` |
| Bring Online | Available at the beginning of `r + 2` |
| Signal Audit | Exact post-resolution reading of `r`, then exact planning readings through `r + 2` |
| Quarantine | Active during resolutions `r` and `r + 1`, expires before `r + 2` |

All due effects are processed before a player is offered the next planning snapshot. A repair completing beyond the mission deadline does not count as a restored relay at mission end. Public previews must show the exact scheduled completion round.

Optional edge thermal wear is deferred until the initial game is balanced. When enabled in a versioned scenario, it must only reduce integrity; a floor must never increase a previously destroyed or more severely damaged trunk. Arc heating and edge degradation require independent sensitivity and recoverability tests before activation.

## 11. Mission outcomes and scoring

### 11.1 Mission outcome

A scenario defines its deadline, collapse criteria, mandatory victory conditions and secondary objectives. The inherited standard profile is the starting design:

| Result | Candidate condition |
| --- | --- |
| Collapse | Stability ≤ 0, at least four of six relays offline, or all factions at or below hostility threshold |
| Victory | At the end of the final round: true stability ≥ 60, no offline relays, every faction above hostility threshold, delivered service ≥ final demand |
| Complete without victory | Deadline reached without collapse, but at least one mandatory victory condition is unmet |

Collapse takes precedence over victory when conditions coincide. The offline-collapse threshold is scenario-specific and must scale meaningfully with graph size. A mission terminates exactly once; a terminal mission cannot accept new operations.

True array stability is defined as the rounded complement of mean authoritative strain, treating offline relays as strain 100:

```text
stability = round_half_up((100 × relay_count - sum(effective_strain)) / relay_count)
```

Round-half-up is defined in Section 16. The displayed live stability estimate and the authoritative scoring value are distinct when telemetry is incomplete.

### 11.2 Standard secondary objectives

1. Achieve stability of at least 65 for four consecutive completed rounds at any time during the mission. Record the longest achieved streak so a later setback does not erase the accomplishment.
2. Finish the mission with all factions at or above their leverage thresholds.
3. Prevent any relay from going offline during the mission.
4. Meet the demand schedule at every completed round.

An objective has an explicit lifecycle (pending, met, failed, or ongoing) and a documented evaluation point. During play, an ongoing condition is not displayed as already permanently achieved. These four objectives are not additional mandatory victory conditions unless a scenario declares otherwise.

### 11.3 Competitive ranking

Rank Parallel Operations participants lexicographically by the following criteria, in order. Only compare the next criterion when the previous criterion ties.

| Priority | Criterion | Preferred result |
| --- | --- | --- |
| 1 | Mission outcome | Victory > Complete > Collapse |
| 2 | Secondary objectives | More achieved |
| 3 | Cumulative delivered service toward demand | Higher |
| 4 | Final stability | Higher |
| 5 | Final hardware and faction condition | Higher mean relay integrity, then mean faction trust |
| 6 | Operational resource efficiency | Lower cumulative weighted gross resource expenditure for the tied outcome |
| 7 | Equality | Draw |

For competitive service accounting, sum `min(delivered_service, demand)` across the scheduled mission rounds; rounds after an early collapse contribute zero. This prevents surplus in an early round from erasing a later deficit. Resource-efficiency weights are explicit scenario constants (candidate defaults: one point per E, B or C spent). Use gross expenditure rather than final unspent balances, so regeneration and resource caps do not disguise costs. Compare only participants using the same scenario and rules version. The precise ranking definitions above are proposed specification decisions and require balance testing.

A convenient legacy score may also be displayed:

```text
score = 10 × final_stability
      + 5 × average_final_trust
      + 150 × objectives_met
      - 80 × final_offline_relays
```

This score is retained for familiarity and historical prototype comparison, not as the primary competitive tie-breaker. A collapsed mission cannot outrank a victory merely because of its numerical score. Leaderboards identify the scenario and rules version; historical scores are not silently reinterpreted under changed criteria.

## 12. Difficulty and replayability

Difficulty arises from interacting constraints, not arbitrary increases to damage.

| Dimension | Examples |
| --- | --- |
| Topology | Central hubs, redundant paths, bottlenecks, clustered sectors |
| Initial condition | Distribution of strain, integrity, assigned load and compromise |
| Information | Quantization, ambiguity, available audit budget and disclosure timing |
| Economy | Resource reserves, regeneration, leverage, action slots |
| Time | Mission duration, demand schedule, recovery deadlines |
| Events | Authored pressure changes, announced disruption and hidden shocks |
| Diplomacy | Competing faction interests and available commitments |

Demand may be constant or follow a deterministic scenario schedule. The candidate `20 + floor(round / 2)` schedule for a 12-round scenario is a balance experiment, not a universal rule. Permanent shedding must have a meaningful opportunity cost and must not make all subsequent rounds trivial. Equally, a growing demand schedule must not make recovery impossible.

Support preventive, reactive, intelligence-led, diplomatic, network-oriented and hybrid strategies. No strategy needs to win every scenario; the objective is to avoid a dominant universal opening and ensure that informed adaptation has measurable value.

Curated scenarios are the initial priority. Procedural scenario generation may be added later with a documented, versioned deterministic generator and an explicit seed used at setup only. Persist the complete generated scenario and generator metadata. Reject invalid or demonstrably unsolvable generated configurations; do not assume all generated scenarios are fair merely because generation is reproducible.

Difficulty selection changes scenario conditions and explicit rules profiles, never the NPC's or SLAI's access to secret information. Controller difficulty can additionally vary search depth, evaluation quality and policy capability without changing gameplay rules.

## 13. Interface and onboarding

Retain the prototype's three-panel concept, with the network as the visual focus.

| Region | Primary contents |
| --- | --- |
| Header / HUD | Round, observable stability, delivered service versus demand, trust, resources and action slots |
| Left panel | Objectives, factions, persistent scheduled alerts, mission history and telemetry audit |
| Central board | Actual relay graph, trunk integrity, visible relay state, selection and propagation overlays |
| Right panel | Four action categories, context-sensitive target selection, costs, draft batch and unified forecast |
| Footer | Observe, Plan, Resolve and Review phase indicator; commitment controls |

Use visible graph edges, tooltips and a persistent relay inspector. A player should be able to inspect a trunk, see the consequences of rerouting, identify an active audit or quarantine and compare current observations with previous forecasts. Color must not be the sole carrier of state information; provide labels, icons, keyboard navigation, focus states and accessible target controls. Support responsive layouts and graphs with varying node counts.

Keep the main view simple. Advanced formulas, feasible state ranges and detailed growth components belong in expandable inspectors. Display resource costs and public legality reasons before commitment. If an action's effect is uncertain, communicate that uncertainty instead of promising an exact outcome. Draft commitments can be edited or removed freely until locked; an empty batch can be submitted after appropriate confirmation. Cosmetic animation must not change the simulation or action ordering.

### 13.1 Tutorial sequence

| Mission | Learning goal |
| --- | --- |
| 1 — Maintenance | Strain, energy and Stabilize |
| 2 — Interdependence | Trunks, neighboring pressure and Reroute |
| 3 — Hidden Signals | Distorted telemetry, anomaly reasoning and Signal Audit |
| 4 — Resource Crisis | Demand, Shed, Quarantine and delayed effects |
| 5 — Diplomacy | Trust, faction leverage and negotiation |
| 6 — Critical Surge | Complete combined gameplay, including recovery and coordinated actions |

Tutorial scenarios should be deterministic, short and focused on one new concept at a time. Each introduces only the operations relevant to its lesson. Full standard play exposes the same rules rather than a separate tutorial simulation.

### 13.2 Review, debrief and replay

Round review summarizes actual observable changes, fulfilled or failed actions, resources and forecast discrepancies. The final debrief reconstructs key decisions using the information available at the time, then may reveal hidden conditions when the match disclosure policy permits.

Distinguish a reasonable decision under uncertainty from a mistake that ignored available evidence. Counterfactual analysis must state its assumptions; a retrospective oracle recommendation must not be presented as something the player necessarily could have known.

Store sufficient history to review earlier compromises and recovered failures, not only the final state. Save/resume must preserve the scenario, phase, public history, private state in authorized storage and uncommitted drafts as appropriate. Competitive replay must honor disclosure timing until all participants have finished and the reveal policy allows full inspection.

## 14. SLAI intelligence and learning

Parallax is intended to provide a reproducible environment for evaluating operational intelligence under incomplete information. Game-playing performance is evidence about performance in this environment, not proof of general intelligence or real-world infrastructure-management competence.

### 14.1 Shared controller interface

All controller types receive the same permitted observations, action vocabulary, public legality constraints and scenario rules. Each returns a proposed batch through a common versioned contract. The game validates and resolves it independently of the controller.

- **Player controller:** converts user selections into a proposed batch.
- **NPC controller:** applies deterministic, inspectable reference policies with stable tie-breaking.
- **SLAI controller:** delegates reasoning, planning and evaluation to available SLAI capabilities through an integration adapter.

The adapter must not silently substitute an NPC and report the resulting actions as SLAI decisions. Connection failures, unsupported capabilities and invalid responses must be reported; any fallback policy must be explicit, versioned and recorded in the match history. Spectator controls and coaching must not grant an active controller additional information.

### 14.2 Agent responsibilities

The following are proposed responsibilities, not claims that all corresponding SLAI agents already exist or are integrated.

| Capability / agent | Role |
| --- | --- |
| Planning | Generate and evaluate multi-round intervention sequences. |
| Prediction | Forecast plausible network conditions and consequences. |
| Reasoning | Infer feasible hidden states and identify inconsistencies. |
| Learning | Improve policy and evaluation functions from recorded episodes. |
| Adaptive | Adjust strategy to unfamiliar scenario characteristics. |
| Negotiation | Evaluate faction interests and agreement tradeoffs. |
| Evaluation | Compare strategies, monitor performance and detect regressions. |
| Control | Coordinate decision execution and authorized action constraints. |
| Governance | Enforce information access, permissions and integration boundaries. |
| Pedagogy | Explain decisions and provide optional, observation-consistent coaching. |

Use the latest actively maintained SLAI implementation, verifying its actual interfaces and capabilities before integration. Reuse shared communication, governance, logging, tuning, learning and evaluation facilities where applicable. Do not duplicate existing SLAI agents merely to create Parallax-specific Signal Analyst or Diplomacy roles. Use game-specific adapters and capabilities instead.

### 14.3 Decision strategy

The combinatorial action space makes unrestricted exhaustive multi-round search unsuitable as a default controller. Prioritize legal batch generation, bounded lookahead, beam search, constraint-based inference, robust decision evaluation, transposition caching where appropriate and deterministic tie-breaking. Use branch-and-bound only with valid bounds; avoid pruning actions merely because a heuristic assumes they are inferior.

SLAI may evaluate multiple hypothetical states consistent with public evidence. It must not simulate the actual hidden state as an oracle or consult unrevealed events, private opponent actions, privileged state hashes or unauthorized scenario metadata. Probabilistic reasoning or learned value functions are permissible inside a controller; they do not introduce randomness into authoritative resolution.

For reproducible evaluation, freeze the policy, model version, configuration, scenario, initial memory and search budget. Prefer node-count or expansion budgets over wall-clock limits. A nondeterministic external inference service is not guaranteed to return identical decisions; record the actual committed actions and distinguish resolver determinism from policy reproducibility.

### 14.4 Learning and evaluation

Use independent training, validation and held-out evaluation scenarios. Separate policy versions and invalidate cached results when the scenario, rules, controller, model or evaluation configuration changes. Do not train on held-out benchmark episodes or permit live adaptation to modify match rules or scenario parameters. Where hidden-state labels are used for offline supervised evaluation, keep them inaccessible to active competitive policies.

| Metric | Purpose |
| --- | --- |
| Mission success and competitive win rate | Overall operational and competitive performance |
| Objective achievement and service fulfillment | Mission reliability |
| Resource expenditure and interventions | Operational efficiency |
| Forecast absolute error and interval coverage | Predictive accuracy and uncertainty quality |
| Compromise-detection precision and recall | Quality of inference from partial observations |
| Recovery after setbacks | Adaptation and resilience |
| Faction and agreement outcomes | Diplomacy and long-horizon planning |
| Held-out scenario performance | Generalization rather than memorization |
| Search expansions, decision latency and memory | Computational efficiency |
| Invalid-action rate and disclosure violations | Controller reliability and fairness |

SvS provides comparative training and self-play data; NvS measures performance against fixed NPC policies. Parallel Operations does not provide direct adversarial action interaction, so claims about opponent adaptation in that format must be limited to observable competitive context. Richer strategic interaction belongs to the planned Contested Network format.

## 15. Technical architecture

This is the actual repository layout, with comments identifying intended responsibilities. The HTML prototype remains independently runnable. The authoritative Python core is exposed through the local operator API. The local graphical Solo client is connected to it. The legacy prototype remains separate. The TypeScript Parallel Operations client connects to the authoritative local API; positive SLAI and browser qualification remain pending. Its rules version differs intentionally from the browser prototype.

```text
Parallax_Protocol/
├── api/                      # Versioned local API
│   ├── contracts.py
│   └── routes.py
├── app/                      # Local launcher, runtime and durable store
│   ├── __main__.py
│   ├── competition.py        # Atomic pair storage
│   ├── competition_cli.py    # Headless NvS/SvS
│   ├── runtime.py
│   ├── server.py
│   ├── store.py
│   └── web/                  # Authenticated authoritative Solo client
├── assets/logo.png
├── configs/parallax_config.yaml
├── controllers/
│   ├── base.py
│   ├── npc.py
│   ├── player.py
│   ├── protocol.py
│   ├── search.py
│   ├── slai.py
│   ├── transport.py
│   └── worker.py
├── core/
│   ├── actions.py
│   ├── economy.py
│   ├── factions.py
│   ├── network.py
│   ├── observation.py
│   ├── rules.py               # Target authoritative rules entry point
│   ├── scenario.py
│   └── state.py
├── data/tactics.json
├── docs/                      # Research library, research register, user guide
├── models/manifest.json
├── services/
│   ├── competition.py
│   ├── scenario_variants.py
│   ├── controller_evaluation.py
│   ├── evaluation.py
│   ├── forecast.py
│   ├── match.py
│   └── replay.py
├── src/client/
│   ├── api.ts
│   ├── app.ts
│   ├── index.html             # Authoritative competitive client
│   ├── legacy.html            # Preserved playable prototype
│   ├── logic.ts
│   ├── main.ts
│   ├── startup.ts
│   ├── style.css
│   └── types.ts
├── tests/
├── tests_ts/
├── utils/
│   ├── config_loader.py
│   ├── model_loader.py
│   ├── pp_errors.py
│   └── pp_helpers.py
├── LICENSE
└── README.md
```

The Python entry point for gameplay is `core/rules.py`. Supporting modules own focused mechanics; controllers and clients must not duplicate validation or resolution. The browser prototype remains a design reference until the authoritative engine and conformance tests exist. The TypeScript competitive client is buildable with npm and checked-in compiled assets. The dependency-free JavaScript served from app/web is the initial graphical Solo implementation; see [the operator guide](docs/USER_GUIDE.md).

### 15.1 Shared SLAI infrastructure

The reference implementation for these utilities is the maintained SLAI branch **SLAI-v.2.5**, commit [c8c30da](https://github.com/The-Outsider-97/SLAI/commit/c8c30da9754040e9a6edb1dbb3fc9e6b0a3e319e) (15 December 2026). It was newer than SLAI main at the time of this revision. Recheck maintained branches when updating integration.

| Utility | Responsibility | Reused infrastructure |
| --- | --- | --- |
| `utils/pp_errors.py` | Domain-specific errors with stable codes, shared HTTP status and serialization | `applications.tools.errors.AppError` and typed subclasses |
| `utils/pp_helpers.py` | Integer arithmetic, undirected trunk identity, deterministic JSON/digests, strict data JSON decoding | Standard library; Parallax error hierarchy |
| `utils/config_loader.py` | Default YAML path and agent-compatible facade | `src.utils.configuration.ConfigBinding`, `bind_config`, `logs.logger.get_logger` |
| `utils/model_loader.py` | Versioned local manifest, exact artifact selection, size/digest checks, immutable verified bytes | Parallax helper and error modules; standard library |

Do not create a second YAML cache, generic application-error hierarchy, storage backend, logging framework or agent orchestration layer. The Python utilities expect a compatible SLAI checkout on the import path. They do not require SLAI to run the HTML prototype. The local API backend and Solo client are implemented. The headless SLAI controller is implemented against real AgentHub, Reasoning and Planning interfaces; its full runtime acceptance is not yet demonstrated. See [controller qualification](docs/EVALUATION.md#headless-slai-controller-qualification).

### 15.2 Configuration contract

The default path is `configs/parallax_config.yaml`, resolved relative to the utility module rather than the current working directory. The facade exposes the same API as the Control and Prediction subsystem loaders: `resolve_config_path`, `load_global_config`, `reload_config`, `clear_config_cache`, `get_config_cache_info`, and `get_config_section`.

The canonical repository owns safe YAML parsing, duplicate-key checks, cache freshness and defensive copying. Native configuration exceptions are preserved; domain-specific required fields and ranges are validated by their owners. No fallback parser or hidden default values are introduced. The YAML now contains an explicit schema-2 tuning profile and two Sector Kappa scenarios, with an explicit tutorial or advanced qualification profile. `core/scenario.py` validates every required field, domain, event, graph, resource cap and cross-field constraint before freezing immutable records. Missing or unsupported definitions fail rather than falling back to defaults.

At match creation, validate and freeze the effective rules/scenario/controller values. Exclude machine-local bookkeeping such as `__config_path__` from replay identity. Never allow cache refresh or administrative reload to change a match already in progress.

### 15.3 Model artifact contract

`models/manifest.json` is a valid, explicit empty inventory; no trained model is shipped or selected. The local loader accepts a version-1 manifest with exactly `schema_version` and `models`. Each entry contains an exact ID, version, format, relative path, SHA-256, byte length and versioned controller compatibility contract.

Illustrative schema only (a valid empty inventory; not a trained model):

```json
{"schema_version": 1, "models": []}
```

An actual entry must have all seven fields: `id`, `version`, `format` (json, safetensors or onnx), `path`, `sha256`, `size_bytes`, `contract`. Model identities and contracts are portable non-empty tokens, paths must stay inside the manifest directory, and exact versions are required. No implicit latest-model selection, remote fetching, pickle/joblib loading, arbitrary import, automatic inference or silent fallback is performed. Binary formats are integrity-checked opaque bytes; an explicitly approved controller backend must validate and interpret them. For JSON artifacts, call `VerifiedModel.json_data()` to strictly decode the data and require an object root; controller-level schema checks are still required. `load()` establishes byte integrity, not backend or policy-schema validity.

A registry freezes the manifest and supplies immutable verified artifact bytes. SHA-256 verifies consistency with trusted metadata, not the authenticity of metadata; the release manifest and its directory must be protected from untrusted writers. Record manifest and artifact digests in authorized evaluation/replay provenance. Defaults bound the manifest to 1 MiB and artifacts to 64 MiB (caller-configurable artifact limit). A missing or malformed manifest fails explicitly; no pretend default model.

### 15.4 Contracts and lifecycle

Version scenario, state, observation, action-batch, match-result and replay schemas. Validate externally supplied payloads and scenario definitions at their boundaries, including IDs, integer domains, capacities, topology, event schedules and supported rules versions.

A submitted batch binds to a specific match, participant, round, observation version and commitment state. Reject stale, duplicate, unauthorized and out-of-phase commands without exposing hidden state. Accepted commitments are immutable during resolution. Retry or reconnection must not execute a round or consume resources twice.

Authoritative state and hidden scenario data stay in trusted storage for competitive online matches. The HTML prototype is not a security boundary. Competitive PvP and externally controlled matches require an authoritative host and per-participant disclosure enforcement. Local player-vs-SLAI must also enforce the controller observation contract.

## 16. Determinism and integrity contract

The authoritative transition is a function of the versioned scenario, prior state and accepted action batches. Presentation timing, machine speed, asynchronous response order and controller identity cannot affect its result.

| Invariant | Required behavior |
| --- | --- |
| No runtime RNG | No random draws, wall-clock time or environment-dependent values in gameplay resolution. |
| Integer semantics | Gameplay quantities use integers; division and rounding are explicitly defined. |
| Canonical ordering | Stable identifiers, sorted unordered collections and documented tie-breaking. |
| Simultaneous effects | Common snapshots and deterministic aggregate effects; batch permutation does not change semantics. |
| Conservation | No unrecorded creation or destruction of assigned workload or resources. |
| Atomic legality | The authoritative entry point validates every batch; UI validation is not sufficient. |
| Observation isolation | Equal permitted observations produce equivalent public previews and legality responses. |
| Terminal integrity | No repeated or post-terminal resolution. |
| Replay equivalence | Canonical replay reconstructs the authoritative state and outcome. |
| Version isolation | Rule or schema changes do not silently alter historical matches. |

### 16.1 Arithmetic and canonical encoding

For nonnegative numerator `n` and positive denominator `d`, use integer division:

```text
floor_div(n, d) = n // d
round_half_up(n, d) = (2 × n + d) // (2 × d)
```

Signed divisions, if needed, must specify their rounding direction and be covered by fixtures. Do not replace rounding of a complement with the complement of a rounded quantity without checking half-tie behavior. Bound intermediate values to supported safe integer ranges for cross-runtime implementations.

Use canonical serialization with documented object-key ordering, stable identifiers and explicit ordering for each collection. The initial Python helper uses strict integer-domain JSON, Unicode code-point key ordering, UTF-8, compact separators and SHA-256; it preserves list order, rejects floats and unsafe integers, and is not RFC 8785/JCS. Cross-runtime conformance must be demonstrated, especially for Unicode and numeric-looking keys. Preserve meaningful sequence order in histories; canonicalize only semantically unordered collections. Include rules and schema versions in replay identity. Hash canonical bytes using a documented algorithm, such as SHA-256, with test vectors shared across supported runtimes.

Replay records contain the full initial scenario snapshot, accepted batches, relevant controller configuration, version metadata and authoritative verification data. Private state and hashes stay within authorized storage until permitted disclosure. Cosmetic UI state and nondeterministic debug metadata do not affect authoritative hashes. Full replay equivalence must include semantically meaningful pending effects and outcomes, not merely the final score.

## 17. Verification and balance

The prototype's four-strategy Self-Check Harness is useful but insufficient to verify correctness or solvability. Retain the harness and expand it into independent verification layers.

### 17.1 Correctness gates

| Test category | Required evidence |
| --- | --- |
| Determinism | Repeat identical inputs; compare canonical state and replay hashes. |
| Permutation independence | Reorder legal action batches, unordered graph collections and simultaneous commitments; compare outcomes. |
| Legality | Reject invalid action types, malformed targets, insufficient budgets, duplicate commitments, invalid phases and unauthorized actions. |
| Conservation | Test simultaneous reroutes, full destinations, shedding, failures, recovery and zero-capacity boundaries. |
| Information isolation | Compare different hidden states with identical observations; previews, legal-options responses and controller payloads must not distinguish them. |
| Timed effects | Verify repair, reserve, audit, quarantine and event disclosure boundaries, including the final round. |
| State transitions | Test threshold equality, hysteresis, offline load, zero integrity and recovery. |
| Forecast consistency | Compare forecasts with direct shared-rule execution on identical hypotheses; measure observational residuals correctly. |
| Objective and ranking | Verify streaks, service shortfalls, collapse precedence, ties and ranking order. |
| Persistence | Save/resume and replay preserve all gameplay-relevant state, including uncommitted drafts. |
| Controller conformance | P, N and S use the same legal contracts and receive equivalent authorized information. |
| Cross-runtime conformance | Run shared golden fixtures on every supported authoritative or offline runtime. |

Property-based tests should generate valid and invalid states around boundaries. Test validators and resolvers directly, not just through UI interactions. Information-isolation tests should include hidden faction conditions, event metadata, targetability, audit indicators, forecasts, errors and logs.

### 17.2 Balance harness

| Reference policy | Standard-scenario design target |
| --- | --- |
| Idle | Fails without intervention. |
| Naive | Generally performs worse than informed play; does not reliably win the standard challenge. |
| Competent | Demonstrates a viable winning strategy with meaningful objective achievement. |
| Expert | Demonstrates stronger or more efficient performance across a scenario suite. |

The older single-scenario assertions (Idle no objectives, Naive at most one, Competent at least two, Expert at least three) are retained as historical tuning targets, not universal definitions of intelligence. Do not force a desired hierarchy by weakening a legitimate strategy or overfitting the rules to one baseline.

The preceding prototype assessment reported collapse for all four supplied policies in both the original and the proposed patched rules. A limited parameter experiment produced winning trajectories after reducing pressure and hardware-damage growth, but did not satisfy every legacy assertion. Those results are diagnostics, not a final tuning profile or proof of general solvability.

Before release, demonstrate at least one reproducible legal winning trajectory for each intended playable standard scenario. Then establish credible observation-only strategies capable of winning; a hidden-state oracle trajectory alone is not adequate evidence of fair difficulty. Evaluate multiple policy archetypes, scenario families and held-out conditions. Run human playtests to measure comprehension, perceived fairness and recovery opportunities. Publish the exact rules version, scenario, policy versions and benchmark configuration alongside results.

The authoritative offline harness is now implemented in `services/evaluation.py`. `python -m services.evaluation --qualify --repeat 2` checks the complete repeated reference/stress portfolio, at least one non-idle reference victory, and no idle or single-mechanic stress victory. Failure exits 2 and reports evidence without altering tuning. These conservative criteria are provisional, not proof of overall balance. Run `python -m services.evaluation --stress --repeat 2` against the real SLAI foundation to evaluate nine regular policies (including the naive baseline and investigative policy) and three targeted stress policies. Also run `python -m services.evaluation --scenario kappa-02 --qualify --repeat 2` to enforce the advanced gate: highest-strain stabilization must lose and a non-naive reference winner must perform a successful audit or reroute. Reports include actual terminal outcomes and replay SHA-256 identities, not precomputed claims. See [evaluation and profiling guide](docs/EVALUATION.md) for private replay export, measurement methodology and limitations.

### 17.3 Performance gates

Measure headless simulation throughput, observation and forecast costs, controller decision latency, search-node counts, memory and UI responsiveness. Establish explicit budgets for supported hardware and network profiles before claiming scalability or production readiness. Optimize measured hotspots without weakening validation, determinism or information isolation. The optional `--profile --memory --storage` evaluation flags collect engine-stage timings, initial-snapshot measurements, Python allocation peaks and real SQLite-backed application timings, including an actual restart. No performance threshold or measured improvement has yet been certified. Normal CI now includes an explicit scenario-qualification gate, independent JavaScript contract tests and real browser acceptance; see the verification register for actual evidence and blockers.

## 18. Development status and roadmap

### 18.1 Current implementation versus target

| Component | Current repository status |
| --- | --- |
| `src/client/legacy.html` | Legacy playable six-relay prototype with eight original actions. Its known information, conservation, legality and balance defects are not repaired by adding the Python core. |
| `core/` | Versioned immutable Python state, strict scenario schema, resource economy, ten operations and three combinations, integer propagation, hidden telemetry, event timing, faction support, outcomes and ranking. Runtime verification and balance remain release gates. |
| `services/forecast.py` | Bounded deterministic hypotheses from current observations and public meters, projected through the same transition kernel as real rounds. Selected-hypothesis ranges, not exhaustive historical inference or probability estimates. |
| `services/replay.py` | Private replay/checkpoint restoration by re-executing every accepted batch and verifying digests; terminal historical debrief reconstruction. |
| `services/match.py` | Guarded single-mission lifecycle and private persistent session snapshot, including pending commitments. |
| `app/`, `api/` | Local single-operator API using shared SLAI HTTP and SQLite tools; transactional mission persistence, immutable command receipts, restart recovery, bounded forecasts and terminal-only debrief/replay. |
| `app/web/` | Authoritative dependency-free graphical Solo client: topology, telemetry, drafts, commitment, forecast, round review, recovery, terminal debrief and replay. Browser acceptance and human playtesting remain release gates. |
| `services/evaluation.py` | Offline observation-only reference/stress policies, deterministic mission evaluation, replay-linked metrics, headless and persistent application profiling. Runtime and numerical balance certification remain outstanding. |
| `controllers/` | Shared observation-only Policy, deterministic NPC portfolio, bounded shared search and persistent real-agent SLAI worker. Headless runtime qualification pending; competitive UI is Stage 4. |
| `src/client/*.ts`, `style.css`, `tests_ts/` | Reserved client and test files; no connected TypeScript build established. |
| `utils/` | Foundational errors, deterministic helpers, shared config facade and model artifact loader. |
| `configs/parallax_config.yaml` | Explicit experimental `pp-core-2` tuning, schema 2, tutorial and advanced Sector Kappa scenarios. |
| `models/manifest.json`, `data/tactics.json` | Valid empty model inventory; tactics data remains reserved. No trained policy claimed. |
| `docs/` | Research register, 18 existing academic PDFs, Solo operator guide and evaluation guide. |
| PvN, PvS, NvS, SvS, PvP | Target competitive modes, not currently playable integrations. |

The initial Python core implements the target operation semantics rather than reproducing the browser's defects. Its candidate profile uses pressure gain 3 and damage divisor 15, informed by the earlier limited prototype sweep but not validated for the new engine. It also introduces explicit deterministic faction support: favored negotiations gain 35% of remaining trust and other negotiations 15%, before clipping and action/drift effects. Helios evaluates public estimated stability, Verdant service, and Meridian fresh discrepancy and audits. The resulting trust changes are intentional public measurements, not hidden-state oracle queries.

The rules in [the engine contract](docs/ENGINE.md) specify v1 implementation decisions and exceptions to legacy behavior. This is not a claim of production readiness or tested scenario solvability.

### 18.2 Priority roadmap

| Stage | Work | Exit gate |
| --- | --- | --- |
| **P0.1 — Correctness** | Fix observation leaks, batch validation, load conservation, offline invariants, timing, forecast consistency and canonical replay. | Independent correctness and information-isolation tests pass. |
| **P0.2 — Balance** | Recalibrate propagation, income, slots, service targets and failure feedback; verify viable trajectories. | Standard scenarios have reproducible wins and credible observation-only strategies. |
| **P1.1 — Core refinement** | Add Quarantine, Overhaul, three combinations, explicit routing and improved faction interests; tune incrementally. | All ten operations have useful, distinguishable roles without correctness regressions. |
| **P1.2 — Controller integration** | Add PvN, PvS, NvS and SvS through Parallel Operations, common controller contracts, headless matches and benchmarking. | Each mode works through the same authoritative engine; SLAI access and policy provenance verified. |
| **P1.3 — Playability** | Add curated scenarios, tutorials, graph visualization, persistent alerts, saved drafts, replay and explanatory debriefs. | Human playtests demonstrate comprehension and basic accessibility; persistence and performance gates pass. |
| **P2 — Expansion** | Larger topologies, conditional agreements, procedural scenarios, Contested Network, co-op, optional edge thermal wear and later PvP. | Each feature independently passes balance, security, deterministic conformance and usability gates. |

Correctness takes precedence over expansion. Do not add a new operation, resource, faction or agent unless its strategic or architectural benefit is demonstrated and cannot be achieved by refining existing mechanisms. Implement changes in small, testable increments; report failures and unresolved risks rather than declaring completion prematurely.

## 19. Installation and running Parallax

### Native SLAI installation (recommended)

Parallax is a native SLAI application. From the existing SLAI repository root, with its compatible Python environment activated, run:

```bash
cd applications
git clone https://github.com/The-Outsider-97/Parallax_Protocol.git
cd Parallax_Protocol
python -m pip install -r requirements.txt
python -m app --check
python -m app
```

The launcher automatically discovers the parent SLAI root before importing shared tools and uses the active Python interpreter for agent workers. No manual `PYTHONPATH` or second checkout is needed in this layout. Native gameplay uses the actual parent SLAI runtime, including local tracked modifications, with a versioned `local-v2:<HEAD>:<fingerprint>` identity. Formal qualification and external checkout overrides still require a clean reviewed revision. Real agent dependencies remain required; a local runtime identity is not a qualification certificate. Runtime fingerprints cover source, configuration and model input trees rather than unrelated applications and generated diagnostics. Planning checkpoints and heuristic performance persistence are isolated in the worker's temporary configuration. Unplayed local matches may bind the current runtime when their first successful round commits; played matches retain their recorded identity and policy and require a new match if those change (including older played local-v1 matches). Explicit `--slai-checkout` and `--slai-python` overrides remain available for independent evaluation. Standalone development can still use the import-path configuration below.

### Historical standalone prototype

For an independent static prototype checkout, clone the official repository:

```bash
git clone https://github.com/The-Outsider-97/Parallax_Protocol.git
cd Parallax_Protocol
python -m http.server 8000 --bind 127.0.0.1
```

Open [http://127.0.0.1:8000/src/client/legacy.html](http://127.0.0.1:8000/src/client/legacy.html), or open the HTML file directly in a modern browser. Stop the local static server with Ctrl+C. This does not start a Python gameplay service. The browser prototype has **RUN SELF-CHECK** and **RESTART SCENARIO** controls; the self-check is a balance diagnostic, not proof of correctness.

### 19.1 Python engine development

Use Python 3.11 or 3.12 and an importable compatible SLAI checkout with its declared dependencies installed according to that checkout's instructions. Install Parallax's pinned runtime dependency with `python -m pip install -r requirements.txt`; browser-test dependencies are in `requirements-dev.txt`. For example, with Parallax as the working directory, add the SLAI repository root to the Python module search path before importing `utils`:

```bash
# POSIX shell; replace the example path with the actual SLAI checkout.
export PYTHONPATH="/path/to/SLAI${PYTHONPATH:+:$PYTHONPATH}"
python -m unittest discover -s tests -p 'test_*.py'
```

```powershell
# PowerShell; replace the example path with the actual SLAI checkout.
$env:PYTHONPATH = "C:\path\to\SLAI;$env:PYTHONPATH"
python -m unittest discover -s tests -p 'test_*.py'
```

The test suite includes application/API persistence, authentication and HTTP contract fixtures, utility contracts and core regression fixtures for scenarios, operations, simultaneous allocation, event timing, conservation, public information noninterference, replay and mission-session revision guards. Run the tests before merging; passing these fixtures is not sufficient proof of balance, browser conformance or live SLAI integration. There is no Parallax-specific dependency lockfile or production deployment command yet; add verified commands when those components exist.

### 19.2 Headless authoritative engine

After making the compatible SLAI checkout importable as described above, use the actual Python engine:

```python
from core.scenario import load_scenario
from core.rules import new_game, observe, legal_intents, step, begin_round
from core.state import Action
from services.forecast import forecast
from services.replay import build_replay, restore_replay

state = new_game(load_scenario("kappa-01"))
public = observe(state)
print(public.assigned_meter, public.discrepancy, public.slots)
print(legal_intents(public))
plan = (Action("audit", "C4"), Action("stabilize", "C4"))
projection = forecast(public, plan, horizon=3)
state = step(state, plan)
state = restore_replay(build_replay(state))
if state.phase == "review":
    state = begin_round(state)
```

This example executes a real round and verifies a private replay checkpoint. Do not send `state` or replay bytes to a player/controller. The host should expose only the allowlisted observation and guarded session API. A scenario may terminate before the deadline. See [docs/ENGINE.md](docs/ENGINE.md) for precise v1 contracts, trust boundaries and verification commands.

### 19.3 Local authoritative application

From the native application directory (or with a compatible standalone SLAI checkout on PYTHONPATH), launch the local single-operator API:

```bash
python -m app --check
python -m app --port 0
```

The check validates the scenario catalog and verifies SQLite, saved missions, pending commitments and command receipts. It opens the configured data directory and may initialize/migrate the database. The launcher prints a token-bearing loopback link; open it locally to establish the authenticated cookie. Its authenticated landing page is the initial authoritative Solo graphical client. It supports saved missions, topology, draft operations, forecasting, commitment, resolution, recovery and terminal debrief; independent Linux browser acceptance was reported for the reviewed baseline; acceptance of subsequent changes and Windows human playtesting remain outstanding.

See [docs/API.md](docs/API.md) for all endpoints, commands, idempotency, privacy, restart recovery and security boundaries. The legacy prototype is not served by the authoritative application. No raw private replay or debrief can be downloaded during an active mission.

## 20. Contributing and licensing

Contributions should preserve the design principles and authoritative rules contract. A gameplay-changing contribution should include its rationale, affected scenarios and rules versions, before-and-after balance results, relevant correctness fixtures, information-disclosure implications and known limitations. Reuse existing mechanics and utilities rather than creating duplicate implementations.

Maintain `README.md` as the project's design and orientation document. Once the production engine exists, maintain a versioned `RULES.md` and machine-readable scenario/action schemas for exact implemented semantics. Keep these aligned through tests and review. Resolve discrepancies explicitly rather than allowing documentation, UI and engine behavior to diverge.

The project is licensed under the [MIT License](LICENSE), copyright (c) 2026 J.E. Remy. Third-party academic PDFs and dependencies retain their respective licenses and copyright; the MIT license does not grant rights to redistribute those works. Review the [research register](docs/RESEARCH.md) and provenance before distributing them.

---

**Parallax Protocol — easy to learn, difficult to master, uncertain in observation, deterministic in resolution.**

### Parallel Operations (Step 4 candidate)

The local host serves the TypeScript competitive UI at `/competitive.html`
(linked from Solo Operations). PvN uses the real investigative NPC; PvS, NvS
and SvS use genuine Reasoning + Planning workers when explicit reviewed SLAI
paths are supplied. Start the server with the real foundation on PYTHONPATH:

```sh
python -m app --slai-checkout /path/to/clean/SLAI --slai-python /path/to/slai/python
```

For PvN, omit both SLAI flags. For autonomous headless play, use
`python -m app.competition_cli --mode NvS --data-dir PRIVATE_DIR --slai-checkout PATH --slai-python PATH`.
The same durable pair store and comparison are used by browser and CLI. Advanced
matches use a private random seed and a frozen generated scenario, revealed only
at terminal comparison. The tutorial is fixed practice. New controller decisions
are made in fresh per-decision workers; restart does not reuse unpersisted agent
state. This is intentionally local single-operator gameplay, not remote human
multiplayer, an OS security sandbox, or a verified learning release.

Rebuild the client with `npm install --ignore-scripts` then `npm test` (TypeScript
5.8.3, Node 22). The checked-in build is served without a Node runtime. See
[API](docs/API.md), [operator guide](docs/USER_GUIDE.md), and
[verification register](docs/VERIFICATION.md) for precise contracts and evidence.
