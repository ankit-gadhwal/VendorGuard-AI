import { EDGE_CASE_LABELS, StatusBadge } from './StatusBadge';

export default function SubmissionsTable({
  submissions,
  selectedId,
  onSelect,
  statusFilter,
  onStatusFilter,
  edgeFilter,
  onEdgeFilter,
  search,
  onSearch,
}) {
  const statuses = ['all', 'approved', 'pending', 'rejected'];

  return (
    <div className="card">
      <div className="filters-bar">
        <input
          className="input"
          style={{ flex: '1 1 200px' }}
          type="search"
          placeholder="Search vendor, ref code, tax ID, country..."
          value={search}
          onChange={(e) => onSearch(e.target.value)}
        />
        <select
          className="input"
          value={edgeFilter}
          onChange={(e) => onEdgeFilter(e.target.value)}
          aria-label="Filter by edge case"
        >
          <option value="all">All Scenarios & Edge Cases</option>
          {Object.entries(EDGE_CASE_LABELS).map(([code, label]) => (
            <option key={code} value={code}>
              {label}
            </option>
          ))}
        </select>
      </div>

      <div className="pill-group" style={{ marginBottom: 14 }}>
        {statuses.map((st) => (
          <button
            key={st}
            type="button"
            className={`pill ${statusFilter === st ? 'active' : ''}`}
            onClick={() => onStatusFilter(st)}
          >
            {st.charAt(0).toUpperCase() + st.slice(1)}
          </button>
        ))}
      </div>

      <div className="submission-list">
        {submissions.length === 0 ? (
          <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-muted)' }}>
            No submissions match your filters.
          </div>
        ) : (
          submissions.map((sub) => (
            <div
              key={sub.id}
              role="button"
              tabIndex={0}
              className={`sub-row ${selectedId === sub.id ? 'selected' : ''}`}
              onClick={() => onSelect(sub.id)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') onSelect(sub.id);
              }}
            >
              <div className="sub-row-top">
                <div>
                  <div className="sub-title">{sub.legal_name}</div>
                  <div className="sub-meta">
                    {sub.reference_code} • {sub.country} • {sub.tax_id_type || 'Tax'}: {sub.tax_id || '—'} • $
                    {Number(sub.expected_annual_spend_usd || 0).toLocaleString()}/yr
                  </div>
                </div>
                <StatusBadge status={sub.status} />
              </div>

              <div className="sub-meta" style={{ marginTop: 6, color: '#cbd5e1' }}>
                Risk: <strong>{sub.risk_score}/100</strong> ({sub.risk_tier}) • {sub.document_count} PDF(s) •{' '}
                {sub.check_counts?.critical_reject || 0} critical / {sub.check_counts?.action_required || 0}{' '}
                action needed
              </div>

              {sub.edge_cases_triggered?.length > 0 && (
                <div className="tag-row">
                  {sub.edge_cases_triggered.map((ec) => (
                    <span key={ec} className="edge-tag">
                      {EDGE_CASE_LABELS[ec] || ec}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
