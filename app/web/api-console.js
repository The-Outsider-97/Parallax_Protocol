"use strict";

const $ = id => document.getElementById(id);
const API = "/api/v1";
// Engine-specific browser recovery state must not cross a rules upgrade.
const CLIENT_RULES = "pp-core-2";
const CLIENT_SCHEMA = 2;
const PENDING = "parallax.pending." + CLIENT_RULES;
const DRAFT = "parallax.draft." + CLIENT_RULES;
const ACTIVE = "parallax.active." + CLIENT_RULES;
const PAGE = 25;
const uuid = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, "0")).join("");
const key = a => JSON.stringify([a.kind, a.target ?? null, a.destination ?? null]);
const label = a => a.kind.replaceAll("_", " ") + (a.target ? " · " + a.target : "") + (a.destination ? " → " + a.destination : "");
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const clear = (id, text) => $(id).replaceChildren(el("p", text));
let view = null, draft = [], pending = null, busy = false, offset = 0, total = 0, selected = null, nextFrame = 1;
let storageReady = true;

function saved(name) {
  const raw = sessionStorage.getItem(name);
  return raw === null ? null : JSON.parse(raw);
}
function save(name, value) {
  if (value === null) sessionStorage.removeItem(name);
  else sessionStorage.setItem(name, JSON.stringify(value));
}
function error(message) { $("error").hidden = !message; $("error").textContent = message || ""; }
function missionPath(id) { return "/matches/" + encodeURIComponent(id); }
const isId = value => typeof value === "string" && /^[0-9a-f]{32}$/.test(value);
const isObject = value => value !== null && typeof value === "object" && !Array.isArray(value);
const fieldsOf = value => Object.keys(value).sort().join(",");
function actionRecord(action) {
  return isObject(action) && typeof action.kind === "string" &&
    Object.keys(action).every(k => ["kind","target","destination"].includes(k)) &&
    ["target","destination"].every(k => !(k in action) || action[k] === null || typeof action[k] === "string");
}
function pendingRecord(value) {
  if (value === null) return null;
  if (!isObject(value) || fieldsOf(value) !== "body,method,path" ||
      typeof value.path !== "string" || typeof value.method !== "string" ||
      !isObject(value.body) || !isId(value.body.request_id)) throw new Error("Invalid retry record.");
  const match = /^\/matches\/([0-9a-f]{32})(?:\/(commit|resolve|advance))?$/.exec(value.path);
  const fields = fieldsOf(value.body);
  if (value.path === "/matches" && value.method === "POST" && fields === "request_id,scenario_id" &&
      typeof value.body.scenario_id === "string" && /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(value.body.scenario_id)) return value;
  if (!match || !Number.isSafeInteger(value.body.revision) || value.body.revision < 0) throw new Error("Invalid retry record.");
  if (!match[2] && value.method === "DELETE" && fields === "confirm,request_id,revision" && value.body.confirm === true) return value;
  if (value.method !== "POST") throw new Error("Invalid retry record.");
  if (match[2] === "commit" && fields === "actions,observation_token,request_id,revision" &&
      Array.isArray(value.body.actions) && value.body.actions.every(actionRecord) &&
      typeof value.body.observation_token === "string" &&
      /^[0-9a-f]{64}$/.test(value.body.observation_token)) return value;
  if (["resolve","advance"].includes(match[2]) && fields === "request_id,revision") return value;
  throw new Error("Invalid retry record.");
}

function receiptMatches(cmd, receipt) {
  if (!isObject(receipt) || fieldsOf(receipt) !== "committed,deleted,match_id,operation,outcome,phase,request_id,revision") return false;
  const target = cmd.path.split("/")[2];
  const op = cmd.path === "/matches" ? "create" : cmd.method === "DELETE" ? "delete" : cmd.path.split("/")[3];
  if (receipt.request_id !== cmd.body.request_id || receipt.operation !== op ||
      !isId(receipt.match_id) || (target && receipt.match_id !== target) ||
      receipt.deleted !== (op === "delete") ||
      receipt.revision !== (op === "create" ? 0 : cmd.body.revision + 1) ||
      typeof receipt.committed !== "boolean" ||
      !["planning","review","terminal"].includes(receipt.phase) ||
      !["active","victory","complete","collapse"].includes(receipt.outcome) ||
      (receipt.phase === "terminal") !== (receipt.outcome !== "active")) return false;
  if (op === "commit") return receipt.committed && receipt.phase === "planning";
  if (receipt.committed) return false;
  if (op === "create" || op === "advance") return receipt.phase === "planning";
  if (op === "resolve") return receipt.phase === "review" || receipt.phase === "terminal";
  return op === "delete";
}

class APIError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}
async function request(path, method = "GET", body) {
  const options = { method, credentials: "same-origin", cache: "no-store", redirect: "error" };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json", "X-SLAI-parallax": "1" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch(API + path, options);
  const data = await response.json();
  if (!response.ok || data.ok !== true) throw new APIError(data.error?.message || "API request failed.", response.status);
  return data.data;
}
function buttons() {
  const o = view?.observation;
  const planning = o?.phase === "planning" && !view.committed;
  const locked = Boolean(pending) || busy || !storageReady;
  $("refresh").disabled = busy;
  $("retry").disabled = busy || !storageReady || !pending;
  $("recovery").hidden = !pending;
  $("pending-info").textContent = pending ? pending.method + " " + pending.path + " · request " + pending.body.request_id : "";
  $("create").disabled = locked || !$("scenario").value;
  $("prev").disabled = locked || offset === 0;
  $("next").disabled = locked || offset + PAGE >= total;
  $("home-button").disabled = locked;
  $("sync").disabled = locked || !view;
  $("operation").disabled = locked || !planning;
  $("add").disabled = locked || !planning || draft.length >= o.slots || !$("operation").value;
  $("clear").disabled = locked || !planning || !draft.length;
  $("forecast").disabled = locked || !planning;
  $("commit").disabled = locked || !planning;
  $("resolve").disabled = locked || !view?.committed;
  $("resolve-next").disabled = locked || !view?.committed;
  $("advance").disabled = locked || o?.phase !== "review";
  $("delete").disabled = locked || !view || view.committed;
  $("more").disabled = locked || nextFrame === null;
  for (const b of document.querySelectorAll("[data-draft-remove], [data-open]")) b.disabled = locked;
}
async function run(fn) {
  if (busy) return;
  busy = true; error(""); buttons();
  try { await fn(); }
  catch (e) { error(e.message || "Unexpected request failure."); }
  finally { busy = false; buttons(); }
}
function persistDraft() {
  if (view && !view.committed && view.observation.phase === "planning") {
    save(DRAFT, { id: view.match_id, revision: view.revision, token: view.observation_token, actions: draft });
  } else save(DRAFT, null);
}
function invalidateProjection() { clear("projection", "No current projection. Forecast the current draft."); }

async function listMatches() {
  const data = await request("/matches?offset=" + offset + "&limit=" + PAGE);
  total = data.total;
  if (offset >= total && offset > 0) { offset = Math.max(0, Math.floor((total - 1) / PAGE) * PAGE); return listMatches(); }
  $("matches").replaceChildren();
  for (const m of data.items) {
    const row = el("div", undefined, "saved");
    row.append(el("span", m.scenario_id + " · round " + m.round + " · " + m.phase + " · " + m.outcome + (m.committed ? " · locked" : "")));
    const b = el("button", "Open mission"); b.type = "button"; b.dataset.open = m.match_id;
    b.addEventListener("click", () => run(() => openMission(m.match_id)));
    row.append(b); $("matches").append(row);
  }
  if (!data.items.length) clear("matches", "No saved missions.");
  $("count").textContent = (total ? offset + 1 : 0) + "–" + Math.min(offset + PAGE, total) + " of " + total;
}
async function refresh() {
  const [health, scenarios] = await Promise.all([request("/health"), request("/scenarios")]);
  if (health.rules_version !== CLIENT_RULES || health.schema_version !== CLIENT_SCHEMA) {
    storageReady = false;
    throw new Error("Client and engine rules/schema differ. Reload the matching application.");
  }
  $("status").textContent = "Connected · " + health.rules_version + " · API " + health.api_version +
    (health.legacy_saves_present ? " · Older pp-core-1 saves preserved; open with the legacy engine." : "");
  const previous = $("scenario").value;
  $("scenario").replaceChildren();
  for (const s of scenarios) {
    const item = el("option", s.title + " · " + s.qualification_profile + " · " + s.rounds + " rounds · " + s.relay_count + " relays");
    item.value = s.id; $("scenario").append(item);
  }
  if (scenarios.some(s => s.id === previous)) $("scenario").value = previous;
  await listMatches();
}
function table(id, headers, rows) {
  const t = $(id);
  for (const old of t.querySelectorAll("thead,tbody")) old.remove();
  const head = el("thead"), hr = el("tr");
  for (const h of headers) { const cell = el("th", h); cell.scope = "col"; hr.append(cell); }
  head.append(hr); t.append(head);
  const body = el("tbody");
  for (const row of rows) {
    const tr = el("tr");
    for (const value of row) tr.append(el("td", String(value ?? "—")));
    body.append(tr);
  }
  t.append(body);
}
function metric(container, name, value) {
  const box = el("div", undefined, "metric"); box.append(el("span", name), el("strong", String(value))); container.append(box);
}
function inspect(id) {
  selected = id;
  const r = view.observation.relays.find(item => item.id === id);
  if (!r) return;
  clear("relay-detail", r.id + " · " + r.status + " · " + (r.verified ? "verified" : "unverified") +
    " · reported strain " + r.strain + " · load " + r.load + "/" + r.capacity + " · integrity " + r.integrity +
    " · recovery " + (r.repair_due ?? "none") + " · audit through " + (r.audit_until ?? "—") +
    " · quarantine through " + (r.quarantine_until ?? "—"));
}
function svg(tag, attrs, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k,v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  if (text !== undefined) node.textContent = text;
  return node;
}
function graph(o) {
  const root = $("network"); root.replaceChildren();
  const n = o.relays.length, radius = Math.max(155, n * 13);
  const width = Math.max(640, 2 * radius + 100), height = Math.max(440, 2 * radius + 100);
  root.setAttribute("viewBox", "0 0 " + width + " " + height);
  root.setAttribute("width", width); root.setAttribute("height", height);
  const nodes = new Map(o.relays.map((r,i) => [r.id, [width/2 + radius*Math.cos(2*Math.PI*i/n-Math.PI/2), height/2 + radius*Math.sin(2*Math.PI*i/n-Math.PI/2)]]));
  for (const e of o.trunks) {
    const [x1,y1] = nodes.get(e.a), [x2,y2] = nodes.get(e.b);
    const line = svg("line", {x1,y1,x2,y2, class: e.integrity === 0 ? "trunk broken" : "trunk", "stroke-width": 1 + e.integrity/25});
    line.append(svg("title", {}, e.a + "–" + e.b + ": integrity " + e.integrity)); root.append(line);
  }
  for (const r of o.relays) {
    const [x,y] = nodes.get(r.id);
    const g = svg("g", {transform:"translate("+x+" "+y+")", tabindex:0, role:"button", class:"relay "+r.status,
      "aria-label":r.id+" "+r.status+" reported strain "+r.strain+" load "+r.load});
    g.append(svg("circle",{r:24}),svg("text",{y:-3},r.id),svg("text",{y:12},r.verified ? "V "+r.strain : "? "+r.strain));
    g.addEventListener("click", () => inspect(r.id));
    g.addEventListener("keydown", e => { if(e.key==="Enter" || e.key===" "){e.preventDefault();inspect(r.id);} });
    root.append(g);
  }
  inspect(nodes.has(selected) ? selected : o.relays[0].id);
}
function renderDraft() {
  const list = $("draft"); list.replaceChildren();
  const actions = view.committed ? view.committed_actions : draft;
  for (const [i,a] of (actions || []).entries()) {
    const item = el("li",label(a));
    if (!view.committed && view.observation.phase === "planning") {
      const b = el("button","Remove"); b.type="button"; b.dataset.draftRemove="1";
      b.addEventListener("click", () => { draft.splice(i,1); persistDraft(); invalidateProjection(); renderDraft(); buttons(); });
      item.append(" ",b);
    }
    list.append(item);
  }
  if (!list.children.length) list.append(el("li",view.committed ? "Committed pass" : "Empty batch"));
  const cost = {energy:0,bandwidth:0,credits:0};
  for (const a of actions || []) for (const name of Object.keys(cost)) cost[name] += view.operation_costs[a.kind][name];
  const remaining = view.observation.resources;
  const affordable = Object.keys(cost).every(name => cost[name] <= remaining[name]);
  $("budget").textContent = (actions || []).length + " / " + view.observation.slots + " action slots · cost " +
    costLabel(cost) + (view.committed ? " · locked" : affordable ? " · within visible resources" : " · exceeds visible resources");
  // The host still validates simultaneous conflicts and all combined legality.
}
const operationHelp = Object.freeze({
  stabilize: "Reduce relay strain; an audit in the same batch improves the effect and avoids wear.",
  hard_reset: "Rapidly reduce strain at the cost of hardware wear; can spread strain to neighbors.",
  overhaul: "Restore hardware and the weakest incident trunk; adds strain.",
  repair: "Schedule recovery of an offline relay, restoring limited unserved load after a delay.",
  reroute: "Transfer load over an eligible trunk, subject to true source load and destination headroom.",
  shed: "Remove load to relieve pressure; reduces service and may damage faction trust.",
  quarantine: "Reduce coupling temporarily at the cost of delivered service.",
  audit: "Temporarily verify a relay's telemetry and improve simultaneous stabilization.",
  negotiate: "Improve faction trust, subject to the current faction conditions.",
  reserve: "Request energy for the next round at a faction trust cost."
});
const objectiveNames = ["Stability streak", "All factions meet leverage thresholds",
                        "No relay went offline", "No service shortfall"];
function costLabel(cost) {
  return ["energy", "bandwidth", "credits"].filter(name => cost[name] !== 0)
    .map(name => cost[name] + " " + name).join(", ") || "no resource cost";
}
function updateOperationHelp() {
  const action = view?.legal_actions[Number($("operation").value)];
  $("operation-help").textContent = action ? operationHelp[action.kind] : "No available operation.";
}
function currentRecoveryEstimate(o) {
  // A conditional estimate of current offline recoveries, not a proof of
  // impossibility: future events or different recovery paths may change it.
  const earliest = o.round + (o.phase === "review" ? 1 : 0);
  const recoverable = o.relays.filter(r => r.offline &&
    (r.repair_due ?? earliest + o.tuning.repair_delay) <= o.rounds);
  return o.assigned_meter + Math.min(o.unserved,
    recoverable.reduce((total, r) => total + Math.min(r.capacity, o.tuning.repair_load), 0));
}
function renderGoals(o) {
  const finalDemand = o.demand_schedule.at(-1), offline = o.relays.filter(r => r.offline).length;
  const hostile = o.factions.filter(f => f.trust <= o.tuning.hostile_trust).length;
  const items = [
    "True stability ≥ " + o.tuning.victory_stability + "% (reported estimate " + o.estimated_stability + "%; not proof)",
    "No offline relays (currently " + offline + ")",
    "Meet final demand " + finalDemand + " (current delivered " + o.delivered + ")",
    "All factions above " + o.tuning.hostile_trust + "% trust (currently " + hostile + " hostile)"
  ];
  $("goals").replaceChildren(...items.map(item => el("li", item)));
  const upper = currentRecoveryEstimate(o), warning = $("recovery-warning");
  warning.hidden = o.phase === "terminal" || upper >= finalDemand;
  warning.textContent = warning.hidden ? "" : "Service recovery risk: restoring currently offline relays could raise assigned load to at most " +
    upper + " of final demand " + finalDemand + ", assuming no other changes to workload.";
}
function render() {
  const o = view.observation;
  $("home").hidden = true; $("mission").hidden = false;
  $("mission-title").textContent = o.title;
  $("phase").textContent = "Round " + o.round + "/" + o.rounds + " · " + o.phase + (view.committed ? " · batch locked" : "");
  const metrics = $("metrics"); metrics.replaceChildren();
  for (const [name,val] of [["Round",o.round+"/"+o.rounds],["Public stability estimate",o.estimated_stability+"%"],["Delivered / demand",o.delivered+"/"+o.demand],["Assigned",o.assigned_meter],["Unserved",o.unserved],["Shed",o.shed],["Discrepancy",o.discrepancy],["Energy",o.resources.energy],["Bandwidth",o.resources.bandwidth],["Credits",o.resources.credits],["Slots",o.slots]]) metric(metrics,name,val);
  renderGoals(o);
  graph(o);
  table("relays",["Relay","Status","Reported strain","Load / capacity","Integrity","Verified"],o.relays.map(r=>[r.id,r.status,r.strain,r.load+"/"+r.capacity,r.integrity,r.verified?"Yes":"No"]));
  table("trunks",["From","To","Integrity"],o.trunks.map(t=>[t.a,t.b,t.integrity]));
  $("events").replaceChildren(...o.events.map(e=>el("li","Round "+e.round+" · "+e.text)));
  if (!o.events.length) $("events").append(el("li","No disclosed events."));
  $("factions").replaceChildren(...o.factions.map(f=>el("p",f.id+" · trust "+f.trust+"% · leverage threshold "+f.leverage_threshold+"%")));
  $("operation").replaceChildren();
  for (const [i,a] of view.legal_actions.entries()) {
    const c=view.operation_costs[a.kind];
    const option=el("option",label(a)+" · "+costLabel(c));
    option.value=String(i);$("operation").append(option);
  }
  updateOperationHelp();
  renderDraft(); invalidateProjection();
  const h = o.history.at(-1);
  $("review").replaceChildren();
  if(h) {
    $("review").append(el("p","Round "+h.round+" · delivered "+h.delivered+"/"+h.demand+" · offline "+h.offline+" · discrepancy "+h.discrepancy),
      el("p","Spent E/B/C: "+[h.cost.energy,h.cost.bandwidth,h.cost.credits].join(" / ")+" · income "+[h.income.energy,h.income.bandwidth,h.income.credits].join(" / ")));
    const list=el("ul"); for(const a of h.actions) list.append(el("li",label(a.action)+" · "+a.status+(a.amount!==null?" · "+a.amount:"")));
    if(!h.actions.length) list.append(el("li","Pass"));
    $("review").append(list);
  } else clear("review","No completed rounds.");
  $("terminal").hidden=o.phase!=="terminal";
  $("frames").replaceChildren(); $("summary").replaceChildren(); nextFrame=1;
  if(o.phase==="terminal") $("replay").href=API+missionPath(view.match_id)+"/replay";
  buttons();
}
async function openMission(id) {
  const latest = await request(missionPath(id));
  // Prepare the next view without publishing it over stale on-screen controls.
  let recovered = [];
  let old;
  try { old = saved(DRAFT); }
  catch (_) { save(DRAFT,null); error("Corrupt uncommitted draft discarded; committed state is unchanged."); }
  if (!latest.committed && latest.observation.phase==="planning" && old?.id===id && old.revision===latest.revision && old.token===latest.observation_token && Array.isArray(old.actions)) {
    const legal = new Set(latest.legal_actions.map(key));
    if(old.actions.length<=latest.observation.slots && old.actions.every(a=>actionRecord(a)&&legal.has(key(a))) && new Set(old.actions.map(key)).size===old.actions.length) recovered=old.actions;
  }
  save(ACTIVE,id);
  save(DRAFT, !latest.committed && latest.observation.phase==="planning" ?
    {id,revision:latest.revision,token:latest.observation_token,actions:recovered} : null);
  view = latest; draft = recovered; selected = null;
  render();
  if(latest.observation.phase==="terminal") await debrief();
}
async function showHome() { view=null; draft=[]; save(ACTIVE,null); $("mission").hidden=true; $("home").hidden=false; await listMatches(); }
async function debrief() {
  if(nextFrame===null || view?.observation.phase!=="terminal") return;
  const data=await request(missionPath(view.match_id)+"/debrief?start_round="+nextFrame+"&limit=5");
  $("summary").replaceChildren(el("p",data.summary.outcome+" · "+data.summary.completed_rounds+" completed rounds · true stability "+data.summary.stability+"%"),el("p","Objectives: "+data.summary.objectives.map((status, i) => objectiveNames[i] + ": " + status).join(" · ")+" · cumulative service "+data.summary.cumulative_service));
  for(const frame of data.frames) {
    const d=el("details");d.append(el("summary","Round "+frame.round+" · actual stability "+frame.true_stability+"%"));
    const ul=el("ul");for(const r of frame.true_resolved_relays) ul.append(el("li",r.id+" · true strain "+r.strain+" · load "+r.load+" · integrity "+r.integrity+" · "+(r.compromised?"compromised":"not compromised")));
    d.append(ul);$("frames").append(d);
  }
  nextFrame=data.next_round;buttons();
}
async function sendPending() {
  if(!pending) return;
  const cmd=pending;
  let receipt;
  try { receipt=await request(cmd.path,cmd.method,cmd.body); }
  catch(e) {
    // Definitive application validation rejection; network, auth and server
    // failures remain uncertain and retain the original command.
    if(e instanceof APIError && [400,403,404,409,413,422].includes(e.status)) {
      save(PENDING,null); pending=null;
      if(view) {try {await openMission(view.match_id);} catch(_) {/* original error remains visible */}}
    }
    throw e;
  }
  if (!receiptMatches(cmd, receipt)) {
    throw new Error("Mutation receipt does not match the saved command. Retry remains pending.");
  }
  // Never leave an old revision actionable after a confirmed mutation,
  // even if storage or the subsequent GET fails.
  view=null;draft=[];$("mission").hidden=true;$("home").hidden=false;
  // Record receipt recovery before deleting the retry record.
  save(ACTIVE,receipt.deleted?null:receipt.match_id);
  save(DRAFT,null);
  save(PENDING,null);pending=null;
  if(receipt.deleted) await showHome();
  else await openMission(receipt.match_id);
}
async function mutate(path,method,payload) {
  if(pending || !storageReady) throw new Error("Resolve the pending command before another mutation.");
  const cmd={path,method,body:{request_id:uuid(),...payload}};
  save(PENDING,cmd);pending=cmd;buttons();await sendPending();
}
function current(operation) { return missionPath(view.match_id)+"/"+operation; }
function planning() { return view && !view.committed && view.observation.phase==="planning"; }

function boot() {
$("refresh").addEventListener("click",()=>run(async()=>{
  await refresh();
  if(!pending && saved(ACTIVE)) await openMission(saved(ACTIVE));
}));
$("retry").addEventListener("click",()=>run(sendPending));
$("create-form").addEventListener("submit",e=>{e.preventDefault();run(()=>mutate("/matches","POST",{scenario_id:$("scenario").value}));});
$("prev").addEventListener("click",()=>run(async()=>{offset=Math.max(0,offset-PAGE);await listMatches();}));
$("next").addEventListener("click",()=>run(async()=>{offset+=PAGE;await listMatches();}));
$("home-button").addEventListener("click",()=>run(showHome));
$("sync").addEventListener("click",()=>run(()=>openMission(view.match_id)));
$("operation").addEventListener("change",updateOperationHelp);
$("add").addEventListener("click",()=>run(async()=>{
  if(!planning())return;
  const a=view.legal_actions[Number($("operation").value)];
  if(!a || draft.length>=view.observation.slots || draft.some(x=>key(x)===key(a)))throw new Error("Operation already selected or slot limit reached.");
  draft.push(a);persistDraft();invalidateProjection();renderDraft();
}));
$("clear").addEventListener("click",()=>run(async()=>{draft=[];persistDraft();invalidateProjection();renderDraft();}));
$("forecast").addEventListener("click",()=>run(async()=>{
  const result=await request(current("forecast"),"POST",{revision:view.revision,observation_token:view.observation_token,actions:draft,horizon:5,max_hypotheses:32,node_budget:100000});
  if(result.revision!==view.revision || result.observation_token!==view.observation_token || result.match_id!==view.match_id)throw new Error("Forecast binding differs from the current observation.");
  const f=result.forecast, panel=$("projection");panel.replaceChildren(el("p",f.hypothesis_count+" hypotheses · "+f.search_nodes+" nodes · "+(f.exhaustive_current_snapshot?"exhaustive current snapshot":"bounded sample")));
  for(const p of f.points)panel.append(el("p","R"+p.round+" · stability "+p.stability_range.join("–")+"% · offline "+p.offline_range.join("–")+" · delivered "+p.delivered_range.join("–")+"/"+p.demand+" · "+p.samples+" samples · "+p.collapse_samples+" collapse / "+p.victory_samples+" victory"));
  const ul=el("ul");for(const a of f.assumptions)ul.append(el("li",a));panel.append(ul);
}));
$("commit").addEventListener("click",()=>run(()=>mutate(current("commit"),"POST",{revision:view.revision,observation_token:view.observation_token,actions:draft})));
$("resolve").addEventListener("click",()=>run(()=>mutate(current("resolve"),"POST",{revision:view.revision})));
$("resolve-next").addEventListener("click",()=>run(async()=>{
  if (!view?.committed) return;
  const id = view.match_id, revision = view.revision;
  await mutate(current("resolve"),"POST",{revision});
  // Advance only the exact acknowledged review of this round. If either
  // request is uncertain, existing pending-command recovery takes priority.
  if (!pending && view?.match_id === id && view.revision === revision + 1 &&
      view.observation.phase === "review") {
    await mutate(current("advance"),"POST",{revision:view.revision});
  }
}));
$("advance").addEventListener("click",()=>run(()=>mutate(current("advance"),"POST",{revision:view.revision})));
$("more").addEventListener("click",()=>run(debrief));
$("delete").addEventListener("click",()=>{if(confirm("Permanently delete this mission?"))run(()=>mutate(missionPath(view.match_id),"DELETE",{revision:view.revision,confirm:true}));});
run(async()=>{
  try { const probe="parallax.probe";save(probe,1);save(probe,null);pending=pendingRecord(saved(PENDING)); }
  catch(e) {storageReady=false;throw new Error("Session storage is unavailable or corrupt. Mutations are disabled to protect retry identity.");}
  await refresh();
  if(!pending && saved(ACTIVE)) await openMission(saved(ACTIVE));
});
}
if (typeof document !== "undefined") boot();
