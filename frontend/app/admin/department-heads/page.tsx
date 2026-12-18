import type { Metadata } from "next";
import { DepartmentHeadsConsole } from "./department-heads-console";

export const metadata: Metadata = {
  title: "Department heads | TRANSPIRE Administration",
  description: "Who heads each department, by site, country or the whole group.",
};

export default function Page() {
  return <DepartmentHeadsConsole />;
}
