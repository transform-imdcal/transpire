import { redirect } from "next/navigation";
import { tenantPath } from "@/lib/tenant-routing";

/** The workspace address on its own opens the home page (which signs people in first). */
export default async function WorkspaceRoot({ params }: { params: Promise<{ tenantSlug: string }> }) {
  redirect(tenantPath((await params).tenantSlug, "/home"));
}
