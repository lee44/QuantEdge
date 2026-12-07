"use client";

import { useQuery } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { api } from "@/lib/api";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { SectionHeading } from "@/components/page-layout";

/** Render performance and notification activity on the Overview page.
 *
 * Returns:
 *   The activity cards.
 */
export function Phase5Activity() {
  const performance = useQuery({ queryKey: ["performance"], queryFn: api.performance });
  const notifications = useQuery({ queryKey: ["notifications"], queryFn: api.notifications });
  return <section className="mt-[13px] grid gap-[13px] lg:grid-cols-2" id="risk">
    <Card><CardHeader><SectionHeading eyebrow="PERFORMANCE" title="Ledger returns" /></CardHeader><CardContent><strong className="text-[30px] text-[#38d6c7]">{performance.data ? `${Number(performance.data.return_percent).toFixed(2)}%` : "—"}</strong><p className="mt-2 text-xs text-[#647587]">Calculated from persisted simulation snapshots.</p></CardContent></Card>
    <Card><CardHeader><SectionHeading eyebrow="NOTIFICATIONS" title="Audit alerts" action={<Bell />} /></CardHeader><CardContent>{notifications.data?.slice(0, 3).map((item) => <p className="m-0 border-t border-[#1d2a38] py-2 text-xs text-[#7f91a5]" key={item.id}>{item.message}</p>)}{!notifications.data?.length && <p className="text-xs text-[#647587]">No notifications yet.</p>}</CardContent></Card>
  </section>;
}
