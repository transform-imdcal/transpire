import type { Metadata } from "next";
import { IdeaSummary } from "./summary/idea-summary";

export const metadata: Metadata = {
  title: "Idea | TRANSPIRE",
  description: "An idea, where it is in its journey, and what happens next.",
};

/** The one page for an idea. /ideas/{id}/summary renders the same page for older links. */
export default async function IdeaPage({ params }: { params: Promise<{ ideaId: string }> }) {
  const { ideaId } = await params;
  return <IdeaSummary ideaId={ideaId} />;
}
