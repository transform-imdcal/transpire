import styles from "./completion-ribbon.module.css";

/** A ribbon across the top-right corner, shown once the project behind an idea closes as a success. */
export function CompletionRibbon() {
  return <div className={styles.corner} role="img" aria-label="Completed: the project closed as a success"><span className={styles.ribbon} aria-hidden="true">COMPLETED</span></div>;
}
