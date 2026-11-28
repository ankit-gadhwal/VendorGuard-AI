import { useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { createSubmission, fetchPresets } from '../api';

const EMPTY_FORM = {
  legal_name: '',
  trade_name: '',
  country: 'US',
  entity_type: 'LLC',
  incorporation_date: '2021-01-15',
  registered_address: '',
  website: '',
  contact_name: '',
  contact_email: '',
  contact_phone: '',
  tax_id: '',
  tax_id_type: 'EIN',
  bank_account_holder: '',
  bank_name: '',
  account_number: '',
  routing_or_swift_or_ifsc: '',
  iban: '',
  currency: 'USD',
  vendor_category: 'Software/SaaS',
  expected_annual_spend_usd: 20000,
  is_related_party_or_pep: false,
};

export default function NewSubmissionModal({ open, onClose, onCreated }) {
  const dialogRef = useRef(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [presets, setPresets] = useState([]);
  const [files, setFiles] = useState({
    tax_certificate: null,
    bank_letter: null,
    incorporation_cert: null,
    compliance_doc: null,
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
      fetchPresets()
        .then((res) => setPresets(res.presets || []))
        .catch(() => {});
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  function updateField(key, val) {
    setForm((prev) => ({ ...prev, [key]: val }));
  }

  function applyPreset(tag) {
    const found = presets.find((p) => p.scenario_tag === tag);
    if (found) setForm({ ...EMPTY_FORM, ...found.form });
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const fileItems = Object.entries(files)
        .filter(([, f]) => Boolean(f))
        .map(([slot, file]) => ({ slot, file }));
      const created = await createSubmission(form, fileItems, false);
      setForm(EMPTY_FORM);
      setFiles({
        tax_certificate: null,
        bank_letter: null,
        incorporation_cert: null,
        compliance_doc: null,
      });
      onCreated(created);
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <dialog
      ref={dialogRef}
      className="modal"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: '1.15rem' }}>Submit New Vendor Onboarding</h2>
          <p style={{ margin: 0, fontSize: '0.8rem', color: 'var(--text-muted)' }}>
            Triggers async FastAPI PyMuPDF + OCR extraction, rule validation, and decision engine.
          </p>
        </div>
        <button type="button" className="btn btn-sm" onClick={onClose} aria-label="Close modal">
          <X size={15} />
        </button>
      </div>

      {presets.length > 0 && (
        <div style={{ marginBottom: 14 }}>
          <label className="field-label">Quick-Fill Test Preset (Optional)</label>
          <select
            className="input"
            style={{ width: '100%' }}
            defaultValue=""
            onChange={(e) => applyPreset(e.target.value)}
          >
            <option value="">-- Choose a preset to pre-populate form fields --</option>
            {presets.map((p) => (
              <option key={p.scenario_tag} value={p.scenario_tag}>
                {p.label} ({p.scenario_tag})
              </option>
            ))}
          </select>
        </div>
      )}

      {error && (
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
          {error}
        </div>
      )}

      <form onSubmit={handleSubmit}>
        <div className="form-grid">
          <div>
            <label className="field-label">Legal Name *</label>
            <input
              className="input"
              style={{ width: '100%' }}
              value={form.legal_name}
              onChange={(e) => updateField('legal_name', e.target.value)}
              required
            />
          </div>
          <div>
            <label className="field-label">Trade Name / DBA</label>
            <input
              className="input"
              style={{ width: '100%' }}
              value={form.trade_name}
              onChange={(e) => updateField('trade_name', e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">Country (ISO 2-letter) *</label>
            <select
              className="input"
              style={{ width: '100%' }}
              value={form.country}
              onChange={(e) => updateField('country', e.target.value)}
            >
              <option value="US">US — United States</option>
              <option value="IN">IN — India</option>
              <option value="GB">GB — United Kingdom</option>
              <option value="DE">DE — Germany</option>
              <option value="CA">CA — Canada</option>
              <option value="SG">SG — Singapore</option>
              <option value="AE">AE — UAE</option>
            </select>
          </div>
          <div>
            <label className="field-label">Tax ID *</label>
            <input
              className="input"
              style={{ width: '100%' }}
              placeholder="e.g. 84-3920145 or 29AABCK4821M1Z5"
              value={form.tax_id}
              onChange={(e) => updateField('tax_id', e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">Tax ID Type</label>
            <input
              className="input"
              style={{ width: '100%' }}
              value={form.tax_id_type}
              onChange={(e) => updateField('tax_id_type', e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">Contact Email *</label>
            <input
              className="input"
              style={{ width: '100%' }}
              type="email"
              value={form.contact_email}
              onChange={(e) => updateField('contact_email', e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">Bank Account Holder *</label>
            <input
              className="input"
              style={{ width: '100%' }}
              value={form.bank_account_holder}
              onChange={(e) => updateField('bank_account_holder', e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">Bank Name *</label>
            <input
              className="input"
              style={{ width: '100%' }}
              value={form.bank_name}
              onChange={(e) => updateField('bank_name', e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">Account Number *</label>
            <input
              className="input"
              style={{ width: '100%' }}
              value={form.account_number}
              onChange={(e) => updateField('account_number', e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">Routing / IFSC / SWIFT</label>
            <input
              className="input"
              style={{ width: '100%' }}
              value={form.routing_or_swift_or_ifsc}
              onChange={(e) => updateField('routing_or_swift_or_ifsc', e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">IBAN (EU / UK / AE)</label>
            <input
              className="input"
              style={{ width: '100%' }}
              value={form.iban}
              onChange={(e) => updateField('iban', e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">Expected Annual Spend (USD)</label>
            <input
              className="input"
              style={{ width: '100%' }}
              type="number"
              min="0"
              value={form.expected_annual_spend_usd}
              onChange={(e) => updateField('expected_annual_spend_usd', Number(e.target.value))}
            />
          </div>
          <div>
            <label className="field-label">Incorporation Date</label>
            <input
              className="input"
              style={{ width: '100%' }}
              type="date"
              value={form.incorporation_date}
              onChange={(e) => updateField('incorporation_date', e.target.value)}
            />
          </div>
          <div>
            <label className="field-label">Registered Address *</label>
            <input
              className="input"
              style={{ width: '100%' }}
              value={form.registered_address}
              onChange={(e) => updateField('registered_address', e.target.value)}
            />
          </div>
        </div>

        <h4 style={{ margin: '16px 0 8px', fontSize: '0.88rem' }}>Supporting PDF Documents</h4>
        <div className="form-grid">
          {[
            ['tax_certificate', 'Tax Certificate (W-9 / GST / VAT)'],
            ['bank_letter', 'Bank Verification Letter'],
            ['incorporation_cert', 'Certificate of Incorporation'],
            ['compliance_doc', 'Compliance / Insurance (COI)'],
          ].map(([slot, label]) => (
            <div key={slot}>
              <label className="field-label">{label}</label>
              <input
                className="input"
                style={{ width: '100%' }}
                type="file"
                accept=".pdf,application/pdf"
                onChange={(e) =>
                  setFiles((prev) => ({ ...prev, [slot]: e.target.files?.[0] || null }))
                }
              />
            </div>
          ))}
        </div>

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10, marginTop: 18 }}>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting ? 'Submitting...' : 'Submit for Automated Verification'}
          </button>
        </div>
      </form>
    </dialog>
  );
}
