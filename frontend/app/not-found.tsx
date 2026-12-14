import type { Metadata } from "next";
import { WorkspaceNotFound } from "@/components/app/workspace-not-found";

export const metadata: Metadata = { title: "Page not found | TRANSPIRE" };

export default function NotFound() {
  return <WorkspaceNotFound />;
}
