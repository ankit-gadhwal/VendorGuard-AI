import { CheckCircle2, Clock, Loader2, XCircle } from 'lucide-react';

export const EDGE_CASE_LABELS = {
  EDGE_CASE_1_DBA_VARIANCE: 'EC1A: DBA Variance',
  EDGE_CASE_1_BANK_DIVERSION: 'EC1B: Bank Diversion',
  EDGE_CASE_2_SHARED_BANK_ACCOUNT: 'EC2: Shared Bank Fraud',
  EDGE_CASE_2_DUPLICATE_VENDOR: 'EC2: Duplicate Vendor',
  EDGE_CASE_3_SPEND_TIER_COMPLIANCE: 'EC3: Spend-Tier Compliance',
  EDGE_CASE_4_SCANNED_OCR_CROSS_FIELD: 'EC4: OCR + Cross-Field',
};

export function StatusBadge({ status }) {
  const s = (status || 'pending').toLowerCase();
  if (s === 'approved') {
    return (
      <span className="status-badge status-approved">
        <CheckCircle2 size={13} /> Approved
      </span>
    );
  }
  if (s === 'rejected') {
    return (
      <span className="status-badge status-rejected">
        <XCircle size={13} /> Rejected
      </span>
    );
  }
  if (s === 'processing') {
    return (
      <span className="status-badge status-processing">
        <Loader2 size={13} /> Processing
      </span>
    );
  }
  return (
    <span className="status-badge status-pending">
      <Clock size={13} /> Pending
    </span>
  );
}
