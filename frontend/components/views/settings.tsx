"use client";

import { FormEvent, useEffect, useState } from "react";
import type React from "react";
import { Check, Send, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import type { User } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ErrorState, LoadingState, PageHeading } from "@/components/views/shared";

type Toast = (message: string, type?: "success" | "error") => void;
const sharedBotUrl = "https://t.me/ParsersTestbot";

function botStatusMessage(status: string): string {
  if (status === "invalid") return "Telegram-მა სერვერზე შენახული ბოტის გასაღები უარყო. ადმინისტრატორმა უნდა განაახლოს გასაღები.";
  if (status === "mismatch") return "სერვერზე შენახული გასაღები სხვა ბოტს ეკუთვნის. საჭიროა @ParsersTestbot-ის გასაღები.";
  if (status === "unconfigured") return "საერთო ბოტის გასაღები სერვერზე მითითებული არ არის.";
  return "Telegram-თან ბოტის შემოწმება ვერ მოხერხდა. სცადე მოგვიანებით.";
}

export function SettingsView({ user, onToast }: { user: User; onToast: Toast }) {
  const [chatId, setChatId] = useState("");
  const [savedChatId, setSavedChatId] = useState("");
  const [botConfigured, setBotConfigured] = useState(false);
  const [botUrl, setBotUrl] = useState(sharedBotUrl);
  const [botStatus, setBotStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [telegramTestResult, setTelegramTestResult] = useState<{ ok: boolean; message: string } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.telegramSettings()
      .then((value) => {
        setChatId(value.chat_id ?? ""); setSavedChatId(value.chat_id ?? ""); setBotConfigured(value.bot_configured);
        setBotUrl(value.bot_url ?? sharedBotUrl); setBotStatus(value.bot_status);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "პარამეტრების ჩატვირთვა ვერ მოხერხდა"))
      .finally(() => setLoading(false));
  }, []);

  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    try {
      const value = await api.saveTelegramSettings({ chat_id: chatId.trim() || null });
      setChatId(value.chat_id ?? "");
      setSavedChatId(value.chat_id ?? "");
      setBotConfigured(value.bot_configured);
      setBotUrl(value.bot_url ?? sharedBotUrl); setBotStatus(value.bot_status);
      setTelegramTestResult(null);
      onToast("Telegram-ის პარამეტრები შენახულია.");
    } catch (e) {
      onToast(e instanceof Error ? e.message : "პარამეტრების შენახვა ვერ მოხერხდა", "error");
    } finally {
      setSaving(false);
    }
  }
  async function test() {
    setTesting(true);
    setTelegramTestResult(null);
    try {
      await api.testTelegram();
      setTelegramTestResult({ ok: true, message: "სატესტო შეტყობინება გაიგზავნა. შეამოწმე Telegram-ში ეს ბოტის პირადი ჩატი." });
      onToast("სატესტო შეტყობინება Telegram-ში გაიგზავნა.");
    } catch (e) {
      const message = e instanceof Error ? e.message : "Telegram-ის შემოწმება ვერ მოხერხდა";
      setTelegramTestResult({ ok: false, message });
      onToast(message, "error");
    } finally {
      setTesting(false);
    }
  }
  return <>
    <PageHeading eyebrow="სამუშაო სივრცე" title="პარამეტრები" description="ანგარიშის ინფორმაცია და შეტყობინებების კავშირები." />
    {error && <div className="mb-5"><ErrorState message={error} /></div>}
    <div className="grid gap-5 lg:grid-cols-2">
      <Card><CardContent className="p-5"><h2 className="flex items-center gap-2 font-semibold"><ShieldCheck size={17} className="text-primary" /> ანგარიში</h2><p className="mt-1 text-xs text-muted-foreground">შესული მომხმარებლის მონაცემები.</p>
        <div className="mt-5 space-y-4"><Field label="სახელი"><Input value={user.full_name || ""} readOnly /></Field><Field label="ელფოსტა"><Input value={user.email} readOnly /></Field><p className="text-xs leading-5 text-muted-foreground">ანგარიშის მონაცემები სერვერზე დაცულად ინახება.</p></div>
      </CardContent></Card>
      <Card><CardContent className="p-5"><h2 className="flex items-center gap-2 font-semibold"><Send size={17} className="text-primary" /> Telegram შეტყობინებები</h2><p className="mt-1 text-xs text-muted-foreground">შეტყობინებები საერთო Telegram ბოტიდან მოვა.</p>
        {loading ? <LoadingState /> : <form onSubmit={save} className="mt-5 space-y-4">
          <div className="rounded-xl bg-muted/40 p-3 text-sm leading-6 text-muted-foreground">
            <p><strong className="text-foreground">1.</strong> <a href={botUrl} target="_blank" rel="noopener noreferrer" className="font-medium text-primary underline">გახსენი @ParsersTestbot</a> ტელეფონის ან კომპიუტერის Telegram-ში. პირად ჩატში დააჭირე <strong className="text-foreground">Start</strong>-ს ან გაგზავნე <code>/start</code>, რომ ბოტისგან შეტყობინებების მიღება შეძლო.</p>
            <p className="mt-2"><strong className="text-foreground">2.</strong> შენი პირადი chat ID ნახე <a href="https://t.me/userinfobot" target="_blank" rel="noopener noreferrer" className="text-primary underline">@userinfobot</a>-თან და ქვემოთ ჩასვი მისი რიცხვითი ID. ბოტის ID არ გამოიყენო.</p>
          </div>
          <Field label="შენი პირადი Telegram chat ID"><Input inputMode="numeric" pattern="[1-9][0-9]{0,19}" value={chatId} onChange={(e) => { setChatId(e.target.value); setTelegramTestResult(null); }} maxLength={20} placeholder="მაგ.: 123456789" /></Field>
          {!botConfigured && <p role="status" className="text-xs text-amber-700 dark:text-amber-300">{botStatusMessage(botStatus)} ID-ის შენახვა შეგიძლია.</p>}
          <div className="flex flex-wrap gap-2"><Button disabled={saving}>{saving ? "ინახება…" : "Telegram პარამეტრების შენახვა"}</Button><Button type="button" variant="outline" disabled={testing || !botConfigured || !chatId || chatId.trim() !== savedChatId} onClick={() => void test()}><Send size={14} />{testing ? "იგზავნება…" : "სატესტო შეტყობინება"}</Button></div>
          {telegramTestResult && <div role={telegramTestResult.ok ? "status" : "alert"} className={`rounded-xl border p-3 text-xs leading-5 ${telegramTestResult.ok ? "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-200" : "border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-200"}`}>{telegramTestResult.message}</div>}
          {botConfigured && chatId && <div className="flex items-center gap-1.5 text-xs text-emerald-600"><Check size={14} /> საერთო ბოტი გამართულია</div>}
        </form>}
      </CardContent></Card>
    </div>
  </>;
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><label className="field-label">{label}</label>{children}</div>;
}
