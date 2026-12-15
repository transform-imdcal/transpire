"use client";

import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  CircleDollarSign,
  Clock3,
  FileText,
  Gauge,
  Info,
  Lightbulb,
  Paperclip,
  Pencil,
  Route,
  RotateCcw,
  Save,
  Sparkles,
  Target,
  UserCircle2,
  WalletCards,
} from "lucide-react";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import { FormEvent, ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { SelectField } from "@/components/ui/select-field";
import { apiRequest } from "@/lib/api";
import { useSession } from "@/lib/use-session";
import { canContribute } from "@/lib/roles";
import { GuidedTour, startTour, useTour } from "@/components/ui/guided-tour";
import { queueFlashToast } from "@/components/ui/flash-toast";
import { IdeaAttachments } from "@/components/ideas/idea-attachments";
import { HowToMenu } from "@/components/learn/how-to-menu";
import { routeFor, type FlowNode } from "@/lib/approval-flow";
import { submitIdeaTourSteps, SUBMIT_IDEA_TOUR_VERSION } from "./submit-idea-tour";
import styles from "./submission.module.css";

type Item = {
  id: string;
  code: string;
  name: string;
  parent_id: string | null;
  site_ids: string[];
  applies_to_all_sites: boolean;
  guidance: Record<string, string>;
};
type ApprovalStage = {
  key: string;
  name: string;
  approver_role: string;
  assignee_name: string | null;
  assignee_email: string | null;
  assignee_status: "active" | "pending" | null;
  sla_hours: number;
  required: boolean;
  parallel_with_previous?: boolean;
};
type ApprovalContract = {
  id: string;
  name: string;
  description: string;
  version: number;
  stages: ApprovalStage[];
  flow?: FlowNode[];
};
type Catalog = {
  sites: Item[];
  departments: Item[];
  categories: Item[];
  subcategories: Item[];
  capex_subtypes?: Item[];
  approval_contract: ApprovalContract | null;
  default_site_id?: string | null;
  default_department_id?: string | null;
};
type IdeaRecord = { id: string; reference: string; status: string; draft_step: number };
type EditableIdea = {
  id: string; reference: string; status: "draft" | "needs_correction" | "submitted"; edit_mode?: "owner" | "reviewer"; updated_at: string; correction_reason: string | null; draft_step: number;
  idea_type: "kaizen" | "project"; project_category: string | null; project_subtype: string | null;
  site_id: string | null; department_id: string | null; category_id: string | null; subcategory_id: string | null;
  title: string; problem_statement: string; business_case: string; measure_name?: string; current_state: string; baseline_uom: string; target_state: string; target_uom: string; target_completion_date: string | null;
  impacts: string[]; estimated_annual_saving: string | null; cost_avoidance: string | null; investment_required: string | null; financial_currency?: string; impact_comment?: string; financial_comment?: string;
};
type FormState = {
  idea_type: "kaizen" | "project";
  project_category: string;
  project_subtype: string;
  site_id: string;
  department_id: string;
  category_id: string;
  subcategory_id: string;
  title: string;
  problem_statement: string;
  business_case: string;
  measure_name: string;
  current_state: string;
  baseline_uom: string;
  target_state: string;
  target_uom: string;
  target_completion_date: string;
  impacts: string[];
  estimated_annual_saving: string;
  cost_avoidance: string;
  investment_required: string;
  financial_currency: string;
  impact_comment: string;
  financial_comment: string;
};

const emptyCatalog: Catalog = {
  sites: [],
  departments: [],
  categories: [],
  subcategories: [],
  capex_subtypes: [],
  approval_contract: null,
};
const initialForm: FormState = {
  idea_type: "kaizen",
  project_category: "",
  project_subtype: "",
  site_id: "",
  department_id: "",
  category_id: "",
  subcategory_id: "",
  title: "",
  problem_statement: "",
  business_case: "",
  measure_name: "",
  current_state: "",
  baseline_uom: "",
  target_state: "",
  target_uom: "",
  target_completion_date: "",
  impacts: [],
  estimated_annual_saving: "",
  cost_avoidance: "",
  investment_required: "",
  financial_currency: "INR",
  impact_comment: "",
  financial_comment: "",
};
const impacts = [
  { key: "safety", label: "S", name: "Safety", description: "Risk, ergonomics, safe work, environment, and sustainability" },
  { key: "quality", label: "Q", name: "Quality", description: "Defects, compliance, and consistency" },
  { key: "delivery", label: "D", name: "Delivery", description: "Lead time, flow, and reliability" },
  { key: "cost", label: "C", name: "Cost", description: "Waste, spend, and avoidable loss" },
  { key: "productivity", label: "P", name: "People", description: "Skills, engagement, productivity and well-being" },
];
const pillarName = (key: string | undefined) => impacts.find((item) => item.key === key)?.name;
const projectSubtypes: Record<string, string[]> = {
  "Lean Six Sigma": ["White Belt", "Yellow Belt", "Green Belt"],
  // Improvement projects don't take a sub-category.
  "Improvement Project": [],
  // Capex sub-categories come from the workspace register (Administration → CAPEX sub-categories).
  "Capex Project": [],
};
const currencies = [
  { code: "INR", symbol: "₹", name: "Indian rupee" },
  { code: "USD", symbol: "$", name: "US dollar" },
  { code: "EUR", symbol: "€", name: "Euro" },
  { code: "GBP", symbol: "£", name: "British pound" },
  { code: "AED", symbol: "AED", name: "UAE dirham" },
  { code: "SGD", symbol: "S$", name: "Singapore dollar" },
  { code: "JPY", symbol: "¥", name: "Japanese yen" },
  { code: "CNY", symbol: "CN¥", name: "Chinese yuan" },
];
const symbolFor = (code: string) => currencies.find((item) => item.code === code)?.symbol ?? code;
const stepCopy = [
  { label: "Impact & type", short: "SQDCP, type and category" },
  { label: "Idea details", short: "Problem and actions" },
  { label: "Value", short: "Estimate and evidence" },
  { label: "Review & submit", short: "Check and send" },
];
export function IdeaSubmission({ resumeIdeaId }: { resumeIdeaId?: string }) {
  const router = useRouter();
  const { session, loading } = useSession();
  const [catalog, setCatalog] = useState<Catalog>(emptyCatalog);
  const [form, setForm] = useState<FormState>(initialForm);
  const [step, setStep] = useState(1);
  const [draft, setDraft] = useState<IdeaRecord | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<keyof FormState, boolean>>>({});
  const [fxRate, setFxRate] = useState<{ rate: string; rate_date: string; source: string } | null>(null);
  const [fxUnavailable, setFxUnavailable] = useState(false);
  const [resumeLoading, setResumeLoading] = useState(Boolean(resumeIdeaId));
  const [correctionReason, setCorrectionReason] = useState("");
  // An approver (or the submitter's HoD) correcting an idea that is in approval.
  const [reviewing, setReviewing] = useState(false);
  const feedbackRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (session && !canContribute(session.roles)) router.replace("/home");
  }, [router, session]);

  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(() => {
      apiRequest("/ideas/submission-catalog")
        .then(async (response) => {
          if (response.status === 401) return router.replace("/sign-in");
          if (!response.ok) throw new Error();
          const loaded = (await response.json()) as Catalog;
          setCatalog(loaded);
          // A new idea starts with the person's own site and department (from HR or their profile).
          if (!resumeIdeaId) setForm((current) => ({ ...current, site_id: current.site_id || loaded.default_site_id || "", department_id: current.department_id || loaded.default_department_id || "" }));
        })
        .catch(() =>
          setError(
            "The submission catalogue could not be loaded. Confirm the backend is available, then reload this page.",
          ),
        );
    }, 0);
    return () => window.clearTimeout(timer);
  }, [resumeIdeaId, router, session]);

  useEffect(() => {
    if (!session) return;
    apiRequest("/ideas/exchange-rate")
      .then(async (response) => {
        if (!response.ok) throw new Error();
        setFxRate(await response.json() as { rate: string; rate_date: string; source: string });
      })
      .catch(() => setFxUnavailable(true));
  }, [session]);

  useEffect(() => {
    if (!session || !resumeIdeaId) return;
    apiRequest(`/ideas/${resumeIdeaId}/edit`)
      .then(async (response) => {
        const body = await response.json().catch(() => null) as EditableIdea | { detail?: string } | null;
        if (!response.ok) throw new Error((body as { detail?: string } | null)?.detail ?? "This idea can no longer be edited.");
        const editable = body as EditableIdea;
        setForm(toFormState(editable));
        setDraft({ id: editable.id, reference: editable.reference, status: editable.status, draft_step: editable.draft_step });
        const reviewer = editable.edit_mode === "reviewer";
        setReviewing(reviewer);
        setStep(reviewer ? 1 : editable.draft_step);
        setCorrectionReason(editable.correction_reason ?? "");
      })
      .catch((reason: Error) => setError(reason.message))
      .finally(() => setResumeLoading(false));
  }, [resumeIdeaId, session]);

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setFieldErrors((current) => {
      if (!current[key]) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });
  };
  const showError = (text: string, fieldId?: string) => {
    setMessage("");
    setError(text);
    window.requestAnimationFrame(() => {
      const target = fieldId ? document.getElementById(fieldId) : feedbackRef.current;
      target?.focus({ preventScroll: true });
      target?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  };
  const departments = useMemo(
    () =>
      catalog.departments.filter(
        (item) =>
          !form.site_id ||
          item.applies_to_all_sites ||
          item.site_ids.includes(form.site_id) ||
          item.parent_id === form.site_id,
      ),
    [catalog.departments, form.site_id],
  );
  const currencyCode = form.financial_currency || "INR";
  const currencySymbol = symbolFor(currencyCode);
  // Categories belong to one SQDCP pillar; offer those of the pillars picked above.
  const categories = useMemo(() => {
    const picked = catalog.categories.filter((item) => !form.impacts.length || form.impacts.includes(item.guidance.pillar ?? "cost") || item.id === form.category_id);
    const order = (item: Item) => Math.max(0, impacts.findIndex((impact) => impact.key === (item.guidance.pillar ?? "cost")));
    return [...picked].sort((a, b) => order(a) - order(b));
  }, [catalog.categories, form.category_id, form.impacts]);
  const subcategories = useMemo(
    () => catalog.subcategories.filter((item) => item.parent_id === form.category_id),
    [catalog.subcategories, form.category_id],
  );
  const selectedSite = catalog.sites.find((item) => item.id === form.site_id);
  const selectedDepartment = catalog.departments.find((item) => item.id === form.department_id);
  const selectedCategory = catalog.categories.find((item) => item.id === form.category_id);
  const selectedSubcategory = catalog.subcategories.find((item) => item.id === form.subcategory_id);
  const benefit = Number(form.estimated_annual_saving) + Number(form.cost_avoidance);
  const payback = Number(form.investment_required) > 0 && benefit > 0
    ? (Number(form.investment_required) / benefit) * 12
    : null;
  const asUsd = (value: string) => value && fxRate && form.financial_currency === "INR"
    ? new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 }).format(Number(value) * Number(fxRate.rate))
    : null;

  const routeStages = catalog.approval_contract ? routeFor(catalog.approval_contract.stages, catalog.approval_contract.flow, {
    idea_type: form.idea_type, project_category: form.project_category, impacts: form.impacts, site_id: form.site_id, department_id: form.department_id, category_id: form.category_id,
  }) : [];

  const subtypesFor = (projectCategory: string) => projectCategory === "Capex Project"
    ? (catalog.capex_subtypes ?? []).map((item) => item.name)
    : projectSubtypes[projectCategory] ?? [];
  const needsSubtype = form.idea_type === "project" && subtypesFor(form.project_category).length > 0;

  const selectSubcategory = (id: string) => {
    const guidance = catalog.subcategories.find((item) => item.id === id)?.guidance;
    setFieldErrors((current) => ({ ...current, subcategory_id: false }));
    setForm((current) => ({
      ...current,
      subcategory_id: id,
      title: current.title || guidance?.title_template || "",
      problem_statement: current.problem_statement || guidance?.problem || "",
      business_case: current.business_case || guidance?.business_case || "",
      measure_name: current.measure_name || guidance?.kpi?.slice(0, 160) || "",
    }));
  };

  const payload = () => ({
    ...form,
    // One unit of measure for both states: the target uses the current state's unit.
    target_uom: form.baseline_uom,
    draft_step: step,
    project_subtype: needsSubtype ? form.project_subtype : "",
    site_id: form.site_id || null,
    department_id: form.department_id || null,
    category_id: form.category_id || null,
    subcategory_id: form.subcategory_id || null,
    target_completion_date: form.target_completion_date || null,
    estimated_annual_saving: form.estimated_annual_saving || null,
    cost_avoidance: form.cost_avoidance || null,
    investment_required: form.investment_required || null,
  });

  const saveDraft = async () => {
    setBusy("save");
    setError("");
    setMessage("");
    try {
      const response = await apiRequest(draft ? `/ideas/${draft.id}` : "/ideas", {
        method: draft ? "PUT" : "POST",
        body: JSON.stringify(payload()),
      });
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail ?? "The draft could not be saved.");
      }
      const record = (await response.json()) as IdeaRecord;
      setDraft(record);
      setMessage(`Draft ${record.reference} saved. You can continue editing this idea.`);
      return record;
    } catch (reason) {
      showError(reason instanceof Error ? reason.message : "The draft could not be saved.");
      return null;
    } finally {
      setBusy("");
    }
  };

  const saveReviewEdit = async () => {
    if (!draft) return;
    let leaving = false;
    setBusy("submit"); setError(""); setMessage("");
    try {
      const response = await apiRequest(`/ideas/${draft.id}/review-edit`, { method: "PUT", body: JSON.stringify(payload()) });
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
        throw new Error(typeof body?.detail === "string" ? body.detail : "Your changes could not be saved.");
      }
      queueFlashToast(`Changes to ${draft.reference} saved. The submitter and other approvers see the updated idea.`);
      leaving = true;
      router.replace(`/ideas/${draft.id}#approval`);
    } catch (reason) {
      showError(reason instanceof Error ? reason.message : "Your changes could not be saved.");
    } finally {
      if (!leaving) setBusy("");
    }
  };

  const ensureDraft = async () => draft?.id ?? (await saveDraft())?.id ?? null;

  const submit = async () => {
    let leaving = false;
    setBusy("submit");
    setError("");
    setMessage("");
    try {
      let record = draft;
      if (!record) {
        const created = await apiRequest("/ideas", {
          method: "POST",
          body: JSON.stringify(payload()),
        });
        if (!created.ok) {
          const body = (await created.json().catch(() => null)) as { detail?: string } | null;
          throw new Error(body?.detail ?? "The draft could not be prepared.");
        }
        record = (await created.json()) as IdeaRecord;
        setDraft(record);
      }
      const correcting = record.status === "needs_correction";
      const response = await apiRequest(`/ideas/${record.id}/${correcting ? "resubmit" : "submit"}`, {
        method: "POST",
        body: JSON.stringify(payload()),
      });
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail ?? `The idea could not be ${correcting ? "resubmitted" : "submitted"}.`);
      }
      const result = (await response.json()) as IdeaRecord;
      queueFlashToast(correcting ? `${result.reference} resubmitted to your approvers.` : `${result.reference} submitted. We'll let you know when your approvers decide.`);
      leaving = true;
      router.replace("/home");
    } catch (reason) {
      showError(reason instanceof Error ? reason.message : "The idea could not be submitted.");
    } finally {
      // Stay "Submitting…" while Home loads, so the button can't be pressed twice.
      if (!leaving) setBusy("");
    }
  };

  const tour = useTour("submit_idea", SUBMIT_IDEA_TOUR_VERSION, Boolean(session && canContribute(session.roles) && !resumeLoading && step === 1));

  const goToStep = (target: number) => {
    setError("");
    setFieldErrors({});
    setStep(target);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const back = () => {
    if (step === 1) router.push("/ideas");
    else goToStep(step - 1);
  };

  const next = () => {
    if (step === 1) {
      const missing: Partial<Record<keyof FormState, boolean>> = {};
      if (!form.impacts.length) missing.impacts = true;
      if (form.idea_type === "project" && !form.project_category) missing.project_category = true;
      if (needsSubtype && !form.project_subtype) missing.project_subtype = true;
      if (!form.category_id) missing.category_id = true;
      if (!form.subcategory_id) missing.subcategory_id = true;
      if (Object.keys(missing).length) {
        setFieldErrors(missing);
        const firstId = missing.impacts ? "impact-safety" : missing.project_category ? "project-category" : missing.project_subtype ? "project-subtype" : missing.category_id ? "category" : "subcategory";
        return showError(missing.impacts ? "Select at least one SQDCP pillar the idea improves." : "Complete the highlighted classification fields before continuing.", firstId);
      }
    }
    if (step === 2) {
      const missing: Partial<Record<keyof FormState, boolean>> = {};
      if (!form.title.trim()) missing.title = true;
      if (!form.problem_statement.trim()) missing.problem_statement = true;
      if (!form.business_case.trim()) missing.business_case = true;
      if (!form.measure_name.trim()) missing.measure_name = true;
      if (!form.current_state.trim()) missing.current_state = true;
      if (!form.target_state.trim()) missing.target_state = true;
      if (Object.keys(missing).length) {
        setFieldErrors(missing);
        const firstId = missing.title ? "idea-title" : missing.problem_statement ? "problem-statement" : missing.business_case ? "business-case" : missing.measure_name ? "measure-name" : missing.current_state ? "current-state" : "target-state";
        return showError("Complete the highlighted idea details before continuing.", firstId);
      }
    }
    goToStep(Math.min(4, step + 1));
  };

  if (loading || !session || resumeLoading) {
    return <main className={styles.loading}>Preparing your idea workspace…</main>;
  }

  const showContinue = step < 4;
  const nextDestination = step < 4 ? stepCopy[step].label : "";
  const backDestination = step > 1 ? stepCopy[step - 2].label : "";

  return (
    <AdminShell
      session={session}
      active="submit"
      eyebrow={reviewing ? "In approval" : draft?.status === "needs_correction" ? "Correction requested" : draft ? "Draft idea" : undefined}
      title={reviewing && draft ? `Edit ${draft.reference}` : draft?.status === "needs_correction" ? `Correct ${draft.reference}` : draft ? `Continue ${draft.reference}` : "Submit an idea"}
      description={undefined}
      actions={<HowToMenu className={styles.secondary} onTour={() => { if (step !== 1) goToStep(1); startTour("submit_idea"); }} />}
    >
      {reviewing && draft ? <section className={styles.correctionBanner}><Pencil size={20} /><div><p>Approver edit</p><h2>You are editing this idea as an approver</h2><span>Your changes are saved to the idea straight away and recorded in the audit log. The approval route stays the same.</span></div><Link href={`/ideas/${draft.id}#approval`}>Back to approval</Link></section> : null}
      {draft?.status === "needs_correction" ? <section className={styles.correctionBanner}><RotateCcw size={20} /><div><p>Approver feedback</p><h2>Changes requested</h2><span>{correctionReason || "Update the idea and resubmit it."}</span></div><Link href={`/ideas/${draft.id}#approval`}>View approval history</Link></section> : null}
      <nav className={styles.stepNavigation} aria-label="Idea submission progress">
        <ol className={styles.steps} data-tour="submit-steps">
          {stepCopy.map((item, index) => {
            const number = index + 1;
            return (
              <li
                key={item.label}
                data-tour={`submit-step-${number}`}
                data-active={step === number}
                data-complete={step > number}
                aria-current={step === number ? "step" : undefined}
              >
                <span>{step > number ? <Check size={14} /> : number}</span>
                <div><strong>{item.label}{step > number ? <span className={styles.visuallyHidden}> (completed)</span> : null}</strong><small>{item.short}</small></div>
              </li>
            );
          })}
        </ol>
        <p>Step {step} of 4 · {stepCopy[step - 1].short}</p>
      </nav>

      <div ref={feedbackRef} className={styles.toastStack} tabIndex={-1}>
        {error ? <DismissibleNotice tone="error" onDismiss={() => setError("")}>{error}</DismissibleNotice> : null}
        {message ? <DismissibleNotice onDismiss={() => setMessage("")}>{message}</DismissibleNotice> : null}
      </div>

      <form className={styles.form} onSubmit={(event: FormEvent) => event.preventDefault()}>
        {step === 1 ? (
          <section aria-labelledby="step-one-title">
            <SectionHeading
              id="step-one-title"
              icon={<Lightbulb size={20} />}
              title="What does it improve?"
            />

            <FormSection tour="submit-impact" icon={<Gauge size={18} />} title="Which SQDCP pillars does it improve?" description="Select all that apply. The categories below follow your choice." required>
              <fieldset className={styles.impactSet} data-invalid={Boolean(fieldErrors.impacts)}>
                <legend className={styles.visuallyHidden}>SQDCP impact dimensions</legend>
                {impacts.map((impact) => {
                  const active = form.impacts.includes(impact.key);
                  return (
                    <button id={`impact-${impact.key}`} key={impact.key} type="button" aria-pressed={active} data-active={active} onClick={() => update("impacts", active ? form.impacts.filter((value) => value !== impact.key) : [...form.impacts, impact.key])}>
                      <span>{impact.label}</span>
                      <div><strong>{impact.name}</strong><small>{impact.description}</small></div>
                      <i>{active ? <Check size={14} /> : null}</i>
                    </button>
                  );
                })}
              </fieldset>
            </FormSection>
            {catalog.sites.length || catalog.departments.length ? <FormSection
              tour="submit-context"
              icon={<UserCircle2 size={18} />}
              title="Where does it happen?"
            >
              <div className={styles.grid}>
                <div className={styles.selectWithHelp}>
                  <SelectField
                    id="site"
                    name="site_id"
                    label="Site"
                    value={form.site_id}
                    onChange={(value) =>
                      setForm((current) => ({ ...current, site_id: value, department_id: "" }))
                    }
                    options={[
                      { value: "", label: catalog.sites.length ? "Select a site" : "No sites configured" },
                      ...catalog.sites.map((item) => ({ value: item.id, label: item.name, description: item.code })),
                    ]}
                  />
                </div>
                <div className={styles.selectWithHelp}>
                  <SelectField
                    id="department"
                    name="department_id"
                    label="Department"
                    value={form.department_id}
                    onChange={(value) => update("department_id", value)}
                    disabled={!departments.length}
                    options={[
                      { value: "", label: departments.length ? "Select a department" : "Choose a site first" },
                      ...departments.map((item) => ({ value: item.id, label: item.name })),
                    ]}
                  />
                </div>
              </div>
            </FormSection> : null}

            <FormSection
              tour="submit-type"
              icon={<Target size={18} />}
              title="Kaizen or project?"
            >
              <div className={styles.typeChoice} role="radiogroup" aria-label="Improvement type">
                <button
                  type="button"
                  role="radio"
                  aria-checked={form.idea_type === "kaizen"}
                  data-active={form.idea_type === "kaizen"}
                  onClick={() => update("idea_type", "kaizen")}
                >
                  <span className={styles.radioDot} aria-hidden="true" />
                  <span className={styles.choiceCopy}>
                    <strong><Sparkles size={17} aria-hidden="true" />Kaizen</strong>
                    <small>A quick, local improvement your team can try within the current process.</small>
                  </span>
                  
                </button>
                <button
                  type="button"
                  role="radio"
                  aria-checked={form.idea_type === "project"}
                  data-active={form.idea_type === "project"}
                  onClick={() => update("idea_type", "project")}
                >
                  <span className={styles.radioDot} aria-hidden="true" />
                  <span className={styles.choiceCopy}>
                    <strong><Route size={17} aria-hidden="true" />Project</strong>
                    <small>A bigger change that needs a plan, investment or several teams.</small>
                  </span>
                  
                </button>
              </div>
              {form.idea_type === "project" ? (
                <div className={styles.progressiveBlock}>
                  <div className={styles.grid}>
                    <SelectField
                      id="project-category"
                      name="project_category"
                      label="Project category"
                      value={form.project_category}
                      onChange={(value) => {
                        setForm((current) => ({ ...current, project_category: value, project_subtype: "" }));
                        setFieldErrors((current) => ({ ...current, project_category: false, project_subtype: false }));
                      }}
                      invalid={Boolean(fieldErrors.project_category)}
                      options={[{ value: "", label: "Select a project category" }, ...Object.keys(projectSubtypes).map((value) => ({ value, label: value }))]}
                    />
                    {!form.project_category || needsSubtype ? <SelectField
                      id="project-subtype"
                      name="project_subtype"
                      label="Project subtype"
                      value={form.project_subtype}
                      onChange={(value) => update("project_subtype", value)}
                      invalid={Boolean(fieldErrors.project_subtype)}
                      disabled={!form.project_category}
                      options={[{ value: "", label: form.project_category ? "Select a project subtype" : "Choose a category first" }, ...subtypesFor(form.project_category).map((value) => ({ value, label: value }))]}
                    /> : null}
                  </div>
                </div>
              ) : null}
            </FormSection>

            <FormSection
              tour="submit-classification"
              icon={<Gauge size={18} />}
              title="Area of improvement"
              required
            >
              <div className={styles.grid}>
                <div className={styles.selectWithHelp}>
                  <SelectField
                    id="category"
                    name="category_id"
                    label="Category"
                    value={form.category_id}
                    onChange={(value) => {
                      setForm((current) => ({ ...current, category_id: value, subcategory_id: "" }));
                      setFieldErrors((current) => ({ ...current, category_id: false, subcategory_id: false }));
                    }}
                    invalid={Boolean(fieldErrors.category_id)}
                    options={[{ value: "", label: categories.length ? "Select a category" : "Pick a pillar first" }, ...categories.map((item) => ({ value: item.id, label: item.name, description: pillarName(item.guidance.pillar ?? "cost") }))]}
                  />
                </div>
                <div className={styles.selectWithHelp}>
                  <SelectField
                    id="subcategory"
                    name="subcategory_id"
                    label="Subcategory"
                    value={form.subcategory_id}
                    onChange={selectSubcategory}
                    invalid={Boolean(fieldErrors.subcategory_id)}
                    disabled={!form.category_id}
                    options={[{ value: "", label: subcategories.length ? "Select a subcategory" : "Choose a category first" }, ...subcategories.map((item) => ({ value: item.id, label: item.name, description: item.guidance.kpi }))]}
                  />
                </div>
              </div>
              {selectedSubcategory ? <GuidancePanel item={selectedSubcategory} /> : null}
            </FormSection>
          </section>
        ) : null}

        {step === 2 ? (
          <section aria-labelledby="step-two-title">
            <SectionHeading
              id="step-two-title"
              icon={<FileText size={20} />}
              title="Describe your idea"
            />

            <FormSection icon={<Lightbulb size={18} />} title="Title" required>
              <Field label="Idea title" example="e.g. Reduce tooling wait time during weekly changeovers" required invalid={Boolean(fieldErrors.title)} count={`${form.title.length} / 120`}>
                <input id="idea-title" aria-invalid={Boolean(fieldErrors.title)} value={form.title} maxLength={120} placeholder="Describe the improvement in one clear line" onChange={(event) => update("title", event.target.value)} />
              </Field>
            </FormSection>

            <FormSection icon={<FileText size={18} />} title="Problem and proposed improvement actions" required>
              <aside className={styles.fiveWOneH}>
                <div><Sparkles size={18} /><p><strong>Tip: cover what, when, where, who, which and how</strong></p></div>
                <ul>
                  <li><b>What</b><span>condition or failure</span></li>
                  <li><b>When</b><span>timing or frequency</span></li>
                  <li><b>Where</b><span>process or location</span></li>
                  <li><b>Who</b><span>people affected</span></li>
                  <li><b>Which</b><span>pattern or variant</span></li>
                  <li><b>How</b><span>scale or consequence</span></li>
                </ul>
              </aside>
              <div className={styles.grid}>
                <Field label="Problem statement" hint="What happens today?" example="e.g. Operators wait 18–25 minutes for tooling at every weekly changeover." required invalid={Boolean(fieldErrors.problem_statement)} count={`${form.problem_statement.length} / 600`}>
                  <textarea id="problem-statement" aria-invalid={Boolean(fieldErrors.problem_statement)} rows={8} value={form.problem_statement} maxLength={600} placeholder="What is happening, where, how often, and with what effect?" onChange={(event) => update("problem_statement", event.target.value)} />
                </Field>
                <Field label="Proposed improvement actions" hint="What should change, and why is it worth it?" required invalid={Boolean(fieldErrors.business_case)} count={`${form.business_case.length} / 600`}>
                  <textarea id="business-case" aria-invalid={Boolean(fieldErrors.business_case)} rows={8} value={form.business_case} maxLength={600} placeholder="What should change, why is it worthwhile, and how might success be demonstrated?" onChange={(event) => update("business_case", event.target.value)} />
                </Field>
              </div>
            </FormSection>

            <FormSection icon={<Target size={18} />} title="Before and after" required>
              <div className={styles.measureName}>
                <Field label="What are you measuring?" hint="The figure the before and after values describe." example="e.g. Tooling wait time per changeover" required invalid={Boolean(fieldErrors.measure_name)} count={`${form.measure_name.length} / 160`}>
                  <input id="measure-name" aria-invalid={Boolean(fieldErrors.measure_name)} value={form.measure_name} maxLength={160} placeholder="e.g. Tooling wait time per changeover" onChange={(event) => update("measure_name", event.target.value)} />
                </Field>
              </div>
              <div className={styles.grid}>
                <Field label="Current state" example="e.g. Average wait 22 min" required invalid={Boolean(fieldErrors.current_state)}>
                  <div className={styles.measureInput}><input id="current-state" aria-invalid={Boolean(fieldErrors.current_state)} value={form.current_state} placeholder="Today" onChange={(event) => update("current_state", event.target.value)} /><input aria-label="Unit of measure" value={form.baseline_uom} maxLength={40} placeholder="UoM, e.g. min, %, kg" onChange={(event) => { const uom = event.target.value; setForm((current) => ({ ...current, baseline_uom: uom, target_uom: uom })); }} /></div>
                </Field>
                <Field label="Target state" example="e.g. Average wait under 5 min" required invalid={Boolean(fieldErrors.target_state)}>
                  <div className={styles.measureInput}><input id="target-state" aria-invalid={Boolean(fieldErrors.target_state)} value={form.target_state} placeholder="After the change" onChange={(event) => update("target_state", event.target.value)} /><input aria-label="Target unit of measure, same as the current state" value={form.baseline_uom} readOnly tabIndex={-1} title="Same unit as the current state" placeholder="Same unit" /></div>
                </Field>
              </div>
            </FormSection>

          </section>
        ) : null}

        {step === 3 ? (
          <section aria-labelledby="step-three-title">
            <SectionHeading
              id="step-three-title"
              icon={<CircleDollarSign size={20} />}
              title="What is it worth?"
            />


            <FormSection icon={<WalletCards size={18} />} title="Financial estimate (leave blank if unknown)">
              <div className={styles.currencyRow}>
                <SelectField
                  id="financial-currency"
                  name="financial_currency"
                  label="Currency"
                  value={form.financial_currency}
                  onChange={(value) => update("financial_currency", value)}
                  options={currencies.map((item) => ({ value: item.code, label: `${item.code} · ${item.name}` }))}
                />
              </div>
              <div className={styles.gridThree}>
                <Field label="Annual saving" example={`${currencyCode} per year`}>
                  <div className={styles.moneyInput}><span>{currencySymbol}</span><input aria-label={`Estimated annual saving in ${currencyCode}`} type="number" min="0" inputMode="decimal" value={form.estimated_annual_saving} placeholder="0" onChange={(event) => update("estimated_annual_saving", event.target.value)} /></div>{asUsd(form.estimated_annual_saving) ? <small className={styles.usdValue}>≈ {asUsd(form.estimated_annual_saving)} USD</small> : null}
                </Field>
                <Field label="Annual cost avoidance" example={`${currencyCode} per year`}>
                  <div className={styles.moneyInput}><span>{currencySymbol}</span><input aria-label={`Annual cost avoidance in ${currencyCode}`} type="number" min="0" inputMode="decimal" value={form.cost_avoidance} placeholder="0" onChange={(event) => update("cost_avoidance", event.target.value)} /></div>{asUsd(form.cost_avoidance) ? <small className={styles.usdValue}>≈ {asUsd(form.cost_avoidance)} USD</small> : null}
                </Field>
                <Field label="Investment required" example={`${currencyCode}, total including any recurring costs`}>
                  <div className={styles.moneyInput}><span>{currencySymbol}</span><input aria-label={`Investment required in ${currencyCode}`} type="number" min="0" inputMode="decimal" value={form.investment_required} placeholder="0" onChange={(event) => update("investment_required", event.target.value)} /></div>{asUsd(form.investment_required) ? <small className={styles.usdValue}>≈ {asUsd(form.investment_required)} USD</small> : null}
                </Field>
              </div>
              <p className={styles.fxNote}>{form.financial_currency !== "INR" ? "" : fxRate ? `USD at the ${fxRate.source} rate of ${new Date(`${fxRate.rate_date}T00:00:00`).toLocaleDateString()}.` : fxUnavailable ? "USD conversion is unavailable right now." : ""}</p>
              <div className={styles.payback} data-calculated={payback !== null}>
                {payback === null ? <CircleDollarSign size={20} /> : <CheckCircle2 size={20} />}
                <div><span>Indicative payback</span><strong>{payback === null ? "Add investment and a saving to calculate" : `${payback.toFixed(1)} months`}</strong></div>
              </div>
              <Field label="Comments" hint="How did you arrive at these figures?" count={`${form.financial_comment.length} / 500`}>
                <textarea id="financial-comment" data-tour="financial-comment" rows={3} value={form.financial_comment} maxLength={500} placeholder="e.g. Saving from fewer repeat tests; investment is the backup instrument." onChange={(event) => update("financial_comment", event.target.value)} />
              </Field>
            </FormSection>

            <FormSection icon={<Paperclip size={18} />} title="Supporting documents (photos, calculations, reports)">
              <IdeaAttachments ideaId={draft?.id ?? null} ensureIdea={ensureDraft} editable={!reviewing} />
            </FormSection>
          </section>
        ) : null}

        {step === 4 ? (
          <section aria-labelledby="step-four-title">
            <SectionHeading
              id="step-four-title"
              icon={<Check size={20} />}
              title="Review and submit"
            />

            {reviewing ? null : <div className={styles.readyBanner} data-ready={Boolean(catalog.approval_contract)}>
              {catalog.approval_contract ? <CheckCircle2 size={24} /> : <Info size={24} />}
              <div><strong>{catalog.approval_contract ? "Ready to submit" : "Approvals not set up"}</strong><p>{catalog.approval_contract ? "Check the details below, then submit." : "Approvals aren't set up yet. Save a draft and ask a Workspace Admin."}</p></div>
            </div>}

            <div className={styles.reviewLayout}><div>
            <ReviewGroup title="Impact, type and category" onEdit={() => goToStep(1)}>
              <div className={styles.reviewGrid}>
                <ReviewFact label="SQDCP pillars" value={form.impacts.map((key) => pillarName(key)).filter(Boolean).join(", ") || "Not provided"} />
                <ReviewFact label="Idea type" value={titleCase(form.idea_type)} meta={form.idea_type === "project" ? [form.project_category, form.project_subtype].filter(Boolean).join(" · ") : "Focused improvement"} />
                <ReviewFact label="Location" value={[selectedSite?.name, selectedDepartment?.name].filter(Boolean).join(" · ") || "Not provided"} />
                <ReviewFact label="Category" value={selectedCategory?.name ?? "Not provided"} />
                <ReviewFact label="Subcategory" value={selectedSubcategory?.name ?? "Not provided"} />
              </div>
            </ReviewGroup>

            <ReviewGroup title="Idea details" onEdit={() => goToStep(2)}>
              <div className={styles.reviewTitle}><span>Idea title</span><strong>{form.title}</strong>{draft ? <small>{draft.reference}</small> : null}</div>
              <div className={styles.reviewNarrative}>
                <ReviewFact label="Problem statement" value={form.problem_statement} />
                <ReviewFact label="Proposed improvement actions" value={form.business_case} />
              </div>
              <div className={styles.reviewGrid}>
                <ReviewFact label="What is measured" value={form.measure_name || "Not provided"} />
                <ReviewFact label="Current state" value={[form.current_state, form.baseline_uom].filter(Boolean).join(" · ") || "Not provided"} />
                <ReviewFact label="Target state" value={[form.target_state, form.baseline_uom].filter(Boolean).join(" · ") || "Not provided"} />
              </div>
            </ReviewGroup>

            <ReviewGroup title="Value" onEdit={() => goToStep(3)}>
              <div className={styles.reviewGrid}>
                <ReviewFact label="Annual saving" value={formatCurrency(form.estimated_annual_saving, currencyCode)} meta={asUsd(form.estimated_annual_saving) ?? undefined} />
                <ReviewFact label="Annual cost avoidance" value={formatCurrency(form.cost_avoidance, currencyCode)} meta={asUsd(form.cost_avoidance) ?? undefined} />
                <ReviewFact label="Investment required" value={formatCurrency(form.investment_required, currencyCode)} meta={asUsd(form.investment_required) ?? undefined} />
                <ReviewFact label="Indicative payback" value={payback === null ? "Not calculated" : `${payback.toFixed(1)} months`} />
              </div>
              {form.financial_comment.trim() ? <div className={styles.reviewGrid}>
                <ReviewFact label="Financial comments" value={form.financial_comment} />
              </div> : null}
            </ReviewGroup>

            {draft ? <ReviewGroup title="Supporting documents" onEdit={() => goToStep(3)}>
              <IdeaAttachments ideaId={draft.id} editable={false} />
            </ReviewGroup> : null}

            </div>
            <ReviewGroup title="Who will approve it" description={reviewing ? undefined : "Based on the pillars, type and category you chose."} tinted>
              {reviewing ? <div className={styles.missingWorkflow}><Info size={18} /><p>The approval route was set when the idea was submitted and does not change with these edits.</p></div> : catalog.approval_contract ? (
                <div className={styles.workflowHeader}>
                  <div><Route size={20} /><p><strong>{catalog.approval_contract.name}</strong>{catalog.approval_contract.description ? <span>{catalog.approval_contract.description}</span> : null}</p></div>
                  <ol className={styles.workflow}>
                    {(reviewing ? [] : routeStages).map((stage, index, all) => (
                      <li key={stage.key}>
                        <span className={styles.stageNumber}>{all.slice(0, index + 1).filter((item, position) => position === 0 || !item.parallel_with_previous).length}</span>
                        <div><strong>{stage.name}</strong><p>{stage.assignee_name ?? titleCase(stage.approver_role)}{stage.parallel_with_previous ? " · at the same time as the step before" : ""}</p>{stage.assignee_email ? <small>{stage.assignee_email}</small> : null}</div>
                        <div className={styles.stageMeta}><span data-status={stage.assignee_status ?? "role"}>{stage.assignee_status ? titleCase(stage.assignee_status) : "Role based"}</span><small><Clock3 size={13} />{formatSla(stage.sla_hours)}</small></div>
                      </li>
                    ))}
                  </ol>
                  <p className={styles.workflowOutcome}><Check size={16} />Once every stage approves, you start the project charter.</p>
                </div>
              ) : <div className={styles.missingWorkflow}><Info size={18} /><p>Approvals aren’t set up yet. Save a draft and ask a Workspace Admin.</p></div>}
            </ReviewGroup></div>
          </section>
        ) : null}

        <footer className={styles.actions}>
          <button type="button" className={styles.secondary} onClick={back}>
            <ArrowLeft size={16} />{step === 1 ? "Cancel" : `Back to ${backDestination}`}
          </button>
          {reviewing ? <span /> : <span className={styles.saved} data-saved={Boolean(draft)}>{draft ? <CheckCircle2 size={16} aria-hidden="true" /> : <Clock3 size={16} aria-hidden="true" />}{draft ? `Saved as ${draft.reference}` : "Not saved yet"}</span>}
          <div>
            {reviewing ? null : <button type="button" className={styles.secondary} data-tour="submit-save" onClick={() => void saveDraft()} disabled={Boolean(busy)}>
              <Save size={16} />{busy === "save" ? "Saving…" : draft ? "Save changes" : "Save draft"}
            </button>}
            {showContinue ? (
              <button type="button" className={styles.primary} onClick={next}>
                Continue to {nextDestination}<ArrowRight size={16} />
              </button>
            ) : reviewing ? (
              <button type="button" className={styles.primary} onClick={() => void saveReviewEdit()} disabled={Boolean(busy)}>
                {busy === "submit" ? "Saving…" : "Save changes"}<Check size={16} />
              </button>
            ) : (
              <button type="button" className={styles.primary} onClick={() => void submit()} disabled={Boolean(busy) || !catalog.approval_contract}>
                {busy === "submit" ? (draft?.status === "needs_correction" ? "Resubmitting…" : "Submitting…") : (draft?.status === "needs_correction" ? "Resubmit correction" : "Submit idea")}<ArrowRight size={16} />
              </button>
            )}
          </div>
        </footer>
      </form>
      <GuidedTour open={tour.open} onClose={tour.close} label="Idea submission guide" steps={submitIdeaTourSteps} />
    </AdminShell>
  );
}

function SectionHeading({ id, icon, title }: { id: string; icon: ReactNode; title: string }) {
  return <header className={styles.sectionHeading}><span>{icon}</span><div><h2 id={id}>{title}</h2></div></header>;
}

function FormSection({ icon, title, description, required = false, tour, children }: { icon: ReactNode; title: string; description?: string; required?: boolean; tour?: string; children: ReactNode }) {
  return <section className={styles.formSection} data-tour={tour}><header><span>{icon}</span><div><div><h3>{title}</h3>{required ? <b>Required</b> : null}</div>{description ? <p>{description}</p> : null}</div></header><div className={styles.sectionBody}>{children}</div></section>;
}

function Field({ label, hint, example, count, required = false, invalid = false, children }: { label: string; hint?: string; example?: string; count?: string; required?: boolean; invalid?: boolean; children: ReactNode }) {
  return <label className={styles.field} data-invalid={invalid}><span><strong>{label}</strong>{required ? <b>Required</b> : <em>Optional</em>}</span>{hint ? <small>{hint}</small> : null}{children}<span className={styles.fieldMeta}>{example ? <i>{example}</i> : <i />}{count ? <em>{count}</em> : null}</span></label>;
}

function GuidancePanel({ item }: { item: Item }) {
  const guidance = item.guidance;
  return <aside className={styles.guidance}><div className={styles.guidanceLead}><Sparkles size={19} /><div><strong>Tips for {item.name}</strong><p>We’ve pre-filled empty fields with a starting point. Replace it with your own facts.</p></div></div><dl><div><dt>Title structure</dt><dd>{guidance.title_template || "Describe the process and intended improvement"}</dd></div><div><dt>Typical problem</dt><dd>{guidance.problem || "Explain the observable current condition"}</dd></div><div><dt>Business-case direction</dt><dd>{guidance.business_case || "Connect the change to measurable operational value"}</dd></div><div><dt>Typical KPI</dt><dd>{guidance.kpi || "Select the measure that best demonstrates improvement"}</dd></div></dl></aside>;
}

function ReviewGroup({ title, description, onEdit, tinted = false, children }: { title: string; description?: string; onEdit?: () => void; tinted?: boolean; children: ReactNode }) {
  return <section className={styles.reviewGroup} data-tinted={tinted}><header><div><h3>{title}</h3>{description ? <p>{description}</p> : null}</div>{onEdit ? <button type="button" onClick={onEdit}><Pencil size={14} />Edit</button> : null}</header><div>{children}</div></section>;
}

function ReviewFact({ label, value, meta }: { label: string; value: string; meta?: string }) {
  return <div className={styles.reviewFact}><span>{label}</span><strong>{value}</strong>{meta ? <small>{meta}</small> : null}</div>;
}

function titleCase(value: string) {
  return value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatCurrency(value: string, currency: string) {
  if (!value) return "Not provided";
  return new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", { style: "currency", currency, maximumFractionDigits: 0 }).format(Number(value));
}

function formatSla(hours: number) {
  if (hours % 24 === 0) return `${hours / 24} business-day target`;
  return `${hours}-hour target`;
}

function toFormState(idea: EditableIdea): FormState {
  return {
    idea_type: idea.idea_type,
    project_category: idea.project_category ?? "",
    project_subtype: idea.project_subtype ?? "",
    site_id: idea.site_id ?? "",
    department_id: idea.department_id ?? "",
    category_id: idea.category_id ?? "",
    subcategory_id: idea.subcategory_id ?? "",
    title: idea.title,
    problem_statement: idea.problem_statement,
    business_case: idea.business_case,
    measure_name: idea.measure_name ?? "",
    current_state: idea.current_state,
    baseline_uom: idea.baseline_uom,
    target_state: idea.target_state,
    target_uom: idea.target_uom,
    target_completion_date: idea.target_completion_date ?? "",
    impacts: idea.impacts,
    estimated_annual_saving: idea.estimated_annual_saving === null ? "" : String(idea.estimated_annual_saving),
    cost_avoidance: idea.cost_avoidance === null ? "" : String(idea.cost_avoidance),
    investment_required: idea.investment_required === null ? "" : String(idea.investment_required),
    financial_currency: idea.financial_currency || "INR",
    impact_comment: idea.impact_comment ?? "",
    financial_comment: idea.financial_comment ?? "",
  };
}
