import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { guideBySlug } from "@/lib/learn/guides";
import { GuideView } from "./guide-view";

type Props = { params: Promise<{ slug: string }>; searchParams: Promise<{ play?: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const guide = guideBySlug((await params).slug);
  return { title: `${guide?.title ?? "Guide"} | Learning Center | TRANSPIRE`, description: guide?.summary };
}

export default async function GuidePage({ params, searchParams }: Props) {
  const [{ slug }, { play }] = await Promise.all([params, searchParams]);
  if (!guideBySlug(slug)) notFound();
  return <GuideView slug={slug} autoPlay={play === "1"} />;
}
