import type { Metadata } from "next";
import { LearningHub } from "./learning-hub";

export const metadata: Metadata = {
  title: "Learning Center | TRANSPIRE",
  description: "Short guides to using TRANSPIRE.",
};

export default function LearningCenterPage() {
  return <LearningHub />;
}
