"use client";

import { useEffect, useState } from "react";
import { Activity, Clock3, RefreshCw, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import type { Job } from "@/lib/types";
import { statusLabel } from "@/lib/locale";
import { formatDate } from "@/lib/utils";
import { CollectorErrorDetails } from "@/components/views/collector-error-details";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ErrorState, LoadingState, PageHeading, statusVariant } from "@/components/views/shared";

type HealthData = { backend?: string; database?: string; scheduler?: string | { running?: boolean; enabled?: boolean }; collector?: string; ai_provider?: string; telegram?: string; sources?: { total?: number; healthy?: number; failing?: number }; failed_jobs_7d?: number; checked_at?: string };

export function HealthView() {
  const [health, setHealth] = useState<HealthData | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [logs, setLogs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function load() {
    setLoading(true); setError("");
    try {
      const [h, j, l] = await Promise.all([api.health(), api.jobs(), api.logs()]);
      setHealth(h as HealthData);
      setJobs(j.items);
      setLogs(l.items);
    } catch (e) { setError(e instanceof Error ? e.message : "სისტემის მდგომარეობის ჩატვირთვა ვერ მოხერხდა"); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, []);

  if (loading && !health) return <LoadingState label="სისტემა მოწმდება" />;
  const scheduler = typeof health?.scheduler === "string" ? health.scheduler : health?.scheduler?.running ? "running" : health?.scheduler?.enabled ? "enabled" : "disabled";
  return <>
    <PageHeading eyebrow="ოპერაციები" title="სისტემის მდგომარეობა" description="შეამოწმე სერვერის, Supabase კავშირის, განრიგისა და ბოლო შეგროვებების მუშაობა." action={<Button variant="outline" size="sm" onClick={() => void load()}><RefreshCw size={14} /> განახლება</Button>} />
    {error && <div className="mb-5"><ErrorState message={error} retry={() => void load()} /></div>}
    {health && <>
      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[["Backend სერვერი", health.backend], ["Supabase მონაცემთა ბაზა", health.database], ["შეგროვების განრიგი", scheduler], ["Gemini AI", health.ai_provider]].map(([label, value]) => <Card key={label} className="p-4"><div className="text-xs text-muted-foreground">{label}</div><div className="mt-2"><Badge variant={statusVariant(String(value ?? "unknown"))}>{statusLabel(String(value ?? "unknown"))}</Badge></div></Card>)}</div>
      <div className="mb-5 grid gap-3 sm:grid-cols-3"><Metric icon={Activity} label="გამართული პარსერები" value={`${health.sources?.healthy ?? 0} / ${health.sources?.total ?? 0}`} /><Metric icon={TriangleAlert} label="შეცდომიანი პარსერები" value={String(health.sources?.failing ?? 0)} /><Metric icon={Clock3} label="შეცდომები · 7 დღე" value={String(health.failed_jobs_7d ?? 0)} /></div>
    </>}
    <Card className="mb-5"><CardContent className="p-5"><h2 className="mb-3 font-semibold">ბოლო შეგროვებები</h2>{jobs.length ? <JobTable jobs={jobs.slice(0, 20)} /> : <p className="py-8 text-center text-sm text-muted-foreground">შეგროვება ჯერ არ გაშვებულა.</p>}</CardContent></Card>
    <Card><CardContent className="p-5"><h2 className="mb-3 font-semibold">ბოლო შეცდომები</h2>{logs.length ? <JobTable jobs={logs.slice(0, 10)} /> : <p className="py-8 text-center text-sm text-muted-foreground">შეგროვების შეცდომები არ არის.</p>}</CardContent></Card>
    {health?.checked_at && <p className="mt-4 text-right text-[11px] text-muted-foreground">შემოწმდა {formatDate(health.checked_at)}</p>}
  </>;
}

function Metric({ icon: Icon, label, value }: { icon: typeof Activity; label: string; value: string }) {
  return <Card className="flex items-center gap-3 p-4"><div className="rounded-xl bg-primary/10 p-2.5 text-primary"><Icon size={17} /></div><div><div className="text-xs text-muted-foreground">{label}</div><div className="mt-1 text-sm font-semibold">{value}</div></div></Card>;
}

function JobTable({ jobs }: { jobs: Job[] }) {
  return <div className="table-scroll"><table className="w-full min-w-[650px] text-left"><thead><tr className="table-head border-b border-border"><th className="py-2">პარსერი</th><th className="py-2">მდგომარეობა</th><th className="py-2">დაწყების დრო</th><th className="py-2">ჩანაწერები</th><th className="py-2">ხანგრძლივობა</th><th className="py-2">დეტალები</th></tr></thead><tbody>{jobs.map((job) => <tr key={job.id} className="border-b border-border/70 last:border-0"><td className="py-3 pr-3 text-sm font-medium">{job.source_name || "პარსერი"}</td><td className="py-3 pr-3"><Badge variant={statusVariant(job.status)}>{statusLabel(job.status)}</Badge></td><td className="py-3 pr-3 text-xs text-muted-foreground">{formatDate(job.started_at)}</td><td className="py-3 pr-3 text-xs">{job.records_collected}</td><td className="py-3 pr-3 text-xs">{job.duration_ms == null ? "—" : `${job.duration_ms} მწმ`}</td><td className="py-3">{job.status === "failed" && (job.error_category || job.error_message || job.http_status_code) ? <CollectorErrorDetails category={job.error_category} message={job.error_message} httpStatus={job.http_status_code} /> : <span className="text-xs text-muted-foreground">—</span>}</td></tr>)}</tbody></table></div>;
}
