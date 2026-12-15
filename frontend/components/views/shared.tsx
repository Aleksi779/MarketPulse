import type React from "react";
import { AlertCircle, LoaderCircle, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

export function PageHeading({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: React.ReactNode }) {
  return <div className="mb-7 flex flex-wrap items-end justify-between gap-4"><div><div className="section-kicker mb-2">{eyebrow}</div><h1 className="page-title">{title}</h1><p className="mt-2 max-w-2xl text-sm leading-6 text-muted-foreground">{description}</p></div>{action}</div>;
}

export function LoadingState({ label = "სამუშაო სივრცის მონაცემები იტვირთება" }: { label?: string }) {
  return <div className="flex min-h-56 flex-col items-center justify-center gap-3 text-sm text-muted-foreground"><LoaderCircle size={22} className="animate-spin text-primary" /><span>{label}</span></div>;
}

export function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return <Card className="flex items-center gap-3 border-rose-200 bg-rose-50/70 p-4 text-sm text-rose-800 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-200"><AlertCircle size={18} className="shrink-0" /><span className="flex-1">{message}</span>{retry && <Button size="sm" variant="outline" onClick={retry}>ხელახლა ცდა</Button>}</Card>;
}

export function EmptyState({ title, description, actionLabel, onAction }: { title: string; description: string; actionLabel?: string; onAction?: () => void }) {
  return <div className="flex min-h-56 flex-col items-center justify-center px-6 text-center"><div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-primary/10 text-primary"><Plus size={21} /></div><div className="font-semibold">{title}</div><p className="mt-1 max-w-md text-sm leading-6 text-muted-foreground">{description}</p>{actionLabel && onAction && <Button size="sm" className="mt-5" onClick={onAction}>{actionLabel}</Button>}</div>;
}

export function DemoLabel() {
  return <span title="საჩვენებელი მონაცემია და ბაზარზე რეალურ დაკვირვებას არ წარმოადგენს" className="inline-flex items-center rounded-full border border-violet-200 bg-violet-50 px-2 py-1 text-[10px] font-semibold uppercase tracking-[.08em] text-violet-700 dark:border-violet-900 dark:bg-violet-950/60 dark:text-violet-300">სატესტო</span>;
}

export function statusVariant(status: string): "success" | "warning" | "danger" | "info" | "muted" {
  if (["success", "succeeded", "complete", "sent", "delivered", "in_stock", "configured", "ok", "running"].includes(status)) return "success";
  if (["queued", "pending", "never", "preorder", "unavailable", "disabled"].includes(status)) return "warning";
  if (["failed", "error", "critical", "out_of_stock"].includes(status)) return "danger";
  if (["in_transit", "medium", "high"].includes(status)) return "info";
  return "muted";
}
