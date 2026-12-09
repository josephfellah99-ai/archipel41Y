import { MoreHorizontal } from "lucide-react";
import { ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

/** Une action secondaire rangée dans le menu « Plus ». Rien n'est retiré : l'action reste à un clic de plus. */
export type PlusItem = {
  label: string;
  onSelect: () => void;
  icon?: ReactNode;
  danger?: boolean;
  disabled?: boolean;
  /** raccourci clavier conservé, affiché pour mémoire */
  hint?: string;
};

/**
 * Menu « Plus » réutilisable (1.10, lot 3) — motif ARIA « menu button » :
 *  - bouton : aria-haspopup="menu", aria-expanded ; Entrée, Espace ou flèche bas ouvrent sur la première action,
 *    flèche haut sur la dernière ;
 *  - menu : flèches haut/bas (en boucle), Début/Fin, lettre initiale, Entrée/Espace pour choisir ; Échap ferme et rend
 *    le focus au bouton ; Tab ferme ; un clic en dehors ferme ;
 *  - focus toujours visible (anneau), position fixe calculée sous le bouton (jamais coupé par une fenêtre défilante).
 */
export function MenuPlus({ items, label = "Plus", className = "", testId }: { items: (PlusItem | false | null | undefined)[]; label?: string; className?: string; testId?: string }) {
  const list = items.filter(Boolean) as PlusItem[];
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [pos, setPos] = useState<{ top: number; left: number; up: boolean } | null>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const id = useRef(`plus-${Math.random().toString(36).slice(2, 9)}`).current;

  const enabled = list.map((x, i) => (x.disabled ? -1 : i)).filter((i) => i >= 0);
  const close = (focusButton = true) => { setOpen(false); if (focusButton) btn.current?.focus(); };
  const show = (where: "first" | "last") => { setActive(where === "first" ? enabled[0] ?? 0 : enabled[enabled.length - 1] ?? 0); setOpen(true); };

  useLayoutEffect(() => {
    if (!open || !btn.current) return;
    const place = () => {
      const r = btn.current!.getBoundingClientRect();
      const h = menu.current?.offsetHeight || 0;
      const w = menu.current?.offsetWidth || 220;
      const up = r.bottom + h + 8 > window.innerHeight && r.top > h + 8;
      setPos({ top: up ? r.top - h - 4 : r.bottom + 4, left: Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8)), up });
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => { window.removeEventListener("resize", place); window.removeEventListener("scroll", place, true); };
  }, [open]);
  useEffect(() => { if (open) refs.current[active]?.focus(); }, [open, active, pos]);
  useEffect(() => {
    if (!open) return;
    const outside = (e: MouseEvent) => { if (!menu.current?.contains(e.target as Node) && !btn.current?.contains(e.target as Node)) close(false); };
    document.addEventListener("mousedown", outside);
    return () => document.removeEventListener("mousedown", outside);
  }, [open]);

  if (!list.length) return null;
  const move = (delta: number) => {
    const k = enabled.indexOf(active);
    setActive(enabled[(k + delta + enabled.length) % enabled.length]);
  };
  const onMenuKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); move(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
    else if (e.key === "Home") { e.preventDefault(); setActive(enabled[0]); }
    else if (e.key === "End") { e.preventDefault(); setActive(enabled[enabled.length - 1]); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === "Tab") { close(false); }
    else if (e.key.length === 1 && /\S/.test(e.key)) {
      const k = enabled.indexOf(active);
      const order = [...enabled.slice(k + 1), ...enabled.slice(0, k + 1)];
      const hit = order.find((i) => list[i].label.toLowerCase().startsWith(e.key.toLowerCase()));
      if (hit !== undefined) setActive(hit);
    }
  };
  const choose = (it: PlusItem) => { if (it.disabled) return; close(); it.onSelect(); };
  return (
    <>
      <button ref={btn} type="button" className={`btn-ghost border border-line focus-visible:ring-2 focus-visible:ring-forest ${className}`} aria-haspopup="menu" aria-expanded={open}
        aria-controls={open ? id : undefined} data-menu-plus data-testid={testId}
        onClick={() => (open ? close(false) : show("first"))}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); show("first"); }
          else if (e.key === "ArrowUp") { e.preventDefault(); show("last"); }
        }}>
        <MoreHorizontal size={15} aria-hidden="true" /> {label}
      </button>
      {open && createPortal(
        <div ref={menu} id={id} role="menu" aria-label={`${label} : autres actions`} onKeyDown={onMenuKey} onMouseDown={(e) => e.stopPropagation()}
          className="fixed z-[80] min-w-[220px] max-w-[320px] rounded-lg border border-line bg-surface shadow-soft py-1"
          style={{ top: pos?.top ?? -9999, left: pos?.left ?? -9999 }}>
          {list.map((it, i) => (
            <button key={it.label} ref={(el) => { refs.current[i] = el; }} type="button" role="menuitem" tabIndex={i === active ? 0 : -1}
              aria-disabled={it.disabled || undefined}
              className={`w-full text-left px-3 py-2 text-sm flex items-center gap-2 outline-none focus-visible:bg-sunken focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-forest hover:bg-sunken
                ${it.danger ? "text-danger border-t border-line mt-1" : ""} ${it.disabled ? "opacity-50 cursor-not-allowed" : ""}`}
              onMouseEnter={() => !it.disabled && setActive(i)} onClick={() => choose(it)}>
              {it.icon}<span className="flex-1">{it.label}</span>{it.hint && <kbd className="text-mini text-muted">{it.hint}</kbd>}
            </button>))}
        </div>, document.body)}
    </>
  );
}
