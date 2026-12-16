# Local application and API — version 1

Parallax's authoritative Python engine is exposed through a local single-operator application. This layer does not implement gameplay a second time, substitute an NPC for SLAI, or claim to be the final TypeScript client.

## Start and verify

Make the compatible SLAI checkout available on PYTHONPATH (see the README). The reference dependency remains SLAI-v.2.5 at commit c8c30da9754040e9a6edb1dbb3fc9e6b0a3e319e.

```bash
python -m app --check
python -m app --port 0 --no-browser
```

The launcher also accepts `--config PATH`, `--data-dir PATH` and `--max-matches N` (default 128, range 1–10000). It always binds IPv4 loopback; port 0 selects a free port. It never silently switches to another interpreter, installs dependencies or supplies fallback rules/configuration.

Data lives in SLAI's standard per-application directory, or the explicitly selected private directory, in `pp-core-2/missions.sqlite3`. The original unversioned `missions.sqlite3` (pp-core-1) and its WAL, receipts and backups are left in place, not opened by the new engine. The client also isolates pending commands and draft state by rules version. On Unix the directory must be owned by the current user and inaccessible to group/other users (0700 is recommended). On Windows the operator must ensure the directory's ACL is private. The application uses shared SLAI Database migrations, WAL and FULL synchronous commits. The data directory is not served as web content. The explicit check initializes/migrates storage if necessary and checks SQLite integrity, every stored checkpoint and all retained command receipts. It is not a game-balance benchmark or a network security certification.

Open the printed token-bearing URL locally. The shared server exchanges the token for its HttpOnly, SameSite=Strict cookie and redirects to a clean URL. Treat the printed URL, local data directory, database, backups and console as private. The authenticated Solo client reads actual health, scenarios, saved mission metadata and public mission observations. It uses this API for all gameplay mutations and forecasting; it has no duplicated simulation or remote networking. See [the operator guide](USER_GUIDE.md).

## Contracts

All API routes start with `/api/v1`. The shared SLAI HTTP layer requires the session cookie and validates Host; mutation methods require the `X-SLAI-parallax` marker and reject foreign browser Origins. JSON requests use Content-Type application/json (UTF-8). The API rejects duplicate object keys, floats/non-finite values, unsupported fields, invalid Unicode, ambiguous framing, compressed/chunked request bodies and bodies over 64 KiB. Read requests accept only the documented query parameters. IDs are 32 lowercase hexadecimal characters; scenario IDs use the versioned scenario identifier format. Revisions are integers; observation tokens are public SHA-256 identifiers, not credentials.

Normal JSON response: `{"ok":true,"data":...}`. Errors use the shared `{"ok":false,"error":{"code":"...","message":"..."}}` envelope with HTTP status. No private state, paths, tokens or raw exceptions are intentionally included in domain errors. A terminal replay download returns the actual JSON replay file, not an envelope.

| Method | Path (after /api/v1) | Input / result |
| --- | --- | --- |
| GET | /health | Actual initialized application/rules/schema version, solo mode, scenario count and `legacy_saves_present` |
| GET | /scenarios | Public IDs, titles, rounds, graph sizes and `qualification_profile` (tutorial/advanced) only |
| GET | /matches | offset (default 0), limit (default 25, max 100); public summaries |
| POST | /matches | request_id, scenario_id; 201 mutation receipt |
| GET | /matches/{match_id} | Current MissionView: revision, commitment, public observation/token, legal actions, owner's committed_actions and operation_costs |
| POST | /matches/{match_id}/commit | request_id, revision, observation_token, actions; immutable commitment |
| POST | /matches/{match_id}/resolve | request_id, revision; apply the locked batch once |
| POST | /matches/{match_id}/advance | request_id, revision; prepare next planning round |
| POST | /matches/{match_id}/forecast | revision, observation_token, actions; optional horizon, max_hypotheses, node_budget |
| GET | /matches/{match_id}/debrief | Terminal only; start_round (default 1), limit (default 5, max 10); historical frames |
| GET | /matches/{match_id}/replay | Terminal only; verified private replay download |
| DELETE | /matches/{match_id} | request_id, revision, confirm=true; delete an uncommitted mission |

The app assigns the local operator identity; HTTP callers cannot claim a different participant or inject authoritative state. Competitive modes, remote identities, external controllers, import of arbitrary replays and network-facing multiplayer are not implemented here.

### Command receipt and retry protocol

Every successful mutation returns a small stable receipt:

```json
{
  "request_id": "0123456789abcdef0123456789abcdef",
  "operation": "commit",
  "match_id": "fedcba9876543210fedcba9876543210",
  "revision": 1,
  "phase": "planning",
  "outcome": "active",
  "committed": true,
  "deleted": false
}
```

IDs are illustrative, not actual saved missions. Generate a fresh request_id per distinct operation. Retry an uncertain operation using the **same request_id and exact payload**, including the original revision/token. JSON object key order is irrelevant; array order is significant for request identity even though authoritative action resolution canonicalizes order. A successful retry returns its original receipt, not a new mutation or necessarily the latest view. A key reused for a different command returns 409. Receipt restoration independently checks operation-specific revision, phase and commitment consistency even when the stored digest is correct. Failed validation or a rolled-back transaction writes no successful receipt.

The GET mission response also includes an additive public operation_costs mapping from operation kind to energy/bandwidth/credits, obtained from the authoritative catalogue for the frozen scenario. It does not disclose private state or validate a combined draft.

Always GET the current mission after a receipt to obtain a new planning token and revision. Create starts at revision 0; commit, resolve and advance each increment revision. A review is not the next planning round. An empty actions array is a committed pass. The authenticated owner's `committed_actions` field is `null` when unlocked, `[]` for a committed pass, or the canonical locked action array for a nonempty commitment. It survives restart and is absent from the controller-facing Observation; future competitive endpoints must not expose it to other participants. Resolve requires a prior lock; advance requires a nonterminal review. Do not retry by creating a new request ID unless you intend a new command.

Deletion requires explicit confirmation, current revision and no unresolved commitment. It removes the mission record; a minimal historical command receipt remains so retries cannot recreate or reapply an old operation. There is no automatic expiration of receipts in v1. Deletion is not a secure erase of SQLite free pages, WAL, backups or exported files.

### Minimal real client example

After starting the server, replace the printed URL below with the actual one. The example uses only Python's standard library and the real HTTP API; it commits and resolves an audit/stabilize combination.

```python
import http.cookiejar
import json
import urllib.request
import uuid
from urllib.parse import urlsplit

launch_url = "http://127.0.0.1:PORT/?token=ACTUAL_TOKEN"
parts = urlsplit(launch_url)
base = f"{parts.scheme}://{parts.netloc}"
opener = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)
with opener.open(launch_url) as response:
    response.read()

def call(path, body=None):
    raw = None if body is None else json.dumps(body).encode("utf-8")
    headers = {} if raw is None else {
        "Content-Type": "application/json", "X-SLAI-parallax": "1"
    }
    request = urllib.request.Request(base + "/api/v1" + path, data=raw, headers=headers)
    with opener.open(request) as response:
        return json.load(response)["data"]

def key():
    return uuid.uuid4().hex

created = call("/matches", {"request_id": key(), "scenario_id": "kappa-01"})
path = "/matches/" + created["match_id"]
view = call(path)
plan = [{"kind": "audit", "target": "C4"}, {"kind": "stabilize", "target": "C4"}]
locked = call(path + "/commit", {
    "request_id": key(), "revision": view["revision"],
    "observation_token": view["observation_token"], "actions": plan
})
review = call(path + "/resolve", {"request_id": key(), "revision": locked["revision"]})
if review["phase"] == "review":
    call(path + "/advance", {"request_id": key(), "revision": review["revision"]})
print(call(path)["observation"]["round"])
```

## Persistence, recovery and trust boundary

A mutation runs in a shared SQLite BEGIN IMMEDIATE transaction. The database, not an in-memory cache, is the source of truth. The host restores a verified replay into the real MissionSession, revalidates the pending lock and exact revision, performs the requested lifecycle operation and persists the new replay, lock, public summary and receipt in the same transaction. An exception rolls back both the mutation and receipt. Independent application processes opening the same database serialize writes through SQLite. The suite includes separate real database connections to exercise revision and receipt consistency. No filesystem write-in-place fallback is used for mission state.

A checkpoint digest binds mission ID, local participant, revision, replay bytes and pending bytes. Replay restoration also verifies every engine round digest. Pending empty arrays are distinct from a missing commitment. SQLite provides transactional recovery; the hashes detect inconsistent stored data but do not authenticate a maliciously rewritten database. Local operator files remain trusted host storage, not a sandbox against a privileged process.

A new scenario catalog is loaded at process startup; existing missions restore their frozen scenario, not the current YAML. Unsupported rules/schema versions are refused. The `/api/v1` transport remains, but pp-core-2 uses engine schema 2; clients must check both engine identifiers. Older checkpoints are not accessible through the new engine. Idempotency keys and receipts survive restart. The explicit full storage check verifies all saved missions and receipts. No automatic repair or discard of corrupt records occurs.

Forecasts run only against a current uncommitted observation. Defaults: five rounds, 64 hypotheses, 100000 search nodes. HTTP limits: ten rounds, 128 hypotheses and 100000 nodes; two concurrent forecasts per application process, otherwise 429. Forecasts are read-only and report the revision/token used, which may be older than a concurrent mutation by the time the result arrives. They never receive true hidden state. Debriefs are paginated and private replay export is refused before termination. The local operator receives terminal hidden state by design. Forecast points now also expose collapse_samples and victory_samples, counts within the selected hypotheses (not calibrated probabilities). The terminal_samples count includes all terminal outcomes, so it must not be interpreted as a count of collapses.

This is a local service, not a hardened public server. It reuses SLAI's authentication and CSP, sets a finite socket timeout and rejects ambiguous framing. It does not claim process isolation, remote TLS, per-user identities, multi-tenant authorization, denial-of-service resistance against other local processes, database encryption or operating-system sandboxing. Full replay reconstruction on each read/write prioritizes correctness and needs performance profiling for large scenarios. Receipts are retained; production retention/export and migration policies remain a separate decision.

## Verification

```bash
python -m compileall -q app api core services utils tests
python -m unittest discover -s tests -p 'test_*.py' -v
```

Application regressions exercise actual temporary SQLite files, restart with empty/nonempty committed batches, concurrent retries, independent database connections, mission capacity, transaction rollback via SQLite trigger, checkpoint/receipt corruption, terminal export, debrief paging, loopback authentication, request marker and Origin checks, invalid/oversized JSON, and actual API round transitions. They do not mock the rules engine or configuration infrastructure. Run the entire suite against the actual pinned SLAI checkout before release.

## Parallel Operations — pp-parallel-1

The existing Solo routes and database remain unchanged. The new local operator
routes use the same session cookie, mutation marker and strict request contract.
Competition pairs live in `pp-core-2/competitions.sqlite3` with separate WAL and
backups. Both verified replay checkpoints, immutable receipt and agent evidence
commit in one SQLite transaction. The database is never served as static content.

| Method | Path after /api/v1 | Contract |
| --- | --- | --- |
| GET | /competition-health | Supported modes and whether both SLAI paths were configured (not a runtime health claim) |
| GET | /competitions | offset/limit; summary rows only |
| POST | /competitions | request_id, scenario_id, mode (PvN/PvS/NvS/SvS) |
| GET | /competitions/{match_id} | Current summary, controller labels, human observation/legality/costs if applicable, terminal result only when both terminate |
| POST | /competitions/{match_id}/step | request_id, revision; add actions AND observation_token only while a human mission is planning |
| POST | /competitions/{match_id}/forecast | revision, observation_token, actions and existing bounded forecast options; human planning only |
| POST | /competitions/{match_id}/cancel | request_id, revision; active only |
| GET | /competitions/{match_id}/replay/{side} | left/right verified private replay, only after both terminate |

Create returns HTTP 201; mutations return a receipt containing exactly
request_id, operation, match_id, revision and status. Reusing an identical
request ID returns its original receipt, even across restart. Reusing it for
another payload returns conflict. Each successful step increments pair revision
once; both active sides resolve the same round or neither does. If one side
terminates early, it stays frozen, and only the other advances. If the human
side is terminal or there is no human, omit actions and observation_token.
Controller failure aborts the step; no fallback or manufactured loss is used.
Only one competitive mutation can run per application process at once; a busy
response permits retry. Cross-process optimistic revision and receipt checks
prevent duplicate publication, not duplicate computational work. Cancellation
cannot interrupt an in-flight agent call; bounded worker deadlines apply.

Active or canceled views do not disclose the opponent's outcome, phase,
actions, observations, seed, agent traces, private digests or replays. The local
operator owns the human side; AI-only modes do not expose live observations.
Terminal comparison uses compare_missions; terminal result includes both engine
summaries, frozen controller versions, actual agent call evidence and the seed
if generated. A canceled match does not publish a winner or private replays.
This is not remote participant authentication or protection against a local user
who can inspect private files or process memory. Controller timing can itself
be an information side channel; no formal noninterference or security sandbox
claim is made. The built client is served under /competitive.html and /client/.
