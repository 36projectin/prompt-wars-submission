import type { Metadata } from "next";
import { DashboardClient } from "@/components/DashboardClient";

export const metadata: Metadata = {
  title: "Dashboard · Year-in-Review",
};

export default function DashboardPage() {
  return <DashboardClient />;
}
