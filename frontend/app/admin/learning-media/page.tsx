import type { Metadata } from "next";
import { LearningMediaConsole } from "./learning-media-console";

export const metadata: Metadata = {
  title: "Learning media | TRANSPIRE",
};

export default function LearningMediaPage() {
  return <LearningMediaConsole />;
}
