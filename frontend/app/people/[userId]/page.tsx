import type { Metadata } from "next";
import { PublicProfile } from "./public-profile";

export const metadata: Metadata = {
  title: "Profile | TRANSPIRE",
  description: "A colleague's TRANSPIRE profile: who they are and what they've contributed.",
};

export default async function PersonPage({ params }: { params: Promise<{ userId: string }> }) {
  const { userId } = await params;
  return <PublicProfile userId={userId} />;
}
