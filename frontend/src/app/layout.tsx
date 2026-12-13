import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Talent Market Scout | AI Agent",
  description: "Human-in-the-loop LangGraph agent turning hiring requests into evidence-backed market briefs.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="antialiased selection:bg-indigo-500/30 selection:text-indigo-200">{children}</body>
    </html>
  );
}
