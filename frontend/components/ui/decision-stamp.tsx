"use client";

import { useId } from "react";
import styles from "./decision-stamp.module.css";

export type Decision = "approved" | "rejected";
type Props = { decision: Decision; decidedAt: string | null | undefined; decidedBy?: string | null };

const SERIF = 'Georgia, "Times New Roman", Times, serif';

/**
 * The review outcome as a simple rubber stamp: a round seal with the word struck across it.
 * Green for approved, red for rejected. Light ink grain so it reads as stamped, not drawn.
 */
export function DecisionStamp({ decision, decidedAt, decidedBy }: Props) {
  const id = useId().replace(/[^a-zA-Z0-9]/g, "");
  const word = decision === "approved" ? "APPROVED" : "REJECTED";
  const date = decidedAt
    ? new Date(decidedAt).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" }).toUpperCase()
    : "";
  const label = `${decision === "approved" ? "Approved" : "Rejected"}${date ? ` on ${date}` : ""}${decidedBy ? ` by ${decidedBy}` : ""}`;

  return <svg className={styles.stamp} data-decision={decision} viewBox="0 0 200 200" role="img" aria-label={label}>
    <defs>
      <path id={`${id}top`} d="M28 100A72 72 0 0 1 172 100" />
      <path id={`${id}bottom`} d="M21 100A79 79 0 0 0 179 100" />
      <filter id={`${id}ink`} x="-5%" y="-5%" width="110%" height="110%">
        <feTurbulence type="fractalNoise" baseFrequency="1.1" numOctaves="2" seed="9" result="noise" />
        <feColorMatrix in="noise" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -1 1.45" result="speckle" />
        <feComposite in="SourceGraphic" in2="speckle" operator="in" />
      </filter>
    </defs>
    <g filter={`url(#${id}ink)`} fill="currentColor" stroke="currentColor">
      <circle cx="100" cy="100" r="95" fill="none" strokeWidth="4" />
      <circle cx="100" cy="100" r="88" fill="none" strokeWidth="1.2" />
      <text fontFamily={SERIF} fontSize="13" fontWeight="700" letterSpacing="5" stroke="none">
        <textPath href={`#${id}top`} startOffset="50%" textAnchor="middle">TRANSPIRE</textPath>
      </text>
      {date ? <text fontFamily={SERIF} fontSize="12" fontWeight="700" letterSpacing="2.5" stroke="none">
        <textPath href={`#${id}bottom`} startOffset="50%" textAnchor="middle">{date}</textPath>
      </text> : null}
      <rect x="8" y="79" width="184" height="42" rx="3" fill="none" strokeWidth="3.5" />
      <text x="100" y="108.5" textAnchor="middle" fontFamily={SERIF} fontSize="23.5" fontWeight="700" letterSpacing="2.4" stroke="none">{word}</text>
    </g>
  </svg>;
}
