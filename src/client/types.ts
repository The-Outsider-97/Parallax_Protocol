export type Mode = 'PvN' | 'PvS' | 'NvS' | 'SvS';
export type Status = 'active' | 'terminal' | 'canceled';
export type Action = {kind: string; target: string | null; destination: string | null};
export type Resources = {energy: number; bandwidth: number; credits: number};
export type Relay = {id: string; strain: number; load: number; capacity: number; integrity: number; offline: boolean; verified: boolean};
export type Observation = {
  title: string; round: number; rounds: number; phase: 'planning' | 'terminal'; outcome: string;
  resources: Resources; slots: number; delivered: number; demand: number; discrepancy: number;
  estimated_stability: number; tuning: {victory_stability: number; hostile_trust: number}; history: {round: number; delivered: number; demand: number; offline: number; actions: {action: Action; status: string}[]}[]; relays: Relay[]; trunks: {a: string; b: string; integrity: number}[];
  factions: {id: string; trust: number}[]; events: {text: string; round: number}[];
};
export type Human = {observation: Observation; observation_token: string; legal_actions: Action[]; operation_costs: Record<string, Resources>};
export type Summary = {match_id: string; mode: Mode; scenario_id: string; revision: number; status: Status};
export type Terminal = {outcome: string; completed_rounds: number; stability: number; objectives: string[]; cumulative_service: number; ranking: number[]};
export type View = Summary & {controllers: string[]; human: Human | null; result: {winner: 'left' | 'right' | 'tie'; left: Terminal; right: Terminal; seed?: string | null} | null};
export type Receipt = {request_id: string; operation: 'create' | 'step' | 'cancel'; match_id: string; revision: number; status: Status};
export type Command = {path: string; body: {request_id: string; scenario_id?: string; mode?: Mode; revision?: number; observation_token?: string; actions?: Action[]}};
export type Scenario = {id: string; title: string; qualification_profile: string; rounds: number};
export type Projection = {points: {round: number; samples: number; stability_range: number[]; offline_range: number[]; delivered_range: number[]; collapse_samples: number; victory_samples: number}[]; hypothesis_count: number; search_nodes: number};
