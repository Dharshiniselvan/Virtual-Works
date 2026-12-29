import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import cytoscape, { type Core, type ElementDefinition, type StylesheetStyle } from "cytoscape";
import type {
  AffectedImpactSummary,
  OEGEdgeType,
  OEGExport,
  OEGNode,
  OEGNodeType,
} from "../types/kairos";
import {
  computeDownstreamPropagation,
  getNodeConnectionsAndEvidence,
} from "../utils/oegHelpers";

interface OegExplorerProps {
  oeg: OEGExport;
  impact: AffectedImpactSummary | null;
  selectedNodeId: string | null;
  highlightMachineId: string | null;
  compact?: boolean;
  onSelectNode: (node: OEGNode | null) => void;
  onNavigateTo3DMachine: (machineId: string | null, node: OEGNode | null) => void;
}

const NODE_TYPE_COLORS: Record<string, { bg: string; border: string; shape: string }> = {
  Machine: { bg: "#0f766e", border: "#2dd4bf", shape: "hexagon" },
  ProductionStage: { bg: "#1e3a5f", border: "#60a5fa", shape: "round-rectangle" },
  Job: { bg: "#065f46", border: "#34d399", shape: "rectangle" },
  Operation: { bg: "#164e63", border: "#22d3ee", shape: "round-tag" },
  FailureEvent: { bg: "#7f1d1d", border: "#ef4444", shape: "octagon" },
  CounterfactualSuppression: { bg: "#4c1d95", border: "#c084fc", shape: "diamond" },
  MaintenanceEvent: { bg: "#0c4a6e", border: "#38bdf8", shape: "barrel" },
  RepairEvent: { bg: "#134e4a", border: "#14b8a6", shape: "round-triangle" },
  MaterialShortage: { bg: "#78350f", border: "#f59e0b", shape: "diamond" },
  ProductionDelay: { bg: "#7c2d12", border: "#f97316", shape: "vee" },
  RiskSignal: { bg: "#3b0764", border: "#a78bfa", shape: "triangle" },
  SimulationEvent: { bg: "#1e293b", border: "#64748b", shape: "ellipse" },
  ScenarioEvaluation: { bg: "#1e1b4b", border: "#818cf8", shape: "star" },
};

const EDGE_STYLES: Record<string, { color: string; lineStyle: string; width: number }> = {
  PROPAGATED_TO: { color: "#f97316", lineStyle: "solid", width: 2.8 },
  CAUSED_BY: { color: "#e879f9", lineStyle: "dashed", width: 2.0 },
  INTERRUPTED: { color: "#ef4444", lineStyle: "solid", width: 2.6 },
  AFFECTED: { color: "#fb7185", lineStyle: "solid", width: 2.2 },
  DELAYED: { color: "#f59e0b", lineStyle: "solid", width: 2.2 },
  OCCURRED_ON: { color: "#38bdf8", lineStyle: "solid", width: 1.5 },
  EVALUATED_BY: { color: "#34d399", lineStyle: "dashed", width: 1.4 },
  ASSOCIATED_WITH: { color: "#64748b", lineStyle: "dotted", width: 1.2 },
};

type LayoutMode = "cose" | "breadthfirst" | "concentric";

function buildCytoscapeStyles(): StylesheetStyle[] {
  const styles: StylesheetStyle[] = [
    {
      selector: "node",
      style: {
        label: "data(shortLabel)",
        "font-size": 10,
        color: "#e2e8f0",
        "text-valign": "bottom",
        "text-halign": "center",
        "text-margin-y": 4,
        "text-background-color": "#0b0f14",
        "text-background-opacity": 0.85,
        "text-background-padding": "2px",
        "border-width": 2,
        width: 28,
        height: 28,
        "background-color": "#1e293b",
        "border-color": "#64748b",
      },
    },
    {
      selector: 'node[nodeType = "SimulationEvent"], node[nodeType = "RiskSignal"]',
      style: {
        width: 18,
        height: 18,
        "font-size": 8,
        "min-zoomed-font-size": 13,
      },
    },
    {
      selector: 'node[nodeType = "RiskSignal"]',
      style: {
        "border-style": "dashed",
      },
    },
    {
      selector: 'node[nodeType = "Machine"], node[nodeType = "ProductionStage"]',
      style: {
        width: 38,
        height: 38,
        "font-size": 11,
        "font-weight": "bold",
      },
    },
    {
      selector: "edge",
      style: {
        width: 1.4,
        "line-color": "#64748b",
        "target-arrow-color": "#64748b",
        "target-arrow-shape": "triangle",
        "curve-style": "bezier",
        "arrow-scale": 0.8,
        opacity: 0.78,
      },
    },
    {
      selector: "node.dimmed, edge.dimmed",
      style: {
        opacity: 0.14,
      },
    },
    {
      selector: "node.highlighted",
      style: {
        "border-width": 3.5,
        "border-color": "#38bdf8",
        "min-zoomed-font-size": 0,
        "z-index": 20,
      },
    },
    {
      selector: "node.propagation-node",
      style: {
        "border-width": 3.5,
        "border-color": "#f97316",
        "min-zoomed-font-size": 0,
        "z-index": 25,
      },
    },
    {
      selector: "edge.propagation-edge",
      style: {
        width: 3.4,
        "line-color": "#f97316",
        "target-arrow-color": "#f97316",
        opacity: 1,
        "z-index": 25,
      },
    },
    {
      selector: "node:selected",
      style: {
        "border-width": 4,
        "border-color": "#fde047",
        "min-zoomed-font-size": 0,
        "z-index": 30,
      },
    },
  ];

  for (const [ntype, spec] of Object.entries(NODE_TYPE_COLORS)) {
    styles.push({
      selector: `node[nodeType = "${ntype}"]`,
      style: {
        "background-color": spec.bg,
        "border-color": spec.border,
        shape: spec.shape as cytoscape.Css.NodeShape,
      },
    });
  }

  for (const [rel, spec] of Object.entries(EDGE_STYLES)) {
    styles.push({
      selector: `edge[relationship = "${rel}"]`,
      style: {
        "line-color": spec.color,
        "target-arrow-color": spec.color,
        "line-style": spec.lineStyle as cytoscape.Css.LineStyle,
        width: spec.width,
      },
    });
  }

  return styles;
}

function getShortNodeLabel(node: OEGNode): string {
  if (node.node_type === "Machine") {
    return String(node.attributes.machine_id ?? node.label);
  }
  if (node.node_type === "ProductionStage") {
    return `${String(node.attributes.stage_id ?? "")}: ${node.label}`;
  }
  if (node.node_type === "Job") {
    return String(node.attributes.job_id ?? node.label);
  }
  if (node.node_type === "Operation") {
    return String(node.attributes.operation_id ?? node.label);
  }
  if (node.node_type === "FailureEvent") {
    return `FAIL ${String(node.attributes.machine_id ?? "")} (${String(node.attributes.event_id ?? "")})`;
  }
  if (node.node_type === "MaterialShortage") {
    return `SHORTAGE ${String(node.attributes.stage_id ?? "")}`;
  }
  if (node.node_type === "ProductionDelay") {
    return `DELAY ${String(node.attributes.job_id ?? "")}`;
  }
  if (node.node_type === "RiskSignal") {
    const mid = String(node.attributes.machine_id ?? "");
    const step = String(node.attributes.time_step ?? "");
    return `RISK ${mid}@${step}h`;
  }
  if (node.node_type === "ScenarioEvaluation") {
    return oegShortScenario(node.label);
  }
  return node.label;
}

function oegShortScenario(label: string): string {
  return label.length > 26 ? `${label.slice(0, 24)}…` : label;
}

export function OegExplorer({
  oeg,
  impact,
  selectedNodeId,
  highlightMachineId,
  compact = false,
  onSelectNode,
  onNavigateTo3DMachine,
}: OegExplorerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);

  const availableNodeTypes = useMemo(() => {
    const counts = new Map<OEGNodeType, number>();
    for (const n of oeg.nodes) {
      counts.set(n.node_type, (counts.get(n.node_type) ?? 0) + 1);
    }
    return Array.from(counts.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [oeg]);

  const availableEdgeTypes = useMemo(() => {
    const counts = new Map<OEGEdgeType, number>();
    for (const e of oeg.edges) {
      counts.set(e.relationship, (counts.get(e.relationship) ?? 0) + 1);
    }
    return Array.from(counts.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [oeg]);

  const [enabledNodeTypes, setEnabledNodeTypes] = useState<Set<OEGNodeType>>(
    () => new Set(oeg.nodes.map((n) => n.node_type))
  );
  const [enabledEdgeTypes, setEnabledEdgeTypes] = useState<Set<OEGEdgeType>>(
    () => new Set(oeg.edges.map((e) => e.relationship))
  );
  const [searchQuery, setSearchQuery] = useState("");
  const [layoutMode, setLayoutMode] = useState<LayoutMode>("cose");
  const [highlightMode, setHighlightMode] = useState<"none" | "selected_downstream" | "all_propagation">("none");

  const nodeById = useMemo(
    () => new Map(oeg.nodes.map((n) => [n.node_id, n])),
    [oeg]
  );

  // Sync filters when oeg dataset changes
  useEffect(() => {
    setEnabledNodeTypes(new Set(oeg.nodes.map((n) => n.node_type)));
    setEnabledEdgeTypes(new Set(oeg.edges.map((e) => e.relationship)));
  }, [oeg]);

  const matchingSearchNodes = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [];
    return oeg.nodes
      .filter((n) => {
        if (n.node_id.toLowerCase().includes(q)) return true;
        if (n.label.toLowerCase().includes(q)) return true;
        for (const val of Object.values(n.attributes)) {
          if (typeof val === "string" && val.toLowerCase().includes(q)) return true;
        }
        return false;
      })
      .slice(0, 12);
  }, [oeg.nodes, searchQuery]);

  const filteredData = useMemo(() => {
    const nodes = oeg.nodes.filter((n) => enabledNodeTypes.has(n.node_type));
    const visibleNodeIds = new Set(nodes.map((n) => n.node_id));
    const edges = oeg.edges.filter(
      (e) =>
        enabledEdgeTypes.has(e.relationship) &&
        visibleNodeIds.has(e.source_id) &&
        visibleNodeIds.has(e.target_id)
    );
    return { nodes, edges };
  }, [oeg, enabledNodeTypes, enabledEdgeTypes]);

  const elements = useMemo<ElementDefinition[]>(() => {
    const nodeEls: ElementDefinition[] = filteredData.nodes.map((n) => ({
      data: {
        id: n.node_id,
        nodeType: n.node_type,
        tier: n.tier,
        provenance: n.provenance,
        shortLabel: getShortNodeLabel(n),
      },
    }));
    const edgeEls: ElementDefinition[] = filteredData.edges.map((e, idx) => ({
      data: {
        id: `edge_${idx}_${e.source_id}_${e.target_id}_${e.relationship}`,
        source: e.source_id,
        target: e.target_id,
        relationship: e.relationship,
        edgeKey: `${e.source_id}|${e.target_id}|${e.relationship}`,
      },
    }));
    return [...nodeEls, ...edgeEls];
  }, [filteredData]);

  const runLayout = useCallback((cy: Core, mode: LayoutMode) => {
    const layoutOptions =
      mode === "breadthfirst"
        ? {
            name: "breadthfirst",
            directed: true,
            spacingFactor: 1.35,
            padding: 28,
            animate: false,
          }
        : mode === "concentric"
          ? {
              name: "concentric",
              minNodeSpacing: 32,
              padding: 28,
              animate: false,
            }
          : {
              name: "cose",
              idealEdgeLength: 95,
              nodeRepulsion: 14000,
              nodeOverlap: 22,
              padding: 28,
              animate: false,
              randomize: false,
            };
    cy.layout(layoutOptions).run();
    cy.fit(undefined, 28);
  }, []);

  // Build / rebuild Cytoscape graph when filtered elements or layout change
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const cy = cytoscape({
      container,
      elements,
      style: buildCytoscapeStyles(),
      wheelSensitivity: 0.25,
      minZoom: 0.15,
      maxZoom: 3.5,
    });

    cyRef.current = cy;
    runLayout(cy, layoutMode);

    cy.on("tap", "node", (evt) => {
      const id = evt.target.id();
      const clicked = nodeById.get(id) ?? null;
      onSelectNode(clicked);
    });

    cy.on("tap", (evt) => {
      if (evt.target === cy) {
        onSelectNode(null);
      }
    });

    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [elements, layoutMode, nodeById, onSelectNode, runLayout]);

  // Apply selection & propagation highlights without destroying layout
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    cy.elements().removeClass("dimmed highlighted propagation-node propagation-edge");
    cy.nodes().unselect();

    if (highlightMode === "all_propagation") {
      const propNodeIds = new Set<string>();
      const propEdgeKeys = new Set<string>();
      if (impact) {
        for (const p of impact.propagation_paths) {
          for (const nid of p.node_path) propNodeIds.add(nid);
        }
      }
      for (const e of filteredData.edges) {
        if (
          ["PROPAGATED_TO", "INTERRUPTED", "AFFECTED", "DELAYED"].includes(
            e.relationship
          )
        ) {
          propEdgeKeys.add(`${e.source_id}|${e.target_id}|${e.relationship}`);
          propNodeIds.add(e.source_id);
          propNodeIds.add(e.target_id);
        }
      }
      if (propNodeIds.size > 0) {
        cy.elements().addClass("dimmed");
        cy.nodes().forEach((n) => {
          if (propNodeIds.has(n.id())) {
            n.removeClass("dimmed").addClass("propagation-node");
          }
        });
        cy.edges().forEach((e) => {
          if (propEdgeKeys.has(e.data("edgeKey"))) {
            e.removeClass("dimmed").addClass("propagation-edge");
          }
        });
      }
    } else if (highlightMode === "selected_downstream" && selectedNodeId) {
      const sub = computeDownstreamPropagation(oeg, selectedNodeId);
      cy.elements().addClass("dimmed");
      cy.nodes().forEach((n) => {
        if (sub.nodeIds.has(n.id())) {
          n.removeClass("dimmed").addClass("propagation-node");
        }
      });
      cy.edges().forEach((e) => {
        if (sub.edgeKeys.has(e.data("edgeKey"))) {
          e.removeClass("dimmed").addClass("propagation-edge");
        }
      });
    } else if (highlightMachineId && !selectedNodeId) {
      const mNid = `machine:${highlightMachineId}`;
      const match = cy.getElementById(mNid);
      if (match.nonempty()) {
        match.addClass("highlighted");
      }
    }

    if (selectedNodeId) {
      const sel = cy.getElementById(selectedNodeId);
      if (sel.nonempty()) {
        sel.select();
        sel.removeClass("dimmed").addClass("highlighted");
      }
    }
  }, [
    filteredData.edges,
    highlightMachineId,
    highlightMode,
    impact,
    oeg,
    selectedNodeId,
  ]);

  const selectedDetails = useMemo(
    () => (selectedNodeId ? getNodeConnectionsAndEvidence(oeg, selectedNodeId) : null),
    [oeg, selectedNodeId]
  );

  const selectedDownstream = useMemo(
    () =>
      selectedNodeId ? computeDownstreamPropagation(oeg, selectedNodeId) : null,
    [oeg, selectedNodeId]
  );

  const mappedMachineId = useMemo(() => {
    if (!selectedDetails) return null;
    const { node } = selectedDetails;
    if (node.node_type === "Machine") {
      return String(node.attributes.machine_id ?? node.node_id.replace(/^machine:/, ""));
    }
    const attrMid = node.attributes.machine_id;
    return typeof attrMid === "string" && attrMid.length > 0 ? attrMid : null;
  }, [selectedDetails]);

  const handleToggleNodeType = (ntype: OEGNodeType) => {
    setEnabledNodeTypes((prev) => {
      const next = new Set(prev);
      if (next.has(ntype)) next.delete(ntype);
      else next.add(ntype);
      return next;
    });
  };

  const handleToggleEdgeType = (etype: OEGEdgeType) => {
    setEnabledEdgeTypes((prev) => {
      const next = new Set(prev);
      if (next.has(etype)) next.delete(etype);
      else next.add(etype);
      return next;
    });
  };

  const applyDisruptionPreset = () => {
    setEnabledNodeTypes(
      new Set<OEGNodeType>([
        "Machine",
        "ProductionStage",
        "Job",
        "Operation",
        "FailureEvent",
        "CounterfactualSuppression",
        "MaintenanceEvent",
        "RepairEvent",
        "MaterialShortage",
        "ProductionDelay",
      ])
    );
    setEnabledEdgeTypes(new Set(oeg.edges.map((e) => e.relationship)));
  };

  const applyAllPreset = () => {
    setEnabledNodeTypes(new Set(oeg.nodes.map((n) => n.node_type)));
    setEnabledEdgeTypes(new Set(oeg.edges.map((e) => e.relationship)));
  };

  const focusNodeInGraph = (node: OEGNode) => {
    if (!enabledNodeTypes.has(node.node_type)) {
      setEnabledNodeTypes((prev) => new Set(prev).add(node.node_type));
    }
    onSelectNode(node);
    const cy = cyRef.current;
    if (cy) {
      const el = cy.getElementById(node.node_id);
      if (el.nonempty()) {
        cy.animate({ center: { eles: el }, zoom: 1.35 }, { duration: 220 });
      }
    }
  };

  const handleResetView = () => {
    setHighlightMode("none");
    const cy = cyRef.current;
    if (cy) {
      runLayout(cy, layoutMode);
    }
  };

  const handleZoom = (factor: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({
      level: cy.zoom() * factor,
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    });
  };

  return (
    <div className="explorer-layout">
      {/* Left Filter & Search Panel */}
      <aside className="side-panel" aria-label="OEG filters and search">
        <div className="panel-section">
          <h2 className="panel-heading">Search Entities &amp; Events</h2>
          <label htmlFor="oeg-search-input" className="skip-link">
            Search machine ID, job ID, operation ID, or event ID
          </label>
          <input
            id="oeg-search-input"
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="M15, JOB_002, EVT_000024..."
            style={{ width: "100%" }}
          />
          {searchQuery.trim() && (
            <div className="card-list" style={{ marginTop: 8 }}>
              {matchingSearchNodes.length === 0 ? (
                <div className="notice-box">No matching OEG nodes.</div>
              ) : (
                matchingSearchNodes.map((node) => (
                  <button
                    key={node.node_id}
                    type="button"
                    className="detail-card clickable"
                    onClick={() => focusNodeInGraph(node)}
                  >
                    <div className="mono">{node.node_id}</div>
                    <div style={{ color: "var(--text-secondary)", fontSize: "0.76rem" }}>
                      {node.node_type} · {node.label}
                    </div>
                  </button>
                ))
              )}
            </div>
          )}
        </div>

        <div className="panel-section">
          <h2 className="panel-heading">View Presets</h2>
          <div className="toolbar-group">
            <button type="button" onClick={applyDisruptionPreset}>
              Disruption Core
            </button>
            <button type="button" onClick={applyAllPreset}>
              All Nodes ({oeg.summary.node_count})
            </button>
          </div>
        </div>

        <div className="panel-section">
          <h2 className="panel-heading">Node Types</h2>
          <div className="filter-list">
            {availableNodeTypes.map(([ntype, count]) => (
              <div className="filter-row" key={ntype}>
                <label>
                  <input
                    type="checkbox"
                    checked={enabledNodeTypes.has(ntype)}
                    onChange={() => handleToggleNodeType(ntype)}
                  />
                  <span
                    className="dot"
                    style={{
                      backgroundColor: NODE_TYPE_COLORS[ntype]?.border ?? "#94a3b8",
                    }}
                    aria-hidden="true"
                  />
                  <span>{ntype}</span>
                </label>
                <span className="mono" style={{ color: "var(--text-secondary)" }}>
                  {count}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="panel-section">
          <h2 className="panel-heading">Relationship Types</h2>
          <div className="filter-list">
            {availableEdgeTypes.map(([etype, count]) => (
              <div className="filter-row" key={etype}>
                <label>
                  <input
                    type="checkbox"
                    checked={enabledEdgeTypes.has(etype)}
                    onChange={() => handleToggleEdgeType(etype)}
                  />
                  <span
                    className="dot"
                    style={{
                      backgroundColor: EDGE_STYLES[etype]?.color ?? "#94a3b8",
                    }}
                    aria-hidden="true"
                  />
                  <span>{etype}</span>
                </label>
                <span className="mono" style={{ color: "var(--text-secondary)" }}>
                  {count}
                </span>
              </div>
            ))}
          </div>
        </div>
      </aside>

      {/* Center Graph Canvas */}
      <section className="canvas-stage" aria-label="Operational Evidence Graph canvas">
        <div className="stage-toolbar">
          <div className="toolbar-group">
            <span className="badge">
              Nodes: {filteredData.nodes.length}/{oeg.summary.node_count}
            </span>
            <span className="badge">
              Edges: {filteredData.edges.length}/{oeg.summary.edge_count}
            </span>
            <span className="badge">Evidence: {oeg.summary.evidence_count}</span>
            <span className="badge badge-critical">
              Propagation edges: {oeg.summary.edge_type_counts.PROPAGATED_TO ?? 0}
            </span>
          </div>

          <div className="toolbar-group">
            <label htmlFor="oeg-layout-select" className="skip-link">
              Graph layout
            </label>
            <select
              id="oeg-layout-select"
              value={layoutMode}
              onChange={(e) => setLayoutMode(e.target.value as LayoutMode)}
              aria-label="Graph layout"
            >
              <option value="cose">Force Layout (cose)</option>
              <option value="breadthfirst">Hierarchical (breadthfirst)</option>
              <option value="concentric">Concentric</option>
            </select>

            <button
              type="button"
              className={highlightMode === "all_propagation" ? "btn-primary" : ""}
              onClick={() =>
                setHighlightMode((m) =>
                  m === "all_propagation" ? "none" : "all_propagation"
                )
              }
            >
              Highlight Propagation
            </button>
            <button type="button" onClick={() => handleZoom(1.25)} aria-label="Zoom in">
              +
            </button>
            <button type="button" onClick={() => handleZoom(0.8)} aria-label="Zoom out">
              −
            </button>
            <button type="button" onClick={handleResetView}>
              Reset View
            </button>
          </div>
        </div>

        <div
          ref={containerRef}
          className="cytoscape-container"
          style={compact ? { minHeight: 420 } : undefined}
        />

        <div className="legend-overlay" aria-label="Graph legend">
          <span>
            <span className="dot" style={{ backgroundColor: "#f97316" }} /> PROPAGATED_TO
            (causal chain)
          </span>
          <span>
            <span className="dot" style={{ backgroundColor: "#e879f9" }} /> CAUSED_BY
          </span>
          <span>
            <span className="dot" style={{ backgroundColor: "#a78bfa" }} /> RiskSignal
            (uncertain, non-causal)
          </span>
          <span>
            <span className="dot" style={{ backgroundColor: "#64748b" }} /> ASSOCIATED_WITH
            (dotted)
          </span>
        </div>
      </section>

      {/* Right Node, Relationship & Evidence Inspector */}
      <aside className="side-panel right" aria-label="Selected node and evidence details">
        {!selectedDetails ? (
          <div className="panel-section">
            <h2 className="panel-heading">Node &amp; Evidence Inspector</h2>
            <div className="notice-box">
              Select any node in the graph or search on the left to inspect its epistemic
              tier, provenance, incoming/outgoing edges, downstream propagation path, and
              supporting <span className="mono">EvidenceItem</span> records.
            </div>
          </div>
        ) : (
          <>
            <div className="panel-section">
              <h2 className="panel-heading">Selected Node</h2>
              <div style={{ fontWeight: 700, marginBottom: 6 }}>
                {selectedDetails.node.label}
              </div>
              <div className="toolbar-group" style={{ marginBottom: 10 }}>
                <span className="badge">{selectedDetails.node.node_type}</span>
                <span
                  className={`badge ${
                    selectedDetails.node.tier === "uncertain_explanation"
                      ? "badge-model"
                      : selectedDetails.node.tier === "observed_consequence"
                        ? "badge-warning"
                        : ""
                  }`}
                >
                  {selectedDetails.node.tier}
                </span>
                <span className="badge">{selectedDetails.node.provenance}</span>
              </div>

              <div className="toolbar-group" style={{ marginBottom: 10 }}>
                <button
                  type="button"
                  className={
                    highlightMode === "selected_downstream" ? "btn-primary" : ""
                  }
                  onClick={() =>
                    setHighlightMode((m) =>
                      m === "selected_downstream" ? "none" : "selected_downstream"
                    )
                  }
                >
                  {highlightMode === "selected_downstream"
                    ? "Showing Downstream Propagation"
                    : "Highlight Downstream Path"}
                </button>

                {mappedMachineId ? (
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() =>
                      onNavigateTo3DMachine(mappedMachineId, selectedDetails.node)
                    }
                  >
                    Highlight {mappedMachineId} in 3D →
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() =>
                      onNavigateTo3DMachine(null, selectedDetails.node)
                    }
                  >
                    Check 3D Mapping
                  </button>
                )}
              </div>

              {!mappedMachineId && (
                <div className="notice-box" style={{ marginBottom: 10 }}>
                  This {selectedDetails.node.node_type} node does not map to a single
                  physical 3D machine.
                </div>
              )}

              {selectedDownstream && selectedDownstream.edgeKeys.size > 0 && (
                <div className="notice-box warning" style={{ marginBottom: 10 }}>
                  Downstream impact links: {selectedDownstream.edgeKeys.size} edge(s)
                  {selectedDownstream.jobIds.size > 0
                    ? ` · Jobs: ${Array.from(selectedDownstream.jobIds).join(", ")}`
                    : ""}
                  {selectedDownstream.stageIds.size > 0
                    ? ` · Stages: ${Array.from(selectedDownstream.stageIds).join(", ")}`
                    : ""}
                </div>
              )}

              <div className="kv-grid">
                <div className="kv-key">Node ID</div>
                <div className="kv-val mono">{selectedDetails.node.node_id}</div>
                <div className="kv-key">Timestamp</div>
                <div className="kv-val mono">
                  {selectedDetails.node.timestamp ?? "N/A"}
                </div>
                {Object.entries(selectedDetails.node.attributes).map(([k, v]) => (
                  <div key={k} style={{ display: "contents" }}>
                    <div className="kv-key">{k}</div>
                    <div className="kv-val mono">
                      {typeof v === "object" && v !== null
                        ? JSON.stringify(v)
                        : String(v)}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="panel-section">
              <h2 className="panel-heading">
                Outgoing Relationships ({selectedDetails.outgoingEdges.length})
              </h2>
              <div className="card-list">
                {selectedDetails.outgoingEdges.length === 0 ? (
                  <div className="notice-box">No outgoing edges.</div>
                ) : (
                  selectedDetails.outgoingEdges.map((edge, idx) => {
                    const targetNode = nodeById.get(edge.target_id);
                    return (
                      <button
                        key={`${edge.target_id}_${edge.relationship}_${idx}`}
                        type="button"
                        className="detail-card clickable"
                        onClick={() => targetNode && focusNodeInGraph(targetNode)}
                      >
                        <div className="toolbar-group" style={{ marginBottom: 4 }}>
                          <span className="badge">{edge.relationship}</span>
                          <span className="badge">{edge.tier}</span>
                        </div>
                        <div className="mono">→ {edge.target_id}</div>
                        <div style={{ color: "var(--text-secondary)", marginTop: 3 }}>
                          {edge.rationale}
                        </div>
                        {edge.supporting_event_ids.length > 0 && (
                          <div className="mono" style={{ color: "var(--text-muted)", marginTop: 3 }}>
                            Events: {edge.supporting_event_ids.join(", ")}
                          </div>
                        )}
                      </button>
                    );
                  })
                )}
              </div>
            </div>

            <div className="panel-section">
              <h2 className="panel-heading">
                Incoming Relationships ({selectedDetails.incomingEdges.length})
              </h2>
              <div className="card-list">
                {selectedDetails.incomingEdges.length === 0 ? (
                  <div className="notice-box">No incoming edges.</div>
                ) : (
                  selectedDetails.incomingEdges.map((edge, idx) => {
                    const sourceNode = nodeById.get(edge.source_id);
                    return (
                      <button
                        key={`${edge.source_id}_${edge.relationship}_${idx}`}
                        type="button"
                        className="detail-card clickable"
                        onClick={() => sourceNode && focusNodeInGraph(sourceNode)}
                      >
                        <div className="toolbar-group" style={{ marginBottom: 4 }}>
                          <span className="badge">{edge.relationship}</span>
                          <span className="badge">{edge.provenance}</span>
                        </div>
                        <div className="mono">← {edge.source_id}</div>
                        <div style={{ color: "var(--text-secondary)", marginTop: 3 }}>
                          {edge.rationale}
                        </div>
                      </button>
                    );
                  })
                )}
              </div>
            </div>

            <div className="panel-section">
              <h2 className="panel-heading">
                Connected Evidence ({selectedDetails.evidenceItems.length})
              </h2>
              <div className="card-list">
                {selectedDetails.evidenceItems.map((ev) => (
                  <div key={ev.evidence_id} className="detail-card">
                    <div className="toolbar-group" style={{ marginBottom: 4 }}>
                      <span className="mono">{ev.evidence_id}</span>
                      <span className="badge">{ev.provenance}</span>
                      {ev.confidence !== null && (
                        <span className="badge badge-model">
                          conf: {ev.confidence.toFixed(4)}
                        </span>
                      )}
                    </div>
                    <div>
                      <strong>{ev.evidence_type}</strong> · {ev.source}
                    </div>
                    <div className="mono" style={{ color: "var(--text-secondary)" }}>
                      {ev.supporting_event} @ {ev.timestamp}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </>
        )}
      </aside>
    </div>
  );
}
