"use client";

import { useId } from "react";
import styles from "./decision-stamp.module.css";

export type Decision = "approved" | "rejected";
type Props = { decision: Decision; decidedAt: string | null | undefined; decidedBy?: string | null; stage?: string | null; organisation?: string | null };

/**
 * The review outcome as a seal in one ink: two rings, the organisation's name (or TRANSPIRE when the
 * name is too long to sit on the ring) around the top, the
 * date around the bottom, and the TRANSPIRE T (with its rising arrow) above the verdict.
 * Green for approved, red for not approved, tilted with light ink texture like a rubber stamp.
 */
export function DecisionStamp({ decision, decidedAt, decidedBy, stage, organisation }: Props) {
  const id = useId().replace(/[^a-zA-Z0-9]/g, "");
  const approved = decision === "approved";
  const word = approved ? "APPROVED" : "NOT APPROVED";
  const date = decidedAt
    ? new Date(decidedAt).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" }).toUpperCase()
    : "";
  // Short text only, so it never runs off the ring; the stage stays in the accessible label.
  const name = organisation?.trim().toUpperCase() ?? "";
  const ring = name && name.length <= 16 ? name : "TRANSPIRE";
  const label = `${approved ? "Approved" : "Not approved"}${stage ? ` at ${stage}` : ""}${date ? ` on ${date}` : ""}${decidedBy ? ` by ${decidedBy}` : ""}`;

  return <svg className={styles.stamp} data-decision={decision} viewBox="0 0 200 200" role="img" aria-label={label}>
    <title>{label}</title>
    <defs>
      <path id={`${id}top`} d="M32 100A68 68 0 0 1 168 100" />
      <path id={`${id}bottom`} d="M26 100A74 74 0 0 0 174 100" />
      {/* Light, uneven ink: a few specks where the rubber didn't take, like a real stamp. */}
      <filter id={`${id}ink`} x="-5%" y="-5%" width="110%" height="110%">
        <feTurbulence type="fractalNoise" baseFrequency="1.4" numOctaves="2" seed="7" result="noise" />
        <feColorMatrix in="noise" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -.9 1.55" result="speckle" />
        <feComposite in="SourceGraphic" in2="speckle" operator="in" />
      </filter>
    </defs>
    <g filter={`url(#${id}ink)`}>
    <g fill="none" stroke="currentColor">
      <circle cx="100" cy="100" r="94" strokeWidth="4" />
      <circle cx="100" cy="100" r="84" strokeWidth="1.5" />
    </g>
    <g fill="currentColor">
      <text className={styles.text} fontSize="13" fontWeight="600" letterSpacing="4">
        <textPath href={`#${id}top`} startOffset="50%" textAnchor="middle">{ring}</textPath>
      </text>
      {date ? <text className={styles.text} fontSize="12" fontWeight="600" letterSpacing="2">
        <textPath href={`#${id}bottom`} startOffset="50%" textAnchor="middle">{date}</textPath>
      </text> : null}
      {/* The TRANSPIRE T and its rising arrow, drawn in the seal's ink (from the 512px favicon). */}
      <g transform="translate(64 46) scale(.14)">
        <rect x="90" y="90" width="290" height="63" />
        <rect x="190" y="153" width="88" height="265" />
        <path d="M90 372C180 365 235 300 280 245C320 195 360 178 405 180L400 140L452 182L402 224L405 204C365 202 330 220 300 260C252 325 190 378 90 372Z" />
      </g>
      <text className={styles.text} x="100" y="140" textAnchor="middle" fontSize={approved ? 18 : 14.5} fontWeight="700" letterSpacing="2">{word}</text>
    </g>
    </g>
  </svg>;
}

