import contract from '../shared/backend-contract.json';

export interface Health {
  status: 'ok';
  schemaVersion: number;
  modelVersion: string;
  integrations: Record<string, string>;
}
export type BackendConnection =
  | { state: 'checking'; message: string }
  | { state: 'compatible'; health: Health; message: string }
  | { state: 'incompatible' | 'unavailable'; message: string };

export function inspectHealth(data: unknown): BackendConnection {
  const health = data as Partial<Health> | null;
  if (!health || health.status !== 'ok' || health.schemaVersion !== contract.schemaVersion || health.modelVersion !== contract.modelVersion) {
    return { state: 'incompatible', message: `Backend compatibility error: expected schema ${contract.schemaVersion} / model ${contract.modelVersion}; received schema ${health?.schemaVersion ?? 'missing'} / model ${health?.modelVersion ?? 'missing'}. Stop the old backend and restart npm run lab, then retry.` };
  }
  if (!health.integrations || typeof health.integrations !== 'object' || Array.isArray(health.integrations)) {
    return { state: 'incompatible', message: 'Backend compatibility error: malformed health response. Restart npm run lab, then retry.' };
  }
  return { state: 'compatible', health: health as Health, message: `FastAPI connected · schema ${contract.schemaVersion} · model ${contract.modelVersion}` };
}

export function simulationError(status: number): string {
  return status === 422
    ? 'Backend rejected the simulation parameters (HTTP 422). Check the frontend/backend schema contract and restart npm run lab. No browser result has been substituted.'
    : `Backend simulation failed (HTTP ${status}). No browser result has been substituted.`;
}
