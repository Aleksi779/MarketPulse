"use client";

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type React from "react";
import { ArrowDownRight, ArrowUpRight, Box, ChevronDown, Download, ExternalLink, Eye, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import type { MarketEvent, Product, Snapshot, Source } from "@/lib/types";
import { formatDate, formatMoney } from "@/lib/utils";
import { sourceTypeLabel, statusLabel } from "@/lib/locale";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState, ErrorState, LoadingState, PageHeading, statusVariant } from "@/components/views/shared";

type Toast = (message: string, type?: "success" | "error") => void;
type ProductWithChange = Product & { previous_price?: number | string | null; price_change_percent?: number | string | null };

export function ProductsView({ onToast, globalSearch = "", selectedSourceId, onSelectSource }: { onToast: Toast; globalSearch?: string; selectedSourceId: string | null; onSelectSource: (sourceId: string | null) => void }) {
  const [products, setProducts] = useState<ProductWithChange[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState(globalSearch);
  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<ProductWithChange | null>(null);
  const [details, setDetails] = useState<ProductWithChange | null>(null);
  const [busyId, setBusyId] = useState("");
  const [busySourceId, setBusySourceId] = useState("");
  const [exportingSourceId, setExportingSourceId] = useState("");
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});
  const loadSequence = useRef(0);

  useEffect(() => setSearch(globalSearch), [globalSearch]);

  const load = useCallback(async () => {
    const sequence = ++loadSequence.current;
    setLoading(true);
    setError("");
    try {
      const [firstProductPage, sourceData] = await Promise.all([
        api.products(search, selectedSourceId ?? undefined, 100, 0),
        api.sources(),
      ]);
      const loadedProducts = [...firstProductPage.items];
      let offset = firstProductPage.items.length;
      while (offset < firstProductPage.total) {
        const nextPage = await api.products(search, selectedSourceId ?? undefined, 100, offset);
        if (!nextPage.items.length) break;
        loadedProducts.push(...nextPage.items);
        offset += nextPage.items.length;
      }
      if (sequence !== loadSequence.current) return;
      setProducts(loadedProducts.filter((product) => !product.is_demo));
      setSources(sourceData.items.filter((source) => source.source_type !== "demo"));
    } catch (err) {
      if (sequence === loadSequence.current) setError(err instanceof Error ? err.message : "პროდუქტების ჩატვირთვა ვერ მოხერხდა");
    } finally {
      if (sequence === loadSequence.current) setLoading(false);
    }
  }, [search, selectedSourceId]);

  useEffect(() => {
    const timer = setTimeout(() => void load(), 250);
    return () => { clearTimeout(timer); loadSequence.current += 1; };
  }, [load]);

  function openCreate() { setEditing(null); setEditorOpen(true); }
  function openEdit(product: ProductWithChange) { setEditing(product); setEditorOpen(true); }

  async function saveProduct(values: Record<string, unknown>) {
    try {
      if (editing) await api.updateProduct(editing.id, values);
      else await api.createProduct(values);
      setEditorOpen(false);
      onToast(editing ? "პროდუქტი განახლდა." : "პროდუქტი მონიტორინგს დაემატა.");
      await load();
    } catch (err) { throw err; }
  }

  async function deleteProduct(product: ProductWithChange) {
    if (!window.confirm(`სამუდამოდ წაიშალოს „${product.name}“ და მისი ფასების ისტორია მონაცემთა ბაზიდან?`)) return;
    setBusyId(product.id);
    try { await api.deleteProduct(product.id); onToast("პროდუქტი და მისი შეგროვებული ისტორია წაიშალა."); await load(); }
    catch (err) { onToast(err instanceof Error ? err.message : "პროდუქტის წაშლა ვერ მოხერხდა", "error"); }
    finally { setBusyId(""); }
  }

  async function deleteParserProducts(group: { source_id: string; source_name: string }) {
    const confirmed = window.confirm(`სამუდამოდ წაიშალოს პარსერის „${group.source_name}“-ის ყველა პროდუქტი და მათი ფასების ისტორია მონაცემთა ბაზიდან?`);
    if (!confirmed) return;
    setBusySourceId(group.source_id);
    try {
      const result = await api.deleteSourceProducts(group.source_id);
      onToast(`${result.deleted_count} პროდუქტი და მათი ისტორია მონაცემთა ბაზიდან წაიშალა.`);
      await load();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "პარსერის პროდუქტების წაშლა ვერ მოხერხდა", "error");
    } finally {
      setBusySourceId("");
    }
  }

  async function exportParserProducts(group: { source_id: string; source_name: string }) {
    setExportingSourceId(group.source_id);
    try {
      const allProducts: ProductWithChange[] = [];
      let offset = 0;
      let total = 0;
      do {
        const page = await api.products("", group.source_id, 100, offset);
        if (!page.items.length) break;
        allProducts.push(...page.items.filter((product) => !product.is_demo));
        total = page.total;
        offset += page.items.length;
      } while (offset < total && offset > 0);

      if (!allProducts.length) {
        onToast(`პარსერ „${group.source_name}“-ზე ჩამოსატვირთი პროდუქტი ვერ მოიძებნა.`, "error");
        return;
      }

      const columns: Array<[string, (product: ProductWithChange) => unknown]> = [
        ["პროდუქტის ID", (product) => product.id],
        ["პარსერის ID", (product) => product.source_id],
        ["პარსერი", (product) => product.source_name || group.source_name],
        ["დასახელება", (product) => product.name],
        ["აღწერა", (product) => product.description],
        ["ბრენდი", (product) => product.brand],
        ["კატეგორია", (product) => product.category],
        ["მიმდინარე ფასი", (product) => product.current_price],
        ["წინა ფასი", (product) => product.previous_price],
        ["ფასის ცვლილება (%)", (product) => product.price_change_percent],
        ["ვალუტა", (product) => product.currency],
        ["ხელმისაწვდომობა", (product) => product.availability],
        ["პროდუქტის ბმული", (product) => product.product_url],
        ["სურათის ბმული", (product) => product.image_url],
        ["გვერდის თარიღი", (product) => product.source_published_at],
        ["პოზიცია გვერდზე", (product) => product.source_position],
        ["აქტიურია", (product) => product.is_active ? "კი" : "არა"],
        ["ბოლო შემოწმება", (product) => product.last_checked_at],
        ["შექმნის თარიღი", (product) => product.created_at],
        ["განახლების თარიღი", (product) => product.updated_at],
      ];
      const csvCell = (value: unknown) => {
        let text = value == null ? "" : String(value);
        if (/^[\s]*[=+\-@]/.test(text)) text = `'${text}`;
        return `"${text.replace(/"/g, '""')}"`;
      };
      const csv = [
        columns.map(([title]) => csvCell(title)).join(","),
        ...allProducts.map((product) => columns.map(([, value]) => csvCell(value(product))).join(",")),
      ].join("\r\n");
      const blob = new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      const safeParserName = group.source_name.replace(/[<>:"/\\|?*\x00-\x1F]/g, "-").trim().replace(/\s+/g, "-").slice(0, 70) || group.source_id.slice(0, 8);
      link.href = url;
      link.download = `marketpulse-${safeParserName}-products-${new Date().toISOString().slice(0, 10)}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      onToast(`ჩამოიტვირთა პარსერ „${group.source_name}“-ის ${allProducts.length} პროდუქტი CSV ფაილად.`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "პროდუქტების ფაილის შექმნა ვერ მოხერხდა", "error");
    } finally {
      setExportingSourceId("");
    }
  }

  const filtered = useMemo(() => products.filter((product) => `${product.name} ${product.brand} ${product.category} ${product.source_name}`.toLowerCase().includes(search.toLowerCase())), [products, search]);
  const grouped = useMemo(() => {
    const groups = new Map<string, { source_id: string; source_name: string; products: ProductWithChange[] }>();
    for (const product of filtered) {
      const group = groups.get(product.source_id) ?? { source_id: product.source_id, source_name: product.source_name || "უცნობი პარსერი", products: [] };
      group.products.push(product);
      groups.set(product.source_id, group);
    }
    return Array.from(groups.values()).map((group) => ({
      ...group,
      products: group.products.sort((a, b) => {
        const aDate = a.source_published_at ? Date.parse(a.source_published_at) : null;
        const bDate = b.source_published_at ? Date.parse(b.source_published_at) : null;
        if (aDate !== null && bDate === null) return -1;
        if (aDate === null && bDate !== null) return 1;
        if (aDate !== null && bDate !== null && aDate !== bDate) return bDate - aDate;
        if (a.source_position != null && b.source_position != null && a.source_position !== b.source_position) return a.source_position - b.source_position;
        return Date.parse(b.updated_at) - Date.parse(a.updated_at);
      }),
    })).sort((a, b) => a.source_name.localeCompare(b.source_name, "ka"));
  }, [filtered]);
  const activeSources = sources.filter((source) => source.is_active);
  const parserOptions = useMemo(() => {
    const options = new Map<string, Pick<Source, "id" | "name" | "is_active">>();
    for (const source of sources) {
      if (source.source_type !== "demo") options.set(source.id, source);
    }
    // Keep the current parser selectable even if the product response has it
    // but the source list is temporarily stale or incomplete.
    for (const group of grouped) {
      if (!options.has(group.source_id)) {
        options.set(group.source_id, { id: group.source_id, name: group.source_name, is_active: true });
      }
    }
    return Array.from(options.values()).sort((a, b) => a.name.localeCompare(b.name, "ka"));
  }, [grouped, sources]);
  const selectedSource = parserOptions.find((source) => source.id === selectedSourceId);

  useEffect(() => {
    setOpenGroups(selectedSourceId ? { [selectedSourceId]: true } : {});
  }, [selectedSourceId]);

  return <>
    <PageHeading eyebrow="პროდუქტების მონიტორინგი" title="პროდუქტები" description="ნახე პარსერებით შეგროვებული მიმდინარე ფასი, ხელმისაწვდომობა და ისტორია. თითოეული პროდუქტი შესაბამის პარსერთან ჯგუფდება." action={<Button onClick={openCreate} disabled={!activeSources.length}><Plus size={16} /> პროდუქტის დამატება</Button>} />
    <div className="mb-5 flex flex-wrap items-center justify-between gap-3"><div className="flex w-full flex-wrap gap-2 sm:w-auto"><div className="relative w-full max-w-sm"><Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" /><Input aria-label="პროდუქტების ძიება" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="მოძებნე სახელი, ბრენდი ან კატეგორია…" className="pl-9" /></div><select aria-label="პარსერით გაფილტვრა" value={selectedSourceId ?? ""} onChange={(event) => onSelectSource(event.target.value || null)} className="h-10 min-w-[210px] rounded-xl border border-input bg-background px-3 text-sm"><option value="">ყველა პარსერი</option>{parserOptions.map((source) => <option key={source.id} value={source.id}>{source.name}{source.is_active ? "" : " · შეჩერებულია"}</option>)}</select></div><div className="flex flex-wrap items-center gap-3"><span className="text-xs text-muted-foreground">{filtered.length} პროდუქტი · {activeSources.length} აქტიური პარსერი</span>{selectedSource && <Button size="sm" variant="outline" disabled={!!exportingSourceId} onClick={() => void exportParserProducts({ source_id: selectedSource.id, source_name: selectedSource.name })}><Download size={14} />{exportingSourceId === selectedSource.id ? "მზადდება…" : "არჩეული პარსერის CSV"}</Button>}</div></div>
    {error && <div className="mb-5"><ErrorState message={error} retry={() => void load()} /></div>}
    {loading && !products.length ? <LoadingState label="პროდუქტები იტვირთება" /> : !filtered.length ? <Card><EmptyState title="რეალური პროდუქტის ჩანაწერები ჯერ არ არის" description={activeSources.length ? "გაუშვი პარსერის შეგროვება, რომ პროდუქტები ავტომატურად აღმოაჩინოს, ან დაამატე კონკრეტული პროდუქტი ხელით." : "ჯერ დაამატე და შეამოწმე რეალური პარსერი. პროდუქტის მონაცემები მისგან შეგროვდება."} actionLabel={activeSources.length ? "პროდუქტის დამატება" : undefined} onAction={activeSources.length ? openCreate : undefined} /></Card> : <Card><CardContent className="p-0"><div className="table-scroll"><table className="w-full min-w-[920px] text-left"><thead><tr className="table-head border-b border-border bg-muted/40"><th className="px-5 py-3.5">პროდუქტი</th><th className="px-3 py-3.5">პარსერი</th><th className="px-3 py-3.5">მიმდინარე ფასი</th><th className="px-3 py-3.5">ცვლილება · 30 დღე</th><th className="px-3 py-3.5">ხელმისაწვდომობა</th><th className="px-3 py-3.5">თარიღი · შემოწმება</th><th className="px-4 py-3.5 text-right">ქმედებები</th></tr></thead><tbody>{grouped.flatMap((group) => {
              const isOpen = Boolean(openGroups[group.source_id]);
              return [
                <tr key={`parser-${group.source_id}`} className="border-b border-border/70 bg-muted/25">
                  <td colSpan={7} className="px-4 py-1">
                    <div className="flex items-center gap-2">
                      <button type="button" aria-expanded={isOpen} onClick={() => setOpenGroups((old) => old[group.source_id] ? {} : { [group.source_id]: true })} className="flex min-w-0 flex-1 items-center gap-3 rounded-lg px-2 py-2 text-left hover:bg-muted/60">
                        <ChevronDown size={15} className={`shrink-0 transition-transform ${isOpen ? "rotate-180" : ""}`} />
                        <span className="min-w-0 flex-1"><span className="block truncate text-sm font-semibold">{group.source_name}</span><span className="text-[10px] text-muted-foreground">{sourceTypeLabel(sources.find((source) => source.id === group.source_id)?.source_type)}</span></span>
                        <span className="text-xs text-muted-foreground">{group.products.length} პროდუქტი</span>
                      </button>
                      <Button size="sm" variant="outline" title={`„${group.source_name}“-ის ყველა პროდუქტის CSV ფაილად ჩამოტვირთვა`} aria-label={`${group.source_name}-ის პროდუქტების CSV ფაილად ჩამოტვირთვა`} disabled={!!exportingSourceId || busySourceId === group.source_id} onClick={() => void exportParserProducts(group)} className="shrink-0">
                        <Download size={14} />{exportingSourceId === group.source_id ? "მზადდება…" : "CSV ჩამოტვირთვა"}
                      </Button>
                      <Button size="sm" variant="ghost" title="ამ პარსერის ყველა პროდუქტის მონაცემთა ბაზიდან სამუდამოდ წაშლა" aria-label={`${group.source_name}-ის ყველა პროდუქტის სამუდამოდ წაშლა`} disabled={busySourceId === group.source_id || !!exportingSourceId} onClick={() => void deleteParserProducts(group)} className="shrink-0 text-muted-foreground hover:text-destructive">
                        <Trash2 size={14} />{busySourceId === group.source_id ? "იშლება…" : "ყველას წაშლა"}
                      </Button>
                    </div>
                  </td>
                </tr>,
                ...(isOpen ? group.products.map((product) => (<tr key={product.id} className="border-b border-border/70 transition hover:bg-muted/30 last:border-0"><td className="px-5 py-4"><div className="flex items-center gap-3"><div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-secondary text-secondary-foreground"><Box size={17} /></div><div className="min-w-0"><div className="flex items-center gap-2"><span className="max-w-[260px] truncate text-sm font-semibold">{product.name}</span></div><div className="mt-1 flex items-center gap-1.5 text-[11px] text-muted-foreground"><span>{product.brand || "ბრენდის გარეშე"}</span>{product.category && <><span>·</span><span>{product.category}</span></>}</div>{product.product_url && <a href={product.product_url} target="_blank" rel="noopener noreferrer" title={product.product_url} className="mt-2 inline-flex items-center gap-1.5 rounded-md bg-primary/10 px-2 py-1 text-xs font-medium text-primary transition hover:bg-primary/15 hover:underline"><ExternalLink size={12} />პროდუქტის ბმული</a>}</div></div></td><td className="px-3 py-4"><div className="max-w-[160px] truncate text-xs font-medium">{product.source_name || "—"}</div><div className="mt-1 text-[10px] text-muted-foreground">{sourceTypeLabel(sources.find((source) => source.id === product.source_id)?.source_type)}</div></td><td className="px-3 py-4"><div className="text-sm font-semibold">{formatMoney(product.current_price, product.currency)}</div>{product.previous_price !== undefined && product.previous_price !== null && <div className="mt-1 text-[10px] text-muted-foreground">წინა: {formatMoney(product.previous_price, product.currency)}</div>}</td><td className="px-3 py-4">{product.price_change_percent !== undefined && product.price_change_percent !== null ? <div className={`inline-flex items-center gap-1 text-xs font-semibold ${Number(product.price_change_percent) < 0 ? "text-emerald-600 dark:text-emerald-300" : Number(product.price_change_percent) > 0 ? "text-rose-600 dark:text-rose-300" : "text-muted-foreground"}`}>{Number(product.price_change_percent) < 0 ? <ArrowDownRight size={14} /> : <ArrowUpRight size={14} />}{Math.abs(Number(product.price_change_percent)).toFixed(2)}%</div> : <span className="text-xs text-muted-foreground">ისტორია ჯერ არასაკმარისია</span>}</td><td className="px-3 py-4"><Badge variant={product.availability === "in_stock" ? "success" : product.availability === "out_of_stock" ? "danger" : statusVariant(product.availability)}>{statusLabel(product.availability)}</Badge></td><td className="px-3 py-4 text-xs text-muted-foreground">{product.source_published_at && <div className="mb-1 font-medium text-foreground">გვერდის თარიღი: {formatDate(product.source_published_at, { dateStyle: "medium" })}</div>}<div>შემოწმდა: {formatDate(product.last_checked_at, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</div></td><td className="px-4 py-4"><div className="flex justify-end gap-1"><Button size="icon" variant="ghost" aria-label="პროდუქტის ნახვა" title="პროდუქტისა და ფასის ისტორიის ნახვა" onClick={() => setDetails(product)}><Eye size={15} /></Button><Button size="icon" variant="ghost" aria-label="პროდუქტის შეცვლა" title="პროდუქტის შეცვლა" onClick={() => openEdit(product)}><Pencil size={15} /></Button><Button size="icon" variant="ghost" aria-label="პროდუქტის სამუდამოდ წაშლა" title="პროდუქტის სამუდამოდ წაშლა" disabled={busyId === product.id} onClick={() => void deleteProduct(product)}><Trash2 size={15} /></Button></div></td></tr>)) : []),
              ];
            })}</tbody></table></div></CardContent></Card>}

    <ProductEditor open={editorOpen} product={editing} sources={activeSources} onOpenChange={setEditorOpen} onSave={saveProduct} />
    <ProductDetails product={details} onOpenChange={(open) => !open && setDetails(null)} />
  </>;
}

function ProductEditor({ open, product, sources, onOpenChange, onSave }: { open: boolean; product: ProductWithChange | null; sources: Source[]; onOpenChange: (open: boolean) => void; onSave: (value: Record<string, unknown>) => Promise<void> }) {
  const [sourceId, setSourceId] = useState("");
  const [name, setName] = useState("");
  const [brand, setBrand] = useState("");
  const [category, setCategory] = useState("");
  const [url, setUrl] = useState("");
  const [image, setImage] = useState("");
  const [price, setPrice] = useState("");
  const [currency, setCurrency] = useState("USD");
  const [availability, setAvailability] = useState("unknown");
  const [description, setDescription] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setSourceId(product?.source_id ?? sources[0]?.id ?? "");
    setName(product?.name ?? ""); setBrand(product?.brand ?? ""); setCategory(product?.category ?? "");
    setUrl(product?.product_url ?? ""); setImage(product?.image_url ?? "");
    setPrice(product?.current_price === null || product?.current_price === undefined ? "" : String(product.current_price));
    setCurrency(product?.currency ?? "USD"); setAvailability(product?.availability ?? "unknown"); setDescription(product?.description ?? ""); setError("");
  }, [open, product, sources]);

  async function submit(event: FormEvent) {
    event.preventDefault(); setError(""); setSaving(true);
    const values: Record<string, unknown> = { name, brand, category, product_url: url, image_url: image || null, description, current_price: price ? Number(price) : null, currency, availability };
    if (!product) values.source_id = sourceId;
    try { await onSave(values); }
    catch (err) { setError(err instanceof Error ? err.message : "პროდუქტის შენახვა ვერ მოხერხდა"); }
    finally { setSaving(false); }
  }

  return <Dialog open={open} onOpenChange={onOpenChange}><DialogContent><DialogHeader><DialogTitle>{product ? "მონიტორინგის პროდუქტის შეცვლა" : "პროდუქტის დამატება"}</DialogTitle><DialogDescription>პროდუქტი ერთ პარსერთან იქნება მიბმული. შეგროვებული ისტორია დეტალების შეცვლისას არ იკარგება.</DialogDescription></DialogHeader><form onSubmit={submit} className="space-y-4"><div className="grid gap-4 sm:grid-cols-2"><Field label="პროდუქტის სახელი"><Input value={name} onChange={(event) => setName(event.target.value)} required minLength={2} maxLength={240} /></Field><Field label="მონიტორინგის პარსერი"><select value={sourceId} onChange={(event) => setSourceId(event.target.value)} disabled={!!product} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm" required><option value="" disabled>აირჩიე პარსერი</option>{sources.map((source) => <option value={source.id} key={source.id}>{source.name}</option>)}</select></Field></div><div className="grid gap-4 sm:grid-cols-3"><Field label="ბრენდი"><Input value={brand} onChange={(event) => setBrand(event.target.value)} maxLength={120} /></Field><Field label="კატეგორია"><Input value={category} onChange={(event) => setCategory(event.target.value)} maxLength={120} /></Field><Field label="ხელმისაწვდომობა"><select value={availability} onChange={(event) => setAvailability(event.target.value)} className="h-10 w-full rounded-xl border border-input bg-background px-3 text-sm"><option value="unknown">უცნობია</option><option value="in_stock">მარაგშია</option><option value="out_of_stock">მარაგი ამოწურულია</option><option value="preorder">წინასწარი შეკვეთა</option></select></Field></div><Field label="პროდუქტის მისამართი"><Input type="url" value={url} onChange={(event) => setUrl(event.target.value)} required /></Field><div className="grid gap-4 sm:grid-cols-[1fr_130px]"><Field label="მიმდინარე ფასი"><Input type="number" min="0" step="0.01" value={price} onChange={(event) => setPrice(event.target.value)} placeholder="არასავალდებულო" /></Field><Field label="ვალუტა"><Input value={currency} onChange={(event) => setCurrency(event.target.value.toUpperCase())} minLength={3} maxLength={8} /></Field></div><Field label="პროდუქტის სურათის ბმული (არასავალდებულო)"><Input type="url" value={image} onChange={(event) => setImage(event.target.value)} placeholder="https://…" /></Field><Field label="აღწერა"><textarea value={description} onChange={(event) => setDescription(event.target.value)} rows={3} maxLength={5000} className="w-full rounded-xl border border-input bg-background px-3 py-2.5 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/15" /></Field>{error && <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2.5 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">{error}</div>}<div className="flex justify-end gap-2 border-t border-border pt-4"><Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>გაუქმება</Button><Button disabled={saving}>{saving ? "ინახება…" : product ? "შენახვა" : "პროდუქტის დამატება"}</Button></div></form></DialogContent></Dialog>;
}

function ProductDetails({ product, onOpenChange }: { product: ProductWithChange | null; onOpenChange: (open: boolean) => void }) {
  const [history, setHistory] = useState<Snapshot[]>([]);
  const [events, setEvents] = useState<MarketEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!product) return;
    let mounted = true;
    setLoading(true); setError("");
    Promise.all([api.productHistory(product.id, 90), api.productEvents(product.id)]).then(([h, e]) => { if (mounted) { setHistory(h.items.filter((row) => !row.is_demo)); setEvents(e.items.filter((row) => !row.is_demo)); } }).catch((err) => { if (mounted) setError(err instanceof Error ? err.message : "პროდუქტის ისტორია ვერ ჩაიტვირთა"); }).finally(() => { if (mounted) setLoading(false); });
    return () => { mounted = false; };
  }, [product]);
  const chart = history.filter((row) => row.price !== null && row.price !== undefined).map((row) => ({ date: row.collected_at, price: Number(row.price) }));
  return <Dialog open={!!product} onOpenChange={onOpenChange}><DialogContent className="max-w-4xl"><DialogHeader><DialogTitle>{product?.name}</DialogTitle><DialogDescription>{product?.brand || "ბრენდის გარეშე"} · {product?.source_name} · {product?.category || "კატეგორიის გარეშე"}</DialogDescription></DialogHeader>{loading ? <LoadingState label="დაკვირვებები იტვირთება" /> : error ? <ErrorState message={error} /> : product ? <div className="space-y-5"><div className="grid gap-3 sm:grid-cols-3"><DetailMetric label="მიმდინარე ფასი" value={formatMoney(product.current_price, product.currency)} /><DetailMetric label="ხელმისაწვდომობა" value={statusLabel(product.availability)} /><DetailMetric label="ბოლო შემოწმება" value={formatDate(product.last_checked_at)} /></div><Card><CardContent className="p-5"><div className="mb-4 flex items-center justify-between"><div><div className="section-kicker">შეგროვებული დაკვირვებები</div><div className="mt-1 text-sm font-semibold">ფასის ისტორია · 90 დღე</div></div></div>{chart.length ? <div className="h-[260px]"><ResponsiveContainer width="100%" height="100%"><LineChart data={chart} margin={{ top: 8, right: 12, bottom: 0, left: -20 }}><CartesianGrid strokeDasharray="3 3" vertical={false} stroke="hsl(var(--border))" /><XAxis dataKey="date" tickFormatter={(value) => new Date(value).toLocaleDateString("ka-GE", { month: "short", day: "numeric" })} tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }} axisLine={false} tickLine={false} minTickGap={25} /><YAxis tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }} axisLine={false} tickLine={false} tickFormatter={(value) => formatMoney(value, product.currency).replace(/\.\d\d/, "")} width={72} /><Tooltip labelFormatter={(value) => formatDate(String(value))} formatter={(value) => [formatMoney(Number(value), product.currency), "ფასი"]} contentStyle={{ borderRadius: 12, border: "1px solid hsl(var(--border))", background: "hsl(var(--card))", fontSize: 12 }} /><Line type="monotone" dataKey="price" stroke="#5b6ee1" strokeWidth={2.4} dot={false} activeDot={{ r: 4 }} /></LineChart></ResponsiveContainer></div> : <div className="py-14 text-center text-sm text-muted-foreground">ფასის რეალური დაკვირვება ჯერ არ შეგროვებულა.</div>}</CardContent></Card><div><div className="mb-3 flex items-center justify-between"><div className="text-sm font-semibold">ბოლო ცვლილებები</div><a href={product.product_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline">პარსერის გვერდის გახსნა <ExternalLink size={12} /></a></div>{events.length ? <div className="space-y-2">{events.slice(0, 6).map((event) => <div key={event.id} className="flex items-center justify-between gap-3 rounded-xl border border-border px-3.5 py-3"><div><div className="text-sm font-medium">{event.title}</div><div className="mt-1 text-[11px] text-muted-foreground">{formatDate(event.created_at)}</div></div><Badge variant={statusVariant(event.severity)}>{statusLabel(event.severity)}</Badge></div>)}</div> : <div className="rounded-xl border border-dashed border-border p-5 text-center text-xs text-muted-foreground">ამ პროდუქტზე ცვლილება ჯერ არ დაფიქსირებულა.</div>}</div></div> : null}</DialogContent></Dialog>;
}

function DetailMetric({ label, value }: { label: string; value: string }) {
  return <div className="rounded-xl border border-border bg-muted/30 p-3.5"><div className="text-[10px] font-semibold uppercase tracking-[.1em] text-muted-foreground">{label}</div><div className="mt-1.5 text-sm font-semibold">{value}</div></div>;
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><label className="field-label">{label}</label>{children}</div>;
}
