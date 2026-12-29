import { Component, type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Html, Line, OrbitControls } from "@react-three/drei";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { Mesh } from "three";
import type {
  AffectedImpactSummary,
  OEGExport,
  SimulationResult,
} from "../types/kairos";
import {
  reconstructBuffersAtHour,
  reconstructFlowAtHour,
  reconstructMachinesAtHour,
  type ReconstructedBufferSnapshot,
  type ReconstructedMachineSnapshot,
  type VisualStatusCategory,
} from "../utils/simulationReplay";
import { findImpactPathsForMachine } from "../utils/oegHelpers";

interface Factory3DProps {
  simulation: SimulationResult;
  oeg: OEGExport | null;
  impact: AffectedImpactSummary | null;
  selectedMachineId: string | null;
  compact?: boolean;
  onSelectMachine: (machineId: string | null) => void;
  onNavigateToOegMachine: (machineId: string) => void;
}

const STATUS_META: Record<
  VisualStatusCategory,
  { color: string; badgeClass: string; label: string }
> = {
  NORMAL: { color: "#10b981", badgeClass: "badge-normal", label: "Normal" },
  WARNING: { color: "#f59e0b", badgeClass: "badge-warning", label: "Warning" },
  CRITICAL: { color: "#f97316", badgeClass: "badge-critical", label: "Critical Risk" },
  PLANNED_MAINTENANCE: {
    color: "#38bdf8",
    badgeClass: "badge-maintenance",
    label: "Planned Maintenance",
  },
  UNEXPECTED_DOWNTIME: {
    color: "#ef4444",
    badgeClass: "badge-failure",
    label: "Unexpected Downtime",
  },
  UNAVAILABLE: {
    color: "#6b7280",
    badgeClass: "badge-unavailable",
    label: "Risk Unavailable",
  },
};

class CanvasErrorBoundary extends Component<
  { children: ReactNode },
  { errorMessage: string | null }
> {
  state: { errorMessage: string | null } = { errorMessage: null };

  static getDerivedStateFromError(error: Error) {
    return { errorMessage: error.message };
  }

  render() {
    if (this.state.errorMessage) {
      return (
        <div className="notice-box warning" style={{ margin: 16 }}>
          3D WebGL renderer unavailable in this browser context ({this.state.errorMessage}).
          Machine inspection and timeline controls remain available in the inspector panel.
        </div>
      );
    }
    return this.props.children;
  }
}

function MachineMesh({
  snapshot,
  isSelected,
  isPropagationTarget,
  isPropagationOrigin,
  onSelect,
}: {
  snapshot: ReconstructedMachineSnapshot;
  isSelected: boolean;
  isPropagationTarget: boolean;
  isPropagationOrigin: boolean;
  onSelect: (machineId: string) => void;
}) {
  const pos = snapshot.config?.position_3d ?? snapshot.output.position_3d ?? {
    x: 0,
    y: 0,
    z: 0,
  };
  const scenePos: [number, number, number] = [pos.x, pos.z, pos.y];

  const baseColor =
    snapshot.visualStatus === "NORMAL" && snapshot.stateAtTime === "IDLE"
      ? "#475569"
      : STATUS_META[snapshot.visualStatus].color;

  const beaconRef = useRef<Mesh>(null);
  useFrame(({ clock }) => {
    if (!beaconRef.current) return;
    if (
      snapshot.visualStatus === "UNEXPECTED_DOWNTIME" ||
      snapshot.visualStatus === "CRITICAL"
    ) {
      const pulse = 1 + Math.sin(clock.getElapsedTime() * 4) * 0.16;
      beaconRef.current.scale.setScalar(pulse);
    } else {
      beaconRef.current.scale.setScalar(1);
    }
  });

  return (
    <group position={scenePos}>
      {/* Selection or Propagation Floor Ring */}
      {(isSelected || isPropagationTarget || isPropagationOrigin) && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.03, 0]}>
          <ringGeometry args={[1.25, 1.5, 32]} />
          <meshBasicMaterial
            color={
              isSelected
                ? "#fde047"
                : isPropagationOrigin
                  ? "#ef4444"
                  : "#f97316"
            }
          />
        </mesh>
      )}

      {/* Machine Pedestal */}
      <mesh position={[0, 0.2, 0]} castShadow receiveShadow>
        <boxGeometry args={[2.1, 0.4, 1.8]} />
        <meshStandardMaterial color="#1f2937" roughness={0.6} metalness={0.3} />
      </mesh>

      {/* Main Chassis (clickable) */}
      <mesh
        position={[0, 0.9, 0]}
        castShadow
        receiveShadow
        onClick={(e) => {
          e.stopPropagation();
          onSelect(snapshot.machineId);
        }}
      >
        <boxGeometry args={[1.7, 1.0, 1.4]} />
        <meshStandardMaterial
          color={baseColor}
          roughness={0.4}
          metalness={0.25}
          emissive={isSelected ? "#fde047" : baseColor}
          emissiveIntensity={isSelected ? 0.28 : 0.12}
        />
      </mesh>

      {/* Status Beacon */}
      <mesh ref={beaconRef} position={[0.6, 1.65, 0.45]}>
        <cylinderGeometry args={[0.16, 0.16, 0.38, 16]} />
        <meshStandardMaterial
          color={baseColor}
          emissive={baseColor}
          emissiveIntensity={0.65}
        />
      </mesh>

      {/* Operation Progress Bar if active/interrupted */}
      {snapshot.operationProgress !== null && (
        <group position={[0, 1.55, -0.45]}>
          <mesh>
            <boxGeometry args={[1.4, 0.14, 0.14]} />
            <meshStandardMaterial color="#0f172a" />
          </mesh>
          <mesh
            position={[
              -0.7 + Math.max(0.05, snapshot.operationProgress) * 0.7,
              0,
              0.01,
            ]}
          >
            <boxGeometry
              args={[Math.max(0.08, snapshot.operationProgress * 1.38), 0.12, 0.15]}
            />
            <meshStandardMaterial color="#22d3ee" emissive="#22d3ee" emissiveIntensity={0.35} />
          </mesh>
        </group>
      )}

      {/* HTML Label (no external font fetches) */}
      <Html position={[0, 2.25, 0]} center distanceFactor={16}>
        <button
          type="button"
          onClick={() => onSelect(snapshot.machineId)}
          style={{
            padding: "2px 7px",
            minHeight: 22,
            fontSize: "11px",
            fontFamily: "var(--font-mono)",
            fontWeight: 700,
            background: isSelected ? "#0c4a6e" : "rgba(11, 15, 20, 0.9)",
            border: `1px solid ${isSelected ? "#fde047" : baseColor}`,
            borderRadius: "4px",
            color: "#edf2f7",
            whiteSpace: "nowrap",
          }}
        >
          {snapshot.machineId} · {snapshot.stateAtTime}
        </button>
      </Html>
    </group>
  );
}

function BufferUnit({
  buffer,
  position,
}: {
  buffer: ReconstructedBufferSnapshot;
  position: [number, number, number];
}) {
  const ratio =
    buffer.capacity > 0 ? Math.min(1, buffer.quantity / buffer.capacity) : 0;
  const fillColor = buffer.shortageActiveAtTime
    ? "#ef4444"
    : buffer.bufferFull
      ? "#f59e0b"
      : "#38bdf8";

  return (
    <group position={position}>
      <mesh position={[0, 0.35, 0]}>
        <boxGeometry args={[1.3, 0.7, 1.3]} />
        <meshStandardMaterial
          color="#111827"
          transparent
          opacity={0.75}
          roughness={0.5}
        />
      </mesh>
      <mesh position={[0, 0.05 + ratio * 0.3, 0]}>
        <boxGeometry args={[1.05, Math.max(0.06, ratio * 0.6), 1.05]} />
        <meshStandardMaterial color={fillColor} emissive={fillColor} emissiveIntensity={0.25} />
      </mesh>
      <Html position={[0, 1.15, 0]} center distanceFactor={18}>
        <div
          style={{
            padding: "2px 6px",
            background: "rgba(17, 22, 29, 0.9)",
            border: `1px solid ${fillColor}`,
            borderRadius: "4px",
            fontSize: "10px",
            fontFamily: "var(--font-mono)",
            color: "#cbd5e1",
            whiteSpace: "nowrap",
          }}
        >
          {buffer.bufferId}: {buffer.quantity}/{buffer.capacity}
          {buffer.shortageActiveAtTime ? " (SHORTAGE)" : ""}
        </div>
      </Html>
    </group>
  );
}

function ActiveFlowPulse({
  from,
  to,
}: {
  from: [number, number, number];
  to: [number, number, number];
}) {
  const pulseRef = useRef<Mesh>(null);
  useFrame(({ clock }) => {
    if (!pulseRef.current) return;
    const t = (clock.getElapsedTime() * 0.7) % 1;
    pulseRef.current.position.set(
      from[0] + (to[0] - from[0]) * t,
      0.35,
      from[2] + (to[2] - from[2]) * t
    );
  });

  return (
    <mesh ref={pulseRef}>
      <sphereGeometry args={[0.22, 12, 12]} />
      <meshStandardMaterial color="#22d3ee" emissive="#22d3ee" emissiveIntensity={0.8} />
    </mesh>
  );
}

function FactoryScene({
  simulation,
  machinesAtHour,
  buffersAtHour,
  activeStageTransitions,
  selectedMachineId,
  propagationHighlight,
  controlsRef,
  onSelectMachine,
}: {
  simulation: SimulationResult;
  machinesAtHour: ReconstructedMachineSnapshot[];
  buffersAtHour: ReconstructedBufferSnapshot[];
  activeStageTransitions: Array<{ fromStageId: string; toStageId: string }>;
  selectedMachineId: string | null;
  propagationHighlight: {
    downstreamMachines: Set<string>;
    downstreamStages: Set<string>;
  };
  controlsRef: React.RefObject<OrbitControlsImpl | null>;
  onSelectMachine: (machineId: string | null) => void;
}) {
  const orderedStages = useMemo(
    () =>
      [...simulation.production_config.stages].sort(
        (a, b) => a.sequence_order - b.sequence_order
      ),
    [simulation.production_config.stages]
  );

  const stageCenters = useMemo(() => {
    const map = new Map<string, [number, number, number]>();
    orderedStages.forEach((st, idx) => {
      const p = st.position_3d ?? { x: idx * 10, y: 0, z: 0 };
      map.set(st.stage_id, [p.x, p.z, p.y + 2]);
    });
    return map;
  }, [orderedStages]);

  const activeTransitionKeys = useMemo(
    () => new Set(activeStageTransitions.map((t) => `${t.fromStageId}->${t.toStageId}`)),
    [activeStageTransitions]
  );

  const selectedSnapshot = machinesAtHour.find(
    (m) => m.machineId === selectedMachineId
  );

  return (
    <>
      <color attach="background" args={["#0b0f14"]} />
      <ambientLight intensity={0.65} />
      <directionalLight position={[14, 22, 12]} intensity={1.1} />
      <directionalLight position={[-10, 12, -8]} intensity={0.4} />

      {/* Factory Floor Grid */}
      <gridHelper args={[46, 46, "#243040", "#171e28"]} position={[10, 0, 2]} />
      <mesh
        rotation={[-Math.PI / 2, 0, 0]}
        position={[10, -0.02, 2]}
        onClick={() => onSelectMachine(null)}
      >
        <planeGeometry args={[50, 30]} />
        <meshStandardMaterial color="#0e131b" roughness={0.9} />
      </mesh>

      {/* Stage Zone Pads */}
      {orderedStages.map((stage, idx) => {
        const center = stageCenters.get(stage.stage_id) ?? [idx * 10, 0, 2];
        const isStageDownstream =
          propagationHighlight.downstreamStages.has(stage.stage_id);
        return (
          <group key={stage.stage_id} position={[center[0], 0.01, center[2]]}>
            <mesh rotation={[-Math.PI / 2, 0, 0]}>
              <planeGeometry args={[6.2, 10.5]} />
              <meshStandardMaterial
                color={isStageDownstream ? "#3b1812" : "#151c26"}
                roughness={0.85}
              />
            </mesh>
            <Line
              points={[
                [-3.1, 0.02, -5.25],
                [3.1, 0.02, -5.25],
                [3.1, 0.02, 5.25],
                [-3.1, 0.02, 5.25],
                [-3.1, 0.02, -5.25],
              ]}
              color={isStageDownstream ? "#f97316" : "#334155"}
              lineWidth={isStageDownstream ? 2.5 : 1.2}
            />
            <Html position={[0, 0.15, -4.6]} center distanceFactor={20}>
              <div
                style={{
                  padding: "3px 8px",
                  background: isStageDownstream
                    ? "rgba(124, 45, 18, 0.92)"
                    : "rgba(17, 22, 29, 0.9)",
                  border: `1px solid ${isStageDownstream ? "#f97316" : "#334155"}`,
                  borderRadius: "4px",
                  fontSize: "11px",
                  fontWeight: 700,
                  color: "#e2e8f0",
                  whiteSpace: "nowrap",
                }}
              >
                {stage.stage_id} · {stage.name}
                {isStageDownstream ? " [IMPACTED]" : ""}
              </div>
            </Html>
          </group>
        );
      })}

      {/* Production Flow Conveyors between Stages */}
      {orderedStages.slice(0, -1).map((stage, idx) => {
        const nextStage = orderedStages[idx + 1];
        const p1 = stageCenters.get(stage.stage_id)!;
        const p2 = stageCenters.get(nextStage.stage_id)!;
        const midX = (p1[0] + p2[0]) / 2;
        const hasActiveMove = activeTransitionKeys.has(
          `${stage.stage_id}->${nextStage.stage_id}`
        );
        return (
          <group key={`flow_${stage.stage_id}_${nextStage.stage_id}`}>
            <Line
              points={[
                [p1[0] + 3.1, 0.25, 2],
                [p2[0] - 3.1, 0.25, 2],
              ]}
              color={hasActiveMove ? "#22d3ee" : "#38bdf8"}
              lineWidth={hasActiveMove ? 3 : 1.6}
            />
            {/* Direction cone */}
            <mesh position={[midX + 1.2, 0.25, 2]} rotation={[0, 0, -Math.PI / 2]}>
              <coneGeometry args={[0.24, 0.6, 12]} />
              <meshStandardMaterial color={hasActiveMove ? "#22d3ee" : "#38bdf8"} />
            </mesh>
            {hasActiveMove && (
              <ActiveFlowPulse
                from={[p1[0] + 3.1, 0.35, 2]}
                to={[p2[0] - 3.1, 0.35, 2]}
              />
            )}
          </group>
        );
      })}

      {/* Material & WIP Buffers */}
      {buffersAtHour.map((buf) => {
        let pos: [number, number, number] = [-4.8, 0, 2];
        if (buf.fromStageId) {
          const fromC = stageCenters.get(buf.fromStageId) ?? [0, 0, 2];
          const toC = stageCenters.get(buf.toStageId) ?? [10, 0, 2];
          pos = [(fromC[0] + toC[0]) / 2, 0, 2];
        } else {
          const toC = stageCenters.get(buf.toStageId) ?? [0, 0, 2];
          pos = [toC[0] - 5.2, 0, 2];
        }
        return <BufferUnit key={buf.bufferId} buffer={buf} position={pos} />;
      })}

      {/* Machines */}
      {machinesAtHour.map((m) => (
        <MachineMesh
          key={m.machineId}
          snapshot={m}
          isSelected={m.machineId === selectedMachineId}
          isPropagationOrigin={
            m.machineId === selectedMachineId &&
            propagationHighlight.downstreamMachines.size > 0
          }
          isPropagationTarget={
            m.machineId !== selectedMachineId &&
            propagationHighlight.downstreamMachines.has(m.machineId)
          }
          onSelect={(mid) => onSelectMachine(mid)}
        />
      ))}

      {/* Verified Downstream Propagation Arcs (ONLY from actual OEG paths) */}
      {selectedSnapshot &&
        Array.from(propagationHighlight.downstreamMachines)
          .filter((mid) => mid !== selectedSnapshot.machineId)
          .map((targetMid) => {
            const targetSnap = machinesAtHour.find((m) => m.machineId === targetMid);
            if (!targetSnap) return null;
            const p1 = selectedSnapshot.config?.position_3d ?? { x: 0, y: 0, z: 0 };
            const p2 = targetSnap.config?.position_3d ?? { x: 10, y: 0, z: 0 };
            const midX = (p1.x + p2.x) / 2;
            const midZ = (p1.y + p2.y) / 2;
            return (
              <Line
                key={`prop_arc_${selectedSnapshot.machineId}_${targetMid}`}
                points={[
                  [p1.x, 2.0, p1.y],
                  [midX, 4.4, midZ],
                  [p2.x, 2.0, p2.y],
                ]}
                color="#f97316"
                lineWidth={3}
                dashed
                dashSize={0.5}
                gapSize={0.25}
              />
            );
          })}

      <OrbitControls
        ref={controlsRef}
        target={[10, 0.8, 2]}
        enableDamping
        dampingFactor={0.08}
        maxPolarAngle={Math.PI / 2 - 0.04}
      />
    </>
  );
}

export function Factory3D({
  simulation,
  oeg,
  impact,
  selectedMachineId,
  compact = false,
  onSelectMachine,
  onNavigateToOegMachine,
}: Factory3DProps) {
  const maxHour = Math.max(
    1,
    Math.round(simulation.scenario_metadata.simulation_period_hours)
  );
  // Default to hour 6 where historical Failure #1, missing risk rows, and downstream propagation appear
  const [hourStep, setHourStep] = useState<number>(() => Math.min(6, maxHour));
  const [isPlaying, setIsPlaying] = useState(false);
  const controlsRef = useRef<OrbitControlsImpl | null>(null);

  useEffect(() => {
    setHourStep(Math.min(6, maxHour));
    setIsPlaying(false);
  }, [simulation.scenario_metadata.scenario_id, maxHour]);

  useEffect(() => {
    if (!isPlaying) return;
    const timer = window.setInterval(() => {
      setHourStep((prev) => {
        if (prev >= maxHour) {
          setIsPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, 900);
    return () => window.clearInterval(timer);
  }, [isPlaying, maxHour]);

  const machinesAtHour = useMemo(
    () => reconstructMachinesAtHour(simulation, hourStep),
    [simulation, hourStep]
  );
  const buffersAtHour = useMemo(
    () => reconstructBuffersAtHour(simulation, hourStep),
    [simulation, hourStep]
  );
  const flowAtHour = useMemo(
    () => reconstructFlowAtHour(simulation, hourStep),
    [simulation, hourStep]
  );

  const selectedMachine = useMemo(
    () => machinesAtHour.find((m) => m.machineId === selectedMachineId) ?? null,
    [machinesAtHour, selectedMachineId]
  );

  const propagationHighlight = useMemo(
    () => findImpactPathsForMachine(impact, selectedMachineId),
    [impact, selectedMachineId]
  );

  const selectedMaintenanceRecords = useMemo(
    () =>
      selectedMachineId
        ? simulation.maintenance_records.filter(
            (r) => r.machine_id === selectedMachineId
          )
        : [],
    [simulation.maintenance_records, selectedMachineId]
  );

  const selectedAffectedJobOutputs = useMemo(() => {
    if (!selectedMachine) return [];
    const related = new Set(selectedMachine.affectedJobs);
    return simulation.jobs.filter((j) => related.has(j.job_id));
  }, [selectedMachine, simulation.jobs]);

  const selectedPropagationEvidence = useMemo(() => {
    if (!oeg || propagationHighlight.pathNodeIds.size === 0) return [];
    const evIds = new Set<string>();
    for (const node of oeg.nodes) {
      if (propagationHighlight.pathNodeIds.has(node.node_id)) {
        for (const id of node.evidence_ids) evIds.add(id);
      }
    }
    return oeg.evidence_items
      .filter((e) => evIds.has(e.evidence_id))
      .slice(0, 8);
  }, [oeg, propagationHighlight.pathNodeIds]);

  const stageNameById = useMemo(
    () =>
      new Map(
        simulation.production_config.stages.map((s) => [s.stage_id, s.name])
      ),
    [simulation.production_config.stages]
  );

  const handleResetCamera = () => {
    if (controlsRef.current) {
      controlsRef.current.object.position.set(10, 14, 18);
      controlsRef.current.target.set(10, 0.8, 2);
      controlsRef.current.update();
    }
  };

  return (
    <div className="factory-layout">
      {/* 3D Canvas Stage */}
      <section className="canvas-stage" aria-label="3D Factory Visualization">
        <div className="stage-toolbar">
          <div className="machine-pill-row" role="group" aria-label="Select machine">
            {machinesAtHour.map((m) => (
              <button
                key={m.machineId}
                type="button"
                className={`machine-pill ${
                  m.machineId === selectedMachineId ? "active" : ""
                }`}
                onClick={() => onSelectMachine(m.machineId)}
              >
                <span
                  className="dot"
                  style={{
                    backgroundColor:
                      m.visualStatus === "NORMAL" && m.stateAtTime === "IDLE"
                        ? "#475569"
                        : STATUS_META[m.visualStatus].color,
                    marginRight: 5,
                  }}
                />
                <span className="mono">{m.machineId}</span>
              </button>
            ))}
          </div>

          <div className="toolbar-group">
            <button type="button" onClick={handleResetCamera}>
              Reset Camera
            </button>
          </div>
        </div>

        <div
          className="r3f-container"
          style={compact ? { minHeight: 420 } : undefined}
        >
          <CanvasErrorBoundary>
            <Canvas
              shadows
              camera={{ position: [10, 14, 18], fov: 45, near: 0.1, far: 120 }}
            >
              <FactoryScene
                simulation={simulation}
                machinesAtHour={machinesAtHour}
                buffersAtHour={buffersAtHour}
                activeStageTransitions={flowAtHour.activeStageTransitions}
                selectedMachineId={selectedMachineId}
                propagationHighlight={propagationHighlight}
                controlsRef={controlsRef}
                onSelectMachine={onSelectMachine}
              />
            </Canvas>
          </CanvasErrorBoundary>

          <div className="legend-overlay" aria-label="Machine status legend">
            <span>
              <span className="dot" style={{ backgroundColor: "#10b981" }} /> Processing
            </span>
            <span>
              <span className="dot" style={{ backgroundColor: "#475569" }} /> Idle
            </span>
            <span>
              <span className="dot" style={{ backgroundColor: "#f59e0b" }} /> Warning
            </span>
            <span>
              <span className="dot" style={{ backgroundColor: "#f97316" }} /> Critical /
              Propagation
            </span>
            <span>
              <span className="dot" style={{ backgroundColor: "#38bdf8" }} /> Planned Maint
            </span>
            <span>
              <span className="dot" style={{ backgroundColor: "#ef4444" }} /> Failure /
              Repair
            </span>
          </div>
        </div>

        {/* Deterministic Replay Timeline Scrubber */}
        <div className="timeline-bar">
          <button type="button" onClick={() => setIsPlaying((p) => !p)}>
            {isPlaying ? "Pause" : "Play"}
          </button>
          <button
            type="button"
            onClick={() => setHourStep((h) => Math.max(0, h - 1))}
            disabled={hourStep <= 0}
          >
            −1h
          </button>
          <button
            type="button"
            onClick={() => setHourStep((h) => Math.min(maxHour, h + 1))}
            disabled={hourStep >= maxHour}
          >
            +1h
          </button>
          <label htmlFor="factory-hour-scrubber" className="mono">
            t = {hourStep}h / {maxHour}h
          </label>
          <input
            id="factory-hour-scrubber"
            type="range"
            min={0}
            max={maxHour}
            value={hourStep}
            onChange={(e) => {
              setIsPlaying(false);
              setHourStep(Number(e.target.value));
            }}
          />
          <div className="toolbar-group">
            {[
              { h: 0, label: "0h Risk" },
              { h: 2, label: "2h Maint" },
              { h: 6, label: "6h Fail #1" },
              { h: 24, label: "24h Risk" },
              { h: 30, label: "30h Fail #2" },
              { h: maxHour, label: `${maxHour}h End` },
            ]
              .filter((k) => k.h <= maxHour)
              .map((k) => (
                <button
                  key={k.h}
                  type="button"
                  className={hourStep === k.h ? "btn-primary" : ""}
                  onClick={() => {
                    setIsPlaying(false);
                    setHourStep(k.h);
                  }}
                >
                  {k.label}
                </button>
              ))}
          </div>
        </div>
      </section>

      {/* Right Machine, Risk, Maintenance & Propagation Inspector */}
      <aside className="side-panel right" aria-label="3D machine details">
        {!selectedMachine ? (
          <>
            <div className="panel-section">
              <h2 className="panel-heading">Factory Replay @ t={hourStep}h</h2>
              <div className="notice-box">
                Click any machine in the 3D scene (or choose a machine pill above) to
                inspect operational state, risk predictions, maintenance records, affected
                jobs, and OEG propagation paths.
              </div>
            </div>

            <div className="panel-section">
              <h2 className="panel-heading">
                Events at t={hourStep}h ({flowAtHour.activeEventsAtStep.length})
              </h2>
              <div className="card-list">
                {flowAtHour.activeEventsAtStep.length === 0 ? (
                  <div className="notice-box">No discrete events at this hour step.</div>
                ) : (
                  flowAtHour.activeEventsAtStep.map((ev) => (
                    <div key={ev.event_id} className="detail-card">
                      <div className="toolbar-group" style={{ marginBottom: 3 }}>
                        <span className="mono">{ev.event_id}</span>
                        <span className="badge">{ev.event_type}</span>
                      </div>
                      <div>{ev.description}</div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </>
        ) : (
          <>
            <div className="panel-section">
              <h2 className="panel-heading">Machine Inspection</h2>
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 8,
                  marginBottom: 8,
                }}
              >
                <strong className="mono" style={{ fontSize: "1.1rem" }}>
                  {selectedMachine.machineId}
                </strong>
                <span
                  className={`badge ${STATUS_META[selectedMachine.visualStatus].badgeClass}`}
                >
                  {STATUS_META[selectedMachine.visualStatus].label}
                </span>
              </div>

              <button
                type="button"
                className="btn-primary"
                style={{ width: "100%", marginBottom: 10 }}
                onClick={() => onNavigateToOegMachine(selectedMachine.machineId)}
              >
                Inspect {selectedMachine.machineId} in Evidence Graph →
              </button>

              <div className="kv-grid">
                <div className="kv-key">Stage</div>
                <div className="kv-val">
                  {selectedMachine.stageId} (
                  {stageNameById.get(selectedMachine.stageId) ?? "Unknown"})
                </div>
                <div className="kv-key">State @ {hourStep}h</div>
                <div className="kv-val mono">{selectedMachine.stateAtTime}</div>
                <div className="kv-key">Active Job / Op</div>
                <div className="kv-val mono">
                  {selectedMachine.activeJobId
                    ? `${selectedMachine.activeJobId} / ${selectedMachine.activeOperationId ?? ""}`
                    : "None"}
                </div>
                <div className="kv-key">Model / Age</div>
                <div className="kv-val mono">
                  {selectedMachine.config?.model_type ?? "Unavailable"} /{" "}
                  {selectedMachine.config?.age !== null &&
                  selectedMachine.config?.age !== undefined
                    ? `${selectedMachine.config.age} yrs`
                    : "Unavailable"}
                </div>
                <div className="kv-key">Utilization (48h)</div>
                <div className="kv-val mono">
                  {(selectedMachine.output.utilization * 100).toFixed(1)}% (
                  {selectedMachine.output.processing_time_hours}h proc)
                </div>
                <div className="kv-key">Planned Maint</div>
                <div className="kv-val mono">
                  {selectedMachine.output.planned_maintenance_downtime_hours}h
                </div>
                <div className="kv-key">Unexpected Fail</div>
                <div className="kv-val mono">
                  {selectedMachine.output.unexpected_failure_downtime_hours}h
                </div>
              </div>
            </div>

            {/* Risk Signal Info */}
            <div className="panel-section">
              <h2 className="panel-heading">Risk Prediction Status</h2>
              {selectedMachine.missingRiskAtTime && (
                <div className="notice-box warning" style={{ marginBottom: 8 }}>
                  <strong>Unavailable at t={hourStep}h:</strong>{" "}
                  <span className="mono">{selectedMachine.missingRiskAtTime.status}</span>{" "}
                  (missing feature row in <span className="mono">features.csv</span> — not
                  imputed as failure).
                </div>
              )}
              {selectedMachine.latestRiskSignal ? (
                <div className="kv-grid">
                  <div className="kv-key">Latest Score</div>
                  <div className="kv-val mono">
                    {selectedMachine.latestRiskSignal.risk_score.toFixed(6)} @ t=
                    {selectedMachine.latestRiskSignal.time_step}h
                  </div>
                  <div className="kv-key">Horizon / Model</div>
                  <div className="kv-val mono">
                    {selectedMachine.latestRiskSignal.horizon ?? "N/A"}h ·{" "}
                    {selectedMachine.latestRiskSignal.model_version} (
                    {selectedMachine.latestRiskSignal.source})
                  </div>
                </div>
              ) : (
                <div className="notice-box">
                  No risk prediction snapshot observed up to t={hourStep}h.
                </div>
              )}
            </div>

            {/* Maintenance Records */}
            <div className="panel-section">
              <h2 className="panel-heading">
                Maintenance Records ({selectedMaintenanceRecords.length})
              </h2>
              {selectedMaintenanceRecords.length === 0 ? (
                <div className="notice-box">
                  No maintenance recommendations or windows for {selectedMachine.machineId}.
                </div>
              ) : (
                <div className="card-list">
                  {selectedMaintenanceRecords.map((rec) => (
                    <div key={rec.record_id} className="detail-card">
                      <div className="toolbar-group" style={{ marginBottom: 4 }}>
                        <span className="mono">{rec.record_id}</span>
                        <span
                          className={`badge ${
                            rec.status === "EXECUTED" ? "badge-maintenance" : ""
                          }`}
                        >
                          {rec.status}
                        </span>
                      </div>
                      <div>{rec.reason}</div>
                      <div className="mono" style={{ color: "var(--text-secondary)", marginTop: 3 }}>
                        {rec.actual_start_time
                          ? `${rec.actual_start_time} → ${rec.actual_end_time}`
                          : `Recommended @ ${rec.timestamp}`}{" "}
                        ({rec.duration_hours}h)
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Affected Jobs */}
            <div className="panel-section">
              <h2 className="panel-heading">
                Jobs Associated with {selectedMachine.machineId} (
                {selectedAffectedJobOutputs.length})
              </h2>
              <div className="card-list">
                {selectedAffectedJobOutputs.map((job) => (
                  <div key={job.job_id} className="detail-card">
                    <div className="toolbar-group" style={{ marginBottom: 3 }}>
                      <strong className="mono">{job.job_id}</strong>
                      <span className="badge">{job.job_status}</span>
                      {job.delay_hours > 0 && (
                        <span className="badge badge-warning">
                          +{job.delay_hours}h delay
                        </span>
                      )}
                    </div>
                    {job.delay_reasons.length > 0 && (
                      <div className="mono" style={{ color: "var(--text-secondary)" }}>
                        Reasons: {job.delay_reasons.join(", ")}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* Downstream Propagation Evidence */}
            <div className="panel-section">
              <h2 className="panel-heading">Verified Downstream Propagation</h2>
              {propagationHighlight.downstreamMachines.size === 0 ? (
                <div className="notice-box">
                  No downstream failure propagation chain linked to{" "}
                  {selectedMachine.machineId} in OEG.
                </div>
              ) : (
                <div className="card-list">
                  <div className="notice-box warning">
                    Affected stages:{" "}
                    {Array.from(propagationHighlight.downstreamStages).join(", ") || "None"}
                    <br />
                    Affected jobs:{" "}
                    {Array.from(propagationHighlight.downstreamJobs).join(", ") || "None"}
                  </div>
                  {selectedPropagationEvidence.map((ev) => (
                    <div key={ev.evidence_id} className="detail-card">
                      <div className="toolbar-group" style={{ marginBottom: 2 }}>
                        <span className="mono">{ev.evidence_id}</span>
                        <span className="badge">{ev.tier}</span>
                      </div>
                      <div>
                        {ev.evidence_type} · <span className="mono">{ev.supporting_event}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </aside>
    </div>
  );
}
