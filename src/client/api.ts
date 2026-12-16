import type {Command, Receipt} from './types.js';
import {receiptMatches} from './logic.js';
export class ApiError extends Error {
  constructor(message: string, public readonly definitive: boolean) { super(message); }
}
export async function request<T>(path: string, body?: object): Promise<T> {
  if (!path.startsWith('/') || path.startsWith('//')) throw new Error('Invalid local API path.');
  const res = await fetch('/api/v1' + path, {method: body ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store', redirect: 'error', headers: body ? {'Content-Type':'application/json','X-SLAI-parallax':'1'} : {}, body: body ? JSON.stringify(body) : undefined});
  const data = await res.json();
  if (res.ok && data?.ok === true && 'data' in data) return data.data as T;
  const known = data?.ok === false && typeof data.error?.message === 'string';
  throw new ApiError(known ? data.error.message : 'Unexpected response; reload or retry the exact command.', known && ([400,403,404,409,413,422].includes(res.status) || (res.status === 503 && data.error.code === 'pp_controller_dependency_missing') || (res.status === 502 && ['pp_controller_execution','pp_controller_protocol'].includes(data.error.code)) || (res.status === 504 && data.error.code === 'pp_controller_timeout')));
}
export async function submit(cmd: Command): Promise<Receipt> {
  const receipt = await request<unknown>(cmd.path, cmd.body);
  if (!receiptMatches(cmd, receipt)) throw new Error('Unconfirmed or mismatched command receipt.');
  return receipt;
}
