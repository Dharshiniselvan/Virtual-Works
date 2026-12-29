import type {
  AffectedImpactSummary,
  OEGExport,
  SimulationResult,
} from "../types/kairos";

interface OverviewPanelProps {
  simulation: SimulationResult;
  oeg: OEGExport | null;
  impact: AffectedImpactSummary | null;
  onSelectMachine: (machineId: string) => void;
  onOpenTab: (tab: "3d" | "oeg") => void;
}

export function OverviewPanel({
  simulation,
  oeg,
  impact,
  onSelectMachine,
  onOpenTab,
}: OverviewPanelProps) {
  const m = simulation.metrics;
  const meta = simulation.scenario_metadata;

  return (
    <div className="overview-grid">
      <div className="kpi-row">
        <div className="kpi-box">
          <div className="kpi-label">Jobs Completed</div>
          <div className="kpi-value">
            {m.completed_jobs_count} / {m.total_jobs_count}
          </div>
          <div className="kpi-sub">
            Makespan {m.makespan_hours}h · Throughput {m.throughput_jobs_per_hour} jobs/h
          </div>
        </div>

        <div className="kpi-box">
          <div className="kpi-label">Total Job Delay</div>
          <div className="kpi-value">{m.total_job_delay_hours}h</div>
          <div className="kpi-sub">Schedule-relative deviation</div>
        </div>

        <div className="kpi-box">
          <div className="kpi-label">Planned Maintenance</div>
          <div className="kpi-value">{m.planned_maintenance_downtime_hours}h</div>
          <div className="kpi-sub">
            {m.planned_maintenance_executions} execution ·{" "}
            {m.elapsed_factory_planned_maintenance_hours}h elapsed factory
          </div>
        </div>

        <div className="kpi-box">
          <div className="kpi-label">Unexpected Failures</div>
          <div className="kpi-value" style={{ color: "var(--status-failure)" }}>
            {m.unexpected_failure_count} ({m.unexpected_failure_downtime_hours}h)
          </div>
          <div className="kpi-sub">
            {m.elapsed_factory_unexpected_failure_hours}h elapsed factory union
          </div>
        </div>

        <div className="kpi-box">
          <div className="kpi-label">Average Utilization</div>
          <div className="kpi-value">
            {(m.average_machine_utilization * 100).toFixed(1)}%
          </div>
          <div className="kpi-sub">
            {meta.simulation_period_hours}h simulation horizon
          </div>
        </div>

        <div className="kpi-box">
          <div className="kpi-label">Operational Evidence Graph</div>
          <div className="kpi-value">
            {oeg ? `${oeg.summary.node_count} / ${oeg.summary.edge_count}` : "Unavailable"}
          </div>
          <div className="kpi-sub">
            {oeg ? `${oeg.summary.evidence_count} evidence items` : "No OEG export"}
          </div>
        </div>
      </div>

      <div className="two-col-cards">
        <section className="surface-box">
          <h2>Machine Summary ({simulation.machines.length})</h2>
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Machine</th>
                <th scope="col">Stage</th>
                <th scope="col">Proc</th>
                <th scope="col">Maint</th>
                <th scope="col">Fail</th>
                <th scope="col">Util</th>
              </tr>
            </thead>
            <tbody>
              {simulation.machines.map((mach) => (
                <tr key={mach.machine_id}>
                  <td>
                    <button
                      type="button"
                      className="mono"
                      onClick={() => {
                        onSelectMachine(mach.machine_id);
                        onOpenTab("3d");
                      }}
                    >
                      {mach.machine_id}
                    </button>
                  </td>
                  <td className="mono">{mach.stage_id}</td>
                  <td className="mono">{mach.processing_time_hours}h</td>
                  <td className="mono">{mach.planned_maintenance_downtime_hours}h</td>
                  <td className="mono">{mach.unexpected_failure_downtime_hours}h</td>
                  <td className="mono">{(mach.utilization * 100).toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section className="surface-box">
          <h2>Job Outcomes &amp; Disruption Impact ({simulation.jobs.length})</h2>
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Job</th>
                <th scope="col">Status</th>
                <th scope="col">Completed</th>
                <th scope="col">Delay</th>
                <th scope="col">Reasons</th>
              </tr>
            </thead>
            <tbody>
              {simulation.jobs.map((job) => (
                <tr key={job.job_id}>
                  <td className="mono">{job.job_id}</td>
                  <td>
                    <span className="badge">{job.job_status}</span>
                  </td>
                  <td className="mono">{job.completion_timestamp ?? "Incomplete"}</td>
                  <td className="mono">{job.delay_hours}h</td>
                  <td className="mono" style={{ color: "var(--text-secondary)" }}>
                    {job.delay_reasons.length > 0 ? job.delay_reasons.join(", ") : "None"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {impact && (
            <div className="notice-box" style={{ marginTop: 12 }}>
              <strong>OEG Impact Traversal:</strong> {impact.disruption_ids.length}{" "}
              failure disruptions · Affected jobs:{" "}
              <span className="mono">{impact.affected_jobs.join(", ")}</span> · Affected
              stages: <span className="mono">{impact.affected_stages.join(", ")}</span> ·{" "}
              <button
                type="button"
                style={{ marginLeft: 6 }}
                onClick={() => onOpenTab("oeg")}
              >
                Explore in OEG →
              </button>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
