import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Guided Demo · Year-in-Review",
};

export default function DemoLayout({ children }: { children: React.ReactNode }) {
  return <>{children}</>;
}
