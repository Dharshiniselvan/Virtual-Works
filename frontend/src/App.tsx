import { useCallback, useEffect, useState } from "react";
import {
  fetchImpactSummary,
  fetchOegExport,
  fetchScenarios,
  fetchSimulationResult,
} from "./api/client";
import { Factory3D } from "./components/Factory3D";
import { OegExplorer } from "./components/OegExplorer";
import { OverviewPanel } from "./components/OverviewPanel";
import { ScenarioInfoPanel } from "./components/ScenarioInfoPanel";
import type {
  AffectedImpactSummary,
  OEGExport,
  OEGNode,
  ScenarioListItem,
  SimulationResult,
} from "./types/kairos";

type NavTab = "overview" | "3d" | "oeg" | "split" | "scenario";

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("overview");
  const [scenarios, setScenarios] = useState<ScenarioListItem[]>([]);
  const [selectedScenarioId, setSelectedScenarioId] = useState<string>("");
  const [simulation, setSimulation] = useState<SimulationResult | null>(null);
  const [oeg, setOeg] = useState<OEGExport | null>(null);
  const [impact, setImpact] = useState<AffectedImpactSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Shared cross-visualization selection state
  const [selectedMachineId, setSelectedMachineId] = useState<string | null>(null);
  const [selectedOegNodeId, setSelectedOegNodeId] = useState<string | null>(null);
  const [selectionNotice, setSelectionNotice] = useState<{
    text: string;
    isWarning: boolean;
  } | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchScenarios()
      .then((list) => {
        if (!active) return;
        setScenarios(list);
        if (list.length > 0) {
          setSelectedScenarioId(list[0].scenario_id);
        } else {
          setLoading(false);
          setError("No exported simulation scenarios found from /api/scenarios.");
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        setLoading(false);
        setError(err instanceof Error ? err.message : "Failed to load scenarios.");
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!selectedScenarioId) return;
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all([
      fetchSimulationResult(selectedScenarioId),
      fetchOegExport(selectedScenarioId).catch(() => null),
      fetchImpactSummary(selectedScenarioId).catch(() => null),
    ])
      .then(([simData, oegData, impactData]) => {
        if (!active) return;
        setSimulation(simData);
        setOeg(oegData);
        setImpact(impactData);
        setSelectedMachineId(null);
        setSelectedOegNodeId(null);
        setSelectionNotice(null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load scenario data.");
        setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedScenarioId]);

  const handleSelectMachineFrom3D = useCallback(
    (machineId: string | null) => {
      setSelectedMachineId(machineId);
      if (!machineId) {
        setSelectedOegNodeId(null);
        setSelectionNotice(null);
        return;
      }
      if (!oeg) {
        setSelectedOegNodeId(null);
        setSelectionNotice({
          text: `Selected 3D machine ${machineId}; OEG export is unavailable for this scenario.`,
          isWarning: true,
        });
        return;
      }
      const candidateNodeId = `machine:${machineId}`;
      const match = oeg.nodes.find((n) => n.node_id === candidateNodeId);
      if (match) {
        setSelectedOegNodeId(match.node_id);
        setSelectionNotice({
          text: `Synchronized: 3D machine ${machineId} ↔ OEG node ${match.node_id}`,
          isWarning: false,
        });
      } else {
        setSelectedOegNodeId(null);
        setSelectionNotice({
          text: `Selected 3D machine ${machineId}, but no matching OEG node (${candidateNodeId}) exists.`,
          isWarning: true,
        });
      }
    },
    [oeg]
  );

  const handleNavigateToOegMachine = useCallback(
    (machineId: string) => {
      handleSelectMachineFrom3D(machineId);
      setActiveTab("oeg");
    },
    [handleSelectMachineFrom3D]
  );

  const handleSelectNodeFromOeg = useCallback(
    (node: OEGNode | null) => {
      if (!node) {
        setSelectedOegNodeId(null);
        setSelectedMachineId(null);
        setSelectionNotice(null);
        return;
      }
      setSelectedOegNodeId(node.node_id);

      const rawMid =
        node.node_type === "Machine"
          ? String(node.attributes.machine_id ?? node.node_id.replace(/^machine:/, ""))
          : typeof node.attributes.machine_id === "string"
            ? node.attributes.machine_id
            : null;

      if (!rawMid || !simulation) {
        setSelectedMachineId(null);
        setSelectionNotice({
          text: `Selected OEG ${node.node_type} (${node.node_id}): no single matching 3D machine.`,
          isWarning: false,
        });
        return;
      }

      const machineExists = simulation.machines.some(
        (m) => m.machine_id === rawMid
      );
      if (machineExists) {
        setSelectedMachineId(rawMid);
        setSelectionNotice({
          text: `Synchronized: OEG ${node.node_id} ↔ 3D machine ${rawMid}`,
          isWarning: false,
        });
      } else {
        setSelectedMachineId(null);
        setSelectionNotice({
          text: `OEG node ${node.node_id} references machine ${rawMid}, which is not present in SimulationResult.`,
          isWarning: true,
        });
      }
    },
    [simulation]
  );

  const handleNavigateTo3DMachine = useCallback(
    (machineId: string | null, node: OEGNode | null) => {
      if (!machineId || !simulation) {
        setSelectedMachineId(null);
        setSelectionNotice({
          text: node
            ? `No 3D machine representation exists for ${node.node_type} (${node.node_id}).`
            : "No 3D machine mapping available.",
          isWarning: true,
        });
        return;
      }
      const exists = simulation.machines.some((m) => m.machine_id === machineId);
      if (!exists) {
        setSelectedMachineId(null);
        setSelectionNotice({
          text: `Machine ${machineId} was not found in SimulationResult.machines.`,
          isWarning: true,
        });
        return;
      }
      setSelectedMachineId(machineId);
      setSelectionNotice({
        text: `Focused 3D machine ${machineId} from OEG node ${node?.node_id ?? ""}`,
        isWarning: false,
      });
      setActiveTab("3d");
    },
    [simulation]
  );

  const clearSelection = () => {
    setSelectedMachineId(null);
    setSelectedOegNodeId(null);
    setSelectionNotice(null);
  };

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      <header className="app-header">
        <div className="brand-block">
          <h1>KAIROS 2027</h1>
          <span className="brand-subtitle">
            OEG Explorer &amp; 3D Factory Visualization
          </span>
        </div>

        <nav className="nav-tabs" aria-label="Primary sections">
          {(
            [
              { id: "overview", label: "Overview" },
              { id: "3d", label: "3D Factory" },
              { id: "oeg", label: "Evidence Graph" },
              { id: "split", label: "Connected (3D + OEG)" },
              { id: "scenario", label: "Scenario Information" },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              className="nav-tab"
              aria-current={activeTab === tab.id ? "page" : undefined}
              aria-selected={activeTab === tab.id}
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </nav>

        <div className="scenario-strip">
          {scenarios.length > 0 && (
            <select
              aria-label="Active scenario"
              value={selectedScenarioId}
              onChange={(e) => setSelectedScenarioId(e.target.value)}
            >
              {scenarios.map((sc) => (
                <option key={sc.scenario_id} value={sc.scenario_id}>
                  {sc.scenario_id} ({sc.strategy_name})
                </option>
              ))}
            </select>
          )}
          {simulation && (
            <span className="badge badge-normal">
              {simulation.scenario_metadata.execution_status}
            </span>
          )}
        </div>
      </header>

      {selectionNotice && (
        <div
          className={`selection-banner ${selectionNotice.isWarning ? "is-warning" : ""}`}
          role="status"
          aria-live="polite"
        >
          <span>{selectionNotice.text}</span>
          <div className="toolbar-group">
            {selectedMachineId && activeTab !== "3d" && activeTab !== "split" && (
              <button type="button" onClick={() => setActiveTab("3d")}>
                View in 3D Factory
              </button>
            )}
            {selectedOegNodeId && activeTab !== "oeg" && activeTab !== "split" && (
              <button type="button" onClick={() => setActiveTab("oeg")}>
                View in Evidence Graph
              </button>
            )}
            <button type="button" onClick={clearSelection}>
              Clear Selection
            </button>
          </div>
        </div>
      )}

      <main id="main-content" className="main-workspace" tabIndex={-1}>
        {loading ? (
          <div style={{ padding: 24 }}>
            <div className="notice-box">
              Loading simulation and Operational Evidence Graph exports from FastAPI...
            </div>
          </div>
        ) : error ? (
          <div style={{ padding: 24 }}>
            <div className="notice-box warning">
              <strong>Failed to load backend data:</strong> {error}
            </div>
          </div>
        ) : !simulation ? (
          <div style={{ padding: 24 }}>
            <div className="notice-box warning">No SimulationResult available.</div>
          </div>
        ) : activeTab === "overview" ? (
          <OverviewPanel
            simulation={simulation}
            oeg={oeg}
            impact={impact}
            onSelectMachine={(mid) => handleSelectMachineFrom3D(mid)}
            onOpenTab={(tab) => setActiveTab(tab)}
          />
        ) : activeTab === "3d" ? (
          <Factory3D
            simulation={simulation}
            oeg={oeg}
            impact={impact}
            selectedMachineId={selectedMachineId}
            onSelectMachine={handleSelectMachineFrom3D}
            onNavigateToOegMachine={handleNavigateToOegMachine}
          />
        ) : activeTab === "oeg" ? (
          oeg ? (
            <OegExplorer
              oeg={oeg}
              impact={impact}
              selectedNodeId={selectedOegNodeId}
              highlightMachineId={selectedMachineId}
              onSelectNode={handleSelectNodeFromOeg}
              onNavigateTo3DMachine={handleNavigateTo3DMachine}
            />
          ) : (
            <div style={{ padding: 24 }}>
              <div className="notice-box warning">
                OEGExport JSON is unavailable for this scenario.
              </div>
            </div>
          )
        ) : activeTab === "split" ? (
          <div className="split-layout">
            <Factory3D
              simulation={simulation}
              oeg={oeg}
              impact={impact}
              selectedMachineId={selectedMachineId}
              compact
              onSelectMachine={handleSelectMachineFrom3D}
              onNavigateToOegMachine={handleNavigateToOegMachine}
            />
            {oeg ? (
              <OegExplorer
                oeg={oeg}
                impact={impact}
                selectedNodeId={selectedOegNodeId}
                highlightMachineId={selectedMachineId}
                compact
                onSelectNode={handleSelectNodeFromOeg}
                onNavigateTo3DMachine={handleNavigateTo3DMachine}
              />
            ) : (
              <div style={{ padding: 24 }}>
                <div className="notice-box warning">
                  OEGExport JSON is unavailable for this scenario.
                </div>
              </div>
            )}
          </div>
        ) : (
          <ScenarioInfoPanel simulation={simulation} oeg={oeg} />
        )}
      </main>
    </div>
  );
}

export default App;
