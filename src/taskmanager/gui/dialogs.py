"""Modal dialogs drawn in the app's own theme.

Tk's messagebox draws a native Windows dialog that ignores the palette, which
looks wrong against the dark theme. These are ordinary Toplevels with the title
bar removed, so they follow whichever theme is in use.
"""

from __future__ import annotations

import tkinter as tk
from typing import Optional

from . import animate
from . import theme as t
from .widgets import Card, PillButton


class ConfirmDialog(tk.Toplevel):
    """A themed yes/no box. Use the `confirm()` helper rather than this."""

    WIDTH = 400

    def __init__(self, parent, title: str, message: str,
                 confirm_label: str = "Delete",
                 cancel_label: Optional[str] = "Cancel",
                 danger: bool = True):
        super().__init__(parent, bg=t.C.BORDER_STRONG)
        self.result = False

        self.overrideredirect(True)   # no native title bar, so we can theme it
        self.transient(parent)
        self.resizable(False, False)

        # The 1px outer background shows through as a hairline border.
        self._pad = 20
        card = Card(self, radius=t.RADIUS, padx=22, pady=self._pad,
                    page=t.C.BORDER_STRONG)
        card.pack(fill="both", expand=True, padx=1, pady=1)
        self._card = card

        fonts = t.Fonts()
        tk.Label(card.body, text=title, font=fonts.body_bold, bg=card.fill,
                 fg=t.C.TEXT, anchor="w").pack(fill="x")
        tk.Label(card.body, text=message, font=fonts.small, bg=card.fill,
                 fg=t.C.TEXT_MUTED, anchor="w", justify="left",
                 wraplength=self.WIDTH - 60).pack(fill="x", pady=(8, 0))

        buttons = tk.Frame(card.body, bg=card.fill)
        buttons.pack(fill="x", pady=(20, 0))
        PillButton(buttons, confirm_label, fonts.small_bold,
                   command=self._accept,
                   fill=t.C.DANGER if danger else t.C.ACCENT,
                   fg=t.C.ON_DANGER if danger else t.C.ON_ACCENT,
                   hover=t.C.DANGER if danger else t.C.ACCENT_HOVER,
                   page=card.fill, height=33).pack(side="right")
        if cancel_label:  # a single-button alert leaves this out
            PillButton(buttons, cancel_label, fonts.small_bold,
                       command=self._cancel, fill=t.C.CARD_SOFT,
                       fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER,
                       page=card.fill, height=33).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _e: self._cancel())
        self.bind("<Return>", lambda _e: self._accept())
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        self._place_over(parent)
        self.update_idletasks()

        # A borderless window can otherwise sit *behind* its parent, which for
        # a modal dialog looks like the app has frozen: clicks go nowhere and
        # nothing is on screen to explain why.
        self.lift()
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.0)
        self.grab_set()      # modal: clicks outside are ignored
        self.focus_force()   # overrideredirect windows don't take focus alone
        animate.start(self, "fade", 140,
                      lambda p: self.attributes("-alpha", p))

    def _place_over(self, parent):
        """Centre on the parent window, or the screen if it isn't mapped."""
        self.update_idletasks()
        width = self.WIDTH
        # Measure the content itself: the Card sizes its canvas from a
        # <Configure> that hasn't fired yet, so the Toplevel's own request is
        # not trustworthy this early.
        height = self._card.body.winfo_reqheight() + 2 * self._pad + 2
        try:
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            if pw <= 1:
                raise ValueError
        except (tk.TclError, ValueError):
            px, py = 0, 0
            pw, ph = self.winfo_screenwidth(), self.winfo_screenheight()
        x = px + (pw - width) // 2
        y = py + (ph - height) // 3     # a third down looks better than centred
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")

    def _accept(self):
        self.result = True
        self._close()

    def _cancel(self):
        self.result = False
        self._close()

    def _close(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass

        def gone():
            try:
                self.destroy()
            except tk.TclError:
                pass

        animate.start(self, "fade", 110,
                      lambda p: self.attributes("-alpha", 1.0 - p), gone)


def confirm(parent, title: str, message: str, confirm_label: str = "Delete",
            cancel_label: str = "Cancel", danger: bool = True) -> bool:
    """Show a themed confirmation and wait. True if the user confirmed."""
    dialog = ConfirmDialog(parent, title, message, confirm_label, cancel_label,
                           danger)
    parent.wait_window(dialog)
    return bool(dialog.result)


def alert(parent, title: str, message: str, button: str = "Close") -> None:
    """A themed one-button message, for when there is nothing to decide."""
    dialog = ConfirmDialog(parent, title, message, confirm_label=button,
                           cancel_label=None, danger=False)
    parent.wait_window(dialog)
