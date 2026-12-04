"use client";

import { X } from "lucide-react";
import styles from "./owner-picker.module.css";

type Person = { user_id: string; display_name: string };

/** One or more owners: chosen people as removable chips, plus a list to add another. */
export function OwnerPicker({ people, value, onChange, disabled = false, label }: { people: Person[]; value: string[]; onChange: (ids: string[]) => void; disabled?: boolean; label: string }) {
  const name = (id: string) => people.find((person) => person.user_id === id)?.display_name ?? "Former team member";
  const remaining = people.filter((person) => !value.includes(person.user_id));
  return <div className={styles.picker} role="group" aria-label={label}>
    {value.map((id) => <span key={id} className={styles.chip}>
      {name(id)}
      {disabled ? null : <button type="button" aria-label={`Remove ${name(id)}`} onClick={() => onChange(value.filter((item) => item !== id))}><X size={12} aria-hidden="true" /></button>}
    </span>)}
    {!disabled && remaining.length ? <select className={styles.add} value="" aria-label={value.length ? `Add another owner to ${label}` : `Choose an owner for ${label}`} onChange={(event) => { if (event.target.value) onChange([...value, event.target.value]); }}>
      <option value="">{value.length ? "+ Add owner" : "Choose owner"}</option>
      {remaining.map((person) => <option key={person.user_id} value={person.user_id}>{person.display_name}</option>)}
    </select> : null}
    {!value.length && (disabled || !remaining.length) ? <span className={styles.none}>Unassigned</span> : null}
  </div>;
}
