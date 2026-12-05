import { useEffect, useRef, type RefObject } from 'react';

export function useDialog(
  open: boolean,
  panel: RefObject<HTMLElement | null>,
  close: () => void,
  busy: boolean,
  returnFocus?: RefObject<HTMLElement | null>,
) {
  const current = useRef({ close, busy });
  current.current = { close, busy };
  useEffect(() => {
    if (!open || !panel.current) return;
    const previous = returnFocus?.current ?? (document.activeElement as HTMLElement | null);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    if (!panel.current.contains(document.activeElement)) panel.current.focus();
    function keydown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        if (!current.current.busy) current.current.close();
      }
      if (event.key !== 'Tab') return;
      event.stopPropagation();
      const controls = Array.from(
        panel.current?.querySelectorAll<HTMLElement>(
          'button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, a[href], [tabindex="0"]',
        ) ?? [],
      ).filter((element) => element.tabIndex >= 0 && element.getClientRects().length);
      const first = controls[0];
      const last = controls.at(-1);
      if (!first) {
        event.preventDefault();
      } else if (
        event.shiftKey &&
        (document.activeElement === first ||
          document.activeElement === panel.current ||
          !panel.current?.contains(document.activeElement))
      ) {
        event.preventDefault();
        last?.focus();
      } else if (
        !event.shiftKey &&
        (document.activeElement === last || !panel.current?.contains(document.activeElement))
      ) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener('keydown', keydown, true);
    return () => {
      document.removeEventListener('keydown', keydown, true);
      document.body.style.overflow = overflow;
      if (previous?.isConnected) previous.focus();
    };
  }, [open, panel, returnFocus]);
}
