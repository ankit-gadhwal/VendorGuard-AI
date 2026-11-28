import { useState } from 'react';
import {
  AlertTriangle,
  Check,
  Copy,
  Download,
  FileText,
  History,
  Mail,
  ShieldAlert,
  Upload,
} from 'lucide-react';
import { getDocumentDownloadUrl, resubmitDocuments, submitReviewerOverride } from '../api';
import { EDGE_CASE_LABELS, StatusBadge } from './StatusBadge';

export default function SubmissionDetail({ detail, onUpdated }) {
  const [tab, setTab] = useState('reasoning');
  const [copied, setCopied] = useState(false);

  // Resubmit form state
  const [resubmitSlot, setResubmitSlot] = useState('bank_letter');
  const [resubmitFile, setResubmitFile] = useState(null);
  const [resubmitting, setResubmitting] = useState(false);

  // Reviewer override state
  const [reviewerName, setReviewerName] = useState('Alex Rivera (Procurement Lead)');
  const [overrideDecision, setOverrideDecision] = useState('approved');
  const [overrideNotes, setOverrideNotes] = useState('');
  const [savingReview, setSavingReview] = useState(false);
  const [actionError, setActionError] = useState('');

  if (!detail) {
    return (
      <div className="card" style={{ padding: 40, textAlign: 'center', color: 'var(--text-muted)' }}>
        Select a vendor submission from the queue to inspect extracted PDF data, cross-field
        validation reasoning, vendor follow-up messages, and audit history.
      </div>
    );
  }

  const riskColor =
    detail.risk_score >= 70
      ? 'var(--rejected)'
      : detail.risk_score >= 30
        ? 'var(--pending)'
        : 'var(--approved)';

  async function handleCopyEmail() {
    const content = `Subject: ${detail.communication_subject}\n\n${detail.communication_body}`;
    await navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  async function handleResubmit(e) {
    e.preventDefault();
    if (!resubmitFile) return;
    setActionError('');
    setResubmitting(true);
    try {
      const updated = await resubmitDocuments(detail.id, [{ slot: resubmitSlot, file: resubmitFile }]);
      setResubmitFile(null);
      onUpdated(updated);
    } catch (err) {
      setActionError(err.message);
    } finally {
      setResubmitting(false);
    }
  }

  async function handleReviewSubmit(e) {
    e.preventDefault();
    if (!overrideNotes.trim()) return;
    setActionError('');
    setSavingReview(true);
    try {
      const updated = await submitReviewerOverride(detail.id, {
        reviewer_name: reviewerName,
        decision: overrideDecision,
        notes: overrideNotes,
      });
      setOverrideNotes('');
      onUpdated(updated);
    } catch (err) {
      setActionError(err.message);
    } finally {
      setSavingReview(false);
    }
  }

  return (
    <div className="card">
      <div className="sub-row-top">
        <div>
          <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
            {detail.reference_code} • {detail.country} • {detail.entity_type || 'Entity'}
          </div>
          <h2 style={{ margin: '2px 0 4px', fontSize: '1.25rem' }}>{detail.legal_name}</h2>
          {detail.trade_name && (
            <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
              Trade Name / DBA: {detail.trade_name}
            </div>
          )}
        </div>
        <div style={{ textAlign: 'right' }}>
          <StatusBadge status={detail.status} />
          <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: 6 }}>
            Risk Score: <strong>{detail.risk_score}/100</strong> ({detail.risk_tier})
          </div>
          <div className="risk-meter" style={{ width: 140 }}>
            <div style={{ width: `${detail.risk_score}%`, background: riskColor }} />
          </div>
        </div>
      </div>

      {detail.edge_cases_triggered?.length > 0 && (
        <div className="tag-row">
          {detail.edge_cases_triggered.map((ec) => (
            <span key={ec} className="edge-tag">
              {EDGE_CASE_LABELS[ec] || ec}
            </span>
          ))}
        </div>
      )}

      <div
        style={{
          marginTop: 12,
          padding: '10px 12px',
          borderRadius: 9,
          background: '#080e19',
          border: '1px solid var(--border-strong)',
          fontSize: '0.85rem',
        }}
      >
        <strong style={{ color: 'var(--accent)' }}>Decision Reasoning: </strong>
        {detail.decision_summary}
        {detail.llm_insights?.provider && (
          <div style={{ fontSize: '0.73rem', color: 'var(--text-dim)', marginTop: 4 }}>
            Engine: {detail.llm_insights.provider}
          </div>
        )}
      </div>

      <div className="tabs" role="tablist">
        <button
          type="button"
          className={`tab-btn ${tab === 'reasoning' ? 'active' : ''}`}
          onClick={() => setTab('reasoning')}
        >
          <ShieldAlert size={14} style={{ verticalAlign: -2, marginRight: 5 }} />
          Validation Checks ({detail.checks?.length || 0})
        </button>
        <button
          type="button"
          className={`tab-btn ${tab === 'documents' ? 'active' : ''}`}
          onClick={() => setTab('documents')}
        >
          <FileText size={14} style={{ verticalAlign: -2, marginRight: 5 }} />
          Extracted PDFs ({detail.documents?.length || 0})
        </button>
        <button
          type="button"
          className={`tab-btn ${tab === 'comms' ? 'active' : ''}`}
          onClick={() => setTab('comms')}
        >
          <Mail size={14} style={{ verticalAlign: -2, marginRight: 5 }} />
          Vendor Comms & Resubmit
        </button>
        <button
          type="button"
          className={`tab-btn ${tab === 'audit' ? 'active' : ''}`}
          onClick={() => setTab('audit')}
        >
          <History size={14} style={{ verticalAlign: -2, marginRight: 5 }} />
          Review & Audit ({detail.audit_events?.length || 0})
        </button>
      </div>

      {actionError && (
        <div
          style={{
            marginBottom: 12,
            padding: 10,
            borderRadius: 8,
            background: 'var(--rejected-bg)',
            border: '1px solid var(--rejected-border)',
            fontSize: '0.82rem',
          }}
        >
          {actionError}
        </div>
      )}

      {tab === 'reasoning' && (
        <div>
          <div className="kv-grid">
            <div className="kv-item">
              <label>Tax Registration</label>
              <span>
                {detail.tax_id_type}: {detail.tax_id || '—'}
              </span>
            </div>
            <div className="kv-item">
              <label>Bank Account Holder</label>
              <span>{detail.bank_account_holder || '—'}</span>
            </div>
            <div className="kv-item">
              <label>Bank Routing / IBAN</label>
              <span>{detail.iban || detail.routing_or_swift_or_ifsc || '—'}</span>
            </div>
            <div className="kv-item">
              <label>Annual Spend Tier</label>
              <span>
                ${Number(detail.expected_annual_spend_usd || 0).toLocaleString()} ({detail.vendor_category})
              </span>
            </div>
          </div>

          {detail.checks?.map((chk) => (
            <div key={chk.id} className={`check-card sev-${chk.severity}`}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                <strong style={{ fontSize: '0.84rem' }}>
                  {chk.rule_id} <span style={{ color: 'var(--text-dim)', fontWeight: 400 }}>({chk.category})</span>
                </strong>
                <span
                  style={{
                    fontSize: '0.7rem',
                    fontWeight: 700,
                    textTransform: 'uppercase',
                    color:
                      chk.severity === 'critical_reject'
                        ? 'var(--rejected)'
                        : chk.severity === 'action_required'
                          ? 'var(--pending)'
                          : chk.severity === 'pass'
                            ? 'var(--approved)'
                            : 'var(--accent)',
                  }}
                >
                  {chk.severity.replace('_', ' ')}
                </span>
              </div>
              <div style={{ fontSize: '0.83rem', marginTop: 4 }}>{chk.message}</div>
              <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 5 }}>
                <span>Expected: {chk.expected}</span> • <span>Actual: {chk.actual}</span>
              </div>
              {chk.evidence && (
                <div style={{ fontSize: '0.73rem', color: 'var(--text-dim)', marginTop: 3 }}>
                  Evidence: {chk.evidence}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {tab === 'documents' && (
        <div>
          {detail.documents?.length === 0 ? (
            <div style={{ color: 'var(--text-muted)', padding: 16 }}>No documents uploaded.</div>
          ) : (
            detail.documents.map((doc) => {
              const slotMismatch =
                doc.slot_type !== 'other' &&
                doc.detected_doc_type !== doc.slot_type &&
                doc.detected_doc_type !== 'unknown';
              return (
                <div key={doc.id} className="check-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                    <div>
                      <strong style={{ fontSize: '0.88rem' }}>{doc.filename}</strong>
                      <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                        Uploaded Slot: <code>{doc.slot_type}</code> • Classified As:{' '}
                        <code style={{ color: slotMismatch ? 'var(--rejected)' : 'var(--approved)' }}>
                          {doc.detected_doc_type}
                        </code>{' '}
                        • Method: <code>{doc.extraction_method}</code> ({Math.round(doc.ocr_confidence * 100)}% conf)
                      </div>
                    </div>
                    <a
                      className="btn btn-sm"
                      href={getDocumentDownloadUrl(detail.id, doc.id)}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <Download size={13} /> PDF
                    </a>
                  </div>

                  {slotMismatch && (
                    <div
                      style={{
                        marginTop: 8,
                        fontSize: '0.78rem',
                        color: 'var(--pending)',
                        display: 'flex',
                        alignItems: 'center',
                        gap: 6,
                      }}
                    >
                      <AlertTriangle size={14} /> Document mismatch: slot '{doc.slot_type}' received '
                      {doc.detected_doc_type}'.
                    </div>
                  )}

                  <details style={{ marginTop: 8 }}>
                    <summary style={{ cursor: 'pointer', fontSize: '0.78rem', color: 'var(--accent)' }}>
                      Inspect Extracted JSON & OCR Text
                    </summary>
                    <pre className="raw-text-box" style={{ marginTop: 6 }}>
                      {JSON.stringify(doc.extracted_fields, null, 2)}
                    </pre>
                    <div className="raw-text-box" style={{ marginTop: 6 }}>
                      {doc.raw_text || '(No text extracted)'}
                    </div>
                  </details>
                </div>
              );
            })
          )}
        </div>
      )}

      {tab === 'comms' && (
        <div>
          {detail.status === 'approved' ? (
            <div className="check-card sev-pass">
              Vendor is <strong>APPROVED</strong>. No remediation follow-up communication is required.
            </div>
          ) : (
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                <strong style={{ fontSize: '0.86rem' }}>
                  Auto-Generated Vendor Follow-Up ({detail.status.toUpperCase()})
                </strong>
                <button type="button" className="btn btn-sm" onClick={handleCopyEmail}>
                  {copied ? <Check size={13} /> : <Copy size={13} />}
                  {copied ? 'Copied' : 'Copy Message'}
                </button>
              </div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginBottom: 6 }}>
                To: {detail.contact_email || 'vendor-contact'} • Subject: {detail.communication_subject}
              </div>
              <div className="email-box">{detail.communication_body}</div>
            </div>
          )}

          <form
            onSubmit={handleResubmit}
            style={{
              marginTop: 18,
              paddingTop: 14,
              borderTop: '1px solid var(--border)',
            }}
          >
            <h4 style={{ margin: '0 0 8px', fontSize: '0.9rem' }}>
              Vendor Portal Action: Upload Missing or Replacement PDF
            </h4>
            <div className="form-grid">
              <div>
                <label className="field-label">Document Slot</label>
                <select
                  className="input"
                  style={{ width: '100%' }}
                  value={resubmitSlot}
                  onChange={(e) => setResubmitSlot(e.target.value)}
                >
                  <option value="tax_certificate">Tax Certificate (W-9 / GST / VAT)</option>
                  <option value="bank_letter">Bank Verification Letter</option>
                  <option value="incorporation_cert">Certificate of Incorporation</option>
                  <option value="compliance_doc">Compliance / Insurance (COI)</option>
                </select>
              </div>
              <div>
                <label className="field-label">Replacement PDF File</label>
                <input
                  className="input"
                  style={{ width: '100%' }}
                  type="file"
                  accept=".pdf,application/pdf"
                  onChange={(e) => setResubmitFile(e.target.files?.[0] || null)}
                />
              </div>
            </div>
            <button
              type="submit"
              className="btn btn-primary"
              style={{ marginTop: 10 }}
              disabled={!resubmitFile || resubmitting}
            >
              <Upload size={14} /> {resubmitting ? 'Re-running Pipeline...' : 'Upload & Re-Verify'}
            </button>
          </form>
        </div>
      )}

      {tab === 'audit' && (
        <div>
          <form
            onSubmit={handleReviewSubmit}
            style={{
              marginBottom: 16,
              padding: 12,
              borderRadius: 10,
              background: '#080e19',
              border: '1px solid var(--border)',
            }}
          >
            <h4 style={{ margin: '0 0 8px', fontSize: '0.9rem' }}>Human-in-the-Loop Compliance Override</h4>
            <div className="form-grid">
              <div>
                <label className="field-label">Reviewer Name</label>
                <input
                  className="input"
                  style={{ width: '100%' }}
                  value={reviewerName}
                  onChange={(e) => setReviewerName(e.target.value)}
                  required
                />
              </div>
              <div>
                <label className="field-label">Override Status</label>
                <select
                  className="input"
                  style={{ width: '100%' }}
                  value={overrideDecision}
                  onChange={(e) => setOverrideDecision(e.target.value)}
                >
                  <option value="approved">Approved</option>
                  <option value="pending">Pending</option>
                  <option value="rejected">Rejected</option>
                </select>
              </div>
            </div>
            <div style={{ marginTop: 10 }}>
              <label className="field-label">Audit Justification Notes</label>
              <textarea
                className="input"
                style={{ width: '100%', minHeight: 64 }}
                placeholder="Document why you are overriding or confirming the automated decision..."
                value={overrideNotes}
                onChange={(e) => setOverrideNotes(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary" style={{ marginTop: 10 }} disabled={savingReview}>
              {savingReview ? 'Saving...' : 'Record Compliance Decision'}
            </button>
          </form>

          <h4 style={{ margin: '0 0 8px', fontSize: '0.88rem' }}>Immutable Audit Trail</h4>
          {detail.audit_events?.map((ev) => (
            <div key={ev.id} className="check-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.76rem' }}>
                <strong>{ev.event_type}</strong>
                <span style={{ color: 'var(--text-dim)' }}>
                  {ev.actor} • {new Date(ev.timestamp).toLocaleString()}
                </span>
              </div>
              <div style={{ fontSize: '0.82rem', marginTop: 4, color: '#cbd5e1' }}>{ev.details}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
