import type { AppNotification, ChatReply, Job, MarketEvent, Overview, Product, Report, Rule, Snapshot, Source, SourceInspection, User } from "@/lib/types";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1").replace(/\/$/, "");

type TelegramSettings = {
  configured: boolean;
  bot_configured: boolean;
  bot_status: "ready" | "unconfigured" | "invalid" | "mismatch" | "unavailable";
  bot_url?: string | null;
};

type TelegramLink = { link_id: string; link_url: string; expires_in_seconds: number };

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly code?: string,
    public readonly upstreamStatus?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const hasBody = init.body !== undefined;
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      ...(hasBody ? { "Content-Type": "application/json" } : {}),
      ...(init.headers || {}),
    },
    cache: "no-store",
  });
  if (!response.ok) {
    let message = `მოთხოვნა ვერ შესრულდა (${response.status})`;
    let code: string | undefined;
    let upstreamStatus: number | undefined;
    try {
      const body = await response.json();
      const detail = body.detail;
      const raw = typeof detail === "string" ? detail : detail?.message || body.error?.message || "";
      code = typeof detail?.category === "string" ? detail.category : undefined;
      const statusValue = Number(detail?.http_status_code ?? detail?.status_code);
      upstreamStatus = Number.isFinite(statusValue) && statusValue > 0 ? statusValue : undefined;
      message = raw ? translateError(raw) : message;
    } catch {
      // Keep the status message when the backend has no JSON response.
    }
    throw new ApiError(message, response.status, code, upstreamStatus);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function translateError(message: string): string {
  const translations: Record<string, string> = {
    "Gemini is not configured": "Gemini-ის გასაღები backend-ში ჩატვირთული არ არის. შეამოწმე MarketPulse-ის მთავარი .env ფაილი და გადატვირთე backend.",
    "Gemini API key is not loaded. Add GEMINI_API_KEY to the MarketPulse .env file and restart the backend": "Backend-მა GEMINI_API_KEY ვერ წაიკითხა. გასაღები ჩაწერე MarketPulse-ის მთავარ .env ფაილში (start.ps1-ის გვერდით) და გადატვირთე backend.",
    "Gemini rejected the API key or the key does not have access to this API": "Gemini-მ API გასაღები უარყო ან ამ გასაღებს Gemini API-ზე წვდომა არ აქვს. გადაამოწმე Google AI Studio-ში გასაღების სტატუსი და პროექტის წვდომა.",
    "Gemini model was not found for this API key": "მითითებული Gemini მოდელი ამ API გასაღებისთვის ვერ მოიძებნა.",
    "Gemini API quota or request rate limit was reached": "Gemini-ის მოთხოვნების ლიმიტი ან კვოტა ამოიწურა.",
    "Gemini rejected the request format; check the configured model and output schema": "Gemini-მ მოთხოვნის ფორმატი უარყო. გადაამოწმე მოდელი და პასუხის სქემა.",
    "The configured daily Gemini request limit has been reached": "Gemini-ის დღიური მოთხოვნების ლიმიტი ამოიწურა.",
    "Gemini request timed out": "გასაღები ჩაიტვირთა, მაგრამ Gemini-ის პასუხს 30 წამში არ უპასუხია. დეტალი ჩაიწერება MarketPulse-ის .runtime\\backend-error.log ფაილში.",
    "Gemini API returned a server error": "Gemini-ის სერვერმა დროებითი შიდა შეცდომა (HTTP 5xx) დააბრუნა. დეტალი ნახე MarketPulse-ის .runtime\\backend-error.log ფაილში; ცოტა ხანში ხელახლა სცადე.",
    "Gemini could not analyze the supplied market data": "Gemini-ის API-მ ანალიზს ვერ უპასუხა. ცოტა ხანში ხელახლა სცადე.",
    "Gemini could not answer from the supplied workspace data": "Gemini-ის API-მ კითხვას ვერ უპასუხა. ცოტა ხანში ხელახლა სცადე.",
    "Gemini response did not match the required schema": "Gemini-მ ვერ დააბრუნა მოსალოდნელი ფორმატის პასუხი.",
    "An account with this email already exists": "ამ ელფოსტით ანგარიში უკვე არსებობს.",
    "Invalid email or password": "ელფოსტა ან პაროლი არასწორია.",
    "Authentication required": "სისტემაში შესვლა საჭიროა.",
    "Access token expired": "შესვლის სესიის ვადა ამოიწურა. შედი ხელახლა.",
    "Invalid access token": "შესვლის სესია აღარ მოქმედებს. შედი ხელახლა.",
    "User is unavailable": "ეს ანგარიში ამჟამად მიუწვდომელია.",
    "Source not found": "პარსერი ვერ მოიძებნა.",
    "Product not found": "პროდუქტი ვერ მოიძებნა.",
    "Report not found": "ანგარიში ვერ მოიძებნა.",
  };
  return translations[message] ?? message;
}

const json = (method: string, value?: unknown): RequestInit => ({ method, ...(value === undefined ? {} : { body: JSON.stringify(value) }) });

export const api = {
  auth: {
    me: () => request<User>("/auth/me"),
    login: (email: string, password: string) => request<{ user: User }>("/auth/login", json("POST", { email, password })),
    register: (email: string, password: string, full_name: string) => request<{ user: User }>("/auth/register", json("POST", { email, password, full_name })),
    logout: () => request<void>("/auth/logout", json("POST")),
  },
  overview: () => request<Overview>("/analytics/overview"),
  products: (search = "", sourceId?: string, limit = 100, offset = 0) => request<{ items: Product[]; total: number }>(`/products?limit=${limit}&offset=${offset}${search ? `&search=${encodeURIComponent(search)}` : ""}${sourceId ? `&source_id=${encodeURIComponent(sourceId)}` : ""}`),
  createProduct: (value: Record<string, unknown>) => request<Product>("/products", json("POST", value)),
  updateProduct: (id: string, value: Record<string, unknown>) => request<Product>(`/products/${id}`, json("PUT", value)),
  deleteProduct: (id: string) => request<void>(`/products/${id}`, json("DELETE")),
  deleteSourceProducts: (sourceId: string) => request<{ deleted_count: number }>(`/products/by-source/${encodeURIComponent(sourceId)}`, json("DELETE")),
  productHistory: (id: string, days = 30) => request<{ items: Snapshot[] }>(`/products/${id}/history?days=${days}`),
  productEvents: (id: string) => request<{ items: MarketEvent[] }>(`/products/${id}/events`),
  sources: () => request<{ items: Source[] }>("/sources?limit=100"),
  createSource: (value: Record<string, unknown>) => request<Source>("/sources", json("POST", value)),
  updateSource: (id: string, value: Record<string, unknown>) => request<Source>(`/sources/${id}`, json("PUT", value)),
  inspectSource: (value: { url?: string; source_id?: string; configuration?: Record<string, unknown> }) => request<SourceInspection>("/sources/inspect", json("POST", value)),
  deleteSource: (id: string) => request<void>(`/sources/${id}`, json("DELETE")),
  testSource: (id: string) => request<{ ok: boolean; configuration_updated: boolean; records_found: number; preview: Array<Record<string, unknown>> }>(`/sources/${id}/test`, json("POST")),
  collectSource: (id: string) => request<Job>(`/sources/${id}/collect`, json("POST")),
  sourceJobs: (id: string) => request<{ items: Job[] }>(`/sources/${id}/jobs`),
  sourceJob: (id: string, jobId: string) => request<Job>(`/sources/${id}/jobs/${jobId}`, { signal: AbortSignal.timeout(12000) }),
  events: (filters = "") => request<{ items: MarketEvent[] }>(`/events?days=90&limit=100${filters}`),
  analyzeEvent: (id: string) => request<MarketEvent>(`/events/${id}/analyze`, json("POST")),
  priceMovements: (days = 30) => request<{ items: Array<{ product_id: string; product_name: string; currency: string; is_demo: boolean; points: Array<{ date: string; price: number | string }> }> }>(`/analytics/price-movements?days=${days}`),
  sourcePerformance: () => request<{ items: Array<Record<string, unknown>> }>("/analytics/source-performance"),
  reports: () => request<{ items: Report[] }>("/ai/reports"),
  generateReport: (period_days: number) => request<Report>("/ai/reports/generate", json("POST", { period_days })),
  chat: (message: string, history: Array<{ role: "user" | "assistant"; content: string }>) => request<ChatReply>("/ai/chat", json("POST", { message, history })),
  notifications: () => request<{ items: AppNotification[]; unread_count: number }>("/notifications?limit=100"),
  markRead: (id: string) => request<AppNotification>(`/notifications/${id}/read`, json("PATCH")),
  rules: () => request<{ items: Rule[] }>("/notification-rules"),
  createRule: (value: Record<string, unknown>) => request<Rule>("/notification-rules", json("POST", value)),
  updateRule: (id: string, value: Record<string, unknown>) => request<Rule>(`/notification-rules/${id}`, json("PUT", value)),
  deleteRule: (id: string) => request<void>(`/notification-rules/${id}`, json("DELETE")),
  telegramSettings: () => request<TelegramSettings>("/settings/telegram"),
  createTelegramLink: () => request<TelegramLink>("/settings/telegram/link", json("POST", {})),
  telegramLinkStatus: (id: string) => request<{ status: "pending" | "connected" | "expired" }>(`/settings/telegram/link/${id}`),
  testTelegram: () => request<{ ok: boolean }>("/settings/telegram/test", json("POST")),
  integrations: () => request<{ gemini_configured: boolean; gemini_model: string; telegram_global_bot_configured: boolean }>("/settings/integrations"),
  testGemini: () => request<{ ok: boolean; model: string }>("/settings/integrations/gemini/test", json("POST")),
  health: () => request<Record<string, unknown>>("/health/detailed"),
  jobs: () => request<{ items: Job[] }>("/system/jobs?limit=100"),
  activeJobs: async () => {
    const [queued, running] = await Promise.all([
      request<{ items: Job[] }>("/system/jobs?job_status=queued&limit=200"),
      request<{ items: Job[] }>("/system/jobs?job_status=running&limit=200"),
    ]);
    return { items: [...queued.items, ...running.items] };
  },
  logs: () => request<{ items: Job[] }>("/system/logs?limit=100"),
};

export function csvExportUrl(days = 30) {
  return `${API_BASE}/analytics/report.csv?days=${days}`;
}
