"""NotificationService — alert a list of Telegram users and/or emails.

Channels:
  * Telegram — Bot API sendMessage to each chat_id (free, instant).
  * Email    — SMTP (e.g. Gmail with an App Password) to a recipient list.

Config comes from data/notifications.csv (git-ignored). Each channel is
independent and failure-isolated — a broken channel never breaks discovery.
"""

from __future__ import annotations

import json
import logging
import smtplib
import urllib.error
import urllib.request
from email.mime.text import MIMEText

from jobhunterai.infra import notify_config
from jobhunterai.settings import AppConfig

logger = logging.getLogger(__name__)


class NotificationService:
    def __init__(self, config: AppConfig) -> None:
        self._config = config

    def _cfg(self) -> dict[str, str]:
        return notify_config.load(self._config)

    @staticmethod
    def _truthy(v: str | None) -> bool:
        return (v or "").strip().lower() in {"yes", "y", "true", "1", "on"}

    # -- public -------------------------------------------------------------
    def is_enabled(self) -> bool:
        return self._truthy(self._cfg().get("enabled"))

    def min_score(self) -> int:
        try:
            return int(self._cfg().get("min_score", "85"))
        except ValueError:
            return 85

    def notify(self, subject: str, body: str) -> dict:
        """Send to all configured channels. Returns per-channel result."""
        cfg = self._cfg()
        result = {"telegram": None, "email": None}
        if not self._truthy(cfg.get("enabled")):
            return result
        text = f"{subject}\n\n{body}"

        token = cfg.get("telegram_bot_token")
        chat_ids = [c.strip() for c in (cfg.get("telegram_chat_ids") or "").split(",") if c.strip()]
        if token and chat_ids:
            result["telegram"] = self._send_telegram(token, chat_ids, text)

        if self._truthy(cfg.get("email_enabled")):
            result["email"] = self._send_email(cfg, subject, body)
        return result

    # -- telegram -----------------------------------------------------------
    @staticmethod
    def _send_telegram(token: str, chat_ids: list[str], text: str) -> str:
        ok = 0
        for chat_id in chat_ids:
            try:
                payload = json.dumps({"chat_id": chat_id, "text": text,
                                      "disable_web_page_preview": True}).encode()
                req = urllib.request.Request(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    data=payload, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    if r.status == 200:
                        ok += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("Telegram send to %s failed: %s", chat_id, exc)
        return f"sent to {ok}/{len(chat_ids)} chats"

    def get_chat_ids(self) -> list[dict]:
        """Discover chat IDs of users who have messaged the bot (getUpdates)."""
        token = self._cfg().get("telegram_bot_token")
        if not token:
            return []
        try:
            with urllib.request.urlopen(
                f"https://api.telegram.org/bot{token}/getUpdates", timeout=15) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
        except (urllib.error.URLError, ValueError) as exc:
            logger.warning("getUpdates failed: %s", exc)
            return []
        seen, out = set(), []
        for upd in data.get("result", []):
            chat = (upd.get("message") or upd.get("channel_post") or {}).get("chat", {})
            cid = chat.get("id")
            if cid and cid not in seen:
                seen.add(cid)
                out.append({"chat_id": cid, "name": chat.get("first_name") or chat.get("title"),
                            "username": chat.get("username")})
        return out

    # -- email --------------------------------------------------------------
    @staticmethod
    def _send_email(cfg: dict, subject: str, body: str) -> str:
        host = cfg.get("smtp_host", "smtp.gmail.com")
        port = int(cfg.get("smtp_port", "587"))
        user = cfg.get("smtp_user", "")
        password = cfg.get("smtp_password", "")
        recipients = [e.strip() for e in (cfg.get("email_to") or "").split(",") if e.strip()]
        if not (user and password and recipients):
            return "email not fully configured"
        try:
            msg = MIMEText(body, _charset="utf-8")
            msg["Subject"] = subject
            msg["From"] = user
            msg["To"] = ", ".join(recipients)
            with smtplib.SMTP(host, port, timeout=20) as s:
                s.starttls()
                s.login(user, password)
                s.sendmail(user, recipients, msg.as_string())
            return f"emailed {len(recipients)} recipient(s)"
        except Exception as exc:  # noqa: BLE001
            logger.warning("Email send failed: %s", exc)
            return f"email failed: {exc}"
