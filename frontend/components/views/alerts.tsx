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
import { TelegramConnectionCard } from "@/components/views/telegram-connection";

type Toast = (message: string, type?: "success" | "error") => void;
type Direction = "either" | "increase" | "decrease";
type Unit = "percent" | "amount";
type PriceChangeMode = "threshold" | "any";
type AlertField = "current_price" | "availability" | "source_published_at" | "name" | "description" | "brand" | "category" | "product_url" | "image_url" | "source_position" | "__new_product__" | "__source_status__";
const fieldLabels: Record<AlertField, string> = {
  current_price: "ფასი", availability: "მარაგი / ხელმისაწვდომობა", source_published_at: "გამოქვეყნების თარიღი",
  name: "დასახელება", description: "აღწერა", brand: "ბრენდი", category: "კატეგორია", product_url: "პროდუქტის ბმული",
  image_url: "სურათის ბმული", source_position: "პოზიცია გვერდზე", __new_product__: "ახალი პროდუქტის აღმოჩენა", __source_status__: "პარსერის შეცდომა ან აღდგენა",
};
type RuleDraft = {
  price_change_mode: PriceChangeMode;
  threshold: string;
  threshold_unit: Unit;
  direction: Direction;
  source_ids: string[];
  product_ids: string[];
  fields: AlertField[];
  min_price: string;
  max_price: string;
  currency: string;
  check_interval_minutes: string;
};

const initialDraft: RuleDraft = {
  price_change_mode: "any", threshold: "5", threshold_unit: "percent", direction: "either", source_ids: [], product_ids: [], fields: ["current_price"],
  min_price: "", max_price: "", currency: "", check_interval_minutes: "60",
};

export function AlertsView({ onToast }: { onToast: Toast }) {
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

  async function loadAllProducts() {
    const items: Product[] = [];
    let total = 0;
    do {
      const page = await api.products("", undefined, 100, items.length);
      items.push(...page.items);
      total = page.total;
      if (!page.items.length) break;
    } while (items.length < total);
    return { items };
  }

  async function load() {
    setLoading(true);
    setError("");
    try {
      const [notifications, alertRules, sourceData, productData, telegram] = await Promise.all([
        api.notifications(), api.rules(), api.sources(), loadAllProducts(), api.telegramSettings().catch(() => ({ configured: false })),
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
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      void api.notifications().then((result) => setItems(result.items)).catch(() => {});
    }, 30000);
    return () => window.clearInterval(timer);
  }, []);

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
    const sourceIds = sources.filter((source) => source.is_active).map((source) => source.id);
    setDraft({ ...initialDraft, source_ids: sourceIds, fields: ["current_price"] });
    setEditorOpen(true);
  }
  function openEdit(rule: Rule) {
    setEditing(rule);
    setDraft({
      price_change_mode: Number(rule.threshold) === 0 ? "any" : "threshold",
      threshold: Number(rule.threshold) === 0 ? "5" : String(rule.threshold), threshold_unit: rule.threshold_unit ?? "percent", direction: rule.direction ?? "either",
      source_ids: rule.source_ids?.length ? rule.source_ids : sources.filter((source) => source.is_active).map((source) => source.id),
      product_ids: rule.product_ids ?? [], fields: (rule.fields?.length ? rule.fields.filter((field): field is AlertField => field in fieldLabels) : ["current_price"]) as AlertField[], min_price: rule.min_price == null ? "" : String(rule.min_price),
      max_price: rule.max_price == null ? "" : String(rule.max_price), currency: rule.currency ?? "",
      check_interval_minutes: String(rule.check_interval_minutes ?? 60),
    });
    setEditorOpen(true);
  }

  async function saveRule(event: FormEvent) {
    event.preventDefault();
    if (!draft.source_ids.length) {
      onToast("მონიშნე მინიმუმ ერთი აქტიური პარსერი.", "error");
      return;
    }
    if (!draft.fields.length) {
      onToast("მონიშნე მინიმუმ ერთი მონაცემი, რომლის ცვლილებაც უნდა შემოწმდეს.", "error");
      return;
    }
    setBusy("save-rule");
    try {
      const payload = {
        event_type: "all",
        fields: draft.fields,
        threshold: draft.price_change_mode === "any" ? 0 : Number(draft.threshold),
        threshold_unit: draft.threshold_unit,
        direction: draft.direction,
        source_ids: draft.source_ids,
        product_ids: draft.product_ids,
        min_price: draft.min_price === "" ? null : Number(draft.min_price),
        max_price: draft.max_price === "" ? null : Number(draft.max_price),
        currency: draft.currency || null,
        check_interval_minutes: Number(draft.check_interval_minutes),
        min_severity: "low",
        channel: telegramConfigured ? "both" : "in_app",
        is_enabled: true,
      };
      const saved = editing ? await api.updateRule(editing.id, payload) : await api.createRule(payload);
      setRules((old) => editing ? old.map((rule) => rule.id === saved.id ? saved : rule) : [...old, saved]);
      setEditorOpen(false);
      onToast(editing ? "Alerts წესი განახლდა." : "Alerts წესი შეიქმნა და არჩეული ინტერვალით შემოწმდება.");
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
    if (!window.confirm("ნამდვილად გინდა ამ წესის წაშლა?")) return;
    setBusy(rule.id);
    try {
      await api.deleteRule(rule.id);
      setRules((old) => old.filter((row) => row.id !== rule.id));
      onToast("Alerts წესი წაიშალა.");
    } catch (e) {
      onToast(e instanceof Error ? e.message : "წესის წაშლა ვერ მოხერხდა", "error");
    } finally {
      setBusy("");
    }
  }

  const activeSources = sources.filter((source) => source.is_active);
  const selectedProducts = useMemo(() => products.filter((product) => draft.source_ids.includes(product.source_id)), [products, draft.source_ids]);
  const targetedProducts = useMemo(() => draft.product_ids.length ? selectedProducts.filter((product) => draft.product_ids.includes(product.id)) : selectedProducts, [selectedProducts, draft.product_ids]);
  const availableFields = useMemo(() => {
    const populated = (key: AlertField) => targetedProducts.some((product) => {
      const value = product[key as keyof Product];
      return value !== null && value !== undefined && value !== "" && !(key === "availability" && value === "unknown");
    });
    return (Object.keys(fieldLabels) as AlertField[]).filter((key) => {
      if (key === "__new_product__" || key === "__source_status__") return draft.product_ids.length === 0;
      if (key === "current_price") return true;
      return populated(key);
    });
  }, [targetedProducts, draft.product_ids.length]);
  useEffect(() => {
    if (!editorOpen) return;
    setDraft((old) => {
      const fields = old.fields.filter((field) => availableFields.includes(field));
      return fields.length === old.fields.length ? old : { ...old, fields };
    });
  }, [availableFields, editorOpen]);
  const currencies = useMemo(() => Array.from(new Set(targetedProducts.map((product) => product.currency).filter(Boolean))).sort(), [targetedProducts]);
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
  function selectAllProducts() {
    setDraft((old) => ({ ...old, product_ids: selectedProducts.map((product) => product.id) }));
  }
  const allProductsSelected = selectedProducts.length > 0 && selectedProducts.every((product) => draft.product_ids.includes(product.id));

  return <>
    <PageHeading eyebrow="მონიტორინგი და წესები" title="Alerts" description="ფასის ავტომატური შეტყობინებები უკვე ჩართულია. სურვილის შემთხვევაში დაამატე საკუთარი წესები." />
    {error && <div className="mb-5"><ErrorState message={error} retry={() => void load()} /></div>}
    <div className="mb-5 max-w-2xl"><TelegramConnectionCard onToast={onToast} onConfiguredChange={setTelegramConfigured} /></div>
    <div className="grid gap-5 xl:grid-cols-[1.1fr_.9fr]">
      <Card><CardContent className="p-5">
        <div className="mb-4 flex items-center justify-between"><div><h2 className="font-semibold">ბოლო შეტყობინებები</h2><p className="mt-1 text-xs text-muted-foreground">წაუკითხავი შეტყობინება მონიშნულია ფერით.</p></div><Bell size={17} className="text-primary" /></div>
        {loading && !items.length ? <LoadingState /> : !items.length ? <EmptyState title="შეტყობინება ჯერ არ არის" description="შენი წესით მონიშნული ფასის, თარიღის, მარაგის ან სხვა ველის ცვლილება აქ გამოჩნდება." /> : <div className="space-y-2">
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
        <div className="mb-4 flex items-center justify-between gap-3"><div><h2 className="font-semibold">შენი წესები</h2><p className="mt-1 text-xs text-muted-foreground">ერთი ავტომატური წესი ყველასთვის მოქმედებს. დამატებითი წესები შეგიძლია თავად შექმნა.</p></div><Button size="sm" variant="outline" onClick={openCreate} disabled={!activeSources.length}><Plus size={14} /> წესის შექმნა</Button></div>
        {!rules.length ? <EmptyState title="Alerts წესი ჯერ არ გაქვს" description={activeSources.length ? "აირჩიე პარსერი, პროდუქტები, შესამოწმებელი ველები და ინტერვალი." : "წესის შესაქმნელად ჯერ დაამატე და ჩართე მინიმუმ ერთი პარსერი."} actionLabel={activeSources.length ? "წესის დამატება" : undefined} onAction={activeSources.length ? openCreate : undefined} /> : <div className="space-y-3">
          {rules.map((rule) => <RuleCard key={rule.id} rule={rule} sources={sourceNames} products={productNames} telegramConfigured={telegramConfigured} busy={busy === rule.id} onEdit={() => openEdit(rule)} onToggle={() => void toggleRule(rule)} onDelete={() => void deleteRule(rule)} />)}
        </div>}
        <div className="mt-5 rounded-xl border border-border bg-muted/30 p-4"><div className="flex items-center gap-2 text-sm font-semibold"><Send size={15} className="text-primary" /> შეტყობინების არხები</div><p className="mt-1 text-xs leading-5 text-muted-foreground">შეტყობინება აპში ყოველთვის გამოჩნდება{telegramConfigured ? " და Telegram-შიც გაიგზავნება — კავშირი გამართულია." : ". Telegram-ის დასაკავშირებლად გამოიყენე გვერდის ზედა ნაწილში მოცემული ფორმა."}</p></div>
      </CardContent></Card>
    </div>

    <Dialog open={editorOpen} onOpenChange={setEditorOpen}><DialogContent className="max-h-[92vh] max-w-3xl overflow-y-auto"><DialogHeader><DialogTitle>{editing ? "Alerts წესის შეცვლა" : "Alerts წესის შექმნა"}</DialogTitle><DialogDescription>აირჩიე პარსერი, პროდუქტი და მისი მონაცემები, რომლებსაც სისტემა პერიოდულად შეამოწმებს.</DialogDescription></DialogHeader>
      <form onSubmit={(event) => void saveRule(event)} className="space-y-5">
        <section className="space-y-2"><h3 className="text-sm font-semibold">პარსერები</h3><p className="text-xs text-muted-foreground">მონიშნე ერთი ან რამდენიმე აქტიური პარსერი.</p>
          {!activeSources.length ? <div className="rounded-lg bg-muted/40 p-3 text-sm">აქტიური პარსერი ვერ მოიძებნა.</div> : <div className="grid gap-2 sm:grid-cols-2">{activeSources.map((source) => <label key={source.id} className="flex cursor-pointer items-center gap-2 rounded-lg border border-border p-3 text-sm"><input type="checkbox" checked={draft.source_ids.includes(source.id)} onChange={() => toggleSource(source.id)} className="accent-primary" /><span className="truncate">{source.name}</span></label>)}</div>}
        </section>

        <section className="space-y-2"><div className="flex flex-wrap items-start justify-between gap-2"><div><h3 className="text-sm font-semibold">პროდუქტები</h3><p className="text-xs text-muted-foreground">თუ პროდუქტს არ მონიშნავ, წესი არჩეული პარსერების ყველა აქტიურ პროდუქტზე იმუშავებს.</p></div>{selectedProducts.length > 0 && <Button type="button" size="sm" variant="outline" onClick={selectAllProducts} disabled={allProductsSelected}>{allProductsSelected ? "ყველა პროდუქტი მონიშნულია" : `ყველა პროდუქტის მონიშვნა (${selectedProducts.length})`}</Button>}</div>
          {draft.source_ids.length > 0 && selectedProducts.length > 0 ? <div className="max-h-48 space-y-2 overflow-y-auto rounded-xl border border-border p-3">{activeSources.filter((source) => draft.source_ids.includes(source.id)).map((source) => {
            const parserProducts = selectedProducts.filter((product) => product.source_id === source.id);
            return <div key={source.id}><div className="mb-1 text-xs font-semibold text-muted-foreground">{source.name}</div>{parserProducts.map((product) => <label key={product.id} className="flex cursor-pointer items-center gap-2 py-1.5 text-xs"><input type="checkbox" checked={draft.product_ids.includes(product.id)} onChange={() => toggleProduct(product.id)} className="accent-primary" /><span className="min-w-0 flex-1 truncate">{product.name}</span><span className="text-muted-foreground">{product.current_price == null ? "ფასი უცნობია" : `${product.current_price} ${product.currency}`}</span></label>)}</div>;
          })}</div> : <div className="rounded-lg bg-muted/40 p-3 text-xs text-muted-foreground">არჩეულ პარსერებზე აქტიური პროდუქტი ჯერ არ არის.</div>}
        </section>

        <section className="space-y-2"><div><h3 className="text-sm font-semibold">შესამოწმებელი მონაცემები</h3><p className="text-xs text-muted-foreground">შეგროვებული ველები გამოჩნდება არჩეული პროდუქტების მიხედვით. ფასის შემოწმების ჩართვა მაშინაც შეგიძლია, თუ პროდუქტის ფასი ჯერ არ შეგროვებულა. ასევე შეგიძლია ახალი პროდუქტის აღმოჩენა ან პარსერის სტატუსის ცვლილება მონიშნო.</p></div>
          <div className="grid gap-2 sm:grid-cols-2">{availableFields.map((key) => <label key={key} className="flex cursor-pointer items-center gap-2 rounded-lg border border-border p-3 text-sm"><input type="checkbox" checked={draft.fields.includes(key)} onChange={() => setDraft((old) => ({ ...old, fields: old.fields.includes(key) ? old.fields.filter((field) => field !== key) : [...old.fields, key] }))} className="accent-primary" /><span>{fieldLabels[key]}</span></label>)}</div>
          {!availableFields.length && <div className="rounded-lg bg-muted/40 p-3 text-xs text-muted-foreground">მონიშნულ პარსერებზე აქტიური პროდუქტი ჯერ არ არის.</div>}
        </section>

        {draft.fields.includes("current_price") && <section className="space-y-3"><h3 className="text-sm font-semibold">ფასის ცვლილების პირობა</h3>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="ცვლილების პირობა"><select value={draft.price_change_mode} onChange={(e) => setDraft((old) => ({ ...old, price_change_mode: e.target.value as PriceChangeMode }))} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"><option value="threshold">არჩეული ზღვრის გადაჭარბება</option><option value="any">ნებისმიერი ფასის ცვლილება</option></select></Field>
            <Field label="მიმართულება"><select value={draft.direction} onChange={(e) => setDraft((old) => ({ ...old, direction: e.target.value as Direction }))} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"><option value="either">მატება ან კლება</option><option value="increase">ფასის მატება</option><option value="decrease">ფასის კლება</option></select></Field>
            {draft.price_change_mode === "threshold" && <><Field label="ზღვრის ტიპი"><select value={draft.threshold_unit} onChange={(e) => setDraft((old) => ({ ...old, threshold_unit: e.target.value as Unit }))} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"><option value="percent">პროცენტი</option><option value="amount">ფასის თანხა</option></select></Field>
            <Field label={draft.threshold_unit === "percent" ? "ცვლილება მინიმუმ (%)" : "ცვლილება მინიმუმ თანხით"}><Input required type="number" min="0.01" step="0.01" value={draft.threshold} onChange={(e) => setDraft((old) => ({ ...old, threshold: e.target.value }))} /></Field></>}
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="მიმდინარე ფასი მინიმუმ"><Input type="number" min="0" step="0.01" placeholder="ნებისმიერი" value={draft.min_price} onChange={(e) => setDraft((old) => ({ ...old, min_price: e.target.value }))} /></Field>
            <Field label="მიმდინარე ფასი მაქსიმუმ"><Input type="number" min="0" step="0.01" placeholder="ნებისმიერი" value={draft.max_price} onChange={(e) => setDraft((old) => ({ ...old, max_price: e.target.value }))} /></Field>
            <Field label="ვალუტა"><select value={draft.currency} onChange={(e) => setDraft((old) => ({ ...old, currency: e.target.value }))} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"><option value="">ყველა ვალუტა</option>{currencies.map((currency) => <option key={currency} value={currency}>{currency}</option>)}</select></Field>
          </div>
          <p className="text-[11px] leading-5 text-muted-foreground">„ნებისმიერი ცვლილება“ ფასის ყველა დაფიქსირებულ მატებასა და კლებაზე შეგატყობინებს; სურვილისამებრ მიმართულების, მიმდინარე ფასის დიაპაზონისა და ვალუტის არჩევაც შეგიძლია. ზღვრის რეჟიმში კი შეტყობინება მხოლოდ მითითებული პროცენტის ან თანხის გადაჭარბებისას მოვა.</p>
        </section>}

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="შემოწმების ინტერვალი"><select value={draft.check_interval_minutes} onChange={(e) => setDraft((old) => ({ ...old, check_interval_minutes: e.target.value }))} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm">{[[5, "5 წუთში ერთხელ"], [10, "10 წუთში ერთხელ"], [15, "15 წუთში ერთხელ"], [30, "30 წუთში ერთხელ"], [60, "საათში ერთხელ"], [180, "3 საათში ერთხელ"], [360, "6 საათში ერთხელ"], [720, "12 საათში ერთხელ"], [1440, "დღეში ერთხელ"], [10080, "კვირაში ერთხელ"]].map(([minutes, label]) => <option key={minutes} value={minutes}>{label}</option>)}</select></Field>
          <div><div className="field-label">შეტყობინების არხი</div><div className="rounded-xl border border-border bg-muted/30 px-3 py-[10px] text-sm">{telegramConfigured ? "აპლიკაციასა და Telegram-ში" : "მხოლოდ აპლიკაციაში"}</div><p className="mt-1 text-[11px] text-muted-foreground">არხი ავტომატურად განისაზღვრება Telegram-ის კავშირის მიხედვით.</p></div>
        </div>
        <div className="flex justify-end gap-2 border-t border-border pt-4"><Button type="button" variant="outline" onClick={() => setEditorOpen(false)}>გაუქმება</Button><Button type="submit" disabled={busy === "save-rule" || !activeSources.length}>{busy === "save-rule" ? "ინახება…" : editing ? "ცვლილებების შენახვა" : "წესის შექმნა"}</Button></div>
      </form>
    </DialogContent></Dialog>
  </>;
}

function RuleCard({ rule, sources, products, telegramConfigured, busy, onEdit, onToggle, onDelete }: { rule: Rule; sources: Map<string, string>; products: Map<string, string>; telegramConfigured: boolean; busy: boolean; onEdit: () => void; onToggle: () => void; onDelete: () => void }) {
  if (rule.managed_key === "all_price_changes") return <div className="rounded-xl border border-primary/30 bg-primary/[.035] p-3.5">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <div className="flex flex-wrap items-center gap-2 text-sm font-semibold">ფასის ნებისმიერი ცვლილება <Badge variant={rule.is_enabled ? "success" : "muted"}>ავტომატური</Badge></div>
        <p className="mt-1 text-xs leading-5 text-muted-foreground">ყველა მიმდინარე და მომავალი პროდუქტი · ფასის მატება ან კლება. შემოწმება ხდება პარსერის შეგროვებისას.</p>
      </div>
      <Button size="sm" variant="outline" disabled={busy} onClick={onToggle}>{rule.is_enabled ? "გამორთვა" : "ჩართვა"}</Button>
    </div>
  </div>;
  const parserNames = (rule.source_ids ?? []).map((id) => sources.get(id)).filter(Boolean);
  const selectedProducts = (rule.product_ids ?? []).map((id) => products.get(id)).filter(Boolean);
  const threshold = Number(rule.threshold) === 0 ? "ნებისმიერი ცვლილება" : rule.threshold_unit === "amount" ? `${rule.threshold} ${rule.currency || "ვალუტის ერთეული"}` : `${rule.threshold}%`;
  const direction = rule.direction === "increase" ? "მატება" : rule.direction === "decrease" ? "კლება" : "მატება ან კლება";
  const range = [rule.min_price != null ? `≥ ${rule.min_price}` : "", rule.max_price != null ? `≤ ${rule.max_price}` : ""].filter(Boolean).join(" · ");
  return <div className="rounded-xl border border-border p-3.5">
    <div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0 flex-1">
      <div className="text-sm font-semibold">{rule.fields?.length ? rule.fields.map((field) => fieldLabels[field as AlertField] ?? field).join(", ") : `ფასი · ${direction.toLowerCase()} · ${threshold}`}</div>
      <div className="mt-1 text-xs leading-5 text-muted-foreground">პარსერები: {parserNames.length ? parserNames.join(", ") : "ყველა აქტიური პარსერი"}</div>
      <div className="text-xs leading-5 text-muted-foreground">პროდუქტები: {selectedProducts.length ? selectedProducts.join(", ") : "არჩეული პარსერების ყველა პროდუქტი"}</div>
      <div className="text-xs leading-5 text-muted-foreground">{rule.fields?.includes("current_price") || !rule.fields?.length ? `${direction} · ${threshold}${range ? ` · ფასი ${range}${rule.currency ? ` ${rule.currency}` : ""}` : ""} · ` : ""}შემოწმება ყოველ {rule.check_interval_minutes ?? 60} წთ-ში · {channelLabel(telegramConfigured ? "both" : "in_app")}</div>
      {rule.next_run_at && <div className="mt-1 text-[10px] text-muted-foreground">შემდეგი შემოწმება: {formatDate(rule.next_run_at, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</div>}
    </div><div className="flex items-center gap-1"><Button size="sm" variant={rule.is_enabled ? "secondary" : "outline"} disabled={busy} onClick={onToggle}>{rule.is_enabled ? "ჩართულია" : "შეჩერებულია"}</Button><Button size="icon" variant="ghost" title="წესის შეცვლა" aria-label="წესის შეცვლა" disabled={busy} onClick={onEdit}><Pencil size={14} /></Button><Button size="icon" variant="ghost" title="წესის წაშლა" aria-label="წესის წაშლა" disabled={busy} onClick={onDelete}><Trash2 size={14} /></Button></div></div>
  </div>;
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <div><label className="field-label">{label}</label>{children}</div>;
}
