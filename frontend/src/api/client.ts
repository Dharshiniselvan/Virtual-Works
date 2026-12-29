import type {
  AffectedImpactSummary,
  OEGExport,
  ScenarioListItem,
  SimulationResult,
} from "../types/kairos";

const API_BASE = "/api";

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetch(url, {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // Ignore parse failure on error body
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export function fetchScenarios(): Promise<ScenarioListItem[]> {
  return fetchJson<ScenarioListItem[]>(`${API_BASE}/scenarios`);
}

export function fetchSimulationResult(scenarioId: string): Promise<SimulationResult> {
  return fetchJson<SimulationResult>(
    `${API_BASE}/scenarios/${encodeURIComponent(scenarioId)}/simulation`
  );
}

export function fetchOegExport(scenarioId: string): Promise<OEGExport> {
  return fetchJson<OEGExport>(
    `${API_BASE}/scenarios/${encodeURIComponent(scenarioId)}/oeg`
  );
}

export function fetchImpactSummary(scenarioId: string): Promise<AffectedImpactSummary> {
  return fetchJson<AffectedImpactSummary>(
    `${API_BASE}/scenarios/${encodeURIComponent(scenarioId)}/impact`
  );
}
