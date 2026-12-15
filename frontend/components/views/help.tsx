"use client";

import type { ReactNode } from "react";
import { ArrowRight, Bell, Boxes, CircleHelp, Database, Radar, Send, Settings2 } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { PageHeading } from "@/components/views/shared";

export function HelpView({ onNavigate }: { onNavigate: (page: string) => void }) {
  return <>
    <PageHeading
      eyebrow="დაწყება"
      title="გამოყენების გზამკვლევი"
      description="პარსერის შექმნიდან Telegram შეტყობინების შემოწმებამდე."
    />

    <Card className="mb-5 border-primary/20 bg-primary/[.035]">
      <CardContent className="flex items-start gap-3 p-5">
        <CircleHelp size={19} className="mt-0.5 shrink-0 text-primary" />
        <p className="text-sm leading-6 text-muted-foreground">
          „dressup ჩანთები“, „pcshop.ge ლეპტოპები“ და „კოსმეტიკა“ პარსერები ყველა ანგარიშზე ჩანს. შეგიძლია ისინი გამოიყენო ან საკუთარი დაამატო. შეგროვებული პროდუქტები მხოლოდ შენს ანგარიშში ინახება.
        </p>
      </CardContent>
    </Card>

    <div className="grid gap-5 xl:grid-cols-2">
      <div className="space-y-4">
        <Step number="1" title="აირჩიე ან დაამატე პარსერი" icon={Radar}>
          <p>გახსენი <strong>პარსერები</strong>. გამოიყენე არსებული პარსერი ან დააჭირე <strong>პარსერის დამატება</strong>-ს.</p>
          <p>აირჩიე <strong>საჯარო ვებგვერდი</strong>, შეიყვანე სახელი, გვერდის URL და შემოწმების ინტერვალი წუთებში. MarketPulse HTML-ს ავტომატურად აანალიზებს და სელექტორებს პოულობს, თუმცა შედეგი ყოველთვის ზუსტი არ არის — გადაამოწმე და საჭიროებისას ხელით შეასწორე.</p>
        </Step>

        <Step number="2" title="დააყენე გვერდები და გააანალიზე HTML" icon={CircleHelp}>
          <p>ნაგულისხმევად პარსერი ერთ გვერდს კითხულობს. თუ გვერდს გვერდებად ჰყოფს, მიუთითე URL პარამეტრი (მაგალითად, <code>page</code>) და საწყისი გვერდი; შემდეგ გვერდების რაოდენობა გაზარდე ან მონიშნე <strong>ყველა გვერდი</strong>.</p>
          <p>დააჭირე <strong>გვერდის ანალიზი</strong>-ს. შეამოწმე ჩანაწერის რაოდენობა და ნიმუშებში სახელი, ბმული, ფასი და თარიღი. თუ რომელიმე არასწორია, შეასწორე შესაბამისი CSS სელექტორი. JavaScript-ით ჩატვირთული გვერდისთვის ჩართე <strong>JavaScript-ით ჩატვირთვა</strong> და ხელახლა გააანალიზე.</p>
        </Step>

        <Step number="3" title="შეინახე და გაუშვი შეგროვება" icon={Database}>
          <p>დააჭირე <strong>პარსერის შექმნა</strong>-ს. პარსერის ბარათზე ჯერ გამოიყენე <strong>შემოწმება</strong> შედეგისა და ნიმუშის სანახავად; შემდეგ დააჭირე <strong>ახლავე შეგროვება</strong>-ს, რომ პროდუქტები ბაზაში ჩაიწეროს.</p>
          <p>წარმატებული შეგროვების შემდეგ ჩანაწერები <strong>პროდუქტებში</strong> გამოჩნდება შესაბამისი პარსერის ქვეშ. იქვე შეგიძლია CSV ფაილის ჩამოტვირთვა. შემდეგი შეგროვება მითითებული ინტერვალით მოხდება, როცა პარსერი ჩართულია და სერვერი მუშაობს.</p>
        </Step>

        <Button size="sm" variant="outline" onClick={() => onNavigate("sources")}>პარსერების გახსნა <ArrowRight size={14} /></Button>
      </div>

      <div className="space-y-4">
        <Step number="4" title="ნახე ფასის შეტყობინებები" icon={Bell}>
          <p>გახსენი <strong>Alerts</strong>. ავტომატური წესი ყველა პროდუქტის ფასის ნებისმიერ მატებასა და კლებას აკვირდება. წესის შექმნა და პროდუქტების მონიშვნა საჭირო არ არის.</p>
          <p>სურვილის შემთხვევაში დააჭირე <strong>წესის შექმნა</strong>-ს. აირჩიე პარსერები, პროდუქტები, შესამოწმებელი ველები, ფასის პირობა და შემოწმების ინტერვალი. დამატებითი წესის შეცვლა, შეჩერება ან წაშლა იმავე გვერდიდან შეგიძლია.</p>
          <p>შეტყობინება აპში ყოველთვის გამოჩნდება. Telegram-იც ავტომატურად მიიღებს ასლს, თუ კავშირი გამართულია. ცვლილება მოწმდება შემდეგი წარმატებული შეგროვებისას.</p>
        </Step>

        <Step number="5" title="დააკავშირე Telegram" icon={Send}>
          <p>გახსენი <a href="https://t.me/ParsersTestbot" target="_blank" rel="noopener noreferrer" className="text-primary underline">@ParsersTestbot</a> ტელეფონის ან კომპიუტერის Telegram-ში და დააჭირე <strong>Start</strong>-ს ან გაუგზავნე <code>/start</code>. პირადი chat ID შეგიძლია ნახო <a href="https://t.me/userinfobot" target="_blank" rel="noopener noreferrer" className="text-primary underline">@userinfobot</a>-თან.</p>
          <p>MarketPulse-ში გახსენი <strong>პარამეტრები → Telegram შეტყობინებები</strong> და ჩასვი შენი პირადი რიცხვითი chat ID. საერთო ბოტის გასაღები სერვერზე იმართება.</p>
          <p>დააჭირე შენახვას და შემდეგ <strong>სატესტო შეტყობინება</strong>-ს. წარმატებული ტესტის შემდეგ Alerts შეტყობინებები აპშიც მოვა და Telegram-შიც.</p>
        </Step>

        <Card><CardContent className="flex items-center justify-between gap-4 p-4">
          <div className="flex items-center gap-3"><Settings2 size={17} className="text-primary" /><span className="text-sm font-medium">Telegram-ის პარამეტრებზე გადასვლა</span></div>
          <Button size="sm" variant="outline" onClick={() => onNavigate("settings")}>პარამეტრები <ArrowRight size={14} /></Button>
        </CardContent></Card>

        <Card><CardContent className="flex items-center gap-3 p-4">
          <Boxes size={17} className="shrink-0 text-primary" />
          <p className="text-xs leading-5 text-muted-foreground">თუ პროდუქტები არ გამოჩნდა, გადაამოწმე პარსერის შეგროვების სტატუსი და ისტორია. „შემოწმება“ მხოლოდ გვერდს ამოწმებს; პროდუქტების შესანახად საჭიროა „ახლავე შეგროვება“.</p>
        </CardContent></Card>
      </div>
    </div>
  </>;
}

function Step({ number, title, icon: Icon, children }: { number: string; title: string; icon: LucideIcon; children: ReactNode }) {
  return <Card><CardContent className="p-5">
    <div className="mb-3 flex items-center gap-2"><span className="grid h-7 w-7 place-items-center rounded-lg bg-primary/10 text-xs font-bold text-primary">{number}</span><Icon size={16} className="text-primary" /><h2 className="font-semibold">{title}</h2></div>
    <div className="space-y-2 text-sm leading-6 text-muted-foreground">{children}</div>
  </CardContent></Card>;
}
