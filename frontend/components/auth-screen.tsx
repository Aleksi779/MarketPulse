"use client";

import { FormEvent, useState } from "react";
import { Activity, ArrowRight, Eye, EyeOff, Fingerprint, LineChart, Radar, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import type { User } from "@/lib/types";

export function AuthScreen({ onAuthenticated }: { onAuthenticated: (user: User) => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const result = mode === "login"
        ? await api.auth.login(email, password)
        : await api.auth.register(email, password, name);
      onAuthenticated(result.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "ავტორიზაცია ვერ შესრულდა");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="grid min-h-screen bg-background lg:grid-cols-[1.08fr_.92fr]">
      <section className="relative hidden overflow-hidden bg-[#111a33] px-14 py-12 text-white lg:flex lg:flex-col lg:justify-between xl:px-20">
        <div className="absolute -right-36 top-16 h-[500px] w-[500px] rounded-full border border-white/[.06]" />
        <div className="absolute -right-12 top-40 h-[340px] w-[340px] rounded-full border border-white/[.08]" />
        <div className="absolute bottom-24 right-20 h-64 w-64 rounded-full bg-indigo-500/20 blur-[90px]" />
        <BrandMark />
        <div className="relative z-10 max-w-xl pb-8">
          <div className="mb-7 flex items-center gap-2 text-xs font-semibold uppercase tracking-[.2em] text-indigo-200"><span className="h-px w-8 bg-indigo-300" /> ბაზრის ცვლილებები ერთ სივრცეში</div>
          <h1 className="text-5xl font-semibold leading-[1.08] tracking-[-.055em] xl:text-6xl">შეამჩნიე ცვლილება.<br /><span className="text-indigo-300">გაიგე, რას ნიშნავს.</span></h1>
          <p className="mt-6 max-w-lg text-[15px] leading-7 text-slate-300">დააკვირდი საჯარო პარსერებს, აღმოაჩინე ფასისა და მარაგის ცვლილებები და მტკიცებულებებზე დაყრდნობით შეაჯამე შედეგები.</p>
          <div className="mt-10 grid max-w-lg grid-cols-3 gap-3">
            <Feature icon={Radar} title="მონიტორინგი" detail="ვებგვერდები, API, RSS" />
            <Feature icon={Activity} title="აღმოჩენა" detail="ფასი და მარაგი" />
            <Feature icon={LineChart} title="გააზრება" detail="AI და რეალური ჩანაწერები" />
          </div>
        </div>
        <div className="relative z-10 flex items-center gap-2 text-xs text-slate-400"><ShieldCheck size={15} className="text-emerald-300" /> შენი მონაცემები დაცულია ანგარიშის დონეზე.</div>
      </section>

      <section className="flex items-center justify-center px-5 py-10 sm:px-10">
        <div className="w-full max-w-[410px]">
          <div className="mb-12 lg:hidden"><BrandMark dark /></div>
          <div className="mb-9">
            <div className="mb-4 inline-flex h-11 w-11 items-center justify-center rounded-2xl bg-primary/10 text-primary"><Fingerprint size={21} /></div>
            <h2 className="text-3xl font-semibold tracking-[-.04em]">{mode === "login" ? "კეთილი დაბრუნება" : "შექმენი ანგარიში"}</h2>
            <p className="mt-2 text-sm text-muted-foreground">{mode === "login" ? "შედი შენს MarketPulse სამუშაო სივრცეში." : "შექმენი პირადი სივრცე ბაზრის მონაცემების სამართავად."}</p>
          </div>
          <form className="space-y-5" onSubmit={submit}>
            {mode === "register" && <div><label className="field-label" htmlFor="full-name">სახელი და გვარი <span className="font-normal">(არასავალდებულო)</span></label><Input id="full-name" autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} placeholder="მაგ.: ალექსი" maxLength={160} /></div>}
            <div><label className="field-label" htmlFor="email">ელფოსტა</label><Input id="email" type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="შენი ელფოსტა" required maxLength={320} /></div>
            <div><label className="field-label" htmlFor="password">პაროლი</label><div className="relative"><Input id="password" type={showPassword ? "text" : "password"} autoComplete={mode === "login" ? "current-password" : "new-password"} value={password} onChange={(event) => setPassword(event.target.value)} placeholder={mode === "login" ? "შენი პაროლი" : "მინიმუმ 12 სიმბოლო"} required minLength={mode === "register" ? 12 : 1} maxLength={128} className="pr-11" /><button type="button" aria-label={showPassword ? "პაროლის დამალვა" : "პაროლის ჩვენება"} className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground" onClick={() => setShowPassword((value) => !value)}>{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button></div></div>
            {error && <p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">{error}</p>}
            <Button className="h-11 w-full" disabled={loading}>{loading ? "მოიცადე…" : mode === "login" ? "შესვლა" : "ანგარიშის შექმნა"}<ArrowRight size={16} /></Button>
          </form>
          <p className="mt-7 text-center text-sm text-muted-foreground">{mode === "login" ? "ჯერ არ გაქვს ანგარიში?" : "უკვე გაქვს ანგარიში?"}{" "}<button className="font-semibold text-primary hover:underline" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); }}>{mode === "login" ? "ანგარიშის შექმნა" : "შესვლა"}</button></p>
          <div className="mt-10 flex items-center justify-center gap-2 text-xs text-muted-foreground"><ShieldCheck size={14} /> დაცული და დაშიფრული სესია</div>
        </div>
      </section>
    </main>
  );
}

export function BrandMark({ dark = false }: { dark?: boolean }) {
  return <div className="relative z-10 flex items-center gap-3"><div className="flex h-10 w-10 items-center justify-center rounded-[14px] bg-gradient-to-br from-indigo-400 to-blue-600 text-white shadow-lg shadow-blue-900/30"><Activity size={21} strokeWidth={2.5} /></div><div><div className={`text-[17px] font-bold tracking-[-.04em] ${dark ? "text-slate-900" : "text-white"}`}>MarketPulse</div><div className={`text-[10px] font-medium uppercase tracking-[.16em] ${dark ? "text-slate-500" : "text-slate-400"}`}>ბაზრის მონიტორინგი</div></div></div>;
}

function Feature({ icon: Icon, title, detail }: { icon: typeof Radar; title: string; detail: string }) {
  return <div className="rounded-xl border border-white/[.08] bg-white/[.035] p-3"><Icon size={16} className="mb-3 text-indigo-300" /><div className="text-xs font-semibold text-white">{title}</div><div className="mt-1 text-[10px] leading-4 text-slate-400">{detail}</div></div>;
}
