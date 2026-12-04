"use client";

import { Moon, Sun } from "lucide-react";
import { useId } from "react";
import { setTheme, useTheme } from "@/lib/theme";
import styles from "./theme-toggle.module.css";

/**
 * The landing page's sun/moon radio switch, inside the app. `corner` pins it to the top-right of
 * the window on desktop; `inline` sits in the phone top bar.
 */
export function ThemeToggle({ placement = "inline" }: { placement?: "corner" | "inline" }) {
  const theme = useTheme();
  const name = `theme-${useId()}`;
  return <fieldset className={styles.toggle} data-selected-theme={theme} data-placement={placement}>
    <legend className={styles.srOnly}>Colour theme</legend>
    <span className={styles.indicator} aria-hidden="true" />
    <label className={styles.option} title="Light mode">
      <input type="radio" name={name} value="light" checked={theme === "light"} onChange={() => setTheme("light")} aria-label="Use light mode" />
      <Sun size={15} strokeWidth={2} aria-hidden="true" />
    </label>
    <label className={styles.option} title="Dark mode">
      <input type="radio" name={name} value="dark" checked={theme === "dark"} onChange={() => setTheme("dark")} aria-label="Use dark mode" />
      <Moon size={14} strokeWidth={2} aria-hidden="true" />
    </label>
  </fieldset>;
}
