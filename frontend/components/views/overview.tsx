"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, ArrowRight, Box, CircleCheck, Clock3, FileText, Radar, RefreshCw, TrendingUp, TriangleAlert } from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import type { Overview, Source } from "@/lib/types";
import { eventTypeLabel, sourceTypeLabel, statusLabel } from "@/lib/locale";
import { formatDate, formatMoney, formatNumber } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorState, LoadingState, PageHeading, statusVariant } from "@/components/views/shared";

export function OverviewView({ onNavigate }: { onNavigate: (page: string) => void }) {
  const [data, setData] = useState<Overview | null>(null);
  const [movements, setMovements] = useState<Awaited<ReturnType<typeof api.priceMovements>> | null>(null);
  const [sources, setSources] = useState<Source[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedProduct, setSelectedProduct] = useState("");

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [overview, prices, sourceResult] = await Promise.all([api.overview(), api.priceMovements(30), api.sources()]);
      setData(overview);
      setMovements(prices);
      setSources(sourceResult.items.filter((source) => source.source_type !== "demo"));
      if (prices.items[0]) setSelectedProduct((current) => current || prices.items[0].product_id);
    } catch (err) { setError(err instanceof Error ? err.message : "მიმოხილვის ჩატვირთვა ვერ მოხერხდა"); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const selectedSeries = useMemo(() => movements?.items.find((item) => item.product_id === selectedProduct) ?? movements?.items[0], [movements, selectedProduct]);
  const chartData = (selectedSeries?.points ?? []).map((point) => ({ date: point.date, price: Number(point.price) }));

  if (loading && !data) return <LoadingState />;
  if (error && !data) return <ErrorState message={error} retry={() => void load()} />;
  if (!data) return null;

  const kpis = data.kpis;
  const cards = [
    { title: "აქტიური პარსერები", value: formatNumber(kpis.active_sources), meta: `${sources.filter((source) => source.last_execution_status === "success").length} ბოლოს წარმატებით შემოწმდა`, icon: Radar, color: "text-indigo-600 bg-indigo-50 dark:bg-indigo-950/50 dark:text-indigo-300" },
    { title: "მონიტორინგის პროდუქტები", value: formatNumber(kpis.monitored_products), meta: "შენი აქტიური პარსერებიდან", icon: Box, color: "text-sky-600 bg-sky-50 dark:bg-sky-950/50 dark:text-sky-300" },
    { title: "აღმოჩენილი ცვლილებები", value: formatNumber(kpis.detected_changes), meta: "ბოლო 30 დღე", icon: Activity, color: "text-violet-600 bg-violet-50 dark:bg-violet-950/50 dark:text-violet-300" },
    { title: "წარმატებული შეგროვება", value: `${kpis.collection_success_rate.toFixed(1)}%`, meta: `${kpis.successful_jobs} წარმატებული · ${kpis.failed_jobs} შეცდომა`, icon: CircleCheck, color: "text-emerald-600 bg-emerald-50 dark:bg-emerald-950/50 dark:text-emerald-300" },
  ];
  return <>
    <PageHeading eyebrow="ბაზრის მიმოხილვა" title="შენი ბაზარი ერთ სივრცეში" description="მიმდინარე მონაცემები შენ მიერ დამატებული პარსერებიდან და შეგროვებული ჩანაწერებიდან." action={<Button variant="outline" size="sm" onClick={() => void load()}><RefreshCw size={14} /> განახლება</Button>} />
    {error && <div className="mb-5"><ErrorState message={error} /></div>}

    <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{cards.map(({ title, value, meta, icon: Icon, color }) => <Card key={title} className="overflow-hidden"><CardContent className="flex items-start justify-between p-5"><div><div className="text-xs font-semibold text-muted-foreground">{title}</div><div className="mt-3 text-[30px] font-semibold leading-none tracking-[-.05em]">{value}</div><div className="mt-2 text-[11px] text-muted-foreground">{meta}</div></div><div className={`flex h-10 w-10 items-center justify-center rounded-xl ${color}`}><Icon size={18} /></div></CardContent></Card>)}</div>

    <div className="grid gap-5">
      <Card><CardHeader className="flex-row items-start justify-between gap-4"><div><div className="section-kicker mb-1">შეგროვებული ფასები</div><CardTitle className="text-base">ფასის ცვლილება</CardTitle><p className="mt-1 text-xs text-muted-foreground">ბოლო 30 დღის შენახული დაკვირვებები</p></div>{movements?.items.length ? <select aria-label="პროდუქტის არჩევა" value={selectedSeries?.product_id ?? ""} onChange={(event) => setSelectedProduct(event.target.value)} className="max-w-[210px] rounded-xl border border-input bg-background px-3 py-2 text-xs outline-none focus:border-primary">{movements.items.slice(0, 20).map((item) => <option value={item.product_id} key={item.product_id}>{item.product_name}</option>)}</select> : null}</CardHeader>
        <CardContent>{chartData.length ? <div className="h-[286px] w-full"><ResponsiveContainer width="100%" height="100%"><AreaChart data={chartData} margin={{ top: 10, right: 8, left: -18, bottom: 0 }}><defs><linearGradient id="pulseFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#5b6ee1" stopOpacity={0.24} /><stop offset="100%" stopColor="#5b6ee1" stopOpacity={0.015} /></linearGradient></defs><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="hsl(var(--border))" /><XAxis dataKey="date" tickFormatter={(value) => new Date(value).toLocaleDateString("ka-GE", { month: "short", day: "numeric" })} tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }} axisLine={false} tickLine={false} minTickGap={24} /><YAxis tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }} axisLine={false} tickLine={false} tickFormatter={(value) => formatMoney(value, selectedSeries?.currency).replace(/\.\d\d/, "")} width={74} /><Tooltip labelFormatter={(value) => formatDate(String(value))} formatter={(value) => [formatMoney(Number(value), selectedSeries?.currency), "ფასი"]} contentStyle={{ borderRadius: 12, border: "1px solid hsl(var(--border))", background: "hsl(var(--card))", fontSize: 12 }} /><Area type="monotone" dataKey="price" stroke="#5b6ee1" strokeWidth={2.5} fill="url(#pulseFill)" activeDot={{ r: 4, strokeWidth: 0 }} /></AreaChart></ResponsiveContainer></div> : <div className="flex h-[286px] items-center justify-center rounded-xl border border-dashed border-border px-5 text-center"><div><TrendingUp size={22} className="mx-auto mb-2 text-muted-foreground" /><div className="text-sm font-medium">ფასის ისტორია ჯერ არ არის</div><div className="mt-1 text-xs text-muted-foreground">დაამატე პარსერი და გაუშვი შეგროვება, რომ რეალური ისტორია შეიქმნას.</div><Button variant="link" size="sm" onClick={() => onNavigate("sources")}>პარსერის დამატება <ArrowRight size={13} /></Button></div></div>}</CardContent>
      </Card>

    </div>

    <div className="mt-5 grid gap-5 xl:grid-cols-[1.5fr_1fr]">
      <Card><CardHeader className="flex-row items-center justify-between"><div><div className="section-kicker mb-1">ბოლო სიგნალები</div><CardTitle className="text-base">ბოლო ცვლილებები</CardTitle></div><Button variant="ghost" size="sm" onClick={() => onNavigate("events")}>ყველას ნახვა <ArrowRight size={14} /></Button></CardHeader><CardContent className="pt-0"><div className="table-scroll"><table className="w-full min-w-[540px] border-collapse text-left"><thead><tr className="table-head border-b border-border"><th className="pb-3">მოვლენა</th><th className="pb-3">მნიშვნელობა</th><th className="pb-3">პარსერი</th><th className="pb-3 text-right">როდის</th></tr></thead><tbody>{data.recent_events.filter((event) => !event.is_demo).length ? data.recent_events.filter((event) => !event.is_demo).slice(0, 6).map((event) => <tr key={event.id} className="border-b border-border/70 last:border-0"><td className="py-3.5"><span className="max-w-[260px] truncate text-sm font-medium">{event.title}</span><div className="mt-1 text-[11px] text-muted-foreground">{eventTypeLabel(event.event_type)}</div></td><td><Badge variant={statusVariant(event.severity)}>{statusLabel(event.severity)}</Badge></td><td className="text-xs text-muted-foreground">{event.source_name || "—"}</td><td className="text-right text-xs text-muted-foreground">{formatDate(event.created_at, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</td></tr>) : <tr><td colSpan={4} className="py-8 text-center text-sm text-muted-foreground">რეალური ცვლილება ჯერ არ დაფიქსირებულა.</td></tr>}</tbody></table></div></CardContent></Card>
      <Card><CardHeader className="flex-row items-center justify-between"><div><div className="section-kicker mb-1">პარსერების მდგომარეობა</div><CardTitle className="text-base">მონიტორინგის პარსერები</CardTitle></div><Button variant="ghost" size="icon" onClick={() => onNavigate("sources")} aria-label="პარსერების გახსნა"><ArrowRight size={16} /></Button></CardHeader><CardContent className="space-y-3 pt-0">{sources.length ? sources.slice(0, 5).map((source) => <div key={source.id} className="flex items-center justify-between gap-3 rounded-xl border border-border/70 px-3.5 py-3"><div className="flex min-w-0 items-center gap-3"><div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-secondary text-muted-foreground"><Radar size={15} /></div><div className="min-w-0"><div className="truncate text-sm font-medium">{source.name}</div><div className="mt-1 text-[11px] text-muted-foreground">{sourceTypeLabel(source.source_type)} · {source.last_checked_at ? formatDate(source.last_checked_at, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "ჯერ არ შემოწმებულა"}</div></div></div><Badge variant={statusVariant(source.last_execution_status)}>{statusLabel(source.last_execution_status)}</Badge></div>) : <div className="rounded-xl border border-dashed border-border px-4 py-7 text-center text-sm text-muted-foreground">პარსერი ჯერ არ დაგიმატებია.</div>}<button className="flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-border py-3 text-xs font-semibold text-muted-foreground transition hover:border-primary/40 hover:text-primary" onClick={() => onNavigate("sources")}><Radar size={14} /> პარსერების მართვა</button></CardContent></Card>
    </div>

    <div className="mt-5 grid gap-4 sm:grid-cols-3"><MiniStat icon={Clock3} label="წარმატებული შემოწმებები" value={formatNumber(kpis.successful_jobs)} sub="ბოლო 30 დღე" tone="emerald" /><MiniStat icon={TriangleAlert} label="წარუმატებელი შემოწმებები" value={formatNumber(kpis.failed_jobs)} sub="შეცდომები ჩანს სისტემის მდგომარეობაში" tone="amber" /><MiniStat icon={FileText} label="მონაცემების განახლება" value={formatDate(data.generated_at, { hour: "numeric", minute: "2-digit" })} sub="დაფის ბოლო ჩატვირთვა" tone="blue" /></div>
  </>;
}

function MiniStat({ icon: Icon, label, value, sub, tone }: { icon: typeof Activity; label: string; value: string; sub: string; tone: "emerald" | "amber" | "blue" }) {
  const palette = { emerald: "text-emerald-600 bg-emerald-50 dark:text-emerald-300 dark:bg-emerald-950/50", amber: "text-amber-600 bg-amber-50 dark:text-amber-300 dark:bg-amber-950/50", blue: "text-sky-600 bg-sky-50 dark:text-sky-300 dark:bg-sky-950/50" }[tone];
  return <Card className="flex items-center gap-3 p-4"><div className={`flex h-9 w-9 items-center justify-center rounded-xl ${palette}`}><Icon size={17} /></div><div><div className="text-xs font-semibold">{label}</div><div className="mt-0.5 text-xs text-muted-foreground">{value} <span className="ml-1">· {sub}</span></div></div></Card>;
}
