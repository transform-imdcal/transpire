import type { ReactNode } from "react";
import styles from "./idea-case.module.css";

/**
 * The case an approver reads: what happens today, what will change, and the measured result.
 * Stacked rows with the question on the left are easier to tell apart than two similar
 * paragraphs side by side.
 */
export function IdeaCase({ rows }: { rows: Array<{ label: string; question: string; content: ReactNode }> }) {
  return <dl className={styles.case}>
    {rows.map((row) => <div key={row.label} className={styles.row}>
      <dt><strong>{row.label}</strong><span>{row.question}</span></dt>
      <dd>{row.content}</dd>
    </div>)}
  </dl>;
}
