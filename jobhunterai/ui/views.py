"""Dashboard views for the CustomTkinter shell.

Each view is a CTkFrame built with (parent, app, container):
  * ``app``       — JobHunterApp (navigation + run_async + set_status),
  * ``container`` — DI container (services).

Reads run on the UI thread (cheap, WAL-safe). Mutations (apply / status / cover
/ discovery) are dispatched to the single Worker via ``app.run_async`` and the
view refreshes when the future completes.
"""

from __future__ import annotations

import json
import logging
import os
import webbrowser
from tkinter import messagebox
from urllib.parse import quote

import customtkinter as ctk

from jobhunterai.ui import theme

logger = logging.getLogger(__name__)


def _open_url(url: str) -> None:
    if url:
        webbrowser.open(url)


def _open_path(path: str) -> None:
    try:
        os.startfile(path)  # noqa: S606 — Windows file open
    except Exception:
        logger.exception("Could not open %s", path)


# ===========================================================================
# Base
# ===========================================================================
class BaseView(ctk.CTkFrame):
    title = "View"

    def __init__(self, parent, app, container) -> None:
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.container = container
        self.db = container.db
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 6))
        theme.h1(header, self.title).pack(side="left")
        self._header = header
        self.build()

    def build(self) -> None:  # override
        ...


# ===========================================================================
# Review Jobs
# ===========================================================================
class JobsView(BaseView):
    title = "Review Jobs"

    STATUSES = ["FOUND", "SAVED", "APPLIED", "INTERVIEW", "REJECTED", "OFFER", "ARCHIVED",
                "DUPLICATE"]
    LEGEND = ("Status: FOUND = just discovered · SAVED = shortlisted · APPLIED = you applied · "
              "INTERVIEW = interviewing · REJECTED = not moving forward · OFFER = got an offer · "
              "ARCHIVED = hidden/not pursuing · DUPLICATE = same role from another source")
    _MAX_CARDS = 120

    def build(self) -> None:
        ctk.CTkButton(self._header, text="Refresh", width=80,
                      command=self._hard_refresh).pack(side="right")
        ctk.CTkButton(self._header, text="+ Add Job", width=90,
                      command=self._add_dialog).pack(side="right", padx=8)

        filt = ctk.CTkFrame(self, fg_color="transparent")
        filt.grid(row=1, column=0, sticky="w", padx=24, pady=(58, 0))
        self._search = ctk.CTkEntry(filt, width=190, placeholder_text="search title or #id")
        self._search.pack(side="left", padx=(0, 8))
        self._search.bind("<KeyRelease>", lambda _e: self._render())
        self._min = ctk.CTkOptionMenu(filt, width=80, values=["All", "70+", "80+", "90+"],
                                      command=lambda _=None: self._render())
        self._min.set("All"); self._min.pack(side="left", padx=4)
        self._country = ctk.CTkOptionMenu(filt, width=110,
                                          values=["All countries", "SA", "AE", "QA", "Other"],
                                          command=lambda _=None: self._render())
        self._country.set("All countries"); self._country.pack(side="left", padx=4)
        self._statusf = ctk.CTkOptionMenu(filt, width=120, values=["All status", *self.STATUSES],
                                          command=lambda _=None: self._render())
        self._statusf.set("All status"); self._statusf.pack(side="left", padx=4)

        theme.muted(self, self.LEGEND).grid(row=2, column=0, sticky="w", padx=24, pady=(6, 0))
        self._count = theme.muted(self, "")
        self._count.grid(row=2, column=0, sticky="e", padx=24, pady=(6, 0))

        self._list = ctk.CTkScrollableFrame(self, label_text="")
        self._list.grid(row=3, column=0, sticky="nsew", padx=24, pady=(6, 20))
        self._list.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=0)
        self.grid_rowconfigure(3, weight=1)
        self._cache: list | None = None
        self._rendered = False

    # -- caching: load once; re-render from cache on filter; reload on refresh/status --
    def on_show(self) -> None:
        if self._cache is None:
            self._cache = self._load()
        if not self._rendered:
            self._render()
            self._rendered = True

    def on_event(self, event) -> None:
        if event.type.value == "status" and "Discovery finished" in event.message:
            self._hard_refresh()

    def _load(self) -> list:
        return [dict(r) for r in self.db.query(
            "SELECT j.id, j.title, j.company, j.location, j.url, j.contact_email, j.dedup_key, "
            "j.source_name, m.score, m.priority, m.confidence, COALESCE(a.status,'FOUND') status "
            "FROM jobs j JOIN match_results m ON m.job_id=j.id "
            "LEFT JOIN applications a ON a.job_id=j.id ORDER BY m.score DESC")]

    def _hard_refresh(self) -> None:
        self._cache = self._load()
        self._render()
        self._rendered = True

    def _render(self) -> None:
        from collections import OrderedDict

        from jobhunterai.domain.locations import infer_country
        for w in self._list.winfo_children():
            w.destroy()
        rows = self._cache or []
        min_score = {"All": 0, "70+": 70, "80+": 80, "90+": 90}[self._min.get()]
        csel = self._country.get()
        ssel = self._statusf.get()
        q = self._search.get().strip().lower().lstrip("#")

        def keep(r) -> bool:
            if r["score"] < min_score:
                return False
            if ssel != "All status" and r["status"] != ssel:
                return False
            cc = infer_country(r["location"])
            if csel in ("SA", "AE", "QA") and cc != csel:
                return False
            if csel == "Other" and cc in ("SA", "AE", "QA"):
                return False
            if q and q not in (r["title"] or "").lower() and q != str(r["id"]):
                return False
            return True

        groups: "OrderedDict[str, list]" = OrderedDict()
        for r in rows:
            if keep(r):
                groups.setdefault(r["dedup_key"] or f"url:{r['url']}", []).append(r)

        if not groups:
            theme.muted(self._list, "No jobs match. Adjust filters, or run Find Jobs.").grid(
                row=0, column=0, sticky="w", padx=10, pady=10)
            self._count.configure(text="")
            return
        shown = list(groups.values())[: self._MAX_CARDS]
        self._count.configure(text=f"{len(groups)} match(es)"
                              + (f", showing {self._MAX_CARDS}" if len(groups) > self._MAX_CARDS else ""))
        for i, group in enumerate(shown):
            best = dict(group[0])
            best["_others"] = sorted({g["source_name"] for g in group[1:] if g["source_name"]})
            self._job_card(i, best)

    def _job_card(self, i: int, r: dict) -> None:
        card = ctk.CTkFrame(self._list)
        card.grid(row=i, column=0, sticky="ew", pady=5, padx=4)
        card.grid_columnconfigure(1, weight=1)

        color = theme.PRIORITY_COLORS.get(r["priority"], "#7a7a7a")
        badge = ctk.CTkLabel(card, text=f" {r['score']} ", fg_color=color, corner_radius=8,
                             text_color="white", font=(theme.FONT_FAMILY, 16, "bold"), width=52)
        badge.grid(row=0, column=0, rowspan=2, padx=12, pady=12)

        ctk.CTkLabel(card, text=f"#{r['id']}   {r['title']}", anchor="w",
                     font=(theme.FONT_FAMILY, 14, "bold")).grid(
            row=0, column=1, sticky="w", padx=4, pady=(10, 0))
        sub = f"{r['company'] or '?'}  ·  {r['location'] or '?'}  ·  {r['priority']} / {r['confidence']}"
        if r.get("contact_email"):
            sub += f"   ✉ {r['contact_email']}"
        if r.get("_others"):
            sub += f"   (also via: {', '.join(r['_others'])})"
        theme.muted(card, sub).grid(row=1, column=1, sticky="w", padx=4, pady=(0, 10))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=0, column=2, rowspan=2, padx=10)
        status = ctk.CTkOptionMenu(
            actions, width=120, values=self.STATUSES,
            command=lambda v, jid=r["id"]: self._set_status(jid, v))
        status.set(r["status"])
        status.pack(side="left", padx=4)
        ctk.CTkButton(actions, text="Cover Letter", width=110,
                      command=lambda jid=r["id"]: self._cover(jid)).pack(side="left", padx=4)
        ctk.CTkButton(actions, text="Details", width=80,
                      command=lambda jid=r["id"]: open_detail(self.app, self.container, jid)
                      ).pack(side="left", padx=4)
        ctk.CTkButton(actions, text="Open", width=70, fg_color="transparent",
                      border_width=1, command=lambda u=r["url"]: _open_url(u)).pack(side="left", padx=4)
        if r.get("contact_email"):
            email = r["contact_email"]
            subject = quote(f"Application: {r['title']}")
            ctk.CTkButton(actions, text="✉ Email", width=80,
                          command=lambda e=email, s=subject: _open_url(f"mailto:{e}?subject={s}")
                          ).pack(side="left", padx=4)

    def _set_status(self, job_id: int, status: str) -> None:
        self.app.set_status(f"Updating job {job_id} → {status}…")
        self.app.run_async(
            self.container.tracking_service.set_status, lambda f: self._after_write(f, "Status updated"),
            job_id, status,
        )

    def _cover(self, job_id: int) -> None:
        self.app.set_status(f"Generating cover letter for job {job_id}…")

        def done(fut):
            try:
                res = fut.result()
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("Cover letter", f"Failed: {exc}")
                return
            self.app.set_status(f"Cover letter ready: {os.path.basename(res['pdf_path'])}")
            if messagebox.askyesno("Cover letter generated",
                                   f"Saved to:\n{res['pdf_path']}\n\nOpen the PDF now?"):
                _open_path(res["pdf_path"])

        self.app.run_async(self.container.cover_letter_service.generate, done, job_id)

    def _add_dialog(self) -> None:
        win = ctk.CTkToplevel(self.app)
        win.title("Add a job manually")
        win.geometry("560x560")
        win.grab_set()
        ctk.CTkLabel(win, text="Paste a job you found (e.g. on LinkedIn/Bayt)",
                     font=(theme.FONT_FAMILY, 15, "bold")).pack(anchor="w", padx=16, pady=(14, 6))

        fields = {}
        for key, label in [("title", "Title"), ("company", "Company"),
                           ("location", "Location"), ("url", "URL (optional)")]:
            row = ctk.CTkFrame(win, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=3)
            ctk.CTkLabel(row, text=label, width=90, anchor="w").pack(side="left")
            e = ctk.CTkEntry(row, width=400)
            e.pack(side="left", fill="x", expand=True)
            fields[key] = e

        ctk.CTkLabel(win, text="Job description", anchor="w").pack(anchor="w", padx=16, pady=(8, 2))
        jd = ctk.CTkTextbox(win, height=240)
        jd.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        def submit():
            desc = jd.get("1.0", "end").strip()
            title = fields["title"].get().strip()
            if not (title or desc):
                messagebox.showinfo("Add job", "Enter at least a title or a description.")
                return

            def done(fut):
                try:
                    job_id, result = fut.result()
                except Exception as exc:  # noqa: BLE001
                    messagebox.showerror("Add job", str(exc))
                    return
                self.app.set_status(f"Added job {job_id}: {result.score}/{result.priority.value}")
                win.destroy()
                self._hard_refresh()
                messagebox.showinfo("Job added",
                                    f"Scored {result.score}/100 ({result.priority.value}).\n"
                                    f"Use Cover Letter / Details on it in the list.")

            self.app.run_async(
                self.container.discovery_service.add_manual_job, done,
                title=title or None, description=desc,
                company=fields["company"].get().strip() or None,
                location=fields["location"].get().strip() or None,
                url=fields["url"].get().strip() or None,
            )

        ctk.CTkButton(win, text="Add & Score", command=submit).pack(pady=(0, 14))

    def _after_write(self, fut, msg: str) -> None:
        try:
            fut.result()
            self.app.set_status(msg)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Error", str(exc))
        self._hard_refresh()


# ===========================================================================
# Find Jobs (discovery)
# ===========================================================================
class SearchView(BaseView):
    title = "Find Jobs"

    def build(self) -> None:
        self._run_btn = ctk.CTkButton(self._header, text="▶  Search selected", width=160,
                                       command=self._run)
        self._run_btn.pack(side="right")
        theme.muted(self, "Tick the sources to search, then Search. Company boards are unlimited; "
                          "API sources show what's left of your free monthly quota.").grid(
            row=0, column=0, sticky="w", padx=24, pady=(60, 0))

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=24, pady=(8, 20))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        self._sources_box = ctk.CTkScrollableFrame(body, label_text="Sources", width=300)
        self._sources_box.grid(row=0, column=0, sticky="nsw", padx=(0, 12))
        self._log = ctk.CTkTextbox(body, font=("Consolas", 12))
        self._log.grid(row=0, column=1, sticky="nsew")
        self._log.insert("end", "Ready. Pick sources and hit Search.\n"
                                "Failures per source are isolated; you'll get a summary here.\n")
        self._log.configure(state="disabled")
        self._vars: dict[str, ctk.BooleanVar] = {}

    def on_show(self) -> None:
        from jobhunterai.infra import usage
        for w in self._sources_box.winfo_children():
            w.destroy()
        self._vars.clear()
        snap = usage.snapshot()
        active = self.container.config_service.get_active_profile()
        sources = self.container.source_repo.list_enabled()
        if active:
            ctk.CTkLabel(self._sources_box, text=f"Profile: {active['name']}",
                         font=(theme.FONT_FAMILY, 12, "bold")).pack(anchor="w", pady=(2, 6))
        for s in sources:
            limit = usage.KNOWN_LIMITS.get(s.name)
            if limit is not None:
                used = snap.get(s.name, 0)
                tag = f"  ({max(0, limit - used)}/{limit} left)"
            else:
                tag = "  (unlimited)"
            var = ctk.BooleanVar(value=True)
            ctk.CTkCheckBox(self._sources_box, text=f"{s.name}{tag}", variable=var).pack(
                anchor="w", pady=3)
            self._vars[s.name] = var
        if not sources:
            theme.muted(self._sources_box, "No enabled sources.\nEnable some in Manage Config.").pack(
                anchor="w")

    def on_event(self, event) -> None:
        if event.type.value in ("log", "status"):
            self._append(event.message)

    def _append(self, text: str) -> None:
        self._log.configure(state="normal")
        self._log.insert("end", text + "\n")
        self._log.see("end")
        self._log.configure(state="disabled")

    def _run(self) -> None:
        chosen = {name for name, var in self._vars.items() if var.get()}
        if not chosen:
            messagebox.showinfo("Find Jobs", "Tick at least one source.")
            return
        self._run_btn.configure(state="disabled", text="Searching…")
        self._append(f"\n=== Searching: {', '.join(sorted(chosen))} ===")

        def done(fut):
            self._run_btn.configure(state="normal", text="▶  Search selected")
            try:
                summary = fut.result()
                d = summary.as_dict()
                self._append(f"=== Done — {d['jobs_found_new']} new, {d['jobs_matched']} matched, "
                             f"{d['high_priority']} high-priority ===")
                self.on_show()  # refresh usage counters
                self.app.select_view("jobs")
            except Exception as exc:  # noqa: BLE001
                self._append(f"!!! Error: {exc}")
                messagebox.showerror("Discovery", str(exc))

        self.app.run_async(self.container.discovery_service.run_now, done, only=chosen)


# ===========================================================================
# Recruiter Call search
# ===========================================================================
class RecruiterView(BaseView):
    title = "Recruiter Call"

    def build(self) -> None:
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=0, column=0, sticky="e", padx=24, pady=(64, 0))
        self._entry = ctk.CTkEntry(row, width=320, placeholder_text="company / role / keyword")
        self._entry.pack(side="left", padx=6)
        self._entry.bind("<Return>", lambda _e: self._search())
        ctk.CTkButton(row, text="Search", width=90, command=self._search).pack(side="left")

        self._results = ctk.CTkScrollableFrame(self)
        self._results.grid(row=1, column=0, sticky="nsew", padx=24, pady=(10, 20))
        self._results.grid_columnconfigure(0, weight=1)

    def _search(self) -> None:
        for w in self._results.winfo_children():
            w.destroy()
        q = self._entry.get().strip()
        if not q:
            return
        hits = self.container.recruiter_service.search(q)
        if not hits:
            theme.muted(self._results, "No matches.").grid(row=0, column=0, sticky="w", padx=10, pady=10)
            return
        for i, h in enumerate(hits):
            card = ctk.CTkFrame(self._results)
            card.grid(row=i, column=0, sticky="ew", pady=4, padx=4)
            card.grid_columnconfigure(0, weight=1)
            score = h["score"] if h["score"] is not None else "—"
            ctk.CTkLabel(card, text=h["title"], anchor="w",
                         font=(theme.FONT_FAMILY, 13, "bold")).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 0))
            theme.muted(card, f"{h['company'] or '?'} · {h['location'] or '?'} · "
                              f"score {score} · status {h['status'] or 'FOUND'} · notes {h['note_count']}").grid(
                row=1, column=0, sticky="w", padx=10, pady=(0, 8))
            ctk.CTkButton(card, text="Details", width=90,
                          command=lambda jid=h["id"]: open_detail(self.app, self.container, jid)).grid(
                row=0, column=1, rowspan=2, padx=10)


# ===========================================================================
# Manage Config
# ===========================================================================
class ConfigView(BaseView):
    title = "Manage Config"

    def build(self) -> None:
        body = ctk.CTkFrame(self)
        body.grid(row=1, column=0, sticky="nsew", padx=24, pady=(6, 20))
        body.grid_columnconfigure(0, weight=1)

        self._summary = theme.muted(body, "")
        self._summary.grid(row=0, column=0, sticky="w", padx=16, pady=16)

        files = [
            ("Skills", self.container.config.skills_path),
            ("Sources", self.container.config.sources_path),
            ("Search Profiles", self.container.config.profiles_path),
            ("Answers", self.container.config.answers_path),
        ]
        grid = ctk.CTkFrame(body, fg_color="transparent")
        grid.grid(row=1, column=0, sticky="w", padx=16)
        for i, (label, path) in enumerate(files):
            ctk.CTkButton(grid, text=f"Open {label} CSV", width=200,
                          command=lambda p=path: _open_path(str(p))).grid(
                row=i // 2, column=i % 2, padx=8, pady=6, sticky="w")

        actions = ctk.CTkFrame(body, fg_color="transparent")
        actions.grid(row=2, column=0, sticky="w", padx=16, pady=(16, 4))
        ctk.CTkButton(actions, text="Reload config", command=self._reload).pack(side="left", padx=(0, 8))
        ctk.CTkButton(actions, text="Onboard from CV", command=self._onboard).pack(side="left", padx=8)
        ctk.CTkButton(actions, text="Set up Telegram alerts",
                      command=self._telegram).pack(side="left", padx=8)
        ctk.CTkButton(actions, text="Open data folder", fg_color="transparent", border_width=1,
                      command=lambda: _open_path(str(self.container.config.data_dir))).pack(
            side="left", padx=8)
        theme.muted(body, "Tip: enable/disable job sources by editing Sources CSV (Enabled = Yes/No), "
                          "then Reload. API keys live in api_keys.csv.").grid(
            row=3, column=0, sticky="w", padx=16, pady=(4, 16))

    def on_show(self) -> None:
        self._refresh_summary()

    def _refresh_summary(self) -> None:
        c = {
            "skills": self.db.query_one("SELECT COUNT(*) n FROM skills")["n"],
            "sources": self.db.query_one("SELECT COUNT(*) n FROM sources WHERE enabled=1")["n"],
            "profiles": self.db.query_one("SELECT COUNT(*) n FROM search_profiles")["n"],
        }
        active = self.container.config_service.get_active_profile()
        self._summary.configure(
            text=f"Active profile: {active['name'] if active else '(none)'}   |   "
                 f"{c['skills']} skills · {c['sources']} enabled sources · {c['profiles']} profiles\n"
                 f"Edit the CSV files (Excel/PyCharm/Notepad), then click Reload.")

    def _reload(self) -> None:
        try:
            counts = self.container.config_service.sync_all()
            self.container.profile_service.invalidate_cache()
            self._refresh_summary()
            messagebox.showinfo("Config reloaded", f"Synced: {counts}")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Config error", str(exc))

    def _onboard(self) -> None:
        data = self.container.onboarding_service.analyze()
        if not data["cv_files"]:
            messagebox.showinfo("Onboard from CV", "No CV found. Put your CV in data/cv/ first.")
            return
        missing = data["missing"]
        if not missing:
            messagebox.showinfo("Onboard from CV", "Your skills already cover the CV. ✔")
            return
        if messagebox.askyesno("Onboard from CV",
                               f"Found {len(missing)} skill(s) in your CV not in your inventory:\n\n"
                               f"{', '.join(missing)}\n\nAdd them to skills.csv?"):
            n = self.container.onboarding_service.apply(missing)
            self._refresh_summary()
            messagebox.showinfo("Onboard from CV", f"Added {n} skill(s).")

    def _telegram(self) -> None:
        chats = self.container.notification_service.get_chat_ids()
        if not chats:
            messagebox.showinfo("Telegram", "No chats yet. Message your bot on Telegram "
                                            "(send any text), then click this again.")
            return
        from jobhunterai.infra import notify_config
        cfg = notify_config.load(self.container.config)
        cfg["telegram_chat_ids"] = ",".join(str(c["chat_id"]) for c in chats)
        notify_config.save(self.container.config, cfg)
        messagebox.showinfo("Telegram", f"Saved {len(chats)} chat(s). Alerts are on.")


# ===========================================================================
# Coming-soon placeholders
# ===========================================================================
class ComingSoonView(BaseView):
    message = "Coming soon."

    def build(self) -> None:
        box = ctk.CTkFrame(self)
        box.grid(row=1, column=0, sticky="nsew", padx=24, pady=(6, 20))
        ctk.CTkLabel(box, text=self.message, font=(theme.FONT_FAMILY, 15)).pack(
            expand=True, padx=30, pady=30)


class InterviewView(BaseView):
    title = "Interview Prep"

    def build(self) -> None:
        self._search = ctk.CTkEntry(self._header, width=150, placeholder_text="search / #id")
        self._search.pack(side="left")
        self._search.bind("<KeyRelease>", lambda _e: self._filter())
        self._job_menu = ctk.CTkOptionMenu(self._header, values=["(no jobs)"], width=300)
        self._job_menu.pack(side="left", padx=8)
        ctk.CTkButton(self._header, text="Generate Prep", width=130,
                      command=self._generate).pack(side="left", padx=8)

        self._out = ctk.CTkScrollableFrame(self)
        self._out.grid(row=1, column=0, sticky="nsew", padx=24, pady=(6, 20))
        self._out.grid_columnconfigure(0, weight=1)
        self._all_jobs: dict[str, int] = {}

    def on_show(self) -> None:
        rows = self.db.query(
            "SELECT j.id, j.title, j.company, m.score FROM jobs j "
            "JOIN match_results m ON m.job_id=j.id ORDER BY m.score DESC"
        )
        self._all_jobs = {f"#{r['id']} — {r['title']} ({r['company'] or '?'}) · {r['score']}": r["id"]
                          for r in rows}
        self._filter()

    def _filter(self) -> None:
        q = self._search.get().strip().lower().lstrip("#")
        items = [lbl for lbl, jid in self._all_jobs.items()
                 if not q or q in lbl.lower() or q == str(jid)]
        values = items[:50] or ["(no match — run Find Jobs first)"]
        self._job_menu.configure(values=values)
        self._job_menu.set(values[0])

    def _generate(self) -> None:
        job_id = self._all_jobs.get(self._job_menu.get())
        if job_id is None:
            q = self._search.get().strip().lstrip("#")
            if q.isdigit() and int(q) in self._all_jobs.values():
                job_id = int(q)
        if job_id is None:
            messagebox.showinfo("Interview Prep", "No job selected. Run discovery first.")
            return
        self.app.set_status("Generating interview prep…")

        def done(fut):
            try:
                result = fut.result()
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("Interview Prep", str(exc))
                return
            self._render(result["prep"])
            self.app.set_status(f"Prep saved: {os.path.basename(result['path'])}")
            if messagebox.askyesno("Interview prep generated",
                                   f"Study sheet saved to:\n{result['path']}\n\nOpen it now?"):
                _open_path(result["path"])

        self.app.run_async(self.container.interview_prep_service.generate, done, job_id)

    def _render(self, prep) -> None:
        for w in self._out.winfo_children():
            w.destroy()
        r = 0

        def section(label, items):
            nonlocal r
            ctk.CTkLabel(self._out, text=label, font=(theme.FONT_FAMILY, 14, "bold")).grid(
                row=r, column=0, sticky="w", padx=8, pady=(12, 2)); r += 1
            for it in items or ["(none)"]:
                ctk.CTkLabel(self._out, text=f"  • {it}", wraplength=820, justify="left").grid(
                    row=r, column=0, sticky="w", padx=8); r += 1

        section("Likely topics", prep.topics)
        section("Likely questions", prep.questions)
        section("Your strengths", prep.strengths)
        section("Knowledge gaps", prep.gaps)
        section("Preparation recommendations", prep.recommendations)


class ReportsView(BaseView):
    title = "Reports & CV Gap"

    def build(self) -> None:
        ctk.CTkButton(self._header, text="Full Report (Excel)", width=150,
                      command=lambda: self._generate("full")).pack(side="right", padx=6)
        ctk.CTkButton(self._header, text="CV Gap Analysis", width=140,
                      command=lambda: self._generate("cv-gap")).pack(side="right")

        self._out = ctk.CTkScrollableFrame(self)
        self._out.grid(row=1, column=0, sticky="nsew", padx=24, pady=(6, 20))
        self._out.grid_columnconfigure(0, weight=1)
        theme.muted(self._out, "Generate a report to see the most-requested skills, "
                               "certifications and tools — and your gaps.").grid(
            row=0, column=0, sticky="w", padx=8, pady=8)

    def _generate(self, kind: str) -> None:
        self.app.set_status("Generating report…")
        fn = (self.container.reporting_service.generate_full_report if kind == "full"
              else self.container.reporting_service.generate_cv_gap_report)

        def done(fut):
            try:
                result = fut.result()
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("Report", str(exc))
                return
            self._render(result["report"])
            self.app.set_status(f"Report saved: {os.path.basename(result['path'])}")
            if messagebox.askyesno("Report generated",
                                   f"Saved to:\n{result['path']}\n\nOpen it now?"):
                _open_path(result["path"])

        self.app.run_async(fn, done)

    def _render(self, report) -> None:
        for w in self._out.winfo_children():
            w.destroy()
        r = 0

        def section(label, rows):
            nonlocal r
            ctk.CTkLabel(self._out, text=label, font=(theme.FONT_FAMILY, 14, "bold")).grid(
                row=r, column=0, sticky="w", padx=8, pady=(12, 2)); r += 1
            if not rows:
                theme.muted(self._out, "  (none yet)").grid(row=r, column=0, sticky="w", padx=8); r += 1
                return
            for dr in rows[:10]:
                theme.muted(self._out, f"  • {dr.term}  —  demand {dr.demand_count}, "
                                       f"missing {dr.missing_count}").grid(
                    row=r, column=0, sticky="w", padx=8); r += 1

        section("Most-requested skills", report.most_requested_skills)
        section("Most-requested certifications", report.most_requested_certifications)
        section("Most-requested tools", report.most_requested_tools)
        section("Your most-frequent gaps", report.most_missing_skills)

        ctk.CTkLabel(self._out, text="Suggested CV improvements",
                     font=(theme.FONT_FAMILY, 14, "bold")).grid(
            row=r, column=0, sticky="w", padx=8, pady=(12, 2)); r += 1
        for s in report.suggestions:
            ctk.CTkLabel(self._out, text=f"  • {s}", wraplength=820, justify="left").grid(
                row=r, column=0, sticky="w", padx=8); r += 1


# ===========================================================================
# Shared detail window
# ===========================================================================
def open_detail(app, container, job_id: int) -> None:
    d = container.recruiter_service.detail(job_id)
    if not d:
        messagebox.showinfo("Details", "Job not found.")
        return
    win = ctk.CTkToplevel(app)
    win.title(f"Job {job_id} — details")
    win.geometry("640x680")
    win.grab_set()

    job, match, appn = d["job"], d.get("match"), d.get("application")
    frame = ctk.CTkScrollableFrame(win)
    frame.pack(fill="both", expand=True, padx=14, pady=14)

    theme.h2(frame, job["title"]).pack(anchor="w")
    theme.muted(frame, f"{job['company'] or '?'} · {job['location'] or '?'}").pack(anchor="w")
    links = ctk.CTkFrame(frame, fg_color="transparent")
    links.pack(anchor="w", pady=6)
    ctk.CTkButton(links, text="Open job link", width=140,
                  command=lambda: _open_url(job["url"])).pack(side="left", padx=(0, 8))
    if job.get("contact_email"):
        em = job["contact_email"]
        subj = quote(f"Application: {job['title']}")
        theme.muted(frame, f"Recruiter email: {em}").pack(anchor="w")
        ctk.CTkButton(links, text="✉ Email recruiter", width=150,
                      command=lambda: _open_url(f"mailto:{em}?subject={subj}")).pack(side="left")

    # Salary (market estimate) — informational only, fetched lazily + cached.
    salary_lbl = theme.muted(frame, "Salary: checking market rate…")
    salary_lbl.pack(anchor="w")

    def _show_salary(fut):
        try:
            band = fut.result()
        except Exception:
            band = None
        if band:
            salary_lbl.configure(text=f"Salary (market est.): {band.summary()}")
        else:
            salary_lbl.configure(text="Salary: no market estimate available")

    app.run_async(container.salary_service.estimate, _show_salary,
                  job["title"], job.get("location"))

    if match:
        theme.h2(frame, f"Match {match['score']}/100 · {match['priority']} · {match['confidence']}").pack(
            anchor="w", pady=(12, 2))
        for label in ("strengths", "weaknesses", "missing_skills", "recommendations"):
            items = json.loads(match[label] or "[]")
            if items:
                ctk.CTkLabel(frame, text=label.replace("_", " ").title() + ":",
                             font=(theme.FONT_FAMILY, 12, "bold")).pack(anchor="w", pady=(8, 0))
                for it in items:
                    theme.muted(frame, f"  • {it}").pack(anchor="w")

    status_txt = appn.status if appn else "FOUND"
    theme.h2(frame, f"Status: {status_txt}").pack(anchor="w", pady=(12, 2))

    # Notes timeline
    theme.h2(frame, "Notes").pack(anchor="w", pady=(12, 2))
    for n in d.get("notes", []):
        who = f" — {n['author']}" if n.get("author") else ""
        theme.muted(frame, f"[{n['created_at'][:16]}] ({n['kind']}){who}: {n['body']}").pack(anchor="w")

    entry = ctk.CTkEntry(frame, width=420, placeholder_text="Add a note (e.g. recruiter call)…")
    entry.pack(anchor="w", pady=(8, 4))
    kind = ctk.CTkOptionMenu(frame, values=["GENERAL", "RECRUITER_CALL", "EMAIL", "INTERVIEW"], width=160)
    kind.pack(anchor="w")

    def add_note():
        text = entry.get().strip()
        if not text:
            return
        app.run_async(container.tracking_service.add_note,
                      lambda f: (win.destroy(), open_detail(app, container, job_id)),
                      job_id, text, kind=kind.get())

    ctk.CTkButton(frame, text="Add note", width=120, command=add_note).pack(anchor="w", pady=6)


class DashboardView(BaseView):
    title = "Dashboard"

    def build(self) -> None:
        self._status = ctk.CTkFrame(self)
        self._status.grid(row=1, column=0, sticky="new", padx=24, pady=(6, 10))
        self._status.grid_columnconfigure((0, 1, 2), weight=1)

        steps = ctk.CTkFrame(self, fg_color="transparent")
        steps.grid(row=2, column=0, sticky="new", padx=24)
        guide = (
            "How it works:\n"
            "  1.  Find Jobs — tick your sources and search (no manual job hunting).\n"
            "  2.  Review Jobs — sorted by match score; ✉ shows recruiter emails, links to apply.\n"
            "  3.  Cover Letter — one click generates a tailored DOCX/PDF for a job.\n"
            "  4.  Apply on the link/email, then set the job's status to track it.\n"
            "  5.  Recruiter Call — instant search when a recruiter phones about a role.\n"
            "  •   You'll get a Telegram alert automatically when new strong matches appear."
        )
        ctk.CTkLabel(steps, text=guide, justify="left", font=(theme.FONT_FAMILY, 13)).pack(
            anchor="w")

        quick = ctk.CTkFrame(self, fg_color="transparent")
        quick.grid(row=3, column=0, sticky="sw", padx=24, pady=20)
        ctk.CTkButton(quick, text="▶  Find Jobs", width=140,
                      command=lambda: self.app.select_view("search")).pack(side="left", padx=(0, 10))
        ctk.CTkButton(quick, text="Review Jobs", width=140, fg_color="transparent", border_width=1,
                      command=lambda: self.app.select_view("jobs")).pack(side="left", padx=10)
        self.grid_rowconfigure(3, weight=1)

    def on_show(self) -> None:
        for w in self._status.winfo_children():
            w.destroy()
        total = self.db.query_one("SELECT COUNT(*) n FROM jobs")["n"]
        strong = self.db.query_one("SELECT COUNT(*) n FROM match_results WHERE score>=85")["n"]
        applied = self.db.query_one("SELECT COUNT(*) n FROM applications WHERE status='APPLIED'")["n"]
        active = self.container.config_service.get_active_profile()
        try:
            from jobhunterai.infra import notify_config
            ncfg = notify_config.load(self.container.config)
            notif = "on" if ncfg.get("telegram_chat_ids") else "set up in Manage Config"
        except Exception:
            notif = "off"

        def tile(col, label, value):
            f = ctk.CTkFrame(self._status)
            f.grid(row=0, column=col, sticky="ew", padx=6, pady=10)
            ctk.CTkLabel(f, text=str(value), font=(theme.FONT_FAMILY, 22, "bold")).pack(pady=(10, 0))
            theme.muted(f, label).pack(pady=(0, 10))

        tile(0, "jobs found", total)
        tile(1, "strong matches (≥85)", strong)
        tile(2, "applied", applied)
        ctk.CTkLabel(self._status,
                     text=f"Active profile: {active['name'] if active else '(none)'}     "
                          f"•     Telegram alerts: {notif}",
                     font=(theme.FONT_FAMILY, 12)).grid(row=1, column=0, columnspan=3, pady=(0, 10))


# View registry (key, sidebar label, class)
VIEW_SPECS = [
    ("dashboard", "Dashboard", DashboardView),
    ("search", "Find Jobs", SearchView),
    ("jobs", "Review Jobs", JobsView),
    ("recruiter", "Recruiter Call", RecruiterView),
    ("reports", "Reports & CV Gap", ReportsView),
    ("interview", "Interview Prep", InterviewView),
    ("config", "Manage Config", ConfigView),
]
