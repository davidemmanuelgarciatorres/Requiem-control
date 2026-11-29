export type Provenance = 'data' | 'calculated' | 'profile' | 'missing' | 'derived' | 'default' | 'user' | 'calibrated';
export type Fact = { key: string; value: number | string | null; provenance: Provenance; source: string };
export type GraphNode = { id: string; domain: 'financial' | 'commercial' | 'operational' | 'inventory'; unit: string; value: number | null; provenance: Provenance };
export type GraphEdge = { from: string; to: string; effect: '+' | '-' | 'risk' };
export type Entity = { id: string; kind: string; name: string; attributes: Record<string, unknown> };
export type BusinessModel = {
  state: {
    financial: { avg_revenue: number; avg_expenses: number; history_months: number; growth_monthly: number | null; volatility: number | null; source: { dataset: string } } | null;
    facts: Fact[];
    missing: string[];
  };
  graph: { nodes: GraphNode[]; edges: GraphEdge[] };
  profile: Record<string, { value: number | string; updated_at: string }>;
  profile_fields: Record<string, 'text' | 'money' | 'int' | 'ratio'>;
  business_types: string[];
  entities: Entity[];
  snapshots: { version: number; created_at: string }[];
};

export type Assumption = {
  key: string; unit: 'money' | 'pct' | 'ratio' | 'int' | 'months' | 'days';
  base: number | null; low: number | null; high: number | null;
  source: Provenance; required: boolean; better: 'higher' | 'lower'; note: string | null;
  calibration?: { ratio: number; evidence: number } | null;
};
export type MonthRow = { month: number; revenue: number; costs: number; profit: number; cash: number; investment: number };
export type Kpis = {
  incremental_profit: number; total_profit: number; investment: number; roi: number | null; payback_month: number | null;
  breakeven_month: number | null; min_cash: number; min_cash_month: number; first_negative_cash_month: number | null;
};
export type ScenarioName = 'conservative' | 'expected' | 'optimistic';
export type SimResults =
  | { status: 'needs_input'; missing: string[] }
  | {
      status: 'ok';
      horizon: number;
      baseline: { months: MonthRow[] };
      scenarios: Record<ScenarioName, { values: Record<string, number>; months: MonthRow[]; kpis: Kpis }>;
      sensitivity: { key: string; low: number; high: number; swing: number }[];
      montecarlo: { available: true; runs: number; total_profit: { p10: number; p50: number; p90: number }; prob_negative_cash: number }
        | { available: false; history_months: number };
      confidence: { level: 'high' | 'medium' | 'low'; reasons: { code: string; params: Record<string, number> }[] };
      calculations: string[];
      invalidators: string[];
      data_used: Fact[];
    };
export type SimulationDetail = {
  id: string; title: string; template: string; question: string | null; latest_version: number;
  versions: { version: number; created_at: string; status: string }[];
  current: { id: string; version: number; snapshot_version: number | null; inputs: { assumptions: Assumption[]; horizon: number }; results: SimResults; created_at: string };
  plan_id: string | null;
};
export type Task = { id: string; title: string; role: string; phase: 'before' | 'during' | 'after'; start_week: number; weeks: number; depends_on: string[]; status: 'todo' | 'doing' | 'done' };
export type PlanAction = {
  id: string; type: string; level: number; status: 'prepared' | 'pending' | 'approved' | 'rejected' | 'executed' | 'failed';
  payload: { intent: string; why: string; affects: string; consequence: string; reversible: boolean };
  result: Record<string, unknown> | null; decided_at: string | null;
};
export type Plan = {
  id: string; title: string; status: 'draft' | 'approved' | 'in_progress' | 'completed' | 'abandoned'; simulation_id: string | null;
  approved_at: string | null; created_at: string;
  content: {
    objective: string; recommendation: { verdict: 'proceed' | 'caution' | 'reconsider'; reasons: { code: string; params: Record<string, number> }[] };
    resources: { investment: number; recurring_costs_monthly: number };
    tasks: Task[]; milestones: { week: number; title: string }[]; risks: string[]; contingencies: string[];
    kpis: { key: string; label: string; target: number }[]; reconsider: string[]; notes: string;
  };
  actions: PlanAction[];
  available_actions: { type: string; level: number; reversible: boolean }[];
  comparison: {
    available: boolean; original_version?: number;
    rows: { month: number; revenue?: { expected: number; actual: number }; costs?: { expected: number; actual: number }; investment?: { expected: number; actual: number } }[];
    deviations: { metric: 'revenue' | 'costs' | 'investment'; expected: number; actual: number; deviation: number | null; significant: boolean; likely_assumptions: string[] }[];
  };
};
