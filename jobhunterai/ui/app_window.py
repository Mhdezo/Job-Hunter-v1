"""JobHunterApp — the CustomTkinter dashboard shell.

Responsibilities:
  * a left navigation sidebar that swaps content views,
  * a thread-safe bridge from the EventBus (publishes on the Worker thread) onto
    the Tk main loop via a queue polled with ``after()``,
  * a ``run_async`` helper that dispatches long work to the single Worker and
    marshals completion back to the UI thread,
  * a bottom status bar showing the latest log/status line.

Views live in ``ui.views`` and receive this app (for navigation + async) and the
DI container (for services). The UI never blocks the main thread.
"""

from __future__ import annotations

import logging
import queue
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any

import customtkinter as ctk

from jobhunterai.core.container import Container
from jobhunterai.core.events import Event
from jobhunterai.ui import theme
from jobhunterai.ui import views as views_mod

logger = logging.getLogger(__name__)


class JobHunterApp(ctk.CTk):
    def __init__(self, container: Container) -> None:
        super().__init__()
        self.container = container
        self.title("JobHunterAI — Personal ATS (KSA · UAE · Qatar)")
        self.geometry("1180x740")
        self.minsize(960, 600)

        self._event_queue: queue.Queue[Event] = queue.Queue()
        self._unsubscribe = container.event_bus.subscribe(self._event_queue.put)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_content()
        self._build_statusbar()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(150, self._poll_events)
        self.select_view("dashboard")

    # -- layout -------------------------------------------------------------
    def _build_sidebar(self) -> None:
        bar = ctk.CTkFrame(self, width=210, corner_radius=0)
        bar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        bar.grid_rowconfigure(99, weight=1)

        ctk.CTkLabel(bar, text="JobHunterAI", font=(theme.FONT_FAMILY, 20, "bold")).grid(
            row=0, column=0, padx=20, pady=(22, 4), sticky="w")
        theme.muted(bar, "KSA → UAE → Qatar").grid(row=1, column=0, padx=20, pady=(0, 16), sticky="w")

        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        for i, (key, label, _cls) in enumerate(views_mod.VIEW_SPECS, start=2):
            btn = ctk.CTkButton(
                bar, text=label, anchor="w", height=38, corner_radius=8,
                fg_color="transparent", text_color=("gray10", "gray90"),
                hover_color=("gray80", "gray25"),
                command=lambda k=key: self.select_view(k),
            )
            btn.grid(row=i, column=0, padx=12, pady=3, sticky="ew")
            self._nav_buttons[key] = btn

        ctk.CTkLabel(bar, text="", ).grid(row=99, column=0)
        self._appearance = ctk.CTkOptionMenu(
            bar, values=["System", "Light", "Dark"],
            command=ctk.set_appearance_mode, width=170)
        self._appearance.grid(row=100, column=0, padx=20, pady=16)

    def _build_content(self) -> None:
        self._content = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        self._content.grid(row=0, column=1, sticky="nsew", padx=0, pady=0)
        self._content.grid_rowconfigure(0, weight=1)
        self._content.grid_columnconfigure(0, weight=1)

        self._views: dict[str, Any] = {}
        for key, _label, cls in views_mod.VIEW_SPECS:
            view = cls(self._content, self, self.container)
            view.grid(row=0, column=0, sticky="nsew")
            self._views[key] = view

    def _build_statusbar(self) -> None:
        bar = ctk.CTkFrame(self, height=30, corner_radius=0)
        bar.grid(row=1, column=1, sticky="ew")
        self._status_var = ctk.StringVar(value="Ready.")
        ctk.CTkLabel(bar, textvariable=self._status_var, anchor="w",
                     font=(theme.FONT_FAMILY, 11)).pack(side="left", padx=14)

    # -- navigation ---------------------------------------------------------
    def select_view(self, key: str) -> None:
        view = self._views.get(key)
        if view is None:
            return
        view.tkraise()
        for k, btn in self._nav_buttons.items():
            btn.configure(fg_color=(theme.ACCENT if k == key else "transparent"))
        if hasattr(view, "on_show"):
            try:
                view.on_show()
            except Exception:
                logger.exception("on_show failed for view %s", key)

    # -- async + events -----------------------------------------------------
    def run_async(self, fn: Callable[..., Any], on_done: Callable[[Future], None] | None = None,
                  *args: Any, **kwargs: Any) -> Future:
        """Run fn on the Worker thread; marshal on_done back to the UI thread."""
        future = self.container.worker.submit(fn, *args, **kwargs)
        if on_done is not None:
            future.add_done_callback(lambda f: self.after(0, on_done, f))
        return future

    def set_status(self, text: str) -> None:
        self._status_var.set(text)

    def _poll_events(self) -> None:
        try:
            while True:
                event = self._event_queue.get_nowait()
                self._status_var.set(event.message)
                for view in self._views.values():
                    if hasattr(view, "on_event"):
                        try:
                            view.on_event(event)
                        except Exception:
                            logger.exception("on_event failed")
        except queue.Empty:
            pass
        self.after(150, self._poll_events)

    # -- lifecycle ----------------------------------------------------------
    def _on_close(self) -> None:
        try:
            self._unsubscribe()
        except Exception:
            pass
        self.destroy()


def run_app(container: Container) -> None:
    theme.init_appearance()
    app = JobHunterApp(container)
    app.mainloop()
