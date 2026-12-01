import { describe, expect, it } from 'vitest';
import contract from '../shared/backend-contract.json';
import { inspectHealth, simulationError } from './backend';

describe('backend compatibility boundary', () => {
  const current = { status: 'ok', ...contract, integrations: {} };
  it('accepts the current contract', () => {
    expect(inspectHealth(current).state).toBe('compatible');
  });
  it.each([
    null, {}, { status: 'ok', integrations: {} },
    { ...current, schemaVersion: 1 }, { ...current, modelVersion: 'lab-v1' },
    { ...current, schemaVersion: String(contract.schemaVersion) },
    { ...current, integrations: null }, { ...current, status: 'starting' },
  ])('rejects stale or malformed health data: %j', health => {
    expect(inspectHealth(health).state).toBe('incompatible');
  });
  it('calls out schema rejection and never promises automatic local fallback', () => {
    expect(simulationError(422)).toContain('schema contract');
    expect(simulationError(500)).toContain('HTTP 500');
    expect(simulationError(422)).toContain('No browser result has been substituted');
  });
});
