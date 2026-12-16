"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import type React from "react";
import { Activity, Boxes, Clock3, Copy, ExternalLink, FileClock, FlaskConical, LoaderCircle, Pause, Pencil, Play, Plus, Sparkles, SquareArrowOutUpRight, Trash2 } from "lucide-react";
import { ApiError, api } from "@/lib/api";
import type { Job, Source, SourceInspection, SourceType } from "@/lib/types";
import { explainCollectorError, type CollectorIssue } from "@/lib/collector-errors";
import { CollectorErrorDetails } from "@/components/views/collector-error-details";
import { formatDate, formatNumber } from "@/lib/utils";
import { sourceTypeLabel, statusLabel } from "@/lib/locale";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState, ErrorState, LoadingState, PageHeading, statusVariant } from "@/components/views/shared";

type Toast = (message: string, type?: "success" | "error") => void;
type SourceTestState = { state: "checking" } | { state: "success"; message: string } | { state: "error"; issue: CollectorIssue };
type PendingCollection = { sourceId: string; sourceType: SourceType; pollFailures: number; reported: boolean };

function detectPageParameter(value: string): { parameter: string; start: string } {
  try {
    const query = new URL(value).searchParams;
    const preferred = ["page", "paged", "page_id", "page_number", "page_num", "pagenum", "pageno", "current_page"];
    for (const wanted of preferred) {
      const match = Array.from(query.keys()).find((key) => key.toLowerCase() === wanted);
      if (match) {
        const candidate = query.get(match) || "1";
        return { parameter: match, start: /^\d+$/.test(candidate) ? candidate : "1" };
      }
    }
  } catch { /* URL may still be incomplete while it is being typed. */ }
  return { parameter: "", start: "1" };
}

function activeCollectionJobs(jobs: Job[]): Record<string, Job> {
  const active: Record<string, Job> = {};
  for (const job of jobs) {
    if ((job.status === "queued" || job.status === "running") && !active[job.source_id]) active[job.source_id] = job;
  }
  return active;
}

export function SourcesView({ onToast, onViewProducts }: { onToast: Toast; onViewProducts: (sourceId: string) => void }) {
  const [sources, setSources] = useState<Source[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<Source | null>(null);
  const [jobsSource, setJobsSource] = useState<Source | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [jobsLoading, setJobsLoading] = useState(false);
  const [busyId, setBusyId] = useState("");
  const [highlightProductsSourceId, setHighlightProductsSourceId] = useState("");
  const [runningJobs, setRunningJobs] = useState<Record<string, Job>>({});
  const [testResults, setTestResults] = useState<Record<string, SourceTestState>>({});
  const [collectionIssues, setCollectionIssues] = useState<Record<string, CollectorIssue>>({});
  const [manualJobs, setManualJobs] = useState<Record<string, Job>>({});
  const pendingCollections = useRef(new Map<string, PendingCollection>());
  const productsHighlightTimer = useRef<number | null>(null);
  const toastRef = useRef(onToast);
  toastRef.current = onToast;
  const hadActiveJobs = useRef(false);
  const polling = useRef(false);
  const lastSourceRefresh = useRef(0);
  const sourcesRef = useRef<Source[]>([]);
  const issueCheckpoints = useRef<Record<string, string | null>>({});
  sourcesRef.current = sources;

  useEffect(() => () => {
    if (productsHighlightTimer.current !== null) window.clearTimeout(productsHighlightTimer.current);
  }, []);

  function highlightProductsButton(sourceId: string) {
    setHighlightProductsSourceId(sourceId);
    if (productsHighlightTimer.current !== null) window.clearTimeout(productsHighlightTimer.current);
    productsHighlightTimer.current = window.setTimeout(() => {
      setHighlightProductsSourceId("");
      productsHighlightTimer.current = null;
    }, 5000);
  }

  function showCollectionIssue(sourceId: string, issue: CollectorIssue) {
    issueCheckpoints.current[sourceId] = sourcesRef.current.find((source) => source.id === sourceId)?.last_checked_at ?? null;
    setCollectionIssues((previous) => ({ ...previous, [sourceId]: issue }));
    toastRef.current(issue.title, "error");
  }

  function applySources(items: Source[]) {
    const visible = items.filter((source) => source.source_type !== "demo");
    setSources(visible);
    const resolved = visible.filter((source) =>
      source.id in issueCheckpoints.current &&
      (source.last_execution_status === "success" || source.last_execution_status === "failed") &&
      source.last_checked_at && source.last_checked_at !== issueCheckpoints.current[source.id]
    ).map((source) => source.id);
    if (resolved.length) {
      for (const id of resolved) delete issueCheckpoints.current[id];
      setCollectionIssues((previous) => {
        const next = { ...previous };
        for (const id of resolved) delete next[id];
        return next;
      });
    }
  }

  function finishCollection(job: Job, sourceId: string, sourceType: SourceType) {
    pendingCollections.current.delete(job.id);
    setManualJobs((previous) => { const next = { ...previous }; delete next[sourceId]; return next; });
    setRunningJobs((previous) => { const next = { ...previous }; delete next[sourceId]; return next; });
    if (job.status === "succeeded" || job.status === "failed") {
      delete issueCheckpoints.current[sourceId];
      setCollectionIssues((previous) => { const next = { ...previous }; delete next[sourceId]; return next; });
      setSources((previous) => previous.map((source) => source.id !== sourceId ? source : {
        ...source,
        last_execution_status: job.status === "succeeded" ? "success" : "failed",
        last_checked_at: job.finished_at ?? job.started_at,
        last_failed_job: job.status === "failed" ? job : null,
      }));
    }
    if (job.status === "succeeded") {
      highlightProductsButton(sourceId);
      const sourceName = sourcesRef.current.find((source) => source.id === sourceId)?.name ?? "პარსერის";
      toastRef.current(`„${sourceName}“-ის შეგროვება დასრულდა · ${job.records_collected} პროდუქტი. ნახე „პროდუქტები“ გვერდზე.`);
    } else if (job.status === "failed") {
      toastRef.current(explainCollectorError({
        category: job.error_category, message: job.error_message,
        httpStatus: job.http_status_code, sourceType,
      }).title, "error");
    } else {
      showCollectionIssue(sourceId, explainCollectorError({
        category: job.error_category, message: job.error_message,
        httpStatus: job.http_status_code, sourceType,
      }));
    }
  }

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [sourceData, jobData] = await Promise.all([api.sources(), api.activeJobs().catch(() => ({ items: [] as Job[] }))]);
      applySources(sourceData.items);
      const activeJobs = activeCollectionJobs(jobData.items);
      setRunningJobs(activeJobs);
      hadActiveJobs.current = Object.keys(activeJobs).length > 0;
      lastSourceRefresh.current = Date.now();
    }
    catch (err) { setError(err instanceof Error ? err.message : "პარსერების ჩატვირთვა ვერ მოხერხდა"); }
    finally { setLoading(false); }
  }

  useEffect(() => { void load(); }, []);
  useEffect(() => {
    let active = true;
    const refreshStatuses = async () => {
      if (polling.current) return;
      polling.current = true;
      try {
        await Promise.all(Array.from(pendingCollections.current.entries()).map(async ([jobId, pending]) => {
          try {
            const job = await api.sourceJob(pending.sourceId, jobId);
            if (!active || !pendingCollections.current.has(jobId)) return;
            if (pending.reported) {
              setCollectionIssues((previous) => { const next = { ...previous }; delete next[pending.sourceId]; return next; });
            }
            pending.pollFailures = 0;
            pending.reported = false;
            if (job.status !== "queued" && job.status !== "running") {
              finishCollection(job, pending.sourceId, pending.sourceType);
            } else {
              setManualJobs((previous) => ({ ...previous, [pending.sourceId]: job }));
            }
          } catch (err) {
            if (!active || !pendingCollections.current.has(jobId)) return;
            pending.pollFailures += 1;
            const terminal = err instanceof ApiError && (err.status === 401 || err.status === 404);
            if ((terminal || pending.pollFailures >= 3) && !pending.reported) {
              pending.reported = true;
              showCollectionIssue(pending.sourceId, {
                title: "შეგროვების სტატუსი ვერ ჩაიტვირთა",
                explanation: "MarketPulse-მა შეგროვების შედეგი ვერ მიიღო. სამუშაო შეიძლება სერვერზე გრძელდებოდეს.",
                nextStep: "გადაამოწმე კავშირი და შესვლის სესია. შედეგი შეგიძლია ნახო პარსერის ისტორიაში.",
                technical: err instanceof Error ? err.message : "კავშირის შეცდომა",
              });
            }
            if (terminal) {
              pendingCollections.current.delete(jobId);
              setManualJobs((previous) => { const next = { ...previous }; delete next[pending.sourceId]; return next; });
            }
          }
        }));
        if (!active) return;
        const jobData = await api.activeJobs();
        if (!active) return;
        const activeJobs = activeCollectionJobs(jobData.items);
        const hasActiveJobs = Object.keys(activeJobs).length > 0;
        const refreshSources = hasActiveJobs || hadActiveJobs.current;
        setRunningJobs(activeJobs);
        hadActiveJobs.current = hasActiveJobs;
        if (refreshSources || Date.now() - lastSourceRefresh.current >= 10000) {
          const sourceData = await api.sources();
          if (active) {
            applySources(sourceData.items);
            lastSourceRefresh.current = Date.now();
          }
        }
      } catch {
        // Keep showing the last known running state and retry on the next poll.
      } finally {
        polling.current = false;
      }
    };
    const timer = window.setInterval(() => void refreshStatuses(), 2000);
    const onVisible = () => { if (document.visibilityState === "visible") void refreshStatuses(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => { active = false; window.clearInterval(timer); document.removeEventListener("visibilitychange", onVisible); };
  }, []);

  function openCreate() { setEditing(null); setEditorOpen(true); }
  function openEdit(source: Source) { setEditing(source); setEditorOpen(true); }

  async function toggleSource(source: Source) {
    setBusyId(source.id);
    try {
      await api.updateSource(source.id, { is_active: !source.is_active });
      onToast(source.is_active ? "პარსერი შეჩერდა." : "პარსერი განახლდა.");
      await load();
    } catch (err) { onToast(err instanceof Error ? err.message : "პარსერი ვერ განახლდა", "error"); }
    finally { setBusyId(""); }
  }

  async function testSource(source: Source) {
    setBusyId(source.id);
    setTestResults((previous) => ({ ...previous, [source.id]: { state: "checking" } }));
    try {
      const result = await api.testSource(source.id);
      const preview = result.preview.slice(0, 2).map((item) => String(item.product_name || "ჩანაწერი")).join(", ");
      const selectorNote = result.configuration_updated ? " · სელექტორები ავტომატურად შენახულია" : "";
      setTestResults((previous) => ({ ...previous, [source.id]: { state: "success", message: `${result.records_found} ჩანაწერი${selectorNote} · ${preview || "კავშირი გამართულია"}` } }));
      onToast(`პარსერმა ${result.records_found} ჩანაწერი დააბრუნა.${result.configuration_updated ? " სელექტორებიც ავტომატურად შეინახა." : ""}`);
    } catch (err) {
      const apiError = err instanceof ApiError ? err : undefined;
      const issue = explainCollectorError({
        category: apiError?.code,
        message: err instanceof Error ? err.message : undefined,
        httpStatus: apiError?.upstreamStatus,
        apiStatus: apiError?.status,
        sourceType: source.source_type,
      });
      setTestResults((previous) => ({ ...previous, [source.id]: { state: "error", issue } }));
      setEditing(source);
      setEditorOpen(true);
    }
    finally { setBusyId(""); }
  }

  async function runCollection(source: Source) {
    setBusyId(source.id);
    setCollectionIssues((previous) => { const next = { ...previous }; delete next[source.id]; return next; });
    try {
      const job = await api.collectSource(source.id);
      if (job.status === "queued" || job.status === "running") {
        pendingCollections.current.set(job.id, { sourceId: source.id, sourceType: source.source_type, pollFailures: 0, reported: false });
        setManualJobs((previous) => ({ ...previous, [source.id]: job }));
        setRunningJobs((previous) => ({ ...previous, [source.id]: job }));
        hadActiveJobs.current = true;
        onToast("შეგროვება დაიწყო. შედეგი აქ გამოჩნდება.");
      } else {
        finishCollection(job, source.id, source.source_type);
      }
    } catch (err) {
      const apiError = err instanceof ApiError ? err : undefined;
      showCollectionIssue(source.id, explainCollectorError({
        category: apiError?.code ?? (!apiError ? "network_error" : undefined),
        message: err instanceof Error ? err.message : undefined,
        httpStatus: apiError?.upstreamStatus, apiStatus: apiError?.status, sourceType: source.source_type,
      }));
    }
    finally { setBusyId(""); }
  }

  async function deleteSource(source: Source) {
    if (!window.confirm(`სამუდამოდ წაიშალოს „${source.name}“? მასთან ერთად წაიშლება ამ პარსერის პროდუქტები, ფასების ისტორია, შეგროვებების ისტორია და შეტყობინებებიც.`)) return;
    setBusyId(source.id);
    try {
      await api.deleteSource(source.id);
      for (const [id, pending] of pendingCollections.current) if (pending.sourceId === source.id) pendingCollections.current.delete(id);
      setTestResults((old) => { const next = { ...old }; delete next[source.id]; return next; });
      setCollectionIssues((old) => { const next = { ...old }; delete next[source.id]; return next; });
      onToast("პარსერი და მასთან დაკავშირებული ჩანაწერები წაიშალა."); await load();
    }
    catch (err) { onToast(err instanceof Error ? err.message : "პარსერის წაშლა ვერ მოხერხდა", "error"); }
    finally { setBusyId(""); }
  }

  async function openJobs(source: Source) {
    setJobsSource(source);
    setJobsLoading(true);
    try { setJobs((await api.sourceJobs(source.id)).items); }
    catch (err) { onToast(err instanceof Error ? err.message : "შეგროვებების ისტორია ვერ ჩაიტვირთა", "error"); }
    finally { setJobsLoading(false); }
  }

  async function saveSource(values: Record<string, unknown>) {
    try {
      if (editing) await api.updateSource(editing.id, values);
      else await api.createSource(values);
      if (editing) setTestResults((previous) => { const next = { ...previous }; delete next[editing.id]; return next; });
      setEditorOpen(false);
      setEditing(null);
      onToast(editing ? "პარსერი განახლდა." : "პარსერი შეიქმნა. შემოწმება განრიგით შესრულდება.");
      await load();
    } catch (err) { throw err; }
  }

  const activeCount = sources.filter((source) => source.is_active).length;
  const healthyCount = sources.filter((source) => source.last_execution_status === "success").length;
  const editorTestResult = editing ? testResults[editing.id] : undefined;
  const editorSourceIssue = editorTestResult?.state === "error" ? editorTestResult.issue : null;

  return <>
    <PageHeading eyebrow="მონიტორინგის გამართვა" title="პარსერები" description="დაამატე საჯარო პროდუქტის გვერდები, RSS არხები ან API-ები. თითოეულ პარსერს აქვს საკუთარი შემოწმების ინტერვალი და შეგროვებების ისტორია." action={<Button onClick={openCreate}><Plus size={16} /> პარსერის დამატება</Button>} />
    <details className="mb-5 rounded-xl border border-border bg-muted/20 px-4 py-3 text-sm">
      <summary className="cursor-pointer font-semibold">რას ნიშნავს პარსერის შეცდომები?</summary>
      <div className="mt-3 space-y-2 text-xs leading-5 text-muted-foreground">
        <p><strong className="text-foreground">HTTP 200, მაგრამ ჩანაწერი არ ჩანს:</strong> გვერდი ჩამოიტვირთა, თუმცა HTTP 200 თავისთავად არ ნიშნავს, რომ პარსერმა პროდუქტის ბარათებიც იპოვა. HTML პარსერის რედაქტორში დააჭირე „გვერდის ანალიზი“ — ნახავ აღმოჩენილ ჩანაწერებს, ველების სელექტორებსა და მაგალითებს. წარმატებული შემოწმება აღმოჩენილ სელექტორებს ავტომატურად ინახავს.</p>
        <p><strong className="text-foreground">MarketPulse API HTTP 401:</strong> თუ ეს კოდი პარსერის ანალიზის დაჭერისას გამოჩნდა, აპში შესვლის სესია ვადაგასულია ან აღარ მოქმედებს. თავიდან შედი აპში და ანალიზი ხელახლა გაუშვი; ეს მონაცემთა საიტის HTTP 401 არ არის.</p>
        <p><strong className="text-foreground">HTTP 401/403:</strong> საიტის სერვერი წვდომას ითხოვს ან კრძალავს. პარსერს ჯერ მონაცემი არ მიუღია. შეამოწმე საჯარო ბმული ან API-ის ოფიციალური ავტორიზაცია.</p>
        <p><strong className="text-foreground">HTTP 404:</strong> გვერდი ან API მისამართი ვერ მოიძებნა. გადაამოწმე URL.</p>
        <p><strong className="text-foreground">HTTP 429:</strong> საიტმა მოთხოვნების სიხშირე შეზღუდა. გაზარდე შემოწმების ინტერვალი.</p>
        <p><strong className="text-foreground">პარსერის შეცდომა:</strong> გვერდი ჩაიტვირთა, მაგრამ საჭირო ველი ვერ მოიძებნა. შეასწორე CSS სელექტორი, API-ის items_path/field_mapping ან RSS არხის ბმული.</p>
      </div>
    </details>
    <div className="mb-5 grid gap-3 sm:grid-cols-3"><Metric label="აქტიური პარსერები" value={formatNumber(activeCount)} icon={Activity} /><Metric label="ბოლო შემოწმება წარმატებულია" value={formatNumber(healthyCount)} icon={FileClock} /><Metric label="მინიმალური ინტერვალი" value="5 წუთი" icon={Clock3} /></div>
    {error && <div className="mb-5"><ErrorState message={error} retry={() => void load()} /></div>}
    {loading ? <LoadingState label="პარსერები იტვირთება" /> : sources.length === 0 ? <Card><EmptyState title="პარსერი ჯერ არ დაგიმატებია" description="დაამატე საჯაროდ ხელმისაწვდომი პროდუქტის გვერდი, RSS არხი ან API. შეამოწმე კავშირი და გაუშვი პირველი შეგროვება — რეალური მონაცემები ამის შემდეგ გამოჩნდება." actionLabel="პირველი პარსერის დამატება" onAction={openCreate} /></Card> : <div className="grid gap-4">{sources.map((source) => {
      const result = testResults[source.id];
      return <div key={source.id} className="space-y-2"><SourceCard source={source} busy={busyId === source.id} collectionJob={manualJobs[source.id] ?? runningJobs[source.id]} highlightProducts={highlightProductsSourceId === source.id} testResult={result?.state === "success" ? result.message : undefined} onViewProducts={() => onViewProducts(source.id)} onEdit={() => openEdit(source)} onToggle={() => void toggleSource(source)} onTest={() => void testSource(source)} onCollect={() => void runCollection(source)} onDelete={() => void deleteSource(source)} onJobs={() => void openJobs(source)} /><SavedCollectionIssue source={source} /><SourceTestNotice result={result} />{collectionIssues[source.id] && <div className="space-y-1"><InlineCollectorIssue issue={collectionIssues[source.id]} /><button type="button" className="text-xs text-muted-foreground hover:underline" onClick={() => setCollectionIssues((previous) => { const next = { ...previous }; delete next[source.id]; return next; })}>შეტყობინების დახურვა</button></div>}</div>;
    })}</div>}

    <SourceEditor open={editorOpen} source={editing} sourceIssue={editorSourceIssue} onOpenChange={setEditorOpen} onSave={saveSource} onToast={onToast} />
    <Dialog open={!!jobsSource} onOpenChange={(open) => !open && setJobsSource(null)}><DialogContent className="max-w-3xl"><DialogHeader><DialogTitle>შეგროვებების ისტორია</DialogTitle><DialogDescription>{jobsSource?.name} · ბოლო შემოწმებები და შეცდომები</DialogDescription></DialogHeader>{jobsLoading ? <LoadingState label="ისტორია იტვირთება" /> : jobs.length ? <div className="table-scroll"><table className="w-full min-w-[570px] text-left"><thead><tr className="table-head border-b border-border"><th className="pb-3">მდგომარეობა</th><th className="pb-3">დაწყება</th><th className="pb-3">ხანგრძლივობა</th><th className="pb-3">ჩანაწერები</th><th className="pb-3">დეტალები</th></tr></thead><tbody>{jobs.map((job) => <tr key={job.id} className="border-b border-border/60 last:border-0"><td className="py-3"><Badge variant={statusVariant(job.status)}>{statusLabel(job.status)}</Badge></td><td className="text-xs text-muted-foreground">{formatDate(job.started_at)}</td><td className="text-xs">{job.duration_ms ? `${(job.duration_ms / 1000).toFixed(1)} წმ` : "—"}</td><td className="text-xs">{job.records_collected}</td><td>{job.status === "failed" && (job.error_category || job.error_message || job.http_status_code) ? <CollectorErrorDetails category={job.error_category} message={job.error_message} httpStatus={job.http_status_code} sourceType={jobsSource?.source_type} /> : <span className="text-xs text-muted-foreground">—</span>}</td></tr>)}</tbody></table></div> : <div className="py-8 text-center text-sm text-muted-foreground">შეგროვება ჯერ არ შესრულებულა.</div>}</DialogContent></Dialog>
  </>;
}

function Metric({ label, value, icon: Icon }: { label: string; value: string; icon: typeof Activity }) {
  return <Card className="flex items-center gap-3 p-4"><div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary/10 text-primary"><Icon size={17} /></div><div><div className="text-[11px] font-semibold text-muted-foreground">{label}</div><div className="mt-1 text-sm font-semibold">{value}</div></div></Card>;
}

function SourceTestNotice({ result }: { result?: SourceTestState }) {
  if (result?.state === "checking") return <div role="status" className="rounded-xl border border-border bg-muted/40 p-4 text-sm text-muted-foreground">პარსერი მოწმდება…</div>;
  return null;
}

function SourceCard({ source, busy, collectionJob, highlightProducts, testResult, onViewProducts, onEdit, onToggle, onTest, onCollect, onDelete, onJobs }: { source: Source; busy: boolean; collectionJob?: Job; highlightProducts: boolean; testResult?: string; onViewProducts: () => void; onEdit: () => void; onToggle: () => void; onTest: () => void; onCollect: () => void; onDelete: () => void; onJobs: () => void }) {
  const typeCopy = sourceTypeLabel(source.source_type);
  const isQueued = collectionJob?.status === "queued";
  const collectionLabel = isQueued ? "რიგშია" : "მუშავდება";
  return <Card className="overflow-hidden"><CardContent className="p-0"><div className="flex flex-col gap-4 p-5 md:flex-row md:items-center md:justify-between"><div className="flex min-w-0 items-start gap-4"><div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[14px] bg-primary/10 text-primary"><ExternalLink size={19} /></div><div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><button type="button" onClick={onViewProducts} className="font-semibold tracking-tight text-left hover:text-primary" title="ამ პარსერის პროდუქტების ნახვა">{source.name}</button><Badge variant={statusVariant(source.last_execution_status)}>{statusLabel(source.last_execution_status)}</Badge>{collectionJob && <span role="status" aria-live="polite" className="inline-flex items-center gap-1.5 rounded-full bg-amber-100 px-2.5 py-1 text-[11px] font-medium text-amber-800 dark:bg-amber-950/50 dark:text-amber-200"><LoaderCircle size={12} className="animate-spin" />{collectionLabel}</span>}{!source.is_active && <Badge variant="muted">შეჩერებულია</Badge>}</div><div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground"><span>{typeCopy}</span><span>·</span><span>ყოველ {source.monitoring_interval} წუთში</span><span>·</span><span>ბოლო შემოწმება: {source.last_checked_at ? formatDate(source.last_checked_at, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "ჯერ არ შემოწმებულა"}</span></div><a href={source.url} target="_blank" rel="noreferrer" className="mt-2 block max-w-[600px] truncate text-xs text-primary/80 hover:underline">{source.url}<SquareArrowOutUpRight className="ml-1 inline" size={11} /></a>{testResult && <div className="mt-2 rounded-lg bg-emerald-50 px-3 py-2 text-[11px] text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300">ბოლო შემოწმება: {testResult}</div>}</div></div><div className="flex shrink-0 flex-wrap items-center gap-2"><Button size="sm" variant="outline" className={highlightProducts ? "animate-pulse border-primary bg-primary text-primary-foreground shadow-lg shadow-primary/40 ring-4 ring-primary/25" : ""} onClick={onViewProducts} aria-label={`„${source.name}“-ის პროდუქტების ნახვა`}><Boxes size={14} /> პროდუქტები</Button><Button size="sm" variant="outline" onClick={onTest} disabled={busy}><FlaskConical size={14} /> შემოწმება</Button><Button size="sm" variant="outline" onClick={onJobs}><FileClock size={14} /> ისტორია</Button><Button size="sm" variant="secondary" onClick={onCollect} disabled={busy || !!collectionJob}>{collectionJob ? <LoaderCircle size={14} className="animate-spin" /> : <Play size={14} />}{collectionJob ? collectionLabel : "ახლავე შეგროვება"}</Button><Button size="icon" variant="ghost" className="h-9 w-9" title={source.is_active ? "შეჩერება" : "ჩართვა"} aria-label={source.is_active ? "შეჩერება" : "ჩართვა"} onClick={onToggle} disabled={busy}>{busy ? <LoaderCircle className="animate-spin" size={16} /> : source.is_active ? <Pause size={15} /> : <Play size={15} />}</Button><Button size="icon" variant="ghost" className="h-9 w-9" title="პარსერის შეცვლა" aria-label="პარსერის შეცვლა" onClick={onEdit}><Pencil size={15} /></Button><Button size="icon" variant="ghost" className="h-9 w-9 text-muted-foreground hover:text-destructive" title="სამუდამოდ წაშლა" aria-label="სამუდამოდ წაშლა" onClick={onDelete} disabled={busy}><Trash2 size={15} /></Button></div></div></CardContent></Card>;
}

function SourceEditor({ open, source, sourceIssue, onOpenChange, onSave, onToast }: { open: boolean; source: Source | null; sourceIssue?: CollectorIssue | null; onOpenChange: (open: boolean) => void; onSave: (value: Record<string, unknown>) => Promise<void>; onToast: Toast }) {
  const [name, setName] = useState("");
  const [type, setType] = useState<SourceType>("html");
  const [url, setUrl] = useState("");
  const [description, setDescription] = useState("");
  const [interval, setInterval] = useState("60");
  const [config, setConfig] = useState("{}");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [inspectionBusy, setInspectionBusy] = useState(false);
  const [inspection, setInspection] = useState<SourceInspection | null>(null);
  const [inspectionIssue, setInspectionIssue] = useState<CollectorIssue | null>(null);
  const [renderJs, setRenderJs] = useState(false);
  const [paginationEnabled, setPaginationEnabled] = useState(false);
  const [pageParameter, setPageParameter] = useState("");
  const [pageParameterEdited, setPageParameterEdited] = useState(false);
  const [pageStart, setPageStart] = useState("1");
  const [pageCount, setPageCount] = useState("1");
  const [allPages, setAllPages] = useState(false);
  const [omitFirstParameter, setOmitFirstParameter] = useState(false);

  useEffect(() => {
    if (!open) return;
    setName(source?.name ?? "");
    setType(source?.source_type ?? "html");
    setUrl(source?.url ?? "");
    setDescription(source?.description ?? "");
    setInterval(String(source?.monitoring_interval ?? 60));
    const initialConfiguration = source?.configuration ?? defaultConfig(source?.source_type ?? "html");
    setConfig(JSON.stringify(initialConfiguration, null, 2));
    setInspection(null);
    setInspectionIssue(null);
    setRenderJs(Boolean(source?.configuration?.render_js));
    const configuredPagination = initialConfiguration.pagination && typeof initialConfiguration.pagination === "object"
      ? initialConfiguration.pagination as Record<string, unknown>
      : {};
    const detectedPage = detectPageParameter(source?.url ?? "");
    const configuredParameter = String(configuredPagination.parameter ?? configuredPagination.param ?? "");
    setPageParameter(configuredParameter || detectedPage.parameter);
    setPageParameterEdited(false);
    setPageStart(String(configuredPagination.start ?? detectedPage.start));
    setPageCount(String(configuredPagination.max_pages ?? 1));
    setAllPages(Boolean(configuredPagination.all_pages));
    setOmitFirstParameter(Boolean(configuredPagination.omit_first_parameter));
    setPaginationEnabled(typeof configuredPagination.enabled === "boolean" ? configuredPagination.enabled : Boolean(configuredParameter || detectedPage.parameter));
    setError("");
  }, [open, source]);

  const configHelp = {
    api: "მიუთითე JSON-ის პროდუქტების გზა და ველების რუკა. მაგალითი: {\"items_path\":\"products\",\"field_mapping\":{\"name\":\"title\",\"price\":\"offers.0.price\",\"currency\":\"offers.0.currency\",\"availability\":\"availability\",\"url\":\"url\"},\"headers\":{},\"query_params\":{},\"timeout\":20}",
    html: "დააჭირე „გვერდის ანალიზი“: აპი ჯერ ამოიცნობს განმეორებად პროდუქტის ბარათებს, შემდეგ თითო ბარათში სათაურს, ფასსა და სხვა ველებს მოძებნის. შედეგში სრულ CSS გზებს, დამთხვევების რაოდენობასა და ნიმუშებს გაჩვენებს; შენახვამდე JSON-ის ხელით შესწორებაც შეგიძლია.",
    rss: "RSS წამკითხველი იღებს არხის სათაურებს, ბმულებსა და მოკლე აღწერებს. მაგალითი: {\"timeout\":20}",
    demo: "სატესტო მონაცემები რეალურ დაკვირვებას არ წარმოადგენს.",
  }[type];

  function withPagination(value: Record<string, unknown>): Record<string, unknown> {
    const previous = value.pagination && typeof value.pagination === "object"
      ? value.pagination as Record<string, unknown>
      : {};
    return {
      ...value,
      pagination: {
        ...previous,
        enabled: paginationEnabled,
        parameter: pageParameter.trim(),
        start: Number(pageStart || 1),
        max_pages: Number(pageCount || 1),
        all_pages: allPages,
        omit_first_parameter: omitFirstParameter,
      },
    };
  }

  async function inspectPage() {
    setError("");
    setInspection(null);
    setInspectionIssue(null);
    let current: Record<string, unknown>;
    try {
      const value = JSON.parse(config || "{}") as unknown;
      if (!value || Array.isArray(value) || typeof value !== "object") throw new Error("კონფიგურაცია JSON ობიექტი უნდა იყოს.");
      current = value as Record<string, unknown>;
    } catch (err) {
      setError(err instanceof Error ? err.message : "JSON კონფიგურაცია არასწორია");
      return;
    }
    setInspectionBusy(true);
    try {
      const result = await api.inspectSource({
        ...(source ? { source_id: source.id, url } : { url }),
        configuration: { ...withPagination(current), render_js: renderJs },
      });
      setConfig(JSON.stringify({
        ...withPagination(current),
        ...result.configuration,
        selectors: result.selectors,
        render_js: renderJs,
      }, null, 2));
      setInspection(result);
    } catch (err) {
      const apiError = err instanceof ApiError ? err : undefined;
      const issue = explainCollectorError({
        category: apiError?.code,
        message: err instanceof Error ? err.message : undefined,
        httpStatus: apiError?.upstreamStatus,
        apiStatus: apiError?.status,
        sourceType: "html",
      });
      setInspectionIssue(issue);
    } finally {
      setInspectionBusy(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    let parsed: Record<string, unknown>;
    try {
      const value = JSON.parse(config || "{}") as unknown;
      if (!value || Array.isArray(value) || typeof value !== "object") throw new Error("კონფიგურაცია JSON ობიექტი უნდა იყოს.");
      parsed = value as Record<string, unknown>;
      if (type === "html" || type === "api") {
        if (paginationEnabled && !pageParameter.trim()) throw new Error("მიუთითე გვერდის URL პარამეტრი, მაგალითად page ან page_id.");
        const start = Number(pageStart);
        const count = Number(pageCount);
        if (!Number.isInteger(start) || start < 0 || start > 1_000_000) throw new Error("საწყისი გვერდი უნდა იყოს 0 ან მეტი მთელი რიცხვი.");
        if (!Number.isInteger(count) || count < 1 || count > 100) throw new Error("გვერდების რაოდენობა უნდა იყოს 1-დან 100-მდე.");
        parsed = withPagination(parsed);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "JSON კონფიგურაცია არასწორია");
      return;
    }
    setSaving(true);
    try {
      await onSave({ name, source_type: type, url, description, monitoring_interval: Number(interval), configuration: parsed });
    } catch (err) {
      setError(err instanceof Error ? err.message : "პარსერის შენახვა ვერ მოხერხდა");
    } finally { setSaving(false); }
  }

  async function copySelector(selector: string) {
    try {
      await navigator.clipboard.writeText(selector);
      onToast("CSS სელექტორი დაკოპირდა.");
    } catch {
      onToast("სელექტორის კოპირება ვერ მოხერხდა.", "error");
    }
  }

  return <Dialog open={open} onOpenChange={onOpenChange}><DialogContent><DialogHeader><DialogTitle>{source ? "პარსერის შეცვლა" : "პარსერის დამატება"}</DialogTitle><DialogDescription>მიუთითე საჯარო პარსერი და განსაზღვრე, რამდენ წუთში ერთხელ შეგროვდეს ინფორმაცია.</DialogDescription></DialogHeader><form onSubmit={submit} className="space-y-4">
    <div className="grid gap-4 sm:grid-cols-[1fr_190px]"><Field label="პარსერის სახელი"><Input value={name} onChange={(event) => setName(event.target.value)} placeholder="მაგ.: ჩანთების კატალოგი" required minLength={2} maxLength={160} /></Field><Field label="პარსერის ტიპი"><select value={type} onChange={(event) => { const next = event.target.value as SourceType; const detected = detectPageParameter(url); setType(next); setConfig(JSON.stringify(defaultConfig(next), null, 2)); setRenderJs(false); setPaginationEnabled(Boolean(detected.parameter)); setPageParameter(detected.parameter); setPageParameterEdited(false); setPageStart(detected.start); setPageCount("1"); setAllPages(false); setInspection(null); setInspectionIssue(null); }} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"><option value="html">საჯარო ვებგვერდი</option><option value="rss">RSS არხი</option><option value="api">REST API</option></select></Field></div>
    <Field label="საჯარო პარსერის მისამართი"><Input type="url" value={url} onChange={(event) => { const nextUrl = event.target.value; setUrl(nextUrl); if (!pageParameterEdited) { const detected = detectPageParameter(nextUrl); setPageParameter(detected.parameter); setPageStart(detected.start); if (detected.parameter) setPaginationEnabled(true); } setInspection(null); setInspectionIssue(null); }} placeholder={type === "rss" ? "https://example.com/feed.xml" : "https://example.com/products"} required /></Field>
    <div className="grid gap-4 sm:grid-cols-[1fr_190px]"><Field label="აღწერა"><Input value={description} onChange={(event) => setDescription(event.target.value)} placeholder="რას შეიცავს ეს პარსერი?" maxLength={2000} /></Field><Field label="შემოწმების ინტერვალი (წუთი)"><Input type="number" min={5} max={10080} value={interval} onChange={(event) => setInterval(event.target.value)} required /></Field></div>
    {(type === "html" || type === "api") && <section className="space-y-3 rounded-xl border border-border bg-muted/20 p-3.5">
      <div><div className="text-sm font-semibold">გვერდებად დაყოფა</div><p className="mt-1 text-xs leading-5 text-muted-foreground">ნაგულისხმევად ერთი გვერდი შეგროვდება. თუ მისამართში გვერდის ნომრის პარამეტრია, მაგალითად <code>page=1</code>, შეგიძლია რაოდენობა გაზარდო ან ყველა გვერდი მონიშნო.</p></div>
      <label className="flex cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={paginationEnabled} onChange={(event) => { const enabled = event.target.checked; setPaginationEnabled(enabled); if (enabled && !pageParameter) { const detected = detectPageParameter(url); setPageParameter(detected.parameter); setPageStart(detected.start); } }} className="accent-primary" /> გვერდების მიხედვით შეგროვება</label>
      {paginationEnabled && <>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="URL პარამეტრის სახელი"><Input value={pageParameter} onChange={(event) => { setPageParameter(event.target.value); setPageParameterEdited(true); }} placeholder="page" required /></Field>
          <Field label="საწყისი გვერდი"><Input type="number" min={0} max={1000000} step={1} value={pageStart} onChange={(event) => setPageStart(event.target.value)} required /></Field>
          {!allPages && <Field label="რამდენი გვერდი წავიკითხო"><Input type="number" min={1} max={100} step={1} value={pageCount} onChange={(event) => setPageCount(event.target.value)} required /></Field>}
        </div>
      <label className="flex cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={allPages} onChange={(event) => setAllPages(event.target.checked)} className="accent-primary" /> ყველა გვერდი, ბოლო გვერდამდე</label>
      <div><label className="flex cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={omitFirstParameter} onChange={(event) => setOmitFirstParameter(event.target.checked)} className="accent-primary" /> პირველი გვერდი URL პარამეტრის გარეშე ჩაიტვირთოს</label><p className="ml-6 text-[11px] leading-5 text-muted-foreground">ჩართე, თუ URL-ში <code>page=1</code>-ზე შეცდომაა, მაგრამ პარამეტრის გარეშე პირველი გვერდი იხსნება. შემდეგი მოთხოვნა დაიწყება მითითებული გვერდიდან.</p></div>
        <p className="text-[11px] leading-5 text-muted-foreground">„ყველა გვერდის“ რეჟიმში შეგროვება შეწყდება, როცა გვერდი ცარიელია, ახალ პროდუქტებს აღარ შეიცავს ან საიტი 404/410 პასუხს დააბრუნებს. უსაფრთხოებისთვის მაქსიმუმ 100 გვერდს წაიკითხავს. წვდომის სხვა შეცდომები, მაგალითად 403, გამოჩნდება.</p>
      </>}
    </section>}
    {type === "html" && <div className="space-y-3 rounded-xl border border-primary/20 bg-primary/[.035] p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-3"><div><div className="text-sm font-semibold">სელექტორების ავტომატური აღმოჩენა</div><p className="mt-1 max-w-xl text-xs leading-5 text-muted-foreground">ანალიზი ეძებს განმეორებად ბარათებს, სახელებს, პროდუქტის ბმულებსა და თარიღის ველებს. თარიღიანი ჩანაწერები უახლესიდან დალაგდება; თარიღის გარეშე — გვერდზე გამოჩენის რიგით.</p></div><Button type="button" size="sm" variant="outline" onClick={() => void inspectPage()} disabled={inspectionBusy || !url.trim()}><Sparkles size={14} />{inspectionBusy ? "გვერდი მოწმდება…" : "გვერდის ანალიზი"}</Button></div>
      <label className="flex items-center gap-2 text-xs text-muted-foreground"><input type="checkbox" checked={renderJs} onChange={(event) => { setRenderJs(event.target.checked); setInspection(null); setInspectionIssue(null); try { const value = JSON.parse(config || "{}"); setConfig(JSON.stringify({ ...value, render_js: event.target.checked }, null, 2)); } catch { /* Keep invalid JSON visible for correction. */ } }} /> JavaScript-ით ჩატვირთვა (თუ გვერდი ცარიელია ან მონაცემები გვიან ჩნდება)</label>
      <InlineCollectorIssue issue={inspectionIssue ?? (inspection ? null : sourceIssue)} />
      {inspection && <div className="rounded-lg border border-border bg-background p-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2"><span className="font-semibold">{inspection.mode === "listing" ? "ჩანაწერების სია ამოიცნო" : "ერთი გვერდი ამოიცნო"}</span><span className="text-muted-foreground">ნდობა: {inspection.confidence} · ნაპოვნია {inspection.records_found}</span></div>
        <div className="mt-3 grid gap-2 border-t border-border pt-3 sm:grid-cols-2">{Object.entries(inspection.field_report ?? {}).map(([key, field]) => {
          const labels: Record<string, string> = { item: "ბარათის კონტეინერი", name: "პროდუქტის სახელი", url: "პროდუქტის ბმული", price: "ფასი", availability: "ხელმისაწვდომობა", date: "თარიღი" };
          const itemCount = inspection.field_report.item?.found || inspection.records_found;
          const total = key === "item" ? null : itemCount;
          const complete = field.found > 0 && (total == null || field.found === total);
          return <div key={key} className="min-w-0 rounded-lg border border-border bg-muted/20 p-2.5">
            <div className="flex items-center justify-between gap-2"><span className="text-xs font-semibold">{labels[key] ?? key}</span><span className={`shrink-0 text-[10px] font-medium ${complete ? "text-emerald-700 dark:text-emerald-300" : "text-amber-700 dark:text-amber-300"}`}>{total == null ? `${field.found} ნაპოვნია` : `${field.found}/${total} მოიძებნა`}</span></div>
            {field.matches != null && <div className="mt-1 text-[10px] text-muted-foreground">CSS სელექტორის დამთხვევა: {field.matches}</div>}
            {field.selector ? <div className="mt-2 flex items-start gap-2"><code className="min-w-0 flex-1 whitespace-pre-wrap break-all font-mono text-[10px] leading-4 text-muted-foreground">{field.selector}</code><button type="button" title="სელექტორის კოპირება" aria-label={`${labels[key] ?? key} სელექტორის კოპირება`} onClick={() => void copySelector(field.selector)} className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"><Copy size={13} /></button></div> : <p className="mt-2 text-[10px] text-muted-foreground">სელექტორი ვერ მოიძებნა</p>}
          </div>;
        })}</div>
        {inspection.warnings.map((warning, index) => <p key={index} className="mt-2 leading-5 text-amber-700 dark:text-amber-300">{warning}</p>)}
        {inspection.preview.length > 0 && <div className="mt-2 max-h-36 space-y-1 overflow-y-auto border-t border-border pt-2">{inspection.preview.map((item, index) => <div key={index} className="truncate"><span className="font-medium">{item.product_name}</span>{item.brand && <span className="text-muted-foreground"> · {item.brand}</span>}{item.price != null && <span className="text-muted-foreground"> · {item.price} {item.currency}</span>}{item.source_date && <span className="text-muted-foreground"> · თარიღი: {formatDate(item.source_date, { dateStyle: "medium" })}</span>}</div>)}</div>}
      </div>}
    </div>}
    {type !== "html" && <InlineCollectorIssue issue={sourceIssue} />}
    <Field label={`შეგროვების პარამეტრები · ${sourceTypeLabel(type)}`}><textarea value={config} onChange={(event) => { setConfig(event.target.value); setInspection(null); setInspectionIssue(null); }} spellCheck={false} rows={8} className="w-full rounded-xl border border-input bg-background px-3 py-2.5 font-mono text-xs leading-5 outline-none focus:border-primary focus:ring-2 focus:ring-primary/15" /></Field><p className="-mt-2 text-[11px] leading-5 text-muted-foreground">{configHelp}{type === "api" && <span className="block text-amber-700 dark:text-amber-300">API-ის header მნიშვნელობები დაშიფრული ინახება და ეკრანზე დამალულია. გამოიყენე HTTPS მისამართი.</span>}{type === "html" && <span className="block text-amber-700 dark:text-amber-300">დაშვებულია მხოლოდ საჯარო გვერდები. დაიცავი robots.txt, საიტის პირობები და მოთხოვნების სიხშირის შეზღუდვა.</span>}</p>
    {error && <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2.5 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">{error}</div>}
    <div className="flex justify-end gap-2 border-t border-border pt-4"><Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>გაუქმება</Button><Button disabled={saving}>{saving ? "ინახება…" : source ? "ცვლილებების შენახვა" : "პარსერის შექმნა"}</Button></div>
  </form></DialogContent></Dialog>;
}

function SavedCollectionIssue({ source }: { source: Source }) {
  const job = source.last_failed_job;
  if (source.last_execution_status !== "failed" || !job) return null;
  const issue = explainCollectorError({
    category: job.error_category, message: job.error_message,
    httpStatus: job.http_status_code, sourceType: source.source_type,
  });
  return <details open={source.last_execution_status === "failed" || undefined} className="rounded-xl border border-rose-300 bg-rose-50 p-3 dark:border-rose-900 dark:bg-rose-950/30">
    <summary className="cursor-pointer text-sm font-semibold text-rose-800 dark:text-rose-200">
      {source.last_execution_status === "failed" ? "ბოლო შეგროვება შეცდომით დასრულდა" : "წინა შეგროვების შეცდომა"} · {formatDate(job.started_at)} · დეტალები
    </summary>
    <div className="mt-3"><InlineCollectorIssue issue={issue} /></div>
  </details>;
}

function InlineCollectorIssue({ issue }: { issue?: CollectorIssue | null }) {
  if (!issue) return null;
  return <div role="alert" className="rounded-lg border border-rose-300 bg-rose-50 p-3 text-xs text-rose-950 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-100"><div className="font-semibold">{issue.title}</div><p className="mt-1 leading-5">{issue.explanation}</p><p className="mt-2 leading-5"><span className="font-semibold">რა გადაამოწმო:</span> {issue.nextStep}</p><details className="mt-2"><summary className="cursor-pointer">ტექნიკური დეტალი</summary><p className="mt-1 font-mono">{issue.technical}</p></details></div>;
}

function defaultConfig(type: SourceType): Record<string, unknown> {
  if (type === "api") return { items_path: "", field_mapping: { name: "name", price: "price", currency: "currency", availability: "availability", url: "url" }, headers: {}, query_params: {}, timeout: 20 };
  if (type === "html") return { selectors: { item: "", name: "", url: "", price: "", availability: "", description: "", brand: "" }, render_js: false, timeout: 20 };
  if (type === "rss") return { timeout: 20 };
  return { label: "SIMULATED" };
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><label className="field-label">{label}</label>{children}</div>;
}
