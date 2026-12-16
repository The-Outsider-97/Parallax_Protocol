# Pre-SLAI verification register — 2026-12-16

## Decision

**Not qualified for release or SLAI agent integration.** Local production
engine, storage, HTTP and scenario qualification have now passed; real browser
acceptance and the supported CI matrix remain open. See the latest execution
record below. The initial source audit is retained as historical evidence.
The inspected main baseline is
`6459faef4343ddbc06eadcbd58c202a7277579aa59c5ae01e3ece15ea82ba192`
(merged PR #7). The compatible SLAI foundation remains pinned to
`c8c30da9754040e9a6edb1dbb3fc9e6b0a3e319e`. Both repositories report public
visibility; the pin's configuration, logging, database and server interfaces
were retrieved and inspected. No dependency substitute was introduced.

## Findings and remediation

| ID | Priority | Finding | Correction / evidence status |
| --- | --- | --- | --- |
| V01 | P0 | A malformed array endpoint passed the browser retry validator by string coercion. Empty stored text could also be treated as missing. | Reproduced against baseline JS; stricter record and receipt validation, corrupt-draft recovery and pure-client regressions committed. |
| V02 | P0 | Receipt identity checks omitted expected revision and operation-specific phase/lock consistency. The database reader also accepted digest-consistent impossible lifecycle records. | Client and store checks added; isolated predicate tests executed; real SQLite regression pending. |
| V03 | P0 | Historical state checks did not reconcile terminal outcomes or last resolved service/telemetry. | Shared outcome predicate and historical reconciliation; independent numeric and corruption tests added; engine execution pending. |
| V04 | P0 | Qualification accepted a repetition count separate from evidence. | Actual repeated-run helper compares full metrics and exact replay bytes, records per-run fingerprints, checks count and digest consistency; regression pending. |
| V05 | P1 | Lookahead counted only pre-deadline terminal samples as collapse, treating all final-round terminal outcomes alike. | Forecast adds separate collapse/victory counts. Reference policy version advanced to reference-2; sampled outcome ranking corrected; runtime comparison pending. |
| V06 | P1 | Shipped model manifest was blank and invalid. | Explicit valid empty inventory; no fake model; registry test pending. |
| V07 | P1 | Unicode bytes fixtures relied on unrecognized Python escapes. | Use explicit raw bytes for JSON Unicode escapes; forced compilation treats SyntaxWarning as error. |
| V08 | P0 | Scenario qualification was manual-only; no successful CI evidence. | Routine qualification step now fails CI on unmet provisional gate; manual profiling retained; independent Node contract job and report artifact. Runner availability unresolved. |

## Initial executed evidence (historical, limited scope)

1. Baseline production retry function: reproduced acceptance of a JSON array
   endpoint with otherwise valid fields.
2. Corrected production JavaScript and committed tests/client_contracts.cjs:
   82 assertions executed in V8 against the actual fetched source and test
   function, without browser bootstrap. A minimal storage-read fixture tests
   absent, null, empty and invalid JSON. No engine, API or browser is simulated.
   This is pure contract execution, not Chromium acceptance or a Node CI run.
3. Exact extracted classify_outcome and _valid_receipt_lifecycle Python
   functions: copied into a Python 3.13.5 environment and matched to repository
   excerpts by character length and FNV-1a checksum (708/cc15349faf02ac22 and
   927/2924be136bbfee84). Executed 1,152 threshold/decision-table cases and
   21,636 receipt structural cases across revisions 0–600, against independent
   truth-table and enumerated lifecycle expectations. All passed. These
   functions used minimal typed-attribute fixtures, not the imported Parallax
   modules or SLAI foundation. FNV-1a verifies transfer consistency, not
   cryptographic authenticity.
4. Independent first-round idle oracle calculation: incoming pressure
   29,91,24,88,29,60; growth 3,4,9,4,4,3; strains 43,18,75,22,54,27;
   exact average stability 361/6, rounded 60. Python arithmetic independently
   checked the strain vector and exact mean. The full regression also expects
   delivered 33, demand 20, discrepancy 2, no offline relays, resource
   balances 68/27/16 and faction trust 64/68/48 (Helios/Meridian/Verdant).
   These are derived expected values, not an observed engine run.

## Initial blocked execution (historical)

Main CI run [49771050320](https://github.com/The-Outsider-97/Parallax_Protocol/actions/runs/49771050320)
reports failure in four Windows/Ubuntu Python 3.11/3.12 jobs. Sampled job
153329617990 and 153329618434 returned empty step lists and HTTP 404
BlobNotFound on log retrieval. Cause is unknown: do not infer a code failure
or claim an infrastructure-only problem. Direct git checkout in the local
environment fails DNS for github.com. Consequently no full imported Python
suite, application startup, real SQLite lifecycle, real Chromium acceptance,
reference-policy victory, complete qualification report or performance
measurement had been obtained at that initial audit checkpoint.

## Required gates

Execute in the real dependency environment, from repository root with the
pinned SLAI checkout on PYTHONPATH. Do not remove tests, loosen qualification
criteria or substitute fake implementations to obtain a green status.

```sh
python -W error::SyntaxWarning -m compileall -q -f app api core services utils tests
python -m unittest discover -s tests -p 'test_*.py' -v
node --check app/web/api-console.js
node tests/client_contracts.cjs
python -m app --check
python -m services.evaluation --qualify --repeat 2
```

Install the developer-only Playwright version from the CI workflow, then
Chromium, and run tests/browser_solo.py with the repository root and actual
SLAI checkout on PYTHONPATH. Use a fresh private data directory for startup
and storage qualification. Collect a full report with
`python -m services.evaluation --qualify --repeat 3 --profile --memory --storage`.
Record commit IDs, interpreter, OS, machine, exact scenario and policy versions,
actual test output and report hashes. Browser acceptance and scenario balance
must both pass independently. Never upload private replay bytes to public CI.

Initial P0 targets (engine/API/database execution, actual policy trajectories,
standard-scenario victory, and reproduced stale-batch failure) are addressed
by the local execution record below. Browser acceptance and the supported CI
matrix are still open. P1 remaining: performance and graph-size measurements, independent
cross-runtime replay fixtures, broader scenario/seed-free configuration
sensitivity, hypothesis coverage/diversity, crash interruption rather than
clean restart alone, adversarial HTTP/concurrency, and human accessibility
and playtesting. No live NPC/SLAI orchestration or trained-model readiness
claim is made. The game rules and current scenario tuning are unchanged.

## Methodological basis

- Chen et al. (2018), *Metamorphic Testing: A Review of Challenges and
  Opportunities*, ACM Computing Surveys 51(1), DOI
  [10.1145/3143561](https://doi.org/10.1145/3143561). Use metamorphic relations
  for permutation independence, conservation, observation equivalence and
  replay consistency; complement with independent numerical oracles.
- NIST SP 800-218 (2022), *Secure Software Development Framework (SSDF)
  Version 1.1*, [official publication](https://csrc.nist.gov/pubs/sp/800/218/final).
  Record executable verification, triage and remediation; source review
  does not establish operational or security certification.

These references justify verification methodology, not Parallax's performance,
balance or release status.

## Integrated execution follow-up — 2026-12-16

Tested initial PR head `128156e16f8c28ae14106e7711a6852931de56f2191f7efbfbec974c71a1d719`;
corrected code/test revision `b9a3f29b9fc88d5736fe9535296603d577ba7e10f62d5d8ba6c1517c2fd3156a`. SLAI pin remains
`c8c30da9754040e9a6edb1dbb3fc9e6b0a3e319e`. Direct checkout remained unavailable.
The complete exercised production modules, shipped configuration and all four
Python regression modules were transferred individually from repository contents
and checked against normalized character lengths and FNV-1a checksums. The
correction was applied locally, executed, and the same changed contents were
committed after matching those checksums. This is not a full Git checkout or
cryptographic attestation of the repository tree. No substitute config loader,
engine, API server, database, or runtime dependency was used.

Environment: Linux x86-64, Python 3.13.5, SQLite 3.46.1, PyYAML 6.0.3,
Node 22.16.0. This environment differs from the supported CI Python 3.11/3.12
matrix and CI-pinned PyYAML version.

### Reproduced defect V09 (P0) and remediation

The initial engine suite returned 30 passing tests and one error:
`test_permutation_and_stale_commitment` raised ResourceConflictError when
resolving a prior-round LockedBatch, rather than MatchStateError. A separate
same-round stale-observation-token test with zero available resources also
reproduced the wrong exception. Root cause: revalidating actions against the
current budget preceded checking the commitment identity.

`core/actions.py` now validates phase/type, round and observation identity
before canonical action/budget revalidation, sharing the existing public
validation context. `core/rules.py` resolves the revalidated canonical batch.
`tests/test_engine.py` adds the same-round stale-token case and checks state
digest preservation. Both stale cases reproduced before and passed after.
All ten qualification replay byte strings, full deterministic metrics and
repetition fingerprints remained identical across the correction.

### Local execution results after correction

| Gate | Actual result |
| --- | --- |
| Python forced compilation, SyntaxWarning treated as error | Pass |
| Engine unittest methods | 32/32 |
| Application/HTTP unittest methods | 19/19 |
| Utilities unittest methods | 15/15 |
| Evaluation unittest methods | 7/7 |
| Full Python discovery, single combined run | 73/73; 0 failures, errors or skips; 12.322 s |
| Actual Node syntax and client-contract script | Pass; 82/82 assertions |
| Production launcher with private data directory | Exit 0; one validated scenario; database integrity OK |
| `--qualify --repeat 3 --profile --memory --storage` | Exit 0; all six checks true; 30 headless executions; 10 persistent missions |
| Persistent versus headless replay | 10/10 byte-identical; 309 verified receipts |
| Pre-/post-correction replay equivalence | 10/10 byte-identical |
| Chromium acceptance | Blocked at initial navigation; see below |

Scenario kappa-01, policy reference-2, rules pp-core-1; scenario SHA-256
`cade9979d8f988db3f7f7679923f980b50157d2af002e79cc4aa18aeee4fa014`.
The actual engine matched the independent first-round idle oracle in the
initial audit. Four named observation-only policies won (three distinct
winning replay byte strings; preventive and lookahead produced the same
replay). No idle or single-mechanic stress victory occurred.

| Policy | Outcome | Rounds | Final stability |
| --- | --- | ---: | ---: |
| Idle | Collapse | 9 | 6% |
| Reactive | Victory | 12 | 60% |
| Preventive | Victory | 12 | 64% |
| Workload | Collapse | 9 | 5% |
| Diplomacy | Collapse | 9 | 6% |
| Combined | Victory | 12 | 69% |
| Lookahead | Victory | 12 | 64% |
| Reserve-only | Collapse | 9 | 6% |
| Negotiate-only | Collapse | 9 | 6% |
| Shed-only | Collapse | 10 | 8% |

Initial-snapshot post-correction benchmark (3 timing samples, separate
allocation-tracing execution): observation 22,023 ns / 4,264 traced bytes;
canonical serialization 218,758 ns / 23,634 bytes; legal intents 502,453 ns /
23,458 bytes; bounded forecast 4,733,624 ns / 38,393 bytes. Forecast sampled
8 hypotheses, visited 15 search nodes, was not exhaustive. These are local
microbenchmarks, not process RSS or worst-case latency; no scalability or
optimization superiority claim. Full persistent policy paths took approximately
0.845–2.435 seconds each when summing measured stages.

Local evidence artifact SHA-256:
- Combined regression log: `74d2e6faf41e79e05781a16772dae20bd04230c1881144b181cd0f801a23cf70`.
- Post-correction evaluator report.json: `1efa683d397d8fefee3f791d9f4741b0de4570c7be3c1d3ed4a48f912da76394`.

The report and regression log were provided separately; no private replay
payload was uploaded to the repository.

### Remaining release blockers

PR workflow [49773279771](https://github.com/The-Outsider-97/Parallax_Protocol/actions/runs/49773279771)
failed all five jobs, including the independent Node job; step lists were
empty and the sampled logs were unavailable (404 BlobNotFound). The cause
remains unestablished. Do not treat local pass results as a green CI matrix.

The exact browser acceptance script was attempted with locally installed
Playwright 1.57.0 and system Chromium 144.0.7559.96 (the bundled browser was
absent). Chromium launched, but navigation to the authenticated loopback
application failed with ERR_BLOCKED_BY_ADMINISTRATOR. No browser policy was
disabled or bypassed. The graphical lifecycle is unverified. Run the
unmodified acceptance script with the CI-pinned Playwright/browser and
permitted local loopback access on the supported environment.

Remain draft pending real browser acceptance, supported Windows/Ubuntu
Python 3.11/3.12 checks and retrievable CI evidence. Clean restart evidence
does not certify power-loss durability; this one-scenario portfolio does
not certify human fairness, optimality, adversarial security or live SLAI
agent orchestration. No scenario tuning or gameplay mechanics were changed
during this execution follow-up.

## pp-core-2 candidate verification (16 December 2026)

Base revision: `0f2ccd6a80f324894eaa58acc53e7760215999c0c42c28e6b826a65ec2a32c83`.
The historical pp-core-1 measurements above do not qualify pp-core-2. The
candidate commits introduce rules/schema version separation, relay-specific
telemetry and a late-repair guard, and add tutorial/advanced evaluation profiles.
Source changes were committed via GitHub. Direct clone and archive download were
unavailable in the execution environment; the full regression/browser/qualification
suite was not executed in this session. The exact client contract test function was executed against the candidate
served JavaScript in an isolated V8 runtime: 94 assertions passed (including
rules-version storage keys). This is not a Node CLI or browser result. No new
Python test-pass counts, forecast coverage measurements, or advanced policy
victories are asserted.

New or strengthened executable gates:
- full public-observation equality for different hidden compromise counts, including
  equal legality and forecasts, and feasible hypotheses for both counts;
- deadline-inclusive repair legality and explicit legacy replay rejection;
- original database byte preservation with separate new storage, API profile disclosure,
  and browser-side retry isolation;
- both scenario portfolios must pass; advanced pure stabilization must lose and a
  non-naive reference winner must successfully audit or reroute;
- existing six-policy forecast coverage regression remains at least 90%, without
  replacing its population or weakening the threshold.

Reproduce using the actual pinned SLAI foundation:

```sh
python -m unittest discover -s tests -p 'test_*.py' -v
node --check app/web/api-console.js
node tests/client_contracts.cjs
python -m app --check
python -m services.evaluation --scenario kappa-01 --qualify --repeat 2
python -m services.evaluation --scenario kappa-02 --qualify --repeat 2
python -m tests.browser_solo
```

The advanced scenario is a controlled strategic contrast, not a demonstrated
balanced scenario. Its naive failure follows from the trust update rules; victory
by a more capable policy, the retained tutorial browser outcome, crash recovery,
and observed forecast coverage must still be measured. Human playtesting on Windows
and full runtime verification remain open. No SLAI controller work is included.

## Stage 3 — controller transport execution (2026-12-16)

Base: `14f238a356127adbd94688510a788c08ac48f32e1bd69d64e47b0569dc4b8b34`. Six Parallax source/test blobs were independently matched by SHA-256 Git object identity; shared SLAI errors and validation were matched by SHA-1 against `c0205ede00679b7b19180d26098ee0f8b27a8b7e`. Python 3.13 Linux execution of the actual protocol and real OS subprocess transport suites: **13/13 passed** (5.683 s). After bounded chunk-read hardening and two new real subprocess regressions: **15/15 passed** (7.184 s). The new tests cover a maximum-size 128 KiB frame followed by a second request, and rejection of concatenated unsolicited frames. Timing samples include process startup and are not an agent latency or speedup claim. The child processes in these transport tests are explicit fault fixtures, not SLAI agents.

Exact locally tested Git blob identities after the fix:
- `controllers/transport.py`: `eaa3118ae25e033d7801f0c40d633aea09d2de12de64a5380f7c794861879131`
- `tests/test_controller_transport.py`: `f2c7958476dca6f60b05f154017af4cd5dbc5adcf4188adb0bfb23bb6a749bab`

Full checkout retrieval remains blocked by DNS and archive access in this runtime. Neither actual Reasoning/Planning execution nor the full scenario benchmark has been run here; the transport test pass is not Stage 3 qualification. Python 3.11/3.12 and Windows execution remain separate gates.

Protocol follow-up: startup identity and explicit startup error frames were added to pp-controller-3, and complete raw-pipe write handling was tested. The local protocol/transport suite passed **17/17** (8.062 s, Linux Python 3.13); tested Git blobs: `controllers/protocol.py` = `3eaacede39f1e1a08fc4c9a4bd7541c013b393b1a6545377520a35c0885913e9`, `tests/test_controller_protocol.py` = `8742639f1e63d5190ff4e5ec66c0c66f7f49ce7d48702504b2d87ae7cd4a4be7`. Worker/host integration and actual SLAI acceptance remain unexecuted in this environment. The acceptance entry point now supports `--qualify --output DIRECTORY` to chain actual real-agent tests with the existing held-out benchmark. A real POSIX process-suspension regression is included but not claimed passing.

A further real child-process test reproduced a startup race: the host discarded a buffered startup error if the child exited before the read. The transport now drains that frame for read-only startup exchanges and still rejects new writes to a dead worker. Exact `worker.py` was materialized and Git-blob verified, then executed in reasoning and full mode with a deliberately incomplete dependency tree (actual shared SLAI error and validation modules, no replacement agent). Both produced a valid bound `dependency_missing` frame, exited 1, and kept the traceback on stderr. This is a genuine worker **negative** acceptance test, not successful reasoning or planning. The two regression tests passed; the complete locally available controller protocol/transport suite passed **19/19** in 11.789 s on Python 3.13 Linux. Final tested blob IDs: transport `494c7c64c56b986bf5e4e7a2042729a9f467777e92008c3ad5f306df34c5b765`; transport tests `c56ff1df6d5bce9b020e64f2bbe6eea51b2ad001c9f276e2a78744a191a32f85`; worker `d98ce297d6746255a2d061f4ef5073352e90a5f0bbaa3948e4eea7a898e328f4`. Positive real-agent qualification remains open until the complete actual SLAI checkout and compatible runtime are available.

## Step 4 candidate (16 December 2026)

Base revision `d1054275209bcd7c063b4b70f59318badd226c82a9805c4d1ec74cf2feaa7202`.
The competitive service, pair store, seeded advanced scenarios, local API,
TypeScript client and headless runner have been committed on the Step 4 branch.
Executed locally: strict TypeScript 5.8.3 compilation and three Node 22.16.0
contract test groups (3 passed, 0 failed). All 20 transferred source/build/test
files matched the actual Git SHA-256 blob identities of the tested files.
This is client compilation and contract verification, not real HTTP/browser or
Python competition execution. Direct GitHub checkout still fails DNS and
archive retrieval is unavailable. The actual engine/SQLite/HTTP, browser and
positive SLAI acceptance gates are added, but no new passing results for them
are claimed. Stage 1–3 pending runtime gates remain relevant. No learned model
or Windows human-playtest results are asserted.

## Native SLAI startup correction

The launcher now discovers the enclosing SLAI root for the exact applications/Parallax layout before importing shared tools. The active interpreter and parent checkout are the default worker paths; an explicit pair of overrides remains supported. The worker path guard permits this verified parent, not arbitrary ancestors or descendants. Revision pinning and isolated process staging remain unchanged. Four standard-library layout/path-policy tests passed locally (directory-marker fixtures, not real agent execution). Full Windows startup and positive agent qualification remain outstanding.

## Native local gameplay and explicit controller rejections

Local competitive gameplay now records a distinct working-tree identity for the native parent SLAI installation rather than requiring a clean reviewed checkout. Formal agent qualification retains the previous strict pin and clean-tree checks. The local identity covers Git HEAD, tracked working-tree changes (excluding generated diagnostics and the nested Parallax application), and nonignored files in the agent/shared-tool/logging source trees. It does not certify the full Python environment or ignored files. A runtime change during a decision rejects that round. Four real temporary Git repository tests passed on Linux Python 3.13 (0.511 s); they exercise the fingerprint helper, not actual agent execution. The competitive client treats explicit typed dependency/protocol/execution/timeout rejections as definitive, while ambiguous network and generic server failures retain exact-command recovery. Full integrated Windows/SLAI execution remains to be verified.

The changed API client and its existing logic/types dependencies were compiled with TypeScript 5.8.3 in strict mode. Node 22.16.0 executed all four client contract test groups successfully, including explicit controller rejection and ambiguous error cases (HTTP response fixtures, not a running Python host). The compiled API module, runtime identity helper, and regression files matched the repository SHA-256 Git blob identities. Full live competitive and positive SLAI tests are still outstanding.

## Agent initialization diagnostics

The native worker may still fail during real SLAI initialization. The shared AgentHub records original import/constructor errors; the old adapter discarded them. The worker now retains the original local diagnostic, distinguishes missing-module/import failures from constructor failures, and sends only bounded component/exception/module identifiers to the authenticated client. The host logs raw local stderr after cleanup. The added regression tests cover direct and wrapped missing imports, constructor errors and rejection of unsafe diagnostic fields; complete positive agent startup is not claimed.

Executed `python -m unittest discover -s tests -v` on the isolated diagnostic helper and its four new tests: 4/4 passed (Linux; 0.001 s). Exact SHA-256 Git blobs matched the committed helper (`0710208871232a67b4c7292a0b1385e42e83e3933b076a2716e561a956b6c64c`) and tests (`401564ccd8b999b63ec531c5f0e594ca76be183c8a2afdf1c321ef4f8b84a15e`). This is diagnostic-unit evidence only; the changed protocol/worker integration and positive agent startup have not been executed against the complete SLAI checkout. Direct GitHub clone remained blocked by DNS in the execution environment.

## Windows worker Unicode startup correction

A real Windows operator reported ReasoningCache initialization failing with UnicodeEncodeError (charmap cannot encode U+2714). The worker launcher now requests Python UTF-8 mode explicitly with `-I -X utf8 -u` (isolated mode ignores ambient PYTHON environment variables), and the staged worker configures both diagnostic text streams as UTF-8 with backslash replacement for malformed Unicode before importing SLAI. The duplicated binary stdout handle remains reserved for protocol frames. No terminal setting or SLAI agent replacement is needed. Three actual isolated subprocess tests passed on Linux Python 3.13.5 (5.659 s): reproducing the CP1252 failure, verifying UTF-8 diagnostics and exact binary stdout, and checking explicit UTF-8 mode under isolation. This is cross-platform subprocess regression evidence, not a Windows or successful full SLAI mission result. Exact tested helper and test blobs: e819abbce02e89d983ab581249a2e5742726cd704344df6a0f7a24afc7faa8bb and 06704f329bde454157944975279af48b7c94b85c77790b62d9b91fb8196aba16.

## Native runtime binding and private planning state

A real operator reached the post-initialization identity check but an unplayed local match held a stale runtime identity. Native local identities now use a versioned local-v2 fingerprint over runtime input trees, excluding generated diagnostics, bytecode, and the shared legacy planning performance/checkpoint outputs. The actual reviewed SLAI heuristic selector loads and writes heuristic_performance.joblib and PlanningMemory loads persisted checkpoints, so the worker now configures a private YAML derivative using the existing SLAI planning loader before agent construction. Model paths and algorithms are retained, persistent heuristic statistics are disabled for the isolated game worker, and planner checkpoints are private. The SLAI policy version advances to slai-intent-3. Round-zero native matches bind the current local identity and policy only in their first successful atomic round; played matches and formal pinned identities are not silently rewritten. Strict research checkout checks remain. Eight focused tests executed on Linux Python 3.13.5 (0.616 s): six actual temporary Git repository tests and two configuration transformation/YAML round-trip tests. No positive SLAI agent execution or complete Windows match has been demonstrated here. The private config activation against the installed full SLAI loader and paired round transaction remain integration gates. Direct GitHub checkout was blocked by DNS.
