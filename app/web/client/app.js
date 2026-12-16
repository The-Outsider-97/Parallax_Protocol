import { ApiError, request, submit } from './api.js';
import { MODES, canAdd, cost, isId, label, pendingRecord } from './logic.js';
const PENDING = 'parallax.parallel.pp-parallel-1.pending';
const ACTIVE = 'parallax.parallel.pp-parallel-1.active';
const uuid = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
function get(id) { const node = document.getElementById(id); if (!node)
    throw new Error('Missing client element: ' + id); return node; }
function element(tag, text) { const n = document.createElement(tag); n.textContent = text; return n; }
const button = (id) => get(id);
const select = (id) => get(id);
const path = (id) => { if (!isId(id))
    throw new Error('Invalid match ID.'); return '/competitions/' + id; };
export class App {
    view = null;
    draft = [];
    pending = null;
    busy = false;
    storageReady = true;
    offset = 0;
    total = 0;
    projection = null;
    error(message) { get('error').textContent = message; }
    async task(fn) {
        if (this.busy)
            return;
        this.busy = true;
        this.error('');
        this.render();
        try {
            await fn();
        }
        catch (e) {
            this.error(e instanceof Error ? e.message : String(e));
        }
        finally {
            this.busy = false;
            this.render();
        }
    }
    async start() {
        try {
            this.pending = pendingRecord(JSON.parse(sessionStorage.getItem(PENDING) ?? 'null'));
        }
        catch (e) {
            this.storageReady = false;
            this.error(String(e));
        }
        button('create').onclick = () => void this.task(async () => this.mutate({ path: '/competitions', body: { request_id: uuid(), scenario_id: select('scenario').value, mode: select('mode').value } }));
        button('retry').onclick = () => void this.task(async () => { if (this.pending)
            await this.send(); });
        button('refresh').onclick = () => void this.task(async () => { await this.catalog(); if (this.view)
            await this.open(this.view.match_id); });
        button('prev').onclick = () => void this.task(async () => { this.offset = Math.max(0, this.offset - 25); await this.catalog(); });
        button('next').onclick = () => void this.task(async () => { this.offset += 25; await this.catalog(); });
        button('add').onclick = () => { const h = this.view?.human, a = h?.legal_actions[Number(select('operation').value)]; if (h && a && canAdd(h, this.draft, a)) {
            this.draft.push(a);
            this.projection = null;
        } this.render(); };
        button('clear').onclick = () => { this.draft = []; this.projection = null; this.render(); };
        button('forecast').onclick = () => void this.task(async () => { const v = this.view, h = v?.human; if (!v || !h || h.observation.phase !== 'planning')
            return; const response = await request(path(v.match_id) + '/forecast', { revision: v.revision, observation_token: h.observation_token, actions: this.draft, horizon: 2, max_hypotheses: 32 }); if (response.match_id !== v.match_id || response.revision !== v.revision || response.observation_token !== h.observation_token)
            throw new Error('Stale forecast response.'); this.projection = response.forecast; });
        button('step').onclick = () => void this.task(async () => { const v = this.view; if (!v)
            return; const body = { request_id: uuid(), revision: v.revision }; if (v.human?.observation.phase === 'planning') {
            body.observation_token = v.human.observation_token;
            body.actions = [...this.draft];
        } await this.mutate({ path: path(v.match_id) + '/step', body }); });
        button('cancel').onclick = () => void this.task(async () => { const v = this.view; if (v && confirm('Cancel this match? No private opponent replay will be released.'))
            await this.mutate({ path: path(v.match_id) + '/cancel', body: { request_id: uuid(), revision: v.revision } }); });
        await this.task(async () => { await this.catalog(); const id = sessionStorage.getItem(ACTIVE); if (isId(id))
            await this.open(id); });
    }
    async catalog() {
        const [health, scenarios, list] = await Promise.all([request('/competition-health'), request('/scenarios'), request('/competitions?offset=' + this.offset + '&limit=25')]);
        get('status').textContent = health.slai_configured ? 'SLAI paths configured (runtime verified on use).' : 'NPC available. Start host with SLAI paths for S modes.';
        const s = select('scenario'), m = select('mode'), oldS = s.value, oldM = m.value;
        s.replaceChildren(...scenarios.map(x => new Option(x.title + ' · ' + x.qualification_profile, x.id)));
        if (scenarios.some(x => x.id === oldS))
            s.value = oldS;
        m.replaceChildren(...MODES.filter(x => health.modes.includes(x)).map(x => { const o = new Option(x, x); o.disabled = x.includes('S') && !health.slai_configured; return o; }));
        if (Array.from(m.options).some(o => o.value === oldM && !o.disabled))
            m.value = oldM;
        this.total = list.total;
        get('count').textContent = list.total + ' matches';
        get('matches').replaceChildren(...list.items.map(x => { const b = element('button', x.mode + ' · ' + x.scenario_id + ' · ' + x.status + ' · round ' + x.revision); b.type = 'button'; b.onclick = () => void this.task(() => this.open(x.match_id)); return b; }));
    }
    async open(id) { const next = await request(path(id)); if (next.match_id !== id)
        throw new Error('Match response identity mismatch.'); if (this.view?.match_id !== id || this.view.revision !== next.revision) {
        this.draft = [];
        this.projection = null;
    } this.view = next; sessionStorage.setItem(ACTIVE, id); }
    async mutate(cmd) { if (this.pending || !this.storageReady)
        throw new Error('Resolve the pending command or storage error first.'); this.pending = pendingRecord(cmd); try {
        sessionStorage.setItem(PENDING, JSON.stringify(this.pending));
    }
    catch (e) {
        this.storageReady = false;
        throw e;
    } await this.send(); }
    async send() {
        const cmd = this.pending;
        if (!cmd)
            return;
        let receipt;
        try {
            receipt = await submit(cmd);
        }
        catch (e) {
            if (e instanceof ApiError && e.definitive) {
                sessionStorage.removeItem(PENDING);
                this.pending = null;
            }
            throw e;
        }
        sessionStorage.setItem(ACTIVE, receipt.match_id);
        sessionStorage.removeItem(PENDING);
        this.pending = null;
        this.draft = [];
        this.projection = null;
        await this.open(receipt.match_id);
        await this.catalog();
    }
    render() {
        const v = this.view, h = v?.human, o = h?.observation, active = v?.status === 'active', locked = this.busy || !!this.pending || !this.storageReady;
        button('create').disabled = locked || !select('scenario').value || !select('mode').value;
        button('retry').disabled = this.busy || !this.pending || !this.storageReady;
        get('pending').hidden = !this.pending;
        button('refresh').disabled = this.busy;
        button('prev').disabled = this.busy || this.offset === 0;
        button('next').disabled = this.busy || this.offset + 25 >= this.total;
        get('mission').hidden = !v;
        if (!v)
            return;
        get('title').textContent = v.mode + ' · ' + v.scenario_id + ' · ' + v.status;
        get('round').textContent = 'Completed parallel rounds: ' + v.revision;
        get('human').hidden = !h;
        get('result').hidden = !v.result;
        get('sealed').hidden = v.status !== 'active';
        button('cancel').disabled = locked || !active;
        button('step').disabled = locked || !active;
        button('step').textContent = o?.phase === 'planning' ? 'Commit and resolve parallel round' : 'Advance sealed autonomous round';
        if (h && o) {
            get('metrics').textContent = 'Round ' + o.round + '/' + o.rounds + ' · estimated stability ' + o.estimated_stability + '% · service ' + o.delivered + '/' + o.demand + ' · discrepancy ' + o.discrepancy;
            get('resources').textContent = 'Energy ' + o.resources.energy + ' · bandwidth ' + o.resources.bandwidth + ' · credits ' + o.resources.credits + ' · slots ' + o.slots;
            const rows = o.relays.map(r => { const tr = document.createElement('tr'); for (const s of [r.id, r.strain, r.load + '/' + r.capacity, r.integrity, r.offline ? 'offline' : r.verified ? 'verified' : 'reported'])
                tr.append(element('td', String(s))); return tr; });
            get('relays').replaceChildren(...rows);
            get('trunks').replaceChildren(...o.trunks.map(t => element('li', t.a + ' — ' + t.b + ' · integrity ' + t.integrity)));
            get('factions').replaceChildren(...o.factions.map(f => element('li', f.id + ' · trust ' + f.trust + '%')));
            get('events').replaceChildren(...o.events.map(e => element('li', 'Round ' + e.round + ' · ' + e.text)));
            const op = select('operation'), old = op.value;
            op.replaceChildren(...h.legal_actions.map((a, i) => new Option(label(a) + ' · ' + JSON.stringify(h.operation_costs[a.kind]), String(i))));
            if (Array.from(op.options).some(x => x.value === old))
                op.value = old;
            get('draft').replaceChildren(...this.draft.map((a, i) => { const li = element('li', label(a) + ' '), b = element('button', 'Remove'); b.disabled = locked; b.onclick = () => { this.draft.splice(i, 1); this.projection = null; this.render(); }; li.append(b); return li; }));
            const c = cost(h, this.draft);
            get('budget').textContent = 'Draft: ' + c.energy + ' E / ' + c.bandwidth + ' B / ' + c.credits + ' C';
            get('goals').textContent = 'Deadline: true stability at least ' + o.tuning.victory_stability + '%, no offline relays, final service demand met, all factions above ' + o.tuning.hostile_trust + '% trust. Avoid early collapse.';
            const last = o.history.at(-1);
            get('review').textContent = last ? 'Round ' + last.round + ' · service ' + last.delivered + '/' + last.demand + ' · offline ' + last.offline + ' · ' + last.actions.map(a => label(a.action) + ': ' + a.status).join('; ') : 'No completed rounds.';
            get('projection').replaceChildren(...(this.projection ? this.projection.points.map(p => element('li', 'Round ' + p.round + ' · ' + p.samples + ' samples · stability ' + p.stability_range.join('–') + ' · delivered ' + p.delivered_range.join('–') + ' · offline ' + p.offline_range.join('–') + ' · collapses ' + p.collapse_samples)) : [element('li', 'No current projection.')]));
            button('forecast').disabled = locked || o.phase !== 'planning';
            button('add').disabled = locked || !h.legal_actions.length;
            button('clear').disabled = locked || !this.draft.length;
            op.disabled = locked;
        }
        if (v.result) {
            get('winner').textContent = 'Winner: ' + (v.result.winner === 'tie' ? 'Exact tie' : v.result.winner + ' (' + v.controllers[v.result.winner === 'left' ? 0 : 1] + ')');
            get('seed').textContent = v.result.seed ? 'Match generation seed: ' + v.result.seed : 'Fixed practice scenario.';
            get('comparison').replaceChildren(...['left', 'right'].map(side => { const t = v.result[side]; return element('li', side + ' · ' + t.outcome + ' · stability ' + t.stability + '% · service ' + t.cumulative_service + ' · objectives ' + t.objectives.join(', ') + ' · rank ' + t.ranking.join(' / ')); }));
            for (const side of ['left', 'right'])
                get('replay-' + side).href = '/api/v1' + path(v.match_id) + '/replay/' + side;
        }
    }
}
