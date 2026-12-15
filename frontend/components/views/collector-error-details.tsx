import { explainCollectorError } from "@/lib/collector-errors";

export function CollectorErrorDetails({ category, message, httpStatus, sourceType }: {
  category?: string | null;
  message?: string | null;
  httpStatus?: number | null;
  sourceType?: string | null;
}) {
  const issue = explainCollectorError({ category, message, httpStatus, sourceType });
  return <details className="max-w-[360px] text-xs">
    <summary className="cursor-pointer font-medium text-rose-700 dark:text-rose-300">{issue.title}</summary>
    <p className="mt-1 leading-5 text-muted-foreground">{issue.explanation}</p>
    <p className="mt-1 leading-5 text-muted-foreground"><span className="font-semibold">რა გადაამოწმო:</span> {issue.nextStep}</p>
    <p className="mt-1 font-mono text-[10px] text-muted-foreground">{issue.technical}</p>
  </details>;
}
