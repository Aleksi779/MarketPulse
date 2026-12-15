"use client";

import { useEffect, useState } from "react";
import { Bell, Boxes, ChevronDown, CircleHelp, FileClock, LayoutDashboard, LogOut, Menu, Moon, Radar, Search, Settings2, Sun, X } from "lucide-react";
import { AuthScreen, BrandMark } from "@/components/auth-screen";
import { OverviewView } from "@/components/views/overview";
import { SourcesView } from "@/components/views/sources";
import { ProductsView } from "@/components/views/products";
import { AlertsView } from "@/components/views/alerts";
import { HealthView } from "@/components/views/health";
import { SettingsView } from "@/components/views/settings";
import { HelpView } from "@/components/views/help";
import { api } from "@/lib/api";
import type { User } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { LoadingState } from "@/components/views/shared";

type ToastItem = { id: number; message: string; type: "success" | "error" };
const nav = [
  { id: "overview", label: "მიმოხილვა", icon: LayoutDashboard, group: "სამუშაო სივრცე" },
  { id: "sources", label: "პარსერები", icon: Radar, group: "სამუშაო სივრცე" },
  { id: "products", label: "პროდუქტები", icon: Boxes, group: "სამუშაო სივრცე" },
  { id: "alerts", label: "Alerts", icon: Bell, group: "ანალიზი" },
  { id: "health", label: "სისტემის მდგომარეობა", icon: FileClock, group: "მართვა" },
  { id: "settings", label: "პარამეტრები", icon: Settings2, group: "მართვა" },
  { id: "help", label: "გამოყენების გზამკვლევი", icon: CircleHelp, group: "მართვა" },
];

export function DashboardShell() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [page, setPage] = useState("sources");
  const [query, setQuery] = useState("");
  const [selectedProductSourceId, setSelectedProductSourceId] = useState<string | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [dark, setDark] = useState(false);
  const [unread, setUnread] = useState(0);
  const [toastItems, setToastItems] = useState<ToastItem[]>([]);

  useEffect(() => {
    const savedTheme = localStorage.getItem("marketpulse-theme");
    const useDark = savedTheme ? savedTheme === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    setDark(useDark); document.documentElement.classList.toggle("dark", useDark);
    api.auth.me().then(setUser).catch(() => setUser(null)).finally(() => setChecking(false));
  }, []);
  useEffect(() => { if (!user) return; api.notifications().then((data) => setUnread(data.unread_count)).catch(() => undefined); }, [user, page]);
  useEffect(() => { if (!toastItems.length) return; const id = toastItems[toastItems.length - 1].id; const timer = window.setTimeout(() => setToastItems((all) => all.filter((item) => item.id !== id)), 3800); return () => window.clearTimeout(timer); }, [toastItems]);

  function toast(message: string, type: "success" | "error" = "success") {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToastItems((items) => [...items.slice(-3), { id, message, type }]);
    if (page === "alerts") api.notifications().then((data) => setUnread(data.unread_count)).catch(() => undefined);
  }
  function navigate(id: string) { setPage(id); setMobileOpen(false); if (id !== "products") { setQuery(""); setSelectedProductSourceId(null); } }
  function openSourceProducts(sourceId: string) { setSelectedProductSourceId(sourceId); setQuery(""); setPage("products"); setMobileOpen(false); }
  function toggleTheme() { const next = !dark; setDark(next); document.documentElement.classList.toggle("dark", next); localStorage.setItem("marketpulse-theme", next ? "dark" : "light"); }
  async function logout() { try { await api.auth.logout(); } finally { setUser(null); setPage("sources"); } }

  if (checking) return <div className="grid min-h-screen place-items-center"><LoadingState label="MarketPulse სამუშაო სივრცე იხსნება" /></div>;
  if (!user) return <AuthScreen onAuthenticated={setUser} />;

  const content = (() => {
    switch (page) {
      case "sources": return <SourcesView onToast={toast} onViewProducts={openSourceProducts} />;
      case "products": return <ProductsView onToast={toast} globalSearch={query} selectedSourceId={selectedProductSourceId} onSelectSource={setSelectedProductSourceId} />;
      case "alerts": return <AlertsView onToast={toast} />;
      case "health": return <HealthView />;
      case "settings": return <SettingsView user={user} onToast={toast} />;
      case "help": return <HelpView onNavigate={navigate} />;
      default: return <OverviewView onNavigate={navigate} />;
    }
  })();

  return <div className="min-h-screen bg-background">
    <aside className="desktop-sidebar sidebar-shell fixed inset-y-0 left-0 z-30 flex w-[252px] flex-col px-4 py-5">
      <div className="mb-9 px-2"><BrandMark /></div>
      <nav className="flex-1 space-y-6 overflow-y-auto">{["სამუშაო სივრცე", "ანალიზი", "მართვა"].map((group) => <div key={group}><div className="mb-2 px-3 text-[10px] font-bold uppercase tracking-[.15em] text-slate-500">{group}</div><div className="space-y-1">{nav.filter((item) => item.group === group).map(({ id, label, icon: Icon }) => <button key={id} className={`sidebar-item ${page === id ? "active" : ""}`} onClick={() => navigate(id)}><Icon size={17} /><span className="flex-1 text-left">{label}</span>{id === "alerts" && unread > 0 && <span className="rounded-full bg-indigo-400/25 px-1.5 py-0.5 text-[10px] text-indigo-100">{unread}</span>}</button>)}</div></div>)}</nav>
      <div className="mt-4 rounded-xl border border-white/[.08] bg-white/[.04] p-3"><div className="flex items-center gap-2"><div className="flex h-8 w-8 items-center justify-center rounded-full bg-indigo-400/20 text-xs font-bold text-indigo-200">{(user.full_name || user.email).slice(0, 1).toUpperCase()}</div><div className="min-w-0 flex-1"><div className="truncate text-xs font-semibold text-white">{user.full_name || "სამუშაო სივრცის მფლობელი"}</div><div className="truncate text-[10px] text-slate-400">{user.email}</div></div><button aria-label="გასვლა" title="გასვლა" onClick={() => void logout()} className="rounded-lg p-2 text-slate-400 hover:bg-white/10 hover:text-white"><LogOut size={15} /></button></div></div>
      <div className="px-2 pt-3 text-[10px] text-slate-500">MarketPulse · ბაზრის მონიტორინგი</div>
    </aside>

    {mobileOpen && <div className="fixed inset-0 z-40 bg-slate-950/45 md:hidden" onClick={() => setMobileOpen(false)} />}
    <aside className={`mobile-sidebar sidebar-shell fixed inset-y-0 left-0 z-50 hidden w-[285px] flex-col px-4 py-5 shadow-2xl transition-transform md:hidden ${mobileOpen ? "translate-x-0" : "-translate-x-full"}`}><div className="mb-8 flex items-center justify-between px-2"><BrandMark /><button aria-label="მენიუს დახურვა" onClick={() => setMobileOpen(false)}><X size={18} /></button></div><nav className="flex-1 space-y-1">{nav.map(({ id, label, icon: Icon }) => <button key={id} className={`sidebar-item ${page === id ? "active" : ""}`} onClick={() => navigate(id)}><Icon size={17} />{label}{id === "alerts" && unread > 0 && <span className="ml-auto rounded-full bg-indigo-400/25 px-1.5 py-0.5 text-[10px]">{unread}</span>}</button>)}</nav><div className="mt-4 flex items-center justify-between px-2 text-xs"><span className="truncate">{user.email}</span><button onClick={() => void logout()} aria-label="გასვლა"><LogOut size={16} /></button></div></aside>

    <div className="main-content ml-[252px] min-h-screen"><header className="sticky top-0 z-20 border-b border-border/80 bg-background/90 backdrop-blur-xl"><div className="flex h-[68px] items-center gap-3 px-4 sm:px-7 xl:px-9"><button aria-label="ნავიგაციის გახსნა" className="hidden rounded-lg p-2 hover:bg-muted max-[920px]:inline-flex" onClick={() => setMobileOpen(true)}><Menu size={19} /></button><div className="hidden min-w-0 items-center gap-2 text-xs text-muted-foreground sm:flex"><span>MarketPulse</span><ChevronDown size={13} className="-rotate-90" /><span className="font-semibold capitalize text-foreground">{nav.find((item) => item.id === page)?.label}</span></div><div className="relative ml-auto w-full max-w-[300px]"><Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" /><input value={query} onChange={(e) => { setQuery(e.target.value); if (page !== "products") setPage("products"); }} placeholder="პროდუქტის ძიება…" aria-label="პროდუქტების ძიება" className="h-9 w-full rounded-xl border border-input bg-card pl-9 pr-3 text-xs outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/15" /></div><Button size="icon" variant="ghost" aria-label={dark ? "ღია თემაზე გადართვა" : "მუქ თემაზე გადართვა"} title="თემის შეცვლა" onClick={toggleTheme}>{dark ? <Sun size={17} /> : <Moon size={17} />}</Button><Button size="icon" variant="ghost" aria-label={`Alerts${unread ? `, ${unread} წაუკითხავი` : ""}`} title="Alerts" className="relative" onClick={() => navigate("alerts")}><Bell size={17} />{unread > 0 && <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-rose-500 ring-2 ring-background" />}</Button></div></header>
      <main className="mx-auto w-full max-w-[1600px] px-4 py-7 sm:px-7 xl:px-9">{content}</main>
      <footer className="px-7 pb-6 text-center text-[10px] text-muted-foreground">MarketPulse · შეგროვებული დაკვირვებები ინახება Supabase-ში; სატესტო მონაცემები ცალკეა მონიშნული.</footer>
    </div>
    <div aria-live="polite" className="fixed bottom-5 right-5 z-[60] flex w-[min(390px,calc(100vw-40px))] flex-col gap-2">{toastItems.map((item) => <div key={item.id} role={item.type === "error" ? "alert" : "status"} className={`toast-enter rounded-xl border px-4 py-3 text-sm shadow-xl ${item.type === "error" ? "border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950 dark:text-rose-200" : "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950 dark:text-emerald-200"}`}>{item.message}</div>)}</div>
  </div>;
}

