"""UI theme + small shared style constants for the CustomTkinter dashboard."""

from __future__ import annotations

import customtkinter as ctk

# Brand-ish palette (GCC blue/teal).
ACCENT = "#1f6f8b"
ACCENT_HOVER = "#15596f"
OK_GREEN = "#2e7d32"
WARN_AMBER = "#b26a00"
DANGER_RED = "#b3261e"

# Priority → colour for badges.
PRIORITY_COLORS = {
    "HIGH": "#2e7d32",
    "RECOMMENDED": "#1f6f8b",
    "REVIEW": "#b26a00",
    "IGNORE": "#7a7a7a",
}

FONT_FAMILY = "Segoe UI"


def init_appearance() -> None:
    ctk.set_appearance_mode("System")
    ctk.set_default_color_theme("blue")


def h1(master, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(master, text=text, font=(FONT_FAMILY, 22, "bold"))


def h2(master, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(master, text=text, font=(FONT_FAMILY, 15, "bold"))


def muted(master, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(master, text=text, font=(FONT_FAMILY, 12), text_color="gray")
