# Parallax Protocol — Research foundations and evidence register

This document links peer-reviewed research and relevant academic proceedings to the design, verification and evaluation of Parallax Protocol. It complements the [project specification](../README.md); it does not duplicate normative rules or establish that a proposed mechanic is implemented.

## Scope and evidence standard

The repository contains 18 PDF files corresponding by filename to references R01–R13, R15–R17, R19–R20 below. R14 and R18 are supplementary references not present as local files. The collection covers network science, partial observability, planning, negotiation, human decision-making, game design, learning and simulation validation. It is a curated starting library, not a systematic review.

The **published reference** identifies the academic work; the **repository PDF** is a filename-level inventory of the current collection. A local PDF may be an author manuscript, preprint of a published work, or publisher version. PDF bytes, version, completeness, accessibility and redistribution rights have not been independently audited. Publication venues and DOI/proceedings links identify the work; the Marot paper is specifically a competition-track retrospective, rather than a regular NeurIPS main-track article. A link to a PDF does not imply redistribution permission. The project's MIT license does not relicense third-party scholarship.

The contribution column below summarizes the research idea, and the proposed application is an engineering hypothesis requiring Parallax-specific validation. No source establishes the correct numerical strain coefficient, resource cost, trust threshold, difficulty profile or game score.

## 1. Annotated bibliography

### R01 — Watts, D. J

Watts, D. J. (2002). A simple model of global cascades on random networks. PNAS, 99(9), 5766–5771.

[Published reference](https://doi.org/10.1073/pnas.082090499) · [Repository PDF](./A%20simple%20model%20of%20global%20cascades%20on%20random%20networks.pdf)

**Research contribution:** Threshold cascades can depend strongly on topology and susceptibility; the model is abstract.

**Proposed Parallax application:** Compare ring, hub and mesh scenarios; test threshold boundaries and cascades after a controlled perturbation. Do not copy real-network thresholds into a game.

### R02 — Motter, A. E., & Lai, Y.-C

Motter, A. E., & Lai, Y.-C. (2002). Cascade-based attacks on complex networks. Physical Review E, 66, 065102.

[Published reference](https://doi.org/10.1103/PhysRevE.66.065102) · [Repository PDF](./Cascade-Based%20Attacks%20on%20Complex%20Networks.pdf)

**Research contribution:** Load redistribution and node capacity can create secondary failures.

**Proposed Parallax application:** Use capacity-aware rerouting and load-ledger invariants; compare equal-total-load distributions. The paper's shortest-path load model is not Parallax's local strain formula.

### R03 — Buldyrev, S. V., Parshani, R., Paul, G., Stanley, H. E., & Havlin, S

Buldyrev, S. V., Parshani, R., Paul, G., Stanley, H. E., & Havlin, S. (2010). Catastrophic cascade of failures in interdependent networks. Nature, 464, 1025–1028.

[Published reference](https://doi.org/10.1038/nature08932) · [Repository PDF](./Catastrophic%20Cascade%20of%20Failures%20in%20Interdependent%20Networks.pdf)

**Research contribution:** Coupled network failures can reinforce one another.

**Proposed Parallax application:** Evaluate Contested Network and cross-sector dependencies only after the base simulation is balanced; test containment and recoverability rather than assuming interdependency is always beneficial.

### R04 — Marot, A., et al

Marot, A., et al. (2021). Learning to run a Power Network Challenge: a Retrospective Analysis. PMLR 133, 112–132 (NeurIPS 2020 Competition and Demonstration Track).

[Published reference](https://proceedings.mlr.press/v133/marot21a.html) · [Repository PDF](./Learning%20to%20Run%20a%20Power%20Network%20Challenge_A%20Retrospective%20Analysis.pdf)

**Research contribution:** An operational network-control benchmark highlights sequential decisions, physical constraints and comparative agent evaluation. Proceedings track retrospective; not direct evidence of educational or game balance outcomes.

**Proposed Parallax application:** Design headless operational challenges, fixed reference policies, service/violation metrics and held-out scenarios. Treat Parallax as a stylized system, not an engineering grid simulator.

### R05 — Kaelbling, L. P., Littman, M. L., & Cassandra, A. R

Kaelbling, L. P., Littman, M. L., & Cassandra, A. R. (1998). Planning and acting in partially observable stochastic domains. Artificial Intelligence, 101, 99–134.

[Published reference](https://doi.org/10.1016/S0004-3702(98)00023-X) · [Repository PDF](./Planning%20and%20Acting%20in%20Partially%20Observable%20Stochastic%20Domains.pdf)

**Research contribution:** Belief-state planning formalizes decision-making when the current state is not fully observable.

**Proposed Parallax application:** Define explicit observation contracts and information-gathering actions. A deterministic hidden-state game is a special case, not a requirement to add stochastic transitions.

### R06 — Reiter, R

Reiter, R. (1987). A theory of diagnosis from first principles. Artificial Intelligence, 32(1), 57–95.

[Published reference](https://doi.org/10.1016/0004-3702(87)90062-2) · [Repository PDF](./A%20Theory%20of%20Diagnosis%20from%20First%20Principles.pdf)

**Research contribution:** Model-based diagnosis derives consistent candidate faults from observations and component assumptions.

**Proposed Parallax application:** Maintain sets of feasible compromised relays; test whether the same public history produces the same suspicion information. Diagnosis need not be unique.

### R07 — Bonet, B., & Geffner, H

Bonet, B., & Geffner, H. (2011). Planning under partial observability by classical replanning: Theory and experiments. IJCAI.

[Published reference](https://ijcai.org/proceedings/2011/324) · [Repository PDF](./Planning%20under%20Partial%20Observability%20by%20Classical%20Replanning_Theory%20and%20Experiments.pdf)

**Research contribution:** Classical replanning can address certain partially observable domains under stated assumptions.

**Proposed Parallax application:** Prototype bounded replanning after telemetry reveals; test against an exact small-instance planner. Do not generalize completeness claims beyond those assumptions.

### R08 — Bonet, B., & Geffner, H

Bonet, B., & Geffner, H. (2000). Planning with incomplete information as heuristic search in belief space. AIPS.

[Published reference](https://cdn.aaai.org/AIPS/2000/AIPS00-006.pdf) · [Repository PDF](./Planning%20with%20Incomplete%20Information%20as%20Heuristic%20Search%20in%20Belief%20Space.pdf)

**Research contribution:** Belief-space search connects incomplete information and heuristic planning.

**Proposed Parallax application:** Use belief-consistent candidate batches, deterministic tie-breaking and bounded search; compare search cost and solution quality with simpler baselines.

### R09 — Silver, D., & Veness, J

Silver, D., & Veness, J. (2010). Monte-Carlo planning in large POMDPs. NeurIPS 23.

[Published reference](https://proceedings.neurips.cc/paper/2010/hash/edfbe1afcf9246bb0d40eb4d8027d90f-Abstract.html) · [Repository PDF](./Monte-Carlo%20Planning%20in%20Large%20POMDPs.pdf)

**Research contribution:** Sampling-based belief updates and tree search scale to larger POMDP examples.

**Proposed Parallax application:** Optional controller-side POMCP-style comparison; never sample in authoritative resolution. Freeze RNG state and search budgets for reproducible policy experiments.

### R10 — Zlotkin, G., & Rosenschein, J. S

Zlotkin, G., & Rosenschein, J. S. (1996). Mechanisms for automated negotiation in state oriented domains. JAIR, 5, 163–238.

[Published reference](https://doi.org/10.1613/jair.72) · [Repository PDF](./Mechanisms%20for%20Automated%20Negotiation%20in%20State%20Oriented%20Domains.pdf)

**Research contribution:** Negotiation mechanisms can enable partial cooperation under divergent goals and incomplete information.

**Proposed Parallax application:** Model faction agreements as explicit predicates, deadlines, commitments and rewards; test conflicting conditions and agreement expiration. Do not imply that every agent has the same utility.

### R11 — Kramár, J., et al

Kramár, J., et al. (2022). Negotiation and honesty in artificial intelligence methods for the board game of Diplomacy. Nature Communications, 13, 7214.

[Published reference](https://doi.org/10.1038/s41467-022-34473-5) · [Repository PDF](./Negotiation%20and%20Honesty%20in%20Artificial%20Intelligence%20Methods%20for%20the%20Board%20Game%20of%20Diplomacy.pdf)

**Research contribution:** In the studied Diplomacy setting, communication supports cooperation and sanctions can reduce advantages from breaking commitments.

**Proposed Parallax application:** Evaluate deterministic agreement fulfillment and proportionate consequences in Contested Network. Parallel Operations has no direct shared-resource negotiation between rivals.

### R12 — Andersen, E., et al

Andersen, E., et al. (2012). The impact of tutorials on games of varying complexity. ACM CHI.

[Published reference](https://doi.org/10.1145/2207676.2207687) · [Repository PDF](./The%20Impact%20of%20Tutorials%20on%20Games%20of%20Varying%20Complexity.pdf)

**Research contribution:** Tutorial effectiveness depends on the game and presentation rather than a universal tutorial formula.

**Proposed Parallax application:** Test progressively introduced operations with novice users; measure time to first legal plan, errors, comprehension and completion. Do not assume more instructions are always better.

### R13 — Jaffe, A., et al

Jaffe, A., et al. (2012). Evaluating competitive game balance with restricted play. AAAI AIIDE.

[Published reference](https://doi.org/10.1609/aiide.v8i1.12513) · [Repository PDF](./Evaluating%20Competitive%20Game%20Balance%20with%20Restricted%20Play.pdf)

**Research contribution:** Restricted artificial policies offer a method for analyzing strategic options and competitive balance.

**Proposed Parallax application:** Compare preventive, reactive, information-led, diplomatic, network and hybrid policies using identical observations and scenario versions; supplement with human tests.

### R14 — Sterman, J. D

Sterman, J. D. (1989). Modeling managerial behavior: Misperceptions of feedback in a dynamic decision making experiment. Management Science, 35(3), 321–339.

[Published reference](https://doi.org/10.1287/mnsc.35.3.321) · [External university-hosted PDF](https://www.cs.toronto.edu/~sme/SystemsThinking/Readings2/Sterman1989.pdf) (not in repository).

**Research contribution:** Experimental work examines errors in understanding delayed feedback and dynamic systems.

**Proposed Parallax application:** Make delayed repairs, future resource costs and reinforcing failure cycles explainable. Test causal understanding rather than treating game scores as evidence of transfer learning.

### R15 — Brown, N., & Sandholm, T

Brown, N., & Sandholm, T. (2019). Superhuman AI for multiplayer poker. Science, 365, 885–890.

[Published reference](https://doi.org/10.1126/science.aay2400) · [Repository PDF](./Superhuman%20AI%20for%20Multiplayer%20Poker.pdf)

**Research contribution:** Strong imperfect-information strategies can be learned and evaluated in multiplayer poker.

**Proposed Parallax application:** Use as a methodological precedent for hidden-information policy evaluation, not a direct algorithmic fit for independent network missions; no assumption of equilibrium or optimality.

### R16 — Cobbe, K., Hesse, C., Hilton, J., & Schulman, J

Cobbe, K., Hesse, C., Hilton, J., & Schulman, J. (2020). Leveraging procedural generation to benchmark reinforcement learning. ICML, PMLR 119.

[Published reference](https://proceedings.mlr.press/v119/cobbe20a.html) · [Repository PDF](./Leveraging%20Procedural%20Generation%20to%20Benchmark%20Reinforcement%20Learning.pdf)

**Research contribution:** Procedural variation enables benchmarks of generalization to unseen levels.

**Proposed Parallax application:** Freeze complete generated scenarios at setup; isolate training, validation and test families. Record generator version and seeds for reproducibility.

### R17 — Cobbe, K., Klimov, O., Hesse, C., Kim, T., & Schulman, J

Cobbe, K., Klimov, O., Hesse, C., Kim, T., & Schulman, J. (2019). Quantifying generalization in reinforcement learning. ICML, PMLR 97.

[Published reference](https://proceedings.mlr.press/v97/cobbe19a.html) · [Repository PDF](./Quantifying%20Generalization%20in%20Reinforcement%20Learning.pdf)

**Research contribution:** Training performance may not generalize to held-out environments.

**Proposed Parallax application:** Measure held-out performance and train-test gaps; bind evaluation caches to immutable policy, model, observation, rules and scenario identities.

### R18 — Togelius, J., Yannakakis, G. N., Stanley, K. O., & Browne, C

Togelius, J., Yannakakis, G. N., Stanley, K. O., & Browne, C. (2011). Search-based procedural content generation: A taxonomy and survey. IEEE TCIAIG, 3(3), 172–186.

[Published reference](https://doi.org/10.1109/TCIAIG.2011.2148116) · [External university-hosted PDF](https://course.ccs.neu.edu/cs5150f13/readings/togelius_sbpcg.pdf) (not in repository).

**Research contribution:** Search-based generation evaluates candidate game content against design criteria.

**Proposed Parallax application:** Generate scenarios offline, reject invalid or unsolvable instances, and measure diversity across topology and pressure profiles. Do not equate generator scores with enjoyment.

### R19 — Sargent, R. G

Sargent, R. G. (2013). Verification and validation of simulation models. Journal of Simulation, 7(1), 12–24.

[Published reference](https://doi.org/10.1057/jos.2012.20) · [Repository PDF](./Verification%20and%20Validation%20of%20Simulation%20Models.pdf)

**Research contribution:** Distinguishes conceptual model validity, implementation verification and operational validation.

**Proposed Parallax application:** Separate invariant tests, replay and conformance fixtures from balance and usability experiments. A deterministic incorrect outcome is still incorrect.

### R20 — Miller, T

Miller, T. (2019). Explanation in artificial intelligence: Insights from the social sciences. Artificial Intelligence, 267, 1–38.

[Published reference](https://doi.org/10.1016/j.artint.2018.07.007) · [Repository PDF](./xplanation%20in%20Artificial%20Intelligence_Insights%20from%20the%20Social%20Sciences.pdf)

**Research contribution:** A review emphasizes contrastive and selective explanations grounded in human explanatory practices.

**Proposed Parallax application:** Use observation-time evidence and counterfactual comparisons in debriefs; avoid omniscient explanations during active competition. Test whether explanations improve understanding.

## 2. Research-to-implementation traceability

| Research question | References | Intended ownership | Validation requirement | Priority |
| --- | --- | --- | --- | --- |
| Can local stress and capacity constraints create meaningful cascading consequences? | R01–R04 | core/network.py, core/rules.py | Controlled graph fixtures; threshold boundaries; full load ledger; topology-sensitive recovery and failure curves | P0 |
| Does incomplete information create a fair deduction problem? | R05–R08 | core/observation.py, services/forecast.py | Paired indistinguishable states; no leaks through forecasts, errors, legal options or serialization; quantization and audit-expiry tests | P0 |
| Can the standard mission be won without an oracle? | R04, R07–R09, R13, R19 | services/evaluation.py, controllers/npc.py | Repeatable observation-only winning paths; small-case exhaustive reference; restricted-policy comparisons | P0 |
| Is the simulator correct and repeatable? | R19 | core/rules.py, services/replay.py | Same scenario/rules/actions yield identical canonical bytes; action permutation tests; independent cross-runtime fixtures | P0 |
| Are diplomatic choices meaningful and enforceable? | R10–R11 | core/factions.py | Explicit agreement outcomes, mutually exclusive conditions, deadline handling, breach/recovery, sensitivity of trust incentives | P1 |
| Can players learn the rules progressively? | R12, R14, R20 | src/client/, app/ | Task-based novice playtests, accessibility review, comprehension of feedback, optional explanation ablations | P1 |
| Can SLAI plan under resource constraints and uncertainty? | R04–R09 | controllers/slai.py, services/forecast.py | Deterministic reference policies, bounded decision budget, forecast error/coverage, invalid-action rate and no unauthorized data | P1 |
| Does learning generalize? | R15–R17 | services/evaluation.py, models/ | Frozen policy identities, held-out scenarios, paired matches, repeated training seeds where relevant, no test-set feedback into training | P1 |
| Can generation improve diversity without damaging solvability? | R16–R19 | core/scenario.py | Versioned generator, graph constraints, verified solution paths, duplicate detection and difficulty stratification | P2 |
| Can shared-network competition sustain cooperation? | R03, R10–R11, R15 | services/match.py, core/factions.py | Symmetric role-swap tests; joint collapse handling; payoff sensitivity and no trivial sabotage strategy | P2 |

All implementation paths refer to existing repository locations reserved for these responsibilities, not proof that code exists there.

## 3. Experimental protocol

### 3.1 Correctness before calibration

1. Freeze scenario, rules and observation-schema versions; construct independent minimal fixtures.
2. Check state bounds, integer arithmetic, conservation, phase timing, pending effects, action-order independence and observation noninterference.
3. Include rejected inputs, exact threshold ties, conflicting transfers, zero-capacity trunks, offline nodes, hidden events and malformed replay/model data.
4. Only then measure whether the rules produce viable and strategically diverse missions. Do not tune away a defect or relax an invariant to improve scores.

### 3.2 Balance and strategy

Use identical scenarios for Idle, Naive, Competent, Expert and distinct restricted strategies (preventive, reactive, diplomatic, information-led, network-oriented and hybrid). Compare mission outcome first, then objectives, service, stability, hardware and resource efficiency. Report failure rounds, action utilization, outcome dispersion and resource starvation rather than only aggregate score. Distinguish an oracle feasibility search from an observation-only controller; only the latter demonstrates fair playable solvability.

Stratify by network size/topology, demand schedule, disruption timing, hidden information and resource profile. Conduct sensitivity analysis of correlated parameters rather than adjusting a single coefficient until one reference policy wins. Record test budget, candidate policy restrictions and failed scenarios. A small scenario suite or a single successful replay does not establish overall balance.

### 3.3 Learning and evaluation

For each evaluation record scenario snapshot/digest, rules version, observation and action schema versions, controller code/policy version, model manifest and artifact digests, frozen config, search budget, initial memory and committed actions. Record random seeds only for stochastic controller/training or setup generation, never as a substitute for the actual initial scenario. Use fixed search-expansion budgets when claiming policy reproducibility. Store hidden-state evaluation labels separately from controller observations.

Use disjoint scenario families for training, validation and final testing. Compare paired outcomes under the same scenario rather than comparing unrelated scores. Where statistical analysis is meaningful, report sample size, uncertainty, effect size and the unit of analysis; account for correlated scenarios. Do not call a deterministic failure fraction a probability or a hand-designed telemetry score a calibrated confidence interval.

### 3.4 Human-centered validation

Measure time to first successful plan, legal-action error rate, ability to explain a cascade, forecast comprehension, task completion and voluntary replay. Compare onboarding and explanation variants with appropriate consent and data minimization. A game score is not a validated cognitive or psychological measure. No claims of learning transfer or real-world operational competence without a separately designed study.

## 4. Reproducibility and research governance

Maintain an evidence record for each proposed change: reference IDs, mechanism hypothesis, code owner, exact fixture/scenario versions, baseline and comparison, result, limitations and decision. Keep scientific claims distinct from design judgments. Where evidence conflicts, retain the safer simpler rule until a discriminating experiment is available.

Review bibliographic metadata, PDF edition and third-party rights before distributing releases or adding more PDFs. Prefer publisher or author-authorized open copies; if redistribution is not authorized, retain the reference and link rather than the file. Do not include PDFs in runtime distribution packages unnecessarily. Do not fabricate citations, results, metrics, or successful tests.

## 5. Immediate research priorities

- P0: R19 for verification discipline; R01–R04 for controlled network/flow experiments; R05–R08 for fair observations and replanning; R13 for restricted-policy balance.
- P1: R10–R12, R14 and R20 for understandable negotiation, tutorials and causal debriefs; R15–R17 for measured controller generalization.
- P2: R03 and R18 for interdependent networks and scenario generation; only after the standard game and fair evaluation are reliable.
