import type {
  AffectedImpactSummary,
  EvidenceItem,
  OEGEdge,
  OEGExport,
  OEGNode,
} from "../types/kairos";

export interface OEGNodeConnectionSummary {
  node: OEGNode;
  incomingEdges: OEGEdge[];
  outgoingEdges: OEGEdge[];
  evidenceItems: EvidenceItem[];
}

export function getNodeConnectionsAndEvidence(
  oeg: OEGExport,
  nodeId: string
): OEGNodeConnectionSummary | null {
  const node = oeg.nodes.find((n) => n.node_id === nodeId);
  if (!node) return null;

  const incomingEdges = oeg.edges.filter((e) => e.target_id === nodeId);
  const outgoingEdges = oeg.edges.filter((e) => e.source_id === nodeId);

  const evidenceMap = new Map<string, EvidenceItem>();
  for (const item of oeg.evidence_items) {
    evidenceMap.set(item.evidence_id, item);
  }

  const wantedIds = new Set<string>(node.evidence_ids);
  for (const e of incomingEdges) {
    for (const id of e.evidence_ids) wantedIds.add(id);
  }
  for (const e of outgoingEdges) {
    for (const id of e.evidence_ids) wantedIds.add(id);
  }

  const evidenceItems = Array.from(wantedIds)
    .map((id) => evidenceMap.get(id))
    .filter((item): item is EvidenceItem => Boolean(item));

  return {
    node,
    incomingEdges,
    outgoingEdges,
    evidenceItems,
  };
}

/**
 * Compute downstream propagation subgraph from any node along actual impact edges
 * (`PROPAGATED_TO`, `INTERRUPTED`, `AFFECTED`, `DELAYED`, `OCCURRED_ON`).
 */
export function computeDownstreamPropagation(
  oeg: OEGExport,
  startNodeId: string
): {
  nodeIds: Set<string>;
  edgeKeys: Set<string>;
  machineIds: Set<string>;
  stageIds: Set<string>;
  jobIds: Set<string>;
} {
  const IMPACT_RELS = new Set([
    "PROPAGATED_TO",
    "INTERRUPTED",
    "AFFECTED",
    "DELAYED",
    "OCCURRED_ON",
  ]);
  const nodeById = new Map(oeg.nodes.map((n) => [n.node_id, n]));
  const nodeIds = new Set<string>([startNodeId]);
  const edgeKeys = new Set<string>();
  const machineIds = new Set<string>();
  const stageIds = new Set<string>();
  const jobIds = new Set<string>();

  const queue: string[] = [startNodeId];
  const visited = new Set<string>([startNodeId]);

  const recordEntity = (nid: string) => {
    const n = nodeById.get(nid);
    if (!n) return;
    const mid = n.attributes.machine_id;
    const sid = n.attributes.stage_id;
    const jid = n.attributes.job_id;
    if (typeof mid === "string") machineIds.add(mid);
    if (typeof sid === "string") stageIds.add(sid);
    if (typeof jid === "string") jobIds.add(jid);
  };

  recordEntity(startNodeId);

  while (queue.length > 0) {
    const cur = queue.shift()!;
    for (const edge of oeg.edges) {
      if (edge.source_id !== cur || !IMPACT_RELS.has(edge.relationship)) {
        continue;
      }
      edgeKeys.add(`${edge.source_id}|${edge.target_id}|${edge.relationship}`);
      nodeIds.add(edge.target_id);
      recordEntity(edge.target_id);

      const targetNode = nodeById.get(edge.target_id);
      if (
        targetNode &&
        !visited.has(edge.target_id) &&
        [
          "FailureEvent",
          "MaterialShortage",
          "ProductionDelay",
          "SimulationEvent",
          "Operation",
        ].includes(targetNode.node_type)
      ) {
        visited.add(edge.target_id);
        queue.push(edge.target_id);
      }
    }
  }

  return { nodeIds, edgeKeys, machineIds, stageIds, jobIds };
}

export function findImpactPathsForMachine(
  impact: AffectedImpactSummary | null,
  machineId: string | null
): {
  disruptionIds: Set<string>;
  downstreamMachines: Set<string>;
  downstreamStages: Set<string>;
  downstreamJobs: Set<string>;
  pathNodeIds: Set<string>;
} {
  const disruptionIds = new Set<string>();
  const downstreamMachines = new Set<string>();
  const downstreamStages = new Set<string>();
  const downstreamJobs = new Set<string>();
  const pathNodeIds = new Set<string>();

  if (!impact || !machineId) {
    return {
      disruptionIds,
      downstreamMachines,
      downstreamStages,
      downstreamJobs,
      pathNodeIds,
    };
  }

  const targetMachineNode = `machine:${machineId}`;
  const matchingRoots = new Set<string>();

  for (const p of impact.propagation_paths) {
    if (p.node_path.includes(targetMachineNode)) {
      matchingRoots.add(p.source_node_id);
    }
  }

  for (const p of impact.propagation_paths) {
    if (!matchingRoots.has(p.source_node_id)) continue;
    disruptionIds.add(p.source_node_id);
    for (const nid of p.node_path) {
      pathNodeIds.add(nid);
      if (nid.startsWith("machine:")) downstreamMachines.add(nid.slice(8));
      if (nid.startsWith("stage:")) downstreamStages.add(nid.slice(6));
      if (nid.startsWith("job:")) downstreamJobs.add(nid.slice(4));
    }
  }

  return {
    disruptionIds,
    downstreamMachines,
    downstreamStages,
    downstreamJobs,
    pathNodeIds,
  };
}
