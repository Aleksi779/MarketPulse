import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "MarketPulse · ბაზრის მონიტორინგი",
  description: "დააკვირდი პროდუქტებსა და ფასებს, აღმოაჩინე ცვლილებები და შეაჯამე რეალური მონაცემები.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="ka" suppressHydrationWarning><body>{children}</body></html>;
}
