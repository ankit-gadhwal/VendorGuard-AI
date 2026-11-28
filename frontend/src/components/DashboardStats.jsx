export default function DashboardStats({ metrics }) {
  if (!metrics) return null;
  const { total_submissions, by_status, approval_rate, average_risk_score, edge_case_counts } =
    metrics;
  const totalEdgeCases = Object.values(edge_case_counts || {}).reduce((a, b) => a + b, 0);

  return (
    <section className="kpi-grid" aria-label="Onboarding KPIs">
      <div className="kpi-card">
        <div className="kpi-label">Total Vendors</div>
        <div className="kpi-value">{total_submissions}</div>
        <div className="kpi-sub">Tracked with full audit log</div>
      </div>
      <div className="kpi-card">
        <div className="kpi-label">Approved</div>
        <div className="kpi-value" style={{ color: 'var(--approved)' }}>
          {by_status?.approved ?? 0}
        </div>
        <div className="kpi-sub">{approval_rate}% straight-through rate</div>
      </div>
      <div className="kpi-card">
        <div className="kpi-label">Pending Follow-Up</div>
        <div className="kpi-value" style={{ color: 'var(--pending)' }}>
          {by_status?.pending ?? 0}
        </div>
        <div className="kpi-sub">Vendor comms auto-generated</div>
      </div>
      <div className="kpi-card">
        <div className="kpi-label">Rejected / Fraud Risk</div>
        <div className="kpi-value" style={{ color: 'var(--rejected)' }}>
          {by_status?.rejected ?? 0}
        </div>
        <div className="kpi-sub">Blocked before payment</div>
      </div>
      <div className="kpi-card">
        <div className="kpi-label">Avg Risk Score</div>
        <div className="kpi-value">{average_risk_score} / 100</div>
        <div className="kpi-sub">{totalEdgeCases} edge-case trigger(s)</div>
      </div>
    </section>
  );
}
