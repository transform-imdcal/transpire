import type { Metadata } from "next";
import { LearningMediaConsole } from "./learning-media-console";

export const metadata: Metadata = {
  title: "Learning Center | TRANSPIRE Administration",
};

export default function LearningMediaPage() {
  return <LearningMediaConsole />;
}
