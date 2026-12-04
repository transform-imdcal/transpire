import type { Metadata } from "next";
import { IdeaTabs } from "./idea-tabs";

export const metadata: Metadata = {
  title: "Idea | TRANSPIRE",
  description: "An idea's whole journey in one place: the idea, approval, charter and delivery.",
};

/** Sample of the tabbed idea page, alongside the current one at /ideas/{id}. */
export default async function IdeaTabsPage({ params }: { params: Promise<{ ideaId: string }> }) {
  const { ideaId } = await params;
  return <IdeaTabs ideaId={ideaId} />;
}
