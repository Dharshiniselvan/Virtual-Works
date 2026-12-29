/** TypeScript interfaces matching KAIROS 2027 backend Pydantic schemas (read-only). */

export type MachineState =
  | "IDLE"
  | "PROCESSING"
  | "FAILED"
  | "MAINTENANCE"
  | "REPAIR";

export type JobStatus =
  | "PENDING"
  | "IN_PROGRESS"
  | "INTERRUPTED"
  | "WAITING_MATERIAL"
  | "WAITING_BUFFER"
  | "COMPLETED";

export interface Position3D {
  x: number;
  y: number;
  z: number;
}

export interface StageConfig {
  stage_id: string;
  name: string;
  sequence_order: number;
  position_3d: Position3D | null;
}

export interface BufferConfig {
  buffer_id: string;
  from_stage_id: string | null;
  to_stage_id: string;
  capacity: number;
  initial_quantity: number;
}

export interface MachineConfig {
  machine_id: string;
  stage_id: string;
  capable_operations: string[];
  capacity: number;
  model_type: string | null;
  age: number | null;
  position_3d: Position3D | null;
}

export interface RepairPolicy {
  repair_delay_hours: number;
  default_repair_duration_hours: number;
  component_repair_durations_hours: Record<string, number>;
}

export interface ProductionConfig {
  stages: StageConfig[];
  machines: MachineConfig[];
  buffers: BufferConfig[];
  default_maintenance_duration_hours: number;
  repair_policy: RepairPolicy;
  restart_policy: string;
  enable_counterfactual_maintenance_prevention: boolean;
  counterfactual_prevention_window_hours: number;
}

export interface MachineStateTransition {
  machine_id: string;
  stage_id: string;
  from_state: MachineState;
  to_state: MachineState;
  timestamp: string;
  time_step: number;
  reason: string;
  event_id: string;
  job_id: string | null;
  operation_id: string | null;
}

export interface MachineOutput {
  machine_id: string;
  stage_id: string;
  current_state: MachineState;
  state_history: MachineStateTransition[];
  current_job_id: string | null;
  current_operation_id: string | null;
  processing_progress: number;
  downtime_hours: number;
  planned_maintenance_downtime_hours: number;
  unexpected_failure_downtime_hours: number;
  processing_time_hours: number;
  idle_time_hours: number;
  utilization: number;
  position_3d: Position3D | null;
}

export interface JobOutput {
  job_id: string;
  product_id: string;
  current_operation_id: string | null;
  current_stage_id: string | null;
  assigned_machine_id: string | null;
  job_status: JobStatus;
  completed: boolean;
  processing_progress: number;
  completed_operations: number;
  total_operations: number;
  planned_end_time: string | null;
  delay_hours: number;
  delay_reasons: string[];
  completion_timestamp: string | null;
}

export interface MaterialOutput {
  stage_id: string;
  buffer_id: string | null;
  material_quantity: number;
  wip_quantity: number;
  buffer_capacity: number | null;
  material_movement_event_ids: string[];
  shortage_event_ids: string[];
}

export interface SimulationEvent {
  event_id: string;
  event_type: string;
  timestamp: string;
  time_step: number;
  machine_id: string | null;
  job_id: string | null;
  operation_id: string | null;
  stage_id: string | null;
  related_entities: string[];
  description: string;
  source: string;
  causal_event_ids: string[];
  metadata: Record<string, unknown>;
}

export interface ProductionMetrics {
  throughput_jobs_per_hour: number;
  completed_jobs_count: number;
  total_jobs_count: number;
  machine_utilization: Record<string, number>;
  average_machine_utilization: number;
  total_production_time_hours: number;
  makespan_hours: number;
  job_completion_times: Record<string, string | null>;
  job_delays_hours: Record<string, number>;
  total_job_delay_hours: number;
  planned_maintenance_downtime_hours: number;
  unexpected_failure_downtime_hours: number;
  total_downtime_hours: number;
  elapsed_factory_planned_maintenance_hours: number;
  elapsed_factory_unexpected_failure_hours: number;
  elapsed_factory_any_downtime_hours: number;
  machine_idle_time_hours: Record<string, number>;
  total_machine_idle_time_hours: number;
  planned_maintenance_executions: number;
  unexpected_failure_count: number;
  suppressed_failure_count: number;
  suppressed_alert_count: number;
}

export interface RiskSignalSnapshot {
  machine_id: string;
  risk_score: number;
  timestamp: string;
  time_step: number;
  scenario_id: string;
  horizon: number | null;
  source: string;
  model_version: string;
}

export interface MissingRiskObservation {
  machine_id: string;
  timestamp: string;
  time_step: number;
  scenario_id: string;
  status: string;
}

export interface MaintenanceRecord {
  record_id: string;
  machine_id: string;
  status: "RECOMMENDED" | "SCHEDULED" | "EXECUTED" | string;
  timestamp: string;
  duration_hours: number;
  actual_start_time: string | null;
  actual_end_time: string | null;
  serviced_components: string[];
  recommendation_id: string | null;
  policy_reference: string;
  reason: string;
  simulated_action: boolean;
  historical_replay_note: string;
}

export interface ScenarioMetadata {
  scenario_id: string;
  strategy_name: string;
  scenario_configuration: Record<string, unknown>;
  initial_conditions: Record<string, unknown>;
  random_seed: number;
  start_time: string;
  end_time: string;
  simulation_period_hours: number;
  execution_status: string;
  notes: string[];
}

export interface SimulationResult {
  scenario_metadata: ScenarioMetadata;
  production_config: ProductionConfig;
  machines: MachineOutput[];
  jobs: JobOutput[];
  materials: MaterialOutput[];
  events: SimulationEvent[];
  metrics: ProductionMetrics;
  risk_signals_observed: RiskSignalSnapshot[];
  missing_risk_observations: MissingRiskObservation[];
  suppressed_failures: Record<string, unknown>[];
  suppressed_alerts: Record<string, unknown>[];
  maintenance_records: MaintenanceRecord[];
}

export type OEGNodeType =
  | "Machine"
  | "ProductionStage"
  | "Job"
  | "Operation"
  | "FailureEvent"
  | "CounterfactualSuppression"
  | "MaintenanceEvent"
  | "RepairEvent"
  | "MaterialShortage"
  | "ProductionDelay"
  | "RiskSignal"
  | "SimulationEvent"
  | "ScenarioEvaluation";

export type OEGEdgeType =
  | "OCCURRED_ON"
  | "AFFECTED"
  | "INTERRUPTED"
  | "DELAYED"
  | "PROPAGATED_TO"
  | "CAUSED_BY"
  | "ASSOCIATED_WITH"
  | "EVALUATED_BY";

export type EvidenceTier =
  | "direct_operational_event"
  | "observed_consequence"
  | "derived_relationship"
  | "uncertain_explanation";

export type ProvenanceCategory =
  | "observed"
  | "model_output"
  | "assumption"
  | "inference"
  | "recommendation"
  | "simulated_outcome";

export interface EvidenceItem {
  evidence_id: string;
  source: string;
  timestamp: string;
  related_entity: string;
  evidence_type: string;
  supporting_event: string;
  confidence: number | null;
  tier: EvidenceTier;
  provenance: ProvenanceCategory;
  details: Record<string, unknown>;
}

export interface OEGNode {
  node_id: string;
  node_type: OEGNodeType;
  label: string;
  tier: EvidenceTier;
  provenance: ProvenanceCategory;
  timestamp: string | null;
  attributes: Record<string, unknown>;
  evidence_ids: string[];
}

export interface OEGEdge {
  source_id: string;
  target_id: string;
  relationship: OEGEdgeType;
  tier: EvidenceTier;
  provenance: ProvenanceCategory;
  supporting_event_ids: string[];
  evidence_ids: string[];
  confidence: number | null;
  rationale: string;
}

export interface OEGExport {
  scenario_id: string;
  strategy_name: string;
  nodes: OEGNode[];
  edges: OEGEdge[];
  evidence_items: EvidenceItem[];
  summary: {
    node_count: number;
    edge_count: number;
    evidence_count: number;
    node_type_counts: Record<string, number>;
    edge_type_counts: Record<string, number>;
  };
}

export interface PropagationPath {
  source_node_id: string;
  target_node_id: string;
  node_path: string[];
  edge_relationships: string[];
  supporting_event_ids: string[];
}

export interface AffectedImpactSummary {
  disruption_ids: string[];
  affected_machines: string[];
  affected_operations: string[];
  affected_jobs: string[];
  affected_stages: string[];
  material_shortages: string[];
  production_delays: string[];
  propagation_paths: PropagationPath[];
}

export interface ScenarioListItem {
  scenario_id: string;
  strategy_name: string;
  execution_status: string;
  start_time: string | null;
  end_time: string | null;
  simulation_period_hours: number | null;
  machine_count: number;
  job_count: number;
  event_count: number;
  oeg_summary: OEGExport["summary"] | null;
  has_simulation: boolean;
  has_oeg: boolean;
  simulation_source_path: string | null;
  oeg_source_path: string | null;
}

export interface SelectionContext {
  source: "3d" | "oeg" | "overview";
  machineId: string | null;
  stageId: string | null;
  jobId: string | null;
  oegNodeId: string | null;
  disruptionNodeId: string | null;
  notice: string | null;
}
