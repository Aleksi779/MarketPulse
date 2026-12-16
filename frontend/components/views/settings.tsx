"use client";

import type React from "react";
import { ShieldCheck } from "lucide-react";
import type { User } from "@/lib/types";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PageHeading } from "@/components/views/shared";
import { TelegramConnectionCard } from "@/components/views/telegram-connection";

type Toast = (message: string, type?: "success" | "error") => void;

export function SettingsView({ user, onToast }: { user: User; onToast: Toast }) {
  return <>
    <PageHeading eyebrow="სამუშაო სივრცე" title="პარამეტრები" description="ანგარიშის ინფორმაცია და შეტყობინებების კავშირები." />
    <div className="grid gap-5 lg:grid-cols-2">
      <Card><CardContent className="p-5"><h2 className="flex items-center gap-2 font-semibold"><ShieldCheck size={17} className="text-primary" /> ანგარიში</h2><p className="mt-1 text-xs text-muted-foreground">შესული მომხმარებლის მონაცემები.</p>
        <div className="mt-5 space-y-4"><Field label="სახელი"><Input value={user.full_name || ""} readOnly /></Field><Field label="ელფოსტა"><Input value={user.email} readOnly /></Field><p className="text-xs leading-5 text-muted-foreground">ანგარიშის მონაცემები სერვერზე დაცულად ინახება.</p></div>
      </CardContent></Card>
      <TelegramConnectionCard onToast={onToast} />
    </div>
  </>;
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><label className="field-label">{label}</label>{children}</div>;
}
