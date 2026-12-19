import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Next-Year Plan · Year-in-Review",
};

export default function PlanLayout({ children }: { children: React.ReactNode }) {
  return <>{children}</>;
}
