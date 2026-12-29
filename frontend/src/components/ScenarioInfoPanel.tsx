import type { OEGExport, SimulationResult } from "../types/kairos";

interface ScenarioInfoPanelProps {
  simulation: SimulationResult;
  oeg: OEGExport | null;
}

export function ScenarioInfoPanel({ simulation, oeg }: ScenarioInfoPanelProps) {
  const meta = simulation.scenario_metadata;

  return (
    <div className="scenario-info-grid">
      <div className="two-col-cards">
        <section className="surface-box">
          <h2>Scenario Metadata &amp; Execution Policy</h2>
          <div className="kv-grid">
            <div className="kv-key">Scenario ID</div>
            <div className="kv-val mono">{meta.scenario_id}</div>
            <div className="kv-key">Strategy</div>
            <div className="kv-val mono">{meta.strategy_name}</div>
            <div className="kv-key">Status</div>
            <div className="kv-val mono">{meta.execution_status}</div>
            <div className="kv-key">Window</div>
            <div className="kv-val mono">
              {meta.start_time} → {meta.end_time} ({meta.simulation_period_hours}h)
            </div>
            <div className="kv-key">Random Seed</div>
            <div className="kv-val mono">{meta.random_seed}</div>
            <div className="kv-key">Restart Policy</div>
            <div className="kv-val mono">{simulation.production_config.restart_policy}</div>
            <div className="kv-key">Counterfactual Mode</div>
            <div className="kv-val mono">
              {String(
                simulation.production_config.enable_counterfactual_maintenance_prevention
              )}
            </div>
            <div className="kv-key">Schedule Adapter</div>
            <div className="kv-val mono">
              {String(meta.initial_conditions.source_adapter ?? "Unknown")}
            </div>
            <div className="kv-key">OEG Reference</div>
            <div className="kv-val mono">
              {String(meta.scenario_configuration.oeg_export_path ?? "N/A")} (
              {oeg ? `${oeg.summary.node_count} nodes` : "Not loaded"})
            </div>
          </div>

          <h3 style={{ fontSize: "0.85rem", marginTop: 14, marginBottom: 6 }}>
            Engine Notes
          </h3>
          <ul style={{ margin: 0, paddingLeft: 18, color: "var(--text-secondary)" }}>
            {meta.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </section>

        <section className="surface-box">
          <h2>Maintenance Records &amp; Replay Limitations</h2>
          <div className="card-list">
            {simulation.maintenance_records.map((rec) => (
              <div key={rec.record_id} className="detail-card">
                <div className="toolbar-group" style={{ marginBottom: 4 }}>
                  <strong className="mono">{rec.record_id}</strong>
                  <span className="badge">{rec.status}</span>
                  <span className="mono">{rec.machine_id}</span>
                </div>
                <div>{rec.reason}</div>
                <div className="mono" style={{ color: "var(--text-secondary)", marginTop: 4 }}>
                  Serviced:{" "}
                  {rec.serviced_components.length > 0
                    ? rec.serviced_components.join(", ")
                    : "Advisory only (no stoppage)"}
                </div>
                <div style={{ color: "var(--text-muted)", marginTop: 4, fontSize: "0.78rem" }}>
                  {rec.historical_replay_note}
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>

      <div className="two-col-cards">
        <section className="surface-box">
          <h2>
            Missing Risk Observations ({simulation.missing_risk_observations.length})
          </h2>
          <p style={{ color: "var(--text-secondary)", marginTop: 0, fontSize: "0.84rem" }}>
            Unavailable predictions occur at exact failure timestamps where{" "}
            <span className="mono">handoff/labels.py</span> dropped feature rows. The
            simulator records them explicitly instead of imputing zero risk or inventing
            failures.
          </p>
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Machine</th>
                <th scope="col">Timestamp</th>
                <th scope="col">Step</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {simulation.missing_risk_observations.map((obs) => (
                <tr key={`${obs.machine_id}_${obs.time_step}`}>
                  <td className="mono">{obs.machine_id}</td>
                  <td className="mono">{obs.timestamp}</td>
                  <td className="mono">{obs.time_step}h</td>
                  <td className="mono">{obs.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section className="surface-box">
          <h2>Empty / Pending Integration Fields</h2>
          <div className="card-list">
            <div className="detail-card">
              <strong>suppressed_failures / suppressed_alerts:</strong>{" "}
              <span className="mono">
                {simulation.suppressed_failures.length} /{" "}
                {simulation.suppressed_alerts.length}
              </span>
              <div style={{ color: "var(--text-secondary)", marginTop: 3 }}>
                Empty because{" "}
                <span className="mono">enable_counterfactual_maintenance_prevention</span>{" "}
                is <span className="mono">false</span> (strict historical replay).
              </div>
            </div>
            <div className="detail-card">
              <strong>Schedule Input Provenance:</strong>{" "}
              <span className="mono">temporary_schedule_adapter</span>
              <div style={{ color: "var(--text-secondary)", marginTop: 3 }}>
                Awaiting Shreenithi&apos;s <span className="mono">ScheduleResult</span>{" "}
                adapter implementation (<span className="mono">ShreeScheduleAdapter</span>).
              </div>
            </div>
            <div className="detail-card">
              <strong>Sample Scenario Scope:</strong>
              <div style={{ color: "var(--text-secondary)", marginTop: 3 }}>
                6 machines across 3 stages over 48 hours (Nov 1–3, 2015 Azure PdM window),
                not a live factory feed.
              </div>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
