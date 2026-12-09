import type { Metadata } from "next";
import { CharterDefaultsConsole } from "./charter-defaults-console";

export const metadata: Metadata = {
  title: "Charter defaults | TRANSPIRE Administration",
  description: "Choose who facilitates Kaizens by default, for each site.",
};

export default function Page() {
  return <CharterDefaultsConsole />;
}
