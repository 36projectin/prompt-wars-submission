"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { CalendarRange, Compass, LayoutDashboard, Sparkles, UploadCloud } from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Upload", icon: UploadCloud },
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/timeline", label: "Timeline", icon: CalendarRange },
  { href: "/plan", label: "Next-Year Plan", icon: Compass },
  { href: "/demo", label: "Guided Demo", icon: Sparkles },
];

export function NavBar() {
  const pathname = usePathname() || "/";

  // Hide chrome on clean printable story pages so print-to-PDF stays crisp
  if (pathname.startsWith("/story/")) {
    return null;
  }

  return (
    <nav className="sticky top-0 z-40 border-b border-rule bg-paper/95 backdrop-blur-sm print:hidden">
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-5 py-2.5 sm:px-8">
        <Link href="/dashboard" className="flex items-center gap-2 text-ink">
          <span className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-ink font-serif text-sm font-semibold text-paper">
            Y
          </span>
          <span className="hidden font-serif text-base font-semibold tracking-tight sm:inline">
            Year-in-Review Analyst
          </span>
        </Link>

        <div className="flex items-center gap-1 overflow-x-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={[
                  "inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition",
                  active
                    ? "bg-ink text-paper"
                    : "text-muted hover:bg-stone-200/70 hover:text-ink",
                ].join(" ")}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </div>
      </div>
    </nav>
  );
}
