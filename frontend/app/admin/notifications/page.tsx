import type { Metadata } from "next";
import { NotificationsConsole } from "./notifications-console";

export const metadata: Metadata = {
  title: "Notifications | TRANSPIRE Administration",
  description: "Choose which emails go out, their wording, reminder timing and notification rules.",
};

export default function Page() {
  return <NotificationsConsole />;
}
