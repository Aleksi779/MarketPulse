"use client";

import { FormEvent, ReactNode, useEffect, useMemo, useState } from "react";
import { Bell, Check, Pencil, Plus, Send, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import type { AppNotification, Product, Rule, Source } from "@/lib/types";
import { channelLabel, eventTitleLabel, statusLabel } from "@/lib/locale";
import { formatDate } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState, ErrorState, LoadingState, PageHeading, statusVariant } from "@/components/views/shared";

type Toast = (message: string, type?: "success" | "error") => void;
type Direction = "either" | "increase" | "decrease";
type Unit = "percent" | "amount";
type Channel = "in_app" | "telegram" | "both";
type RuleDraft = {
  threshold: string;
  threshold_unit: Unit;
  direction: Direction;
  source_ids: string[];
  product_ids: string[];
  min_price: string;
  max_price: string;
  currency: string;
  check_interval_minutes: string;
  channel: Channel;
};

const initialDraft: RuleDraft = {
  threshold: "5", threshold_unit: "percent", direction: "either", source_ids: [], product_ids: [],
  min_price: "", max_price: "", currency: "", check_interval_minutes: "60", channel: "in_app",
};

export function NotificationsView({ onToast }: { onToast: Toast }) {
  const [items, setItems] = useState<AppNotification[]>([]);
  const [rules, setRules] = useState<Rule[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [telegramConfigured, setTelegramConfigured] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<Rule | null>(null);
  const [draft, setDraft] = useState<RuleDraft>(initialDraft);

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [notifications, alertRules, sourceData, productData, telegram] = await Promise.all([
        api.notifications(), api.rules(), api.sources(), api.products(), api.telegramSettings(),
      ]);
      setItems(notifications.items);
      setRules(alertRules.items);
      setSources(sourceData.items.filter((source) => source.source_type !== "demo"));
      setProducts(productData.items.filter((product) => !product.is_demo));
      setTelegramConfigured(telegram.configured);
    } catch (e) {
      setError(e instanceof Error ? e.message : "შეტყობინებების ჩატვირთვა ვერ მოხერხდა");
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => { void load(); }, []);

  async function markRead(item: AppNotification) {
    try {
      const updated = await api.markRead(item.id);
      setItems((old) => old.map((row) => row.id === updated.id ? updated : row));
    } catch (e) {
      onToast(e instanceof Error ? e.message : "შეტყობინების განახლება ვერ მოხერხდა", "error");
    }
  }

  function openCreate() {
    setEditing(null);
    setDraft({ ...initialDraft, source_ids: sources.filter((source) => source.is_active).map((source) => source.id) });
    setEditorOpen(true);
  }
  function openEdit(rule: Rule) {
    setEditing(rule);
    setDraft({
      threshold: String(rule.threshold), threshold_unit: rule.threshold_unit ?? "percent", direction: rule.direction ?? "either",
      source_ids: rule.source_ids?.length ? rule.source_ids : sources.filter((source) => source.is_active).map((source) => source.id),
      product_ids: rule.product_ids ?? [], min_price: rule.min_price == null ? "" : String(rule.min_price),
      max_price: rule.max_price == null ? "" : String(rule.max_price), currency: rule.currency ?? "",
      check_interval_minutes: String(rule.check_interval_minutes ?? 60), channel: rule.channel,
    });
    setEditorOpen(true);
  }

  async function saveRule(event: FormEvent) {
    event.preventDefault();
    if (!draft.source_ids.length) {
      onToast("მონიშნე მინიმუმ ერთი აქტიური პარსერი.", "error");
      return;
    }
    setBusy("save-rule");
    try {
      const payload = {
        event_type: "price_changed",
        threshold: Number(draft.threshold),
        threshold_unit: draft.threshold_unit,
        direction: draft.direction,
        source_ids: draft.source_ids,
        product_ids: draft.product_ids,
        min_price: draft.min_price === "" ? null : Number(draft.min_price),
        max_price: draft.max_price === "" ? null : Number(draft.max_price),
        currency: draft.currency || null,
        check_interval_minutes: Number(draft.check_interval_minutes),
        min_severity: "low",
        channel: draft.channel,
        is_enabled: true,
      };
      const saved = editing ? await api.updateRule(editing.id, payload) : await api.createRule(payload);
      setRules((old) => editing ? old.map((rule) => rule.id === saved.id ? saved : rule) : [...old, saved]);
      setEditorOpen(false);
      onToast(editing ? "ფასის წესი განახლდა." : "ფასის წესი შეიქმნა და არჩეული ინტერვალით შემოწმდება.");
    } catch (e) {
      onToast(e instanceof Error ? e.message : "წესის შენახვა ვერ მოხერხდა", "error");
    } finally {
      setBusy("");
    }
  }

  async function toggleRule(rule: Rule) {
    setBusy(rule.id);
    try {
      const updated = await api.updateRule(rule.id, { is_enabled: !rule.is_enabled });
      setRules((old) => old.map((row) => row.id === rule.id ? updated : row));
    } catch (e) {
      onToast(e instanceof Error ? e.message : "წესის განახლება ვერ მოხერხდა", "error");
    } finally {
      setBusy("");
    }
  }
  async function deleteRule(rule: Rule) {
    setBusy(rule.id);
    try {
      await api.deleteRule(rule.id);
      setRules((old) => old.filter((row) => row.id !== rule.id));
      onToast("ფასის წესი წაიშალა.");
    } catch (e) {
      onToast(e instanceof Error ? e.message : "წესის წაშლა ვერ მოხერხდა", "error");
    } finally {
      setBusy("");
    }
  }

  const activeSources = sources.filter((source) => source.is_active);
  const selectedProducts = useMemo(() => products.filter((product) => draft.source_ids.includes(product.source_id)), [products, draft.source_ids]);
  const currencies = useMemo(() => Array.from(new Set(selectedProducts.map((product) => product.currency).filter(Boolean))).sort(), [selectedProducts]);
  const sourceNames = useMemo(() => new Map(sources.map((source) => [source.id, source.name])), [sources]);
  const productNames = useMemo(() => new Map(products.map((product) => [product.id, product.name])), [products]);

  function toggleSource(sourceId: string) {
    setDraft((old) => {
      const selected = old.source_ids.includes(sourceId);
      return {
        ...old,
        source_ids: selected ? old.source_ids.filter((id) => id !== sourceId) : [...old.source_ids, sourceId],
        product_ids: selected ? old.product_ids.filter((id) => products.find((product) => product.id === id)?.source_id !== sourceId) : old.product_ids,
      };
    });
  }
  function toggleProduct(productId: string) {
    setDraft((old) => ({ ...old, product_ids: old.product_ids.includes(productId) ? old.product_ids.filter((id) => id !== productId) : [...old.product_ids, productId] }));
  }

  return <>
    <PageHeading eyebrow="შეტყობინებები და მონიტორინგი" title="შეტყობინებები" description="შექმენი ფასის წესი კონკრეტული პარსერებისა და პროდუქტებისთვის. სისტემა არჩეული ინტერვალით შეაგროვებს ახალ ფასებს და ზღვრის გადალახვისას შეტყობინებას გამოგიგზავნის." />
    {error && <div className="mb-5"><ErrorState message={error} retry={() => void load()} /></div>}
    <div className="grid gap-5 xl:grid-cols-[1.1fr_.9fr]">
      <Card><CardContent className="p-5">
        <div className="mb-4 flex items-center justify-between"><div><h2 className="font-semibold">ბოლო შეტყობინებები</h2><p className="mt-1 text-xs text-muted-foreground">წაუკითხავი შეტყობინება მონიშნულია ფერით.</p></div><Bell size={17} className="text-primary" /></div>
        {loading && !items.length ? <LoadingState /> : !items.length ? <EmptyState title="შეტყობინება ჯერ არ არის" description="როცა შეგროვება წესით განსაზღვრულ ფასის ცვლილებას აღმოაჩენს, შეტყობინება აქ გამოჩნდება." /> : <div className="space-y-2">
          {items.map((item) => <div key={item.id} className={`rounded-xl border p-3.5 ${item.is_read ? "border-border" : "border-primary/30 bg-primary/[.035]"}`}>
            <div className="flex items-start justify-between gap-3"><div>
              <div className="flex flex-wrap items-center gap-2 text-sm font-semibold">{eventTitleLabel(item.title)}{!item.is_read && <span className="h-1.5 w-1.5 rounded-full bg-primary" />}</div>
              <p className="mt-1 whitespace-pre-wrap text-xs leading-5 text-muted-foreground">{item.message}</p>
              <div className="mt-2 flex flex-wrap items-center gap-2 text-[10px] text-muted-foreground"><span>{formatDate(item.created_at)}</span><Badge variant={statusVariant(item.delivery_status)}>{channelLabel(item.channel)} · {statusLabel(item.delivery_status)}</Badge></div>
            </div>{!item.is_read && <Button size="icon" variant="ghost" title="წაკითხულად მონიშვნა" aria-label="წაკითხულად მონიშვნა" onClick={() => void markRead(item)}><Check size={15} /></Button>}</div>
          </div>)}
        </div>}
      </CardContent></Card>

      <Card><CardContent className="p-5">
        <div className="mb-4 flex items-center justify-between gap-3"><div><h2 className="font-semibold">ფასის წესები</h2><p className="mt-1 text-xs text-muted-foreground">თითოეულ წესს საკუთარი პარსერები და შემოწმების სიხშირე აქვს.</p></div><Button size="sm" variant="outline" onClick={openCreate} disabled={!activeSources.length}><Plus size={14} /> წესის შექმნა</Button></div>
        {!rules.length ? <EmptyState title="ფასის წესი ჯერ არ გაქვს" description={activeSources.length ? "შექმენი პირობა: აირჩიე პარსერი, პროდუქტები, ფასის ზღვარი და შემოწმების ინტერვალი." : "ფასის წესისთვის ჯერ დაამატე და ჩართე მინიმუმ ერთი პარსერი."} actionLabel={activeSources.length ? "ფასის წესის დამატება" : undefined} onAction={activeSources.length ? openCreate : undefined} /> : <div className="space-y-3">
          {rules.map((rule) => <RuleCard key={rule.id} rule={rule} sources={sourceNames} products={productNames} busy={busy === rule.id} onEdit={() => openEdit(rule)} onToggle={() => void toggleRule(rule)} onDelete={() => void deleteRule(rule)} />)}
        </div>}
        <div className="mt-5 rounded-xl border border-border bg-muted/30 p-4"><div className="flex items-center gap-2 text-sm font-semibold"><Send size={15} className="text-primary" /> შეტყობინების არხები</div><p className="mt-1 text-xs leading-5 text-muted-foreground">შეტყობინება გამოჩნდება აპში. Telegram-ის ასარჩევად ჯერ მიუთითე ბოტის გასაღები და chat ID პარამეტრებში{telegramConfigured ? " — კავშირი გამართულია." : "."}</p></div>
      </CardContent></Card>
    </div>

    <Dialog open={editorOpen} onOpenChange={setEditorOpen}><DialogContent className="max-h-[92vh] max-w-3xl overflow-y-auto"><DialogHeader><DialogTitle>{editing ? "ფასის წესის შეცვლა" : "ფასის წესის შექმნა"}</DialogTitle><DialogDescription>აირჩიე რომელ მონაცემებზე და რა სიხშირით შეამოწმოს ფასის ცვლილება.</DialogDescription></DialogHeader>
      <form onSubmit={(event) => void saveRule(event)} className="space-y-5">
        <section className="space-y-2"><h3 className="text-sm font-semibold">პარსერები</h3><p className="text-xs text-muted-foreground">მონიშნე ერთი ან რამდენიმე აქტიური პარსერი.</p>
          {!activeSources.length ? <div className="rounded-lg bg-muted/40 p-3 text-sm">აქტიური პარსერი ვერ მოიძებნა.</div> : <div className="grid gap-2 sm:grid-cols-2">{activeSources.map((source) => <label key={source.id} className="flex cursor-pointer items-center gap-2 rounded-lg border border-border p-3 text-sm"><input type="checkbox" checked={draft.source_ids.includes(source.id)} onChange={() => toggleSource(source.id)} className="accent-primary" /><span className="truncate">{source.name}</span></label>)}</div>}
        </section>

        <section className="space-y-2"><div><h3 className="text-sm font-semibold">პროდუქტები</h3><p className="text-xs text-muted-foreground">თუ პროდუქტს არ მონიშნავ, წესი არჩეული პარსერების ყველა აქტიურ პროდუქტზე იმუშავებს.</p></div>
          {draft.source_ids.length > 0 && selectedProducts.length > 0 ? <div className="max-h-48 space-y-2 overflow-y-auto rounded-xl border border-border p-3">{activeSources.filter((source) => draft.source_ids.includes(source.id)).map((source) => {
            const parserProducts = selectedProducts.filter((product) => product.source_id === source.id);
            return <div key={source.id}><div className="mb-1 text-xs font-semibold text-muted-foreground">{source.name}</div>{parserProducts.map((product) => <label key={product.id} className="flex cursor-pointer items-center gap-2 py-1.5 text-xs"><input type="checkbox" checked={draft.product_ids.includes(product.id)} onChange={() => toggleProduct(product.id)} className="accent-primary" /><span className="min-w-0 flex-1 truncate">{product.name}</span><span className="text-muted-foreground">{product.current_price == null ? "ფასი უცნობია" : `${product.current_price} ${product.currency}`}</span></label>)}</div>;
          })}</div> : <div className="rounded-lg bg-muted/40 p-3 text-xs text-muted-foreground">არჩეულ პარსერებზე აქტიური პროდუქტი ჯერ არ არის.</div>}
        </section>

        <section className="space-y-3"><h3 className="text-sm font-semibold">ცვლილების პირობა</h3>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="მიმართულება"><select value={draft.direction} onChange={(e) => setDraft((old) => ({ ...old, direction: e.target.value as Direction }))} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"><option value="either">მატება ან კლება</option><option value="increase">ფასის მატება</option><option value="decrease">ფასის კლება</option></select></Field>
            <Field label="ზღვრის ტიპი"><select value={draft.threshold_unit} onChange={(e) => setDraft((old) => ({ ...old, threshold_unit: e.target.value as Unit }))} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"><option value="percent">პროცენტი</option><option value="amount">ფასის თანხა</option></select></Field>
            <Field label={draft.threshold_unit === "percent" ? "ცვლილება მინიმუმ (%)" : "ცვლილება მინიმუმ თანხით"}><Input required type="number" min="0.01" step="0.01" value={draft.threshold} onChange={(e) => setDraft((old) => ({ ...old, threshold: e.target.value }))} /></Field>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="მიმდინარე ფასი მინიმუმ"><Input type="number" min="0" step="0.01" placeholder="ნებისმიერი" value={draft.min_price} onChange={(e) => setDraft((old) => ({ ...old, min_price: e.target.value }))} /></Field>
            <Field label="მიმდინარე ფასი მაქსიმუმ"><Input type="number" min="0" step="0.01" placeholder="ნებისმიერი" value={draft.max_price} onChange={(e) => setDraft((old) => ({ ...old, max_price: e.target.value }))} /></Field>
            <Field label="ვალუტა"><select value={draft.currency} onChange={(e) => setDraft((old) => ({ ...old, currency: e.target.value }))} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"><option value="">ყველა ვალუტა</option>{currencies.map((currency) => <option key={currency} value={currency}>{currency}</option>)}</select></Field>
          </div>
          <p className="text-[11px] leading-5 text-muted-foreground">ფასის დიაპაზონი მოწმდება ახალი/current ფასით. თანხის ზღვარი ფასდება თითოეული პროდუქტის საკუთარ ვალუტაში; ვალუტის არჩევა შედეგს ზღუდავს შესაბამის პროდუქტებზე.</p>
        </section>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="შემოწმების ინტერვალი"><select value={draft.check_interval_minutes} onChange={(e) => setDraft((old) => ({ ...old, check_interval_minutes: e.target.value }))} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm">{[[5, "5 წუთში ერთხელ"], [10, "10 წუთში ერთხელ"], [15, "15 წუთში ერთხელ"], [30, "30 წუთში ერთხელ"], [60, "საათში ერთხელ"], [180, "3 საათში ერთხელ"], [360, "6 საათში ერთხელ"], [720, "12 საათში ერთხელ"], [1440, "დღეში ერთხელ"], [10080, "კვირაში ერთხელ"]].map(([minutes, label]) => <option key={minutes} value={minutes}>{label}</option>)}</select></Field>
          <Field label="შეტყობინება სად მივიღო"><select value={draft.channel} onChange={(e) => setDraft((old) => ({ ...old, channel: e.target.value as Channel }))} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"><option value="in_app">აპლიკაციაში</option><option value="telegram" disabled={!telegramConfigured}>Telegram{telegramConfigured ? "" : " — ჯერ დააკავშირე პარამეტრებში"}</option><option value="both" disabled={!telegramConfigured}>აპლიკაციასა და Telegram-ში{telegramConfigured ? "" : " — ჯერ დააკავშირე პარამეტრებში"}</option></select></Field>
        </div>
        <div className="flex justify-end gap-2 border-t border-border pt-4"><Button type="button" variant="outline" onClick={() => setEditorOpen(false)}>გაუქმება</Button><Button type="submit" disabled={busy === "save-rule" || !activeSources.length}>{busy === "save-rule" ? "ინახება…" : editing ? "ცვლილებების შენახვა" : "წესის შექმნა"}</Button></div>
      </form>
    </DialogContent></Dialog>
  </>;
}

function RuleCard({ rule, sources, products, busy, onEdit, onToggle, onDelete }: { rule: Rule; sources: Map<string, string>; products: Map<string, string>; busy: boolean; onEdit: () => void; onToggle: () => void; onDelete: () => void }) {
  const parserNames = (rule.source_ids ?? []).map((id) => sources.get(id)).filter(Boolean);
  const selectedProducts = (rule.product_ids ?? []).map((id) => products.get(id)).filter(Boolean);
  const threshold = rule.threshold_unit === "amount" ? `${rule.threshold} ${rule.currency || "ვალუტის ერთეული"}` : `${rule.threshold}%`;
  const direction = rule.direction === "increase" ? "მატება" : rule.direction === "decrease" ? "კლება" : "მატება ან კლება";
  const range = [rule.min_price != null ? `≥ ${rule.min_price}` : "", rule.max_price != null ? `≤ ${rule.max_price}` : ""].filter(Boolean).join(" · ");
  return <div className="rounded-xl border border-border p-3.5">
    <div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0 flex-1">
      <div className="text-sm font-semibold">ფასის {direction.toLowerCase()} · {threshold}</div>
      <div className="mt-1 text-xs leading-5 text-muted-foreground">პარსერები: {parserNames.length ? parserNames.join(", ") : "ყველა აქტიური პარსერი"}</div>
      <div className="text-xs leading-5 text-muted-foreground">პროდუქტები: {selectedProducts.length ? selectedProducts.join(", ") : "არჩეული პარსერების ყველა პროდუქტი"}</div>
      <div className="text-xs leading-5 text-muted-foreground">{range ? `მიმდინარე ფასი ${range}${rule.currency ? ` ${rule.currency}` : ""} · ` : ""}შემოწმება ყოველ {rule.check_interval_minutes ?? 60} წთ-ში · {channelLabel(rule.channel)}</div>
      {rule.next_run_at && <div className="mt-1 text-[10px] text-muted-foreground">შემდეგი შემოწმება: {formatDate(rule.next_run_at, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</div>}
    </div><div className="flex items-center gap-1"><Button size="sm" variant={rule.is_enabled ? "secondary" : "outline"} disabled={busy} onClick={onToggle}>{rule.is_enabled ? "ჩართულია" : "შეჩერებულია"}</Button><Button size="icon" variant="ghost" title="წესის შეცვლა" aria-label="წესის შეცვლა" disabled={busy} onClick={onEdit}><Pencil size={14} /></Button><Button size="icon" variant="ghost" title="წესის წაშლა" aria-label="წესის წაშლა" disabled={busy} onClick={onDelete}><Trash2 size={14} /></Button></div></div>
  </div>;
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <div><label className="field-label">{label}</label>{children}</div>;
}
