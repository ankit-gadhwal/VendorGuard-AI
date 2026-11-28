import { BrainCircuit, FileUp, ScanText, ShieldCheck } from 'lucide-react';

const STAGES = [
  {
    step: 1,
    icon: FileUp,
    title: '1. Vendor Submission',
    desc: 'Structured form + multi-slot PDF upload',
  },
  {
    step: 2,
    icon: ScanText,
    title: '2. Document Extraction',
    desc: 'PyMuPDF text + RapidOCR + Groq/LLM parsing',
  },
  {
    step: 3,
    icon: ShieldCheck,
    title: '3. Validation Engine',
    desc: 'Completeness, MOD-97/ABA/Tax & cross-field rules',
  },
  {
    step: 4,
    icon: BrainCircuit,
    title: '4. Decision Engine',
    desc: 'Risk score, Approved/Pending/Rejected & comms',
  },
];

export default function WorkflowDiagram() {
  return (
    <section className="workflow-strip" aria-label="Onboarding processing pipeline">
      {STAGES.map(({ step, icon: Icon, title, desc }) => (
        <div key={step} className="workflow-node">
          <div className="step-num">
            <Icon size={14} />
          </div>
          <div>
            <h4>{title}</h4>
            <p>{desc}</p>
          </div>
        </div>
      ))}
    </section>
  );
}
