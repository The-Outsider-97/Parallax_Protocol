# Parallax Protocol — Solo operator guide

## Start the authoritative game

Use a compatible actual SLAI foundation on the Python import path as specified
in the root README. From the Parallax repository root:

```sh
python -m app --check
python -m app
```

Open the printed local launch URL if a browser does not open automatically.
The token is exchanged for the authenticated local session cookie; keep the URL
and private application directory confidential. The app binds loopback only.
This interface uses the real Python engine; the standalone legacy HTML prototype
has different rules and is not connected.

## Mission control

Choose a validated scenario and Start new mission. Critical Surge (`kappa-01`) is the tutorial; Contested Command (`kappa-02`) is an advanced candidate with hostile starting Meridian trust and extra capacity for investigation and diplomacy. The catalog displays the qualification profile; it is not a certified human difficulty rating. Open a saved mission to
resume its current authoritative revision, including a committed pass or
nonempty locked action batch. Saved missions are paginated. Reload mission
refreshes the current state from the host. Refresh server rechecks availability
and reloads the active mission. A private database persists actual mission
state even across a server restart. Reopen the authenticated launch URL after
a restart if required.

## Victory and optional objectives

At the deadline, victory requires true stability at or above the scenario's
victory threshold, no offline relays, final service demand met, and every
faction above the hostile trust threshold. Avoid earlier collapse. The goal
panel uses public telemetry only; a reported stability estimate does not
establish actual stability. The recovery warning considers current offline
relays and feasible repair deadlines, capped by the available unserved load.
It is conditional, not a proof of impossibility: future events or different
recovery paths can change the situation.

The four additional ranking objectives are distinct from victory conditions:
maintain the required stability streak, meet every faction's leverage
threshold at the deadline, never lose a relay, and never fall below service
demand. The terminal debrief names these objectives individually.

## Planning

The dashboard displays reported stability, delivered service/demand, assigned
and unserved workload, shedding, discrepancy, resources and action slots.
Unverified compromised relays have a fixed relay-specific load distortion; the aggregate discrepancy may be consistent with different hidden states. The topology shows relays and trunks. Select a relay using mouse or keyboard
(Tab, Enter/Space) to inspect telemetry and effect deadlines. The telemetry
and trunk tables are alternative text-based views; network colors are not
the sole source of status information. Reported strain/load and estimated
stability are not hidden true conditions. Factions show public trust and
leverage thresholds. Only disclosed events appear.

Choose one of the legal single-operation intents and add it to the draft. Bring Online is only legal if its scheduled recovery finishes by the deadline.
The selection displays a short operation explanation and named resource costs.
The displayed costs come from the authoritative catalogue of the frozen
scenario; draft resource totals are simple addition, not a legality decision.
The server enforces simultaneous conflicts and affordability. Remove an
operation or clear the draft as needed. Empty batches are valid passes.
One uncommitted draft is retained in browser sessionStorage, scoped to
mission ID, revision and observation token. Refreshing the same tab can
restore it; switching missions or closing the tab can discard it. It is not
a durable database checkpoint or synchronized across browser tabs.

Forecast draft requests a read-only bounded forecast of the selected batch
through the real forecasting service. Ranges represent evaluated hypotheses,
not probabilities or guaranteed global limits; subsequent projected rounds
pass and undisclosed events remain unknown. Forecasts are invalidated when
the draft changes or the mission reloads.

Commit batch locks the exact batch. It cannot be undone. Resolve and advance
executes the committed round and proceeds to planning only after the exact
review revision has been acknowledged. Resolve and review retains the separate
review step; select Advance to next round when available. The host still
performs distinct operations with separate receipts. If a response is lost,
retry the pending command before proceeding; no additional command is sent
while a response is uncertain.
The client never computes game physics, resource income, legal action
enumeration, terminal outcomes or rankings.

## Legacy saves and recovery

The pp-core-2 engine opens a separate `pp-core-2/missions.sqlite3` under your private data directory. Older unversioned pp-core-1 saves and their receipts/backups remain unchanged. When the old database is present, the launcher and browser show a notice. Older saves are not listed or playable in the new engine. To inspect or finish them, use the matching pp-core-1 checkout (for example the pre-upgrade main revision `0f2ccd6a80f324894eaa58acc53e7760215999c0c42c28e6b826a65ec2a32c83`) with the original private data directory and compatible SLAI foundation. Do not copy the old database into the new version directory or relabel its replay version. Browser retry/draft/active records are also isolated by rules version; no old unconfirmed command is automatically executed against the new database.

## Recovery and review

If a command's response is lost, the retry panel retains its exact request
ID, endpoint and payload in sessionStorage. Retry exact command, rather
than submitting another. Network and server failures leave the command
pending. A definitive API rejection releases it and the operator can refresh
the mission. The client prevents additional mutations while a retry is
unresolved. If sessionStorage is unavailable or corrupt, mutations are
disabled rather than using unsafe retry IDs. SessionStorage is specific to
the tab and origin; it is not guaranteed to survive tab closure or a port
change. Do not retry a command against an unrelated server/database.
The database receipt remains the authoritative source of idempotency.

After termination, the terminal panel shows true stability, objectives,
cumulative service and paginated historical actual relay conditions. Export
downloads the actual verified private replay. Those details are unavailable
before termination. Treat exported replays as private files.

Mission administration offers confirmed deletion when no batch is locked.
Deletion does not erase backups or all historical receipts.

## Current limitations

This is a dependency-free browser client served by the existing local app,
not the reserved TypeScript client, remote multiplayer, or SLAI integration.
No gameplay rules are duplicated. The initial radial layout is a deterministic
visualization, not a physical network model. Large networks may require
scrolling. Browser acceptance and human playtesting must pass before
claiming graphical playability is certified. The shipped scenario remains
provisional until the qualification gate and balance review produce evidence.
See [API.md](API.md), [ENGINE.md](ENGINE.md) and [EVALUATION.md](EVALUATION.md).

## Parallel Operations

Open the Parallel Operations link from Solo Operations. Choose a scenario and
mode. Critical Surge is fixed practice; Contested Command generates a private
seed with changed initial conditions and event timing. Both participants receive
identical frozen scenarios. PvN requires no SLAI agent runtime; PvS, NvS and SvS
require explicit `--slai-checkout` and `--slai-python` at server launch. A configured
path is not proof the agents can load; unavailable dependencies fail explicitly.

For a human round, inspect your telemetry, select a legal operation, add it to
the draft and optionally forecast. Select **Commit and resolve parallel round**
when ready. The host validates both action batches and advances both missions
atomically. The opponent remains sealed. If your mission terminates earlier,
advance the remaining sealed autonomous rounds until comparison is available.
AI-only modes also use the advance button. Saved pairs appear in the competition
list; browser refresh restores the selected pair. If a response is lost, retry
the exact stored command; do not create another action batch while uncertain.
Canceling a match does not disclose either private replay or declare a winner.

When both terminate, the client displays the authoritative winner, both terminal
outcomes, stability, service, objectives, ranking, seed and separate verified
replay downloads. The UI is local; it does not create remote browser join codes.
Human playability and full real-agent acceptance remain release gates.
