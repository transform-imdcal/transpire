"use client";

import { Check, ChevronDown, Search } from "lucide-react";
import { KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import controls from "./ui-controls.module.css";
import styles from "./multi-select-field.module.css";

export type MultiSelectOption = { value: string; label: string; description?: string };

type Props = {
  id: string;
  label: string;
  values: string[];
  options: MultiSelectOption[];
  onChange: (values: string[]) => void;
  placeholder?: string;
  searchPlaceholder?: string;
  emptyMessage?: string;
  disabled?: boolean;
  invalid?: boolean;
};

/** A dropdown that keeps several values: search, tick as many as needed, select all or clear. */
export function MultiSelectField({ id, label, values, options, onChange, placeholder = "Select values", searchPlaceholder = "Search", emptyMessage = "Nothing matches this search.", disabled = false, invalid = false }: Props) {
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const chosen = new Set(values);
  const selected = options.filter((option) => chosen.has(option.value));
  // Values no longer offered (a site renamed or retired) still count, so say so instead of hiding them.
  const unknown = values.filter((value) => !options.some((option) => option.value === value)).length;
  const visible = useMemo(() => {
    const term = query.trim().toLocaleLowerCase();
    return term ? options.filter((option) => `${option.label} ${option.description ?? ""}`.toLocaleLowerCase().includes(term)) : options;
  }, [options, query]);

  const close = () => { setOpen(false); setQuery(""); };

  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) close(); };
    const escape = (event: globalThis.KeyboardEvent) => { if (event.key === "Escape") { event.stopPropagation(); close(); trigger.current?.focus(); } };
    document.addEventListener("pointerdown", outside);
    window.addEventListener("keydown", escape, true);
    window.setTimeout(() => searchInput.current?.focus(), 0);
    return () => { document.removeEventListener("pointerdown", outside); window.removeEventListener("keydown", escape, true); };
  }, [open]);

  const toggle = (value: string) => onChange(chosen.has(value) ? values.filter((item) => item !== value) : [...values, value]);
  const visibleValues = visible.map((option) => option.value);
  const allVisibleChosen = visibleValues.length > 0 && visibleValues.every((value) => chosen.has(value));
  const toggleVisible = () => onChange(allVisibleChosen ? values.filter((value) => !visibleValues.includes(value)) : [...values, ...visibleValues.filter((value) => !chosen.has(value))]);

  const focusOption = (index: number) => root.current?.querySelectorAll<HTMLButtonElement>("[role='option']")[index]?.focus();
  const moveFocus = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const last = visible.length - 1;
    focusOption(event.key === "Home" ? 0 : event.key === "End" ? last : event.key === "ArrowDown" ? Math.min(index + 1, last) : Math.max(index - 1, 0));
  };

  const summary = selected.length === 0 ? (unknown ? `${unknown} value${unknown === 1 ? "" : "s"} no longer available` : placeholder)
    : selected.length <= 2 ? selected.map((option) => option.label).join(", ")
    : `${selected.slice(0, 2).map((option) => option.label).join(", ")} +${selected.length - 2} more`;
  const hint = options.length === 0 ? "No options set up yet" : `${values.length} of ${options.length} selected`;

  return <div className={controls.searchableSelect} ref={root}>
    <label id={`${id}-label`} htmlFor={id}>{label}</label>
    <button ref={trigger} id={id} className={`${controls.selectTrigger} ${styles.trigger}`} type="button" aria-haspopup="listbox" aria-expanded={open} data-invalid={invalid || undefined} aria-labelledby={`${id}-label ${id}-value`} disabled={disabled || options.length === 0} onClick={() => setOpen((current) => !current)} onKeyDown={(event) => { if (["ArrowDown", "ArrowUp"].includes(event.key)) { event.preventDefault(); setOpen(true); } }}>
      <span id={`${id}-value`}><strong data-empty={selected.length === 0}>{summary}</strong><small>{hint}</small></span>
      <ChevronDown aria-hidden="true" size={17} />
    </button>
    <div className={controls.searchableMenu} data-open={open}>
      {options.length > 6 ? <div className={controls.optionSearch}><Search aria-hidden="true" size={15} /><input ref={searchInput} type="search" aria-label={searchPlaceholder} aria-controls={`${id}-options`} value={query} placeholder={searchPlaceholder} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => { if (event.key === "ArrowDown" && visible.length) { event.preventDefault(); focusOption(0); } }} /></div> : null}
      {visible.length ? <div className={styles.bulk}>
        <button type="button" tabIndex={open ? 0 : -1} onClick={toggleVisible}>{allVisibleChosen ? (query ? "Clear matches" : "Clear all") : (query ? "Select matches" : "Select all")}</button>
        {values.length && !allVisibleChosen ? <button type="button" tabIndex={open ? 0 : -1} onClick={() => onChange([])}>Clear</button> : null}
      </div> : null}
      <div id={`${id}-options`} className={`${controls.searchableOptions} ${styles.options}`} role="listbox" aria-multiselectable="true" aria-labelledby={`${id}-label`}>
        {visible.map((option, index) => {
          const on = chosen.has(option.value);
          return <button key={option.value} type="button" role="option" aria-selected={on} tabIndex={open ? 0 : -1} onKeyDown={(event) => moveFocus(event, index)} onClick={() => toggle(option.value)}>
            <span className={styles.box} data-on={on} aria-hidden="true">{on ? <Check size={13} strokeWidth={3} /> : null}</span>
            <span><strong>{option.label}</strong>{option.description ? <small>{option.description}</small> : null}</span>
          </button>;
        })}
        {!visible.length ? <p>{emptyMessage}</p> : null}
      </div>
    </div>
  </div>;
}
