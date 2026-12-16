import type {Action, Command, Human, Receipt, Resources} from './types.js';
export const MODES = ['PvN', 'PvS', 'NvS', 'SvS'] as const;
export const isId = (v: unknown): v is string => typeof v === 'string' && /^[a-f0-9]{32}$/.test(v);
export const isToken = (v: unknown): boolean => typeof v === 'string' && /^[a-f0-9]{64}$/.test(v);
export const key = (a: Action): string => JSON.stringify([a.kind, a.target, a.destination]);
export const label = (a: Action): string => a.kind.replaceAll('_', ' ') + (a.target ? ' · ' + a.target : '') + (a.destination ? ' → ' + a.destination : '');
export function cost(human: Human, draft: Action[]): Resources {
  const total = {energy: 0, bandwidth: 0, credits: 0};
  for (const action of draft) {
    const price = human.operation_costs[action.kind];
    if (!price) throw new Error('Unknown operation cost. Reload the match.');
    total.energy += price.energy; total.bandwidth += price.bandwidth; total.credits += price.credits;
  }
  return total;
}
export function canAdd(h: Human, draft: Action[], action: Action): boolean {
  if (draft.length >= h.observation.slots || draft.some(a => key(a) === key(action)) || !h.legal_actions.some(a => key(a) === key(action))) return false;
  const total = cost(h, [...draft, action]), available = h.observation.resources;
  return total.energy <= available.energy && total.bandwidth <= available.bandwidth && total.credits <= available.credits;
}
const obj = (x: unknown): x is Record<string, unknown> => !!x && typeof x === 'object' && !Array.isArray(x);
const fields = (x: object): string => Object.keys(x).sort().join(',');
function actionRecord(x: unknown): boolean {
  return obj(x) && fields(x) === 'destination,kind,target' && typeof x.kind === 'string' && [x.target, x.destination].every(v => v === null || typeof v === 'string');
}
export function pendingRecord(x: unknown): Command | null {
  if (x === null) return null;
  if (!obj(x) || fields(x) !== 'body,path' || typeof x.path !== 'string' || !obj(x.body) || !isId(x.body.request_id)) throw new Error('Invalid stored competitive command.');
  const b = x.body;
  if (x.path === '/competitions' && fields(b) === 'mode,request_id,scenario_id' && typeof b.scenario_id === 'string' && /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(b.scenario_id) && MODES.some(m => m === b.mode)) return x as unknown as Command;
  const match = /^\/competitions\/([a-f0-9]{32})\/(step|cancel)$/.exec(x.path);
  if (!match || typeof b.revision !== 'number' || !Number.isSafeInteger(b.revision) || b.revision < 0 || b.revision > 200) throw new Error('Invalid stored competitive command.');
  if (fields(b) === 'request_id,revision' || (match[2] === 'step' && fields(b) === 'actions,observation_token,request_id,revision' && isToken(b.observation_token) && Array.isArray(b.actions) && b.actions.length <= 12 && b.actions.every(actionRecord))) return x as unknown as Command;
  throw new Error('Invalid stored competitive command.');
}
export function receiptMatches(cmd: Command, value: unknown): value is Receipt {
  if (!obj(value) || fields(value) !== 'match_id,operation,request_id,revision,status' || value.request_id !== cmd.body.request_id || !isId(value.match_id)) return false;
  const [,,id,op] = cmd.path.split('/');
  if (!id) return value.operation === 'create' && value.revision === 0 && value.status === 'active';
  return value.match_id === id && value.operation === op && value.revision === (cmd.body.revision ?? -1) + 1 && (op === 'cancel' ? value.status === 'canceled' : ['active','terminal'].includes(String(value.status)));
}
