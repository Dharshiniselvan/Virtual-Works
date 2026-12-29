import { describe, expect, it } from "vitest";
import simJson from "../../../../examples/simulation_result.json";
import oegJson from "../../../../examples/oeg_export.json";
import type { OEGExport, SimulationResult } from "../../types/kairos";
import {
  reconstructBuffersAtHour,
  reconstructMachinesAtHour,
} from "../simulationReplay";
import {
  computeDownstreamPropagation,
  getNodeConnectionsAndEvidence,
} from "../oegHelpers";

const sim = simJson as unknown as SimulationResult;
const oeg = oegJson as unknown as OEGExport;

describe("SimulationResult deterministic 3D replay", () => {
  it("reconstructs planned maintenance on M15 at t=2h without suppressing failures", () => {
    const machinesAt2 = reconstructMachinesAtHour(sim, 2);
    const m15 = machinesAt2.find((m) => m.machineId === "M15")!;
    expect(m15.stateAtTime).toBe("MAINTENANCE");
    expect(m15.visualStatus).toBe("PLANNED_MAINTENANCE");
  });

  it("reconstructs unexpected downtime and missing risk observations honestly at t=6h", () => {
    const machinesAt6 = reconstructMachinesAtHour(sim, 6);
    const m15 = machinesAt6.find((m) => m.machineId === "M15")!;
    expect(["FAILED", "REPAIR"]).toContain(m15.stateAtTime);
    expect(m15.visualStatus).toBe("UNEXPECTED_DOWNTIME");
    expect(m15.missingRiskAtTime?.status).toBe("UNAVAILABLE_MISSING_FEATURE_ROW");
  });

  it("reconstructs buffer quantities accurately without exceeding capacity", () => {
    const buffersAt6 = reconstructBuffersAtHour(sim, 6);
    for (const buf of buffersAt6) {
      expect(buf.quantity).toBeGreaterThanOrEqual(0);
      expect(buf.quantity).toBeLessThanOrEqual(buf.capacity);
    }
  });
});

describe("OEG Explorer helpers", () => {
  it("loads exact node, edge, and evidence counts and resolves M15 connections", () => {
    expect(oeg.summary.node_count).toBe(190);
    expect(oeg.summary.edge_count).toBe(293);
    expect(oeg.summary.evidence_count).toBe(483);

    const m15Summary = getNodeConnectionsAndEvidence(oeg, "machine:M15");
    expect(m15Summary).not.toBeNull();
    expect(m15Summary!.incomingEdges.length).toBeGreaterThan(0);
    expect(m15Summary!.outgoingEdges.length).toBeGreaterThan(0);
    expect(m15Summary!.evidenceItems.length).toBeGreaterThan(0);
  });

  it("computes downstream propagation from FailureEvent EVT_000024 on M15", () => {
    const prop = computeDownstreamPropagation(oeg, "event:EVT_000024");
    expect(prop.edgeKeys.size).toBeGreaterThan(0);
    expect(prop.jobIds.has("JOB_002")).toBe(true);
    expect(prop.stageIds.has("STAGE_2")).toBe(true);
    expect(prop.stageIds.has("STAGE_3")).toBe(true);
  });
});
