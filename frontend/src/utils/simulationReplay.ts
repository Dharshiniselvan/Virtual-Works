import type {
  MachineConfig,
  MachineOutput,
  MachineState,
  MissingRiskObservation,
  RiskSignalSnapshot,
  SimulationEvent,
  SimulationResult,
} from "../types/kairos";

export type VisualStatusCategory =
  | "NORMAL"
  | "WARNING"
  | "CRITICAL"
  | "PLANNED_MAINTENANCE"
  | "UNEXPECTED_DOWNTIME"
  | "UNAVAILABLE";

export interface ReconstructedMachineSnapshot {
  machineId: string;
  stageId: string;
  config: MachineConfig | undefined;
  output: MachineOutput;
  stateAtTime: MachineState;
  visualStatus: VisualStatusCategory;
  activeJobId: string | null;
  activeOperationId: string | null;
  operationProgress: number | null;
  latestRiskSignal: RiskSignalSnapshot | null;
  missingRiskAtTime: MissingRiskObservation | null;
  activeRiskWarning: SimulationEvent | null;
  activeFailureEvent: SimulationEvent | null;
  activeMaintenanceEvent: SimulationEvent | null;
  affectedJobs: string[];
}

export interface ReconstructedBufferSnapshot {
  bufferId: string;
  fromStageId: string | null;
  toStageId: string;
  quantity: number;
  capacity: number;
  bufferFull: boolean;
  shortageActiveAtTime: boolean;
}

export interface ReconstructedFlowAtTime {
  activeStageTransitions: Array<{
    fromStageId: string;
    toStageId: string;
    eventId: string;
    jobId: string | null;
  }>;
  activeEventsAtStep: SimulationEvent[];
}

function parseNaiveTimestampMs(ts: string): number {
  return Date.parse(ts.replace(" ", "T") + "Z");
}

export function reconstructMachinesAtHour(
  sim: SimulationResult,
  hourStep: number
): ReconstructedMachineSnapshot[] {
  const startMs = parseNaiveTimestampMs(sim.scenario_metadata.start_time);
  const targetMs = startMs + hourStep * 3600 * 1000;

  const configByMachine = new Map<string, MachineConfig>();
  for (const mc of sim.production_config.machines) {
    configByMachine.set(mc.machine_id, mc);
  }

  // Group events up to targetMs
  const eventsUpToTarget = sim.events.filter((e) => e.time_step <= hourStep);

  return sim.machines.map((mOut) => {
    // 1. Reconstruct physical state from state_history <= targetMs
    let stateAtTime: MachineState = "IDLE";
    let activeJobId: string | null = null;
    let activeOperationId: string | null = null;

    for (const tr of mOut.state_history) {
      const trMs = parseNaiveTimestampMs(tr.timestamp);
      if (trMs <= targetMs) {
        stateAtTime = tr.to_state;
        activeJobId = tr.job_id;
        activeOperationId = tr.operation_id;
      } else {
        break;
      }
    }

    // 2. Reconstruct operation progress per 3D_VISUALIZATION_DATA_CONTRACT.md Section 3
    let operationProgress: number | null = null;
    const machineEvents = eventsUpToTarget.filter((e) => e.machine_id === mOut.machine_id);
    if (stateAtTime === "PROCESSING") {
      const startEv = [...machineEvents]
        .reverse()
        .find(
          (e) =>
            e.event_type === "OPERATION_START" || e.event_type === "OPERATION_RESUMED"
        );
      if (startEv) {
        const nom = Number(startEv.metadata.nominal_duration_hours ?? 0);
        const elapsedBefore = Number(startEv.metadata.elapsed_work_hours ?? 0);
        const startEvMs = parseNaiveTimestampMs(startEv.timestamp);
        const deltaH = Math.max(0, (targetMs - startEvMs) / (3600 * 1000));
        if (nom > 0) {
          operationProgress = Math.min(1, (elapsedBefore + deltaH) / nom);
        }
      }
    } else if (stateAtTime === "FAILED" || stateAtTime === "REPAIR") {
      const intrEv = [...machineEvents]
        .reverse()
        .find((e) => e.event_type === "OPERATION_INTERRUPTED");
      if (intrEv) {
        const nom = Number(intrEv.metadata.nominal_duration_hours ?? 0);
        const worked = Number(intrEv.metadata.worked_before_failure_hours ?? 0);
        if (nom > 0) {
          operationProgress = Math.min(1, worked / nom);
        }
      }
    }

    // 3. Risk signals & missing observations
    const missingRiskAtTime =
      sim.missing_risk_observations.find(
        (mr) => mr.machine_id === mOut.machine_id && mr.time_step === hourStep
      ) ?? null;

    const latestRiskSignal =
      [...sim.risk_signals_observed]
        .filter((rs) => rs.machine_id === mOut.machine_id && rs.time_step <= hourStep)
        .sort((a, b) => b.time_step - a.time_step)[0] ?? null;

    const activeRiskWarning =
      [...machineEvents]
        .reverse()
        .find(
          (e) =>
            e.event_type === "RISK_WARNING" &&
            hourStep - e.time_step <= 6
        ) ?? null;

    const activeFailureEvent =
      stateAtTime === "FAILED" || stateAtTime === "REPAIR"
        ? [...machineEvents]
            .reverse()
            .find((e) => e.event_type === "MACHINE_FAILURE") ?? null
        : null;

    const activeMaintenanceEvent =
      stateAtTime === "MAINTENANCE"
        ? [...machineEvents]
            .reverse()
            .find((e) => e.event_type === "MAINTENANCE_START") ?? null
        : null;

    // 4. Visual status category derived strictly from actual simulation & risk states
    let visualStatus: VisualStatusCategory = "NORMAL";
    if (stateAtTime === "FAILED" || stateAtTime === "REPAIR") {
      visualStatus = "UNEXPECTED_DOWNTIME";
    } else if (stateAtTime === "MAINTENANCE") {
      visualStatus = "PLANNED_MAINTENANCE";
    } else if (latestRiskSignal && latestRiskSignal.risk_score >= 0.8) {
      visualStatus = "CRITICAL";
    } else if (
      (latestRiskSignal && latestRiskSignal.risk_score >= 0.5) ||
      activeRiskWarning !== null
    ) {
      visualStatus = "WARNING";
    } else if (!latestRiskSignal && missingRiskAtTime) {
      visualStatus = "UNAVAILABLE";
    }

    // 5. Affected jobs associated with this machine's events or failures
    const jobSet = new Set<string>();
    for (const ev of sim.events) {
      if (ev.machine_id === mOut.machine_id && ev.job_id) {
        jobSet.add(ev.job_id);
      }
    }

    return {
      machineId: mOut.machine_id,
      stageId: mOut.stage_id,
      config: configByMachine.get(mOut.machine_id),
      output: mOut,
      stateAtTime,
      visualStatus,
      activeJobId,
      activeOperationId,
      operationProgress,
      latestRiskSignal,
      missingRiskAtTime,
      activeRiskWarning,
      activeFailureEvent,
      activeMaintenanceEvent,
      affectedJobs: Array.from(jobSet).sort(),
    };
  });
}

export function reconstructBuffersAtHour(
  sim: SimulationResult,
  hourStep: number
): ReconstructedBufferSnapshot[] {
  const eventsUpToTarget = sim.events.filter((e) => e.time_step <= hourStep);

  return sim.production_config.buffers.map((buf) => {
    let quantity = buf.initial_quantity;
    let bufferFull = quantity >= buf.capacity;

    for (const ev of eventsUpToTarget) {
      if (
        ev.event_type === "BUFFER_CHANGE" &&
        ev.metadata.buffer_id === buf.buffer_id
      ) {
        if (typeof ev.metadata.quantity === "number") {
          quantity = ev.metadata.quantity;
        }
        bufferFull = Boolean(ev.metadata.buffer_full) || quantity >= buf.capacity;
      }
    }

    const shortageActiveAtTime = eventsUpToTarget.some(
      (ev) =>
        ev.event_type === "MATERIAL_SHORTAGE" &&
        ev.stage_id === buf.to_stage_id &&
        ev.time_step === hourStep
    );

    return {
      bufferId: buf.buffer_id,
      fromStageId: buf.from_stage_id,
      toStageId: buf.to_stage_id,
      quantity,
      capacity: buf.capacity,
      bufferFull,
      shortageActiveAtTime,
    };
  });
}

export function reconstructFlowAtHour(
  sim: SimulationResult,
  hourStep: number
): ReconstructedFlowAtTime {
  const activeEventsAtStep = sim.events.filter((e) => e.time_step === hourStep);
  const stageOrder = [...sim.production_config.stages].sort(
    (a, b) => a.sequence_order - b.sequence_order
  );
  const stageIndexById = new Map<string, number>();
  stageOrder.forEach((s, i) => stageIndexById.set(s.stage_id, i));

  const activeStageTransitions: ReconstructedFlowAtTime["activeStageTransitions"] = [];

  for (const ev of activeEventsAtStep) {
    if (
      (ev.event_type === "JOB_MOVEMENT" || ev.event_type === "MATERIAL_MOVEMENT") &&
      ev.stage_id
    ) {
      const idx = stageIndexById.get(ev.stage_id);
      if (idx !== undefined && idx > 0) {
        activeStageTransitions.push({
          fromStageId: stageOrder[idx - 1].stage_id,
          toStageId: ev.stage_id,
          eventId: ev.event_id,
          jobId: ev.job_id,
        });
      }
    }
  }

  return { activeStageTransitions, activeEventsAtStep };
}
