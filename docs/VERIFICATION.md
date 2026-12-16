# Pre-SLAI verification register — 2026-12-16

## Decision

**Not qualified for release or SLAI agent integration.** This is a corrective
source audit and limited executed verification, not a full integration pass.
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

## Executed evidence (limited scope)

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

## Blocked execution

Main CI run [49771050320](https://github.com/The-Outsider-97/Parallax_Protocol/actions/runs/49771050320)
reports failure in four Windows/Ubuntu Python 3.11/3.12 jobs. Sampled job
153329617990 and 153329618434 returned empty step lists and HTTP 404
BlobNotFound on log retrieval. Cause is unknown: do not infer a code failure
or claim an infrastructure-only problem. Direct git checkout in the local
environment fails DNS for github.com. Consequently no full imported Python
suite, application startup, real SQLite lifecycle, real Chromium acceptance,
reference-policy victory, complete qualification report or performance
measurement has been obtained in this audit.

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

P0 remaining: complete real engine/API/database/browser execution; verify
actual policy trajectories and standard-scenario victory; fix reproduced
failures. P1 remaining: performance and graph-size measurements, independent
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
