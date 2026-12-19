import type { Metadata } from "next";
import { Fraunces, Inter, JetBrains_Mono } from "next/font/google";
import { NavBar } from "@/components/NavBar";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const fraunces = Fraunces({ subsets: ["latin"], variable: "--font-fraunces" });
const jetbrains = JetBrains_Mono({ subsets: ["latin"], variable: "--font-jetbrains" });

export const metadata: Metadata = {
  title: "Year-in-Review Analyst",
  description: "Honest, evidence-backed reflection from a year of personal records.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={`${inter.variable} ${fraunces.variable} ${jetbrains.variable}`}>
      <body className="flex min-h-screen flex-col bg-paper font-sans text-ink">
        <NavBar />
        <div className="flex-1">{children}</div>
        <footer className="mt-10 border-t border-rule px-5 py-4 text-center text-xs text-muted print:hidden">
          Every insight cites evidence · thin evidence is labelled · private items never leave your story ·{" "}
          <a
            href="https://github.com/36projectin/prompt-wars-submission"
            target="_blank"
            rel="noopener noreferrer"
            className="underline underline-offset-2 transition hover:text-ink"
          >
            GitHub
          </a>
        </footer>
      </body>
    </html>
  );
}
