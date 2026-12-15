"use client";

import { FormEvent, useEffect, useState } from "react";
import { CalendarClock, MessageSquareText, RefreshCw, Send, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import type { Report } from "@/lib/types";
import { formatDate } from "@/lib/utils";
import { statusLabel } from "@/lib/locale";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { DemoLabel, EmptyState, ErrorState, LoadingState, PageHeading, statusVariant } from "@/components/views/shared";

type Toast = (message: string, type?: "success" | "error") => void;
type ChatMessage = { role: "user" | "assistant"; content: string; meta?: string };
const suggestions = [
  "რომელ პროდუქტზე შეიცვალა ფასი ბოლო კვირაში?",
  "რომელი პარსერი ვერ მოწმდება?",
  "შეაჯამე ჩემი ბოლო ცვლილებები.",
];

export function IntelligenceView({ onToast }: { onToast: Toast }) {
  const [reports, setReports] = useState<Report[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [period, setPeriod] = useState(7);
  const [question, setQuestion] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [geminiStatus, setGeminiStatus] = useState<{ configured: boolean; model: string } | null>(null);

  async function load() {
    setLoading(true); setError("");
    try { setReports((await api.reports()).items); }
    catch (e) { setError(e instanceof Error ? e.message : "ანგარიშების ჩატვირთვა ვერ მოხერხდა"); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, []);
  useEffect(() => {
    api.integrations().then((value) => setGeminiStatus({ configured: value.gemini_configured, model: value.gemini_model })).catch(() => setGeminiStatus(null));
  }, []);

  async function generate() {
    setBusy(true);
    try { const report = await api.generateReport(period); setReports((old) => [report, ...old.filter((r) => r.id !== report.id)]); onToast("ანგარიში შენახული დაკვირვებებიდან შეიქმნა."); }
    catch (e) { onToast(e instanceof Error ? e.message : "ანგარიშის შექმნა ვერ მოხერხდა", "error"); }
    finally { setBusy(false); }
  }

  async function ask(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text || chatBusy) return;
    const history = messages.slice(-12).map(({ role, content }) => ({ role, content }));
    setMessages((old) => [...old, { role: "user", content: text }]);
    setQuestion(""); setChatBusy(true);
    try {
      const reply = await api.chat(text, history);
      const basis = `დამოწმებული ჩანაწერები: ${reply.products_used} პროდუქტი · ${reply.events_used} ცვლილება · ${reply.model}`;
      setMessages((old) => [...old, { role: "assistant", content: reply.answer, meta: basis }]);
    } catch (e) {
      const detail = e instanceof Error ? e.message : "Gemini-სთან კავშირი ვერ მოხერხდა.";
      setMessages((old) => [...old, { role: "assistant", content: `პასუხის შექმნა ვერ მოხერხდა: ${detail}` }]);
    } finally { setChatBusy(false); }
  }

  return <>
    <PageHeading eyebrow="Gemini · რეალურ მონაცემებზე დაყრდნობით" title="ჰკითხე შენს ბაზრის მონაცემებს" description="დაუსვი კითხვა ქართულად. Gemini გამოიყენებს შენს სამუშაო სივრცეში შენახულ რეალურ პარსერებს, პროდუქტებსა და ცვლილებებს." action={<Button variant="outline" size="sm" onClick={() => void load()}><RefreshCw size={14} /> განახლება</Button>} />

    {geminiStatus && <div role="status" className={`mb-4 rounded-xl border px-4 py-3 text-xs leading-5 ${geminiStatus.configured ? "border-emerald-200 bg-emerald-50/70 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-200" : "border-amber-200 bg-amber-50/70 text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200"}`}>{geminiStatus.configured ? `Backend-მა Gemini-ის გასაღები წაიკითხა (${geminiStatus.model}). თუ ძველი „გასაღები დაამატე“ შეტყობინება დარჩა, განაახლე გვერდი.` : "Backend-მა Gemini-ის გასაღები ვერ წაიკითხა. შეამოწმე MarketPulse-ის მთავარ .env ფაილში GEMINI_API_KEY და გადატვირთე backend."}</div>}

    <Card className="mb-6 overflow-hidden border-primary/20 bg-gradient-to-br from-primary/[.08] via-card to-card">
      <CardContent className="p-5 sm:p-6">
        <div className="mb-4 flex items-center gap-2 text-sm font-semibold"><MessageSquareText size={17} className="text-primary" /> Gemini ანალიტიკოსი</div>
        <div className="mb-4 max-h-[420px] space-y-3 overflow-y-auto rounded-xl border border-border/70 bg-background/70 p-3 sm:p-4">
          {!messages.length && <div className="py-5 text-center"><Sparkles size={22} className="mx-auto mb-2 text-primary" /><p className="text-sm font-medium">დაიწყე კითხვით, მაგალითად:</p><div className="mt-3 flex flex-wrap justify-center gap-2">{suggestions.map((item) => <button key={item} type="button" onClick={() => setQuestion(item)} className="rounded-full border border-border bg-card px-3 py-2 text-xs text-muted-foreground transition hover:border-primary/40 hover:text-foreground">{item}</button>)}</div></div>}
          {messages.map((item, index) => <div key={`${item.role}-${index}`} className={`rounded-xl p-3 text-sm leading-6 ${item.role === "user" ? "ml-auto max-w-[85%] bg-primary text-primary-foreground" : "mr-auto max-w-[92%] bg-muted/70"}`}><div className="mb-1 text-[10px] font-semibold uppercase tracking-wide opacity-70">{item.role === "user" ? "შენ" : "Gemini"}</div><p className="whitespace-pre-wrap">{item.content}</p>{item.meta && <div className="mt-2 border-t border-border/60 pt-2 text-[10px] text-muted-foreground">{item.meta}</div>}</div>)}
          {chatBusy && <div className="mr-auto rounded-xl bg-muted/70 px-3 py-2 text-xs text-muted-foreground">Gemini ამოწმებს შენს ჩანაწერებს და ამზადებს პასუხს…</div>}
        </div>
        <form onSubmit={ask} className="flex flex-col gap-2 sm:flex-row sm:items-end">
          <label className="sr-only" htmlFor="market-question">შენი კითხვა</label>
          <textarea id="market-question" value={question} onChange={(e) => setQuestion(e.target.value)} rows={2} maxLength={2000} placeholder="მაგ.: რომელი პარსერის ფასები შეიცვალა ამ თვეში?" className="min-h-[52px] flex-1 resize-y rounded-xl border border-input bg-background px-3 py-3 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/15" />
          <Button type="submit" disabled={chatBusy || !question.trim()} className="h-11"><Send size={15} />{chatBusy ? "მუშავდება…" : "კითხვა"}</Button>
        </form>
        <p className="mt-2 text-[11px] leading-5 text-muted-foreground">პასუხისთვის Gemini-ს ეგზავნება შენი კითხვა და სამუშაო სივრცის რეალური მონაცემების მოკლე კონტექსტი. სატესტო ჩანაწერები ანალიზში არ გამოიყენება.</p>
      </CardContent>
    </Card>

    <Card className="mb-6 overflow-hidden border-border bg-card"><CardContent className="flex flex-wrap items-center justify-between gap-5 p-5 sm:p-6"><div className="max-w-xl"><div className="mb-2 flex items-center gap-2 text-sm font-semibold"><Sparkles size={17} className="text-primary" /> პერიოდული ანგარიში</div><p className="text-sm leading-6 text-muted-foreground">Gemini შეაჯამებს არჩეულ პერიოდში აღმოჩენილ ცვლილებებს, მიუთითებს მათ საფუძველს და შემოგთავაზებს გადასამოწმებელ ნაბიჯებს.</p></div><div className="flex items-center gap-2"><select aria-label="ანგარიშის პერიოდი" value={period} onChange={(e) => setPeriod(Number(e.target.value))} className="h-10 rounded-xl border border-input bg-background px-3 text-sm"><option value={1}>ბოლო 24 საათი</option><option value={7}>ბოლო 7 დღე</option><option value={30}>ბოლო 30 დღე</option><option value={90}>ბოლო 90 დღე</option></select><Button onClick={() => void generate()} disabled={busy}><Sparkles size={15} />{busy ? "იქმნება…" : "ანგარიშის შექმნა"}</Button></div></CardContent></Card>

    {error && <div className="mb-5"><ErrorState message={error} retry={() => void load()} /></div>}
    {loading && !reports.length ? <LoadingState label="შენახული ანგარიშები იტვირთება" /> : !reports.length ? <Card><EmptyState title="ანგარიშები ჯერ არ არის" description="ანგარიშის შესაქმნელად ჯერ დაამატე რეალური პარსერი და შეაგროვე დაკვირვებები. Gemini გამოიყენებს მხოლოდ შენს სამუშაო სივრცეში შენახულ მონაცემებს." actionLabel="ანგარიშის შექმნა" onAction={() => void generate()} /></Card> : <div className="space-y-4">{reports.map((report) => <ReportCard key={report.id} report={report} />)}</div>}
  </>;
}

function ReportCard({ report }: { report: Report }) {
  const content = report.content;
  const findings = Array.isArray(content.key_findings) ? content.key_findings as Array<Record<string, unknown>> : [];
  const recommendations = Array.isArray(content.recommendations) ? content.recommendations as unknown[] : [];
  return <Card><CardContent className="p-6"><div className="flex flex-wrap items-start justify-between gap-3"><div><div className="flex items-center gap-2"><h2 className="text-base font-semibold">{report.title}</h2>{report.is_demo && <DemoLabel />}</div><div className="mt-2 flex items-center gap-1.5 text-xs text-muted-foreground"><CalendarClock size={13} />{formatDate(report.period_start)} — {formatDate(report.period_end)} · {report.model}</div></div><Badge variant={statusVariant(String(content.importance ?? "medium"))}>{statusLabel(String(content.importance ?? "საშუალო მნიშვნელობა"))}</Badge></div><p className="mt-5 whitespace-pre-wrap text-sm leading-7">{String(content.executive_summary ?? "შეჯამება მიუწვდომელია.")}</p>{findings.length > 0 && <div className="mt-5"><h3 className="mb-3 text-xs font-bold uppercase tracking-wider text-muted-foreground">მთავარი მიგნებები</h3><div className="space-y-2">{findings.map((item, index) => <div key={index} className="rounded-xl border border-border p-3.5"><div className="flex flex-wrap items-center justify-between gap-2"><div className="text-sm font-semibold">{String(item.summary ?? item.title ?? "მიგნება")}</div>{item.importance != null ? <Badge variant={statusVariant(String(item.importance))}>{statusLabel(String(item.importance))}</Badge> : null}</div>{item.explanation != null ? <p className="mt-1.5 text-xs leading-5 text-muted-foreground">{String(item.explanation)}</p> : null}</div>)}</div></div>}{recommendations.length > 0 && <div className="mt-5"><h3 className="mb-2 text-xs font-bold uppercase tracking-wider text-muted-foreground">შემდეგი ნაბიჯები</h3><ul className="list-disc space-y-1.5 pl-5 text-sm leading-6">{recommendations.map((item, index) => <li key={index}>{String(item)}</li>)}</ul></div>}<div className="mt-5 border-t border-border pt-3 text-[11px] text-muted-foreground">შექმნილია {formatDate(report.created_at)} · პარსერები: {report.data_sources.length ? report.data_sources.join(", ") : "მოვლენის პარსერი არ არის"}</div></CardContent></Card>;
}
