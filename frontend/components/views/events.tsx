"use client";

import { useCallback, useEffect, useState } from "react";
import { BrainCircuit, RefreshCw, Search } from "lucide-react";
import { api } from "@/lib/api";
import type { MarketEvent } from "@/lib/types";
import { formatDate } from "@/lib/utils";
import { eventTypeLabel, statusLabel } from "@/lib/locale";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { EmptyState, ErrorState, LoadingState, PageHeading, statusVariant } from "@/components/views/shared";

type Toast = (message: string, type?: "success" | "error") => void;

export function EventsView({ onToast }: { onToast: Toast }) {
  const [events, setEvents] = useState<MarketEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState("");
  const load = useCallback(async () => { setLoading(true); setError(""); try { const suffix = filter ? `&severity=${encodeURIComponent(filter)}` : ""; const result = await api.events(suffix); setEvents(result.items.filter((item) => !item.is_demo)); } catch (e) { setError(e instanceof Error ? e.message : "ცვლილებების ჩატვირთვა ვერ მოხერხდა"); } finally { setLoading(false); } }, [filter]);
  useEffect(() => { void load(); }, [load]);
  async function analyze(event: MarketEvent) { setBusy(event.id); try { const updated = await api.analyzeEvent(event.id); setEvents((old) => old.map((row) => row.id === updated.id ? updated : row)); onToast("AI-ის ანალიზი ამ ცვლილების ჩანაწერს მიება."); } catch (e) { onToast(e instanceof Error ? e.message : "ანალიზი ვერ შესრულდა", "error"); } finally { setBusy(""); } }
  const rows = events.filter((event) => `${event.title} ${event.product_name ?? ""} ${event.source_name ?? ""} ${event.event_type}`.toLowerCase().includes(query.toLowerCase()));
  return <>
    <PageHeading eyebrow="ცვლილებების ნაკადი" title="ბაზრის ცვლილებები" description="დაათვალიერე შეგროვებებს შორის აღმოჩენილი ფასის, მარაგისა და პროდუქტის ცვლილებები. Gemini-ს შეუძლია თითოეული მოვლენის მტკიცებულებებზე დაფუძნებული ანალიზი." action={<Button variant="outline" size="sm" onClick={() => void load()}><RefreshCw size={14} /> განახლება</Button>} />
    <div className="mb-5 flex flex-wrap gap-3"><div className="relative min-w-[240px] flex-1"><Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" /><Input aria-label="ცვლილებების ძიება" className="pl-9" placeholder="მოძებნე ცვლილება…" value={query} onChange={(e) => setQuery(e.target.value)} /></div><select aria-label="მნიშვნელობით გაფილტვრა" className="h-10 rounded-xl border border-input bg-background px-3 text-sm" value={filter} onChange={(e) => setFilter(e.target.value)}><option value="">ყველა მნიშვნელობა</option>{["critical", "high", "medium", "low"].map((item) => <option key={item} value={item}>{statusLabel(item)}</option>)}</select></div>
    {error && <div className="mb-5"><ErrorState message={error} retry={() => void load()} /></div>}
    {loading && !events.length ? <LoadingState label="ცვლილებები იტვირთება" /> : !rows.length ? <Card><EmptyState title="რეალური ცვლილებები ჯერ არ არის" description="ცვლილება აქ გამოჩნდება, როცა შენ მიერ დამატებული პარსერი შემოწმდება და სისტემაში რეალურ განსხვავებას აღმოაჩენს." /></Card> : <Card><CardContent className="p-0"><div className="table-scroll"><table className="w-full min-w-[760px] text-left"><thead><tr className="table-head border-b border-border bg-muted/40"><th className="px-5 py-3.5">ცვლილება</th><th className="px-3 py-3.5">მნიშვნელობა</th><th className="px-3 py-3.5">დრო</th><th className="px-4 py-3.5 text-right">ანალიზი</th></tr></thead><tbody>{rows.map((event) => <tr key={event.id} className="border-b border-border/70 last:border-0"><td className="px-5 py-4"><div className="flex items-center gap-2 text-sm font-semibold">{event.title}</div><div className="mt-1 text-xs text-muted-foreground">{event.product_name || event.source_name || "პარსერი"} · {eventTypeLabel(event.event_type)}</div><div className="mt-2 text-xs text-muted-foreground">{String(event.previous_value ?? "—")} → <span className="font-medium text-foreground">{String(event.new_value ?? "—")}</span>{event.percentage_change != null && ` · ${Number(event.percentage_change).toFixed(2)}%`}</div>{event.ai_analysis && <div className="mt-3 max-w-3xl rounded-xl bg-muted/50 p-3 text-xs leading-5"><span className="font-semibold">AI:</span> {String(event.ai_analysis.summary ?? event.ai_analysis.explanation ?? "ანალიზი მზადაა")}</div>}</td><td className="px-3 py-4"><Badge variant={statusVariant(event.severity)}>{statusLabel(event.severity)}</Badge></td><td className="px-3 py-4 text-xs text-muted-foreground">{formatDate(event.created_at)}</td><td className="px-4 py-4 text-right"><Button size="sm" variant="outline" disabled={busy === event.id} onClick={() => void analyze(event)}><BrainCircuit size={14} />{busy === event.id ? "ანალიზდება…" : event.ai_analysis ? "ხელახლა გაანალიზე" : "გაანალიზე"}</Button></td></tr>)}</tbody></table></div></CardContent></Card>}
  </>;
}
