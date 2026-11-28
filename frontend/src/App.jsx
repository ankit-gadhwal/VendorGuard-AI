import { useCallback, useEffect, useRef, useState } from 'react';
import { BookOpen, Plus, RefreshCw, ShieldCheck, X } from 'lucide-react';
import {
  fetchEdgeCases,
  fetchMetrics,
  fetchSubmissionDetail,
  fetchSubmissions,
  resetDemoData,
} from './api';
import DashboardStats from './components/DashboardStats';
import NewSubmissionModal from './components/NewSubmissionModal';
import SubmissionDetail from './components/SubmissionDetail';
import SubmissionsTable from './components/SubmissionsTable';
import WorkflowDiagram from './components/WorkflowDiagram';

export default function App() {
  const [metrics, setMetrics] = useState(null);
  const [submissions, setSubmissions] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [selectedDetail, setSelectedDetail] = useState(null);
  const [statusFilter, setStatusFilter] = useState('all');
  const [edgeFilter, setEdgeFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [modalOpen, setModalOpen] = useState(false);
  const [edgeGuideOpen, setEdgeGuideOpen] = useState(false);
  const [edgeCases, setEdgeCases] = useState([]);
  const [resetting, setResetting] = useState(false);
  const guideDialogRef = useRef(null);

  const loadList = useCallback(async () => {
    const [m, list] = await Promise.all([
      fetchMetrics(),
      fetchSubmissions({ status: statusFilter, search, edgeCase: edgeFilter }),
    ]);
    setMetrics(m);
    setSubmissions(list);
    if (list.length > 0 && (!selectedId || !list.some((s) => s.id === selectedId))) {
      setSelectedId(list[0].id);
    }
  }, [statusFilter, search, edgeFilter, selectedId]);

  useEffect(() => {
    loadList().catch(console.error);
  }, [loadList]);

  useEffect(() => {
    if (!selectedId) {
      setSelectedDetail(null);
      return;
    }
    let timer;
    const loadDetail = async () => {
      const d = await fetchSubmissionDetail(selectedId);
      setSelectedDetail(d);
      if (d.status === 'processing') {
        timer = setTimeout(loadDetail, 1200);
      }
    };
    loadDetail().catch(console.error);
    return () => clearTimeout(timer);
  }, [selectedId]);

  useEffect(() => {
    const dlg = guideDialogRef.current;
    if (!dlg) return;
    if (edgeGuideOpen && !dlg.open) {
      dlg.showModal();
      fetchEdgeCases()
        .then((res) => setEdgeCases(res.edge_cases || []))
        .catch(() => {});
    } else if (!edgeGuideOpen && dlg.open) {
      dlg.close();
    }
  }, [edgeGuideOpen]);

  async function handleResetDemo() {
    setResetting(true);
    try {
      await resetDemoData();
      setSelectedId(null);
      await loadList();
    } finally {
      setResetting(false);
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-icon">
            <ShieldCheck size={22} />
          </div>
          <div>
            <h1>VendorVerify AI</h1>
            <p>Automated Vendor Onboarding, OCR Extraction & Risk Decision Engine</p>
          </div>
        </div>

        <div className="topbar-actions">
          <button type="button" className="btn" onClick={() => setEdgeGuideOpen(true)}>
            <BookOpen size={15} /> Edge Cases Architecture
          </button>
          <button type="button" className="btn" onClick={handleResetDemo} disabled={resetting}>
            <RefreshCw size={15} /> {resetting ? 'Seeding...' : 'Reset Demo Scenarios'}
          </button>
          <button type="button" className="btn btn-primary" onClick={() => setModalOpen(true)}>
            <Plus size={15} /> New Vendor Submission
          </button>
        </div>
      </header>

      <WorkflowDiagram />
      <DashboardStats metrics={metrics} />

      <main className="main-layout">
        <SubmissionsTable
          submissions={submissions}
          selectedId={selectedId}
          onSelect={setSelectedId}
          statusFilter={statusFilter}
          onStatusFilter={setStatusFilter}
          edgeFilter={edgeFilter}
          onEdgeFilter={setEdgeFilter}
          search={search}
          onSearch={setSearch}
        />

        <SubmissionDetail
          detail={selectedDetail}
          onUpdated={(updated) => {
            setSelectedDetail(updated);
            loadList().catch(console.error);
          }}
        />
      </main>

      <NewSubmissionModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreated={(created) => {
          setSelectedId(created.id);
          loadList().catch(console.error);
        }}
      />

      <dialog
        ref={guideDialogRef}
        className="modal"
        onCancel={(e) => {
          e.preventDefault();
          setEdgeGuideOpen(false);
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
          <h2 style={{ margin: 0, fontSize: '1.15rem' }}>Designed Non-Trivial Edge Cases</h2>
          <button type="button" className="btn btn-sm" onClick={() => setEdgeGuideOpen(false)}>
            <X size={15} />
          </button>
        </div>
        {edgeCases.map((ec) => (
          <div key={ec.code} className="check-card" style={{ marginBottom: 10 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
              <strong>{ec.title}</strong>
              <span className="edge-tag">{ec.expected_outcome}</span>
            </div>
            <div style={{ fontSize: '0.82rem', color: '#cbd5e1', marginTop: 6 }}>{ec.why_non_trivial}</div>
            <button
              type="button"
              className="btn btn-sm"
              style={{ marginTop: 8 }}
              onClick={() => {
                setEdgeFilter(ec.code);
                setStatusFilter('all');
                setEdgeGuideOpen(false);
              }}
            >
              Filter Queue to This Edge Case
            </button>
          </div>
        ))}
      </dialog>
    </div>
  );
}
