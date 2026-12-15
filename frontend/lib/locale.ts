const statusLabels: Record<string, string> = {
  success: "წარმატებული",
  succeeded: "წარმატებული",
  complete: "დასრულებული",
  sent: "გაგზავნილი",
  delivered: "მიწოდებული",
  configured: "გამართული",
  ok: "გამართული",
  running: "მიმდინარეობს",
  queued: "რიგშია",
  pending: "მოლოდინშია",
  never: "ჯერ არ შემოწმებულა",
  preorder: "წინასწარი შეკვეთა",
  unavailable: "მიუწვდომელია",
  disabled: "გამორთულია",
  failed: "შეცდომა",
  error: "შეცდომა",
  critical: "კრიტიკული",
  low: "დაბალი",
  medium: "საშუალო",
  high: "მაღალი",
  in_stock: "მარაგშია",
  out_of_stock: "მარაგი ამოწურულია",
  unknown: "უცნობია",
  paused: "შეჩერებულია",
  enabled: "ჩართულია",
  healthy: "გამართულია",
  degraded: "შეზღუდულად მუშაობს",
  unavailable_ai: "AI მიუწვდომელია",
  waiting_for_sources: "პარსერების მოლოდინში",
  not_configured: "არ არის გამართული",
  unconfigured: "არ არის გამართული",
  ready: "მზადაა",
  skipped: "გამოტოვებულია",
  archived: "არქივშია",
};

const eventLabels: Record<string, string> = {
  price_changed: "ფასი შეიცვალა",
  availability_changed: "ხელმისაწვდომობა შეიცვალა",
  product_changed: "პროდუქტის ინფორმაცია შეიცვალა",
  source_failure: "პარსერის შემოწმება ვერ შესრულდა",
  source_recovered: "პარსერი აღდგა",
  new_product: "ახალი პროდუქტი",
};

export function statusLabel(value: string | null | undefined): string {
  if (!value) return "უცნობია";
  return statusLabels[value.toLowerCase()] ?? value.replaceAll("_", " ");
}

export function eventTypeLabel(value: string | null | undefined): string {
  if (!value) return "მოვლენა";
  return eventLabels[value.toLowerCase()] ?? value.replaceAll("_", " ");
}

export function eventTitleLabel(title: string): string {
  const prefixes: Record<string, string> = {
    "price changed": "ფასი შეიცვალა",
    "availability changed": "ხელმისაწვდომობა შეიცვალა",
    "product details changed": "პროდუქტის ინფორმაცია შეიცვალა",
    "source collection failed": "პარსერის შემოწმება ვერ შესრულდა",
    "source is available again": "პარსერი აღდგა",
  };
  const separator = title.indexOf(":");
  if (separator < 0) return title;
  const prefix = title.slice(0, separator).trim().toLowerCase();
  return prefixes[prefix] ? `${prefixes[prefix]}:${title.slice(separator + 1)}` : title;
}

export function sourceTypeLabel(value: string | null | undefined): string {
  const labels: Record<string, string> = {
    api: "REST API",
    html: "ვებგვერდი",
    rss: "RSS არხი",
    demo: "სატესტო ნაკადი",
  };
  return value ? labels[value.toLowerCase()] ?? value : "პარსერი";
}

export function channelLabel(value: string | null | undefined): string {
  const labels: Record<string, string> = { in_app: "აპლიკაცია", telegram: "Telegram", both: "აპლიკაცია და Telegram" };
  return value ? labels[value.toLowerCase()] ?? statusLabel(value) : "უცნობია";
}
