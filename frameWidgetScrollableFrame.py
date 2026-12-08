import customtkinter
import logging

from constants import DEFAULT_BG_COLOR, BG_HOVER_BUTTON
from utils import bind_mousewheel_scrolling

logger = logging.getLogger(__name__)


class FrameWidgetScrollableFrame(customtkinter.CTkFrame):
    """Vertically scrollable area: add widgets to self.inner (with grid or pack).

    customtkinter's CTkScrollableFrame is not used: it only binds <MouseWheel> (not the
    <Button-4>/<Button-5> events sent on Linux) and would conflict with the application-wide
    mouse wheel dispatcher of utils.bind_mousewheel_scrolling().
    """

    def __init__(self, master, width, height):
        super().__init__(
            master, width=width, height=height, corner_radius=0,
            fg_color=DEFAULT_BG_COLOR, bg_color=DEFAULT_BG_COLOR
        )
        self.pack_propagate(False)
        self.canvas = customtkinter.CTkCanvas(self, bg=DEFAULT_BG_COLOR, highlightthickness=0)
        self.scrollbar = customtkinter.CTkScrollbar(
            self, orientation="vertical", command=self.canvas.yview,
            fg_color=DEFAULT_BG_COLOR, button_color=BG_HOVER_BUTTON, button_hover_color=BG_HOVER_BUTTON
        )
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.inner = customtkinter.CTkFrame(
            self.canvas, corner_radius=0, fg_color=DEFAULT_BG_COLOR, bg_color=DEFAULT_BG_COLOR
        )
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda _event: self._update_scroll_region())
        bind_mousewheel_scrolling(self, self.canvas)

    def _update_scroll_region(self):
        bbox = self.canvas.bbox("all")
        if bbox is None:
            return
        # never scroll above the top, nor scroll at all if the content fits
        height = max(bbox[3], self.canvas.winfo_height())
        self.canvas.configure(scrollregion=(0, 0, bbox[2], height))

    def scroll_to_top(self):
        self.canvas.yview_moveto(0)

    def scroll_into_view(self, widget):
        """Scroll so that widget (a descendant of self.inner) is visible, e.g. on keyboard focus."""
        try:
            self.update_idletasks()
            top = widget.winfo_rooty() - self.inner.winfo_rooty()
            bottom = top + widget.winfo_height()
            total = self.inner.winfo_height()
            view_height = self.canvas.winfo_height()
            if total <= view_height:
                return
            view_top = self.canvas.canvasy(0)
            margin = 10
            if top < view_top:
                self.canvas.yview_moveto(max(0, top - margin) / total)
            elif bottom > view_top + view_height:
                self.canvas.yview_moveto(min(total - view_height, bottom + margin - view_height) / total)
        except Exception as e:
            logger.debug(f"scroll_into_view failed: {e}")
