"""Dagster resources for settings, file drops, dbt and alerts."""

from __future__ import annotations

import logging
import smtplib
import subprocess
import sys
import time
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path

import httpx
from dagster import ConfigurableResource

from ingestion.config import Settings
from ingestion.loaders.meta import MetaRepository

logger = logging.getLogger(__name__)


def snapshot_files(directory: Path) -> dict[str, int]:
    """Return file names mapped to modification timestamps."""
    directory = Path(directory)
    if not directory.exists():
        return {}
    return {
        path.name: path.stat().st_mtime_ns for path in sorted(directory.iterdir()) if path.is_file()
    }


def changed_files(previous: dict[str, int], current: dict[str, int]) -> list[str]:
    """Return files that are new or whose modification timestamp changed."""
    return sorted(
        name for name, modified_at in current.items() if previous.get(name) != modified_at
    )


class DataHarborResource(ConfigurableResource):
    """Environment-backed settings shared by orchestration assets."""

    tenant: str
    admin_url: str
    ingest_url: str
    transform_url: str
    reader_url: str
    data_dir: str
    incoming_dir: str
    contracts_dir: str
    api_base_url: str
    api_token: str
    api_page_size: int
    api_rate_limit_per_sec: float
    reconciliation_every_runs: int

    def to_settings(self) -> Settings:
        """Build the ingestion settings object for this resource."""
        return Settings(
            tenant=self.tenant,
            admin_url=self.admin_url,
            ingest_url=self.ingest_url,
            transform_url=self.transform_url,
            reader_url=self.reader_url,
            data_dir=Path(self.data_dir),
            incoming_dir=Path(self.incoming_dir),
            contracts_dir=Path(self.contracts_dir),
            api_base_url=self.api_base_url,
            api_token=self.api_token,
            api_page_size=self.api_page_size,
            api_rate_limit_per_sec=self.api_rate_limit_per_sec,
            reconciliation_every_runs=self.reconciliation_every_runs,
        )


class FileDropResource(ConfigurableResource):
    """Drop-folder state shared by the file sensor."""

    incoming_dir: str

    def snapshot(self) -> dict[str, int]:
        """Return the current files and their modification timestamps."""
        return snapshot_files(Path(self.incoming_dir))


@dataclass(frozen=True)
class DbtCommandResult:
    """Outcome of one dbt command."""

    command: list[str]
    returncode: int
    duration_seconds: float
    stdout: str = ""
    stderr: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "command": self.command,
            "returncode": self.returncode,
            "duration_seconds": round(self.duration_seconds, 3),
            "stdout_tail": self.stdout[-2000:],
            "stderr_tail": self.stderr[-2000:],
        }


@dataclass(frozen=True)
class DbtBuildResult:
    """Outcome of deps + create-fact-tables + build."""

    commands: list[DbtCommandResult] = field(default_factory=list)

    @property
    def duration_seconds(self) -> float:
        """Total wall-clock duration across commands."""
        return round(sum(result.duration_seconds for result in self.commands), 3)

    def to_dict(self) -> dict[str, object]:
        return {
            "duration_seconds": self.duration_seconds,
            "commands": [result.to_dict() for result in self.commands],
        }


class DbtCommandError(RuntimeError):
    """Raised when a dbt command exits non-zero."""

    def __init__(self, result: DbtCommandResult) -> None:
        self.result = result
        super().__init__(
            f"{' '.join(result.command)} exited with {result.returncode}: {result.stderr[-1000:]}"
        )


class DbtProjectResource(ConfigurableResource):
    """Run the dbt project in the current Python environment."""

    project_dir: str
    profiles_dir: str

    def _command(self, *args: str) -> list[str]:
        return [
            sys.executable,
            "-m",
            "dbt.cli.main",
            *args,
            "--project-dir",
            self.project_dir,
            "--profiles-dir",
            self.profiles_dir,
        ]

    def _run(self, *args: str) -> DbtCommandResult:
        command = self._command(*args)
        started = time.monotonic()
        completed = subprocess.run(
            command,
            cwd=self.project_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        result = DbtCommandResult(
            command=command,
            returncode=completed.returncode,
            duration_seconds=time.monotonic() - started,
            stdout=completed.stdout,
            stderr=completed.stderr,
        )
        if result.returncode != 0:
            raise DbtCommandError(result)
        return result

    def _packages_installed(self) -> bool:
        packages_dir = Path(self.project_dir) / "dbt_packages"
        return packages_dir.exists() and any(packages_dir.iterdir())

    def build(self) -> DbtBuildResult:
        """Install packages when needed, ensure fact DDL, then build dbt."""
        commands: list[DbtCommandResult] = []
        if not self._packages_installed():
            commands.append(self._run("deps"))
        commands.append(self._run("run-operation", "create_fact_tables"))
        commands.append(self._run("build"))
        return DbtBuildResult(commands=commands)


class AlertResource(ConfigurableResource):
    """Send alerts through configured channels and record every attempt."""

    meta_url: str
    webhook_url: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_to: str = ""

    def send(
        self,
        *,
        run_id: str | None,
        severity: str,
        subject: str,
        body: str,
    ) -> list[str]:
        """Deliver an alert; never raise because a channel or metadata is down."""
        attempts: list[tuple[str, bool, str | None]] = []

        if self.webhook_url:
            attempts.append(self._send_webhook(run_id, severity, subject, body))
        if self.smtp_host and self.email_to:
            attempts.append(self._send_email(subject, body))
        if self.telegram_bot_token and self.telegram_chat_id:
            attempts.append(self._send_telegram(subject, body))

        if not attempts:
            logger.warning("%s: %s", subject, body)
            attempts.append(("log", True, None))

        for channel, delivered, error in attempts:
            self._record(run_id, channel, severity, subject, body, delivered, error)

        return [channel for channel, _, _ in attempts]

    def _send_webhook(
        self,
        run_id: str | None,
        severity: str,
        subject: str,
        body: str,
    ) -> tuple[str, bool, str | None]:
        payload = {
            "run_id": run_id,
            "severity": severity,
            "subject": subject,
            "body": body,
        }
        try:
            response = httpx.post(self.webhook_url, json=payload, timeout=10)
            response.raise_for_status()
        except Exception as exc:
            return "webhook", False, str(exc)
        return "webhook", True, None

    def _send_email(self, subject: str, body: str) -> tuple[str, bool, str | None]:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.smtp_user or "dataharbor@localhost"
        message["To"] = self.email_to
        message.set_content(body)
        try:
            if self.smtp_port == 465:
                with smtplib.SMTP_SSL(self.smtp_host, self.smtp_port, timeout=15) as smtp:
                    self._login_and_send(smtp, message)
            else:
                with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=15) as smtp:
                    smtp.starttls()
                    self._login_and_send(smtp, message)
        except Exception as exc:
            return "email", False, str(exc)
        return "email", True, None

    def _login_and_send(self, smtp: smtplib.SMTP, message: EmailMessage) -> None:
        if self.smtp_user:
            smtp.login(self.smtp_user, self.smtp_password)
        smtp.send_message(message)

    def _send_telegram(self, subject: str, body: str) -> tuple[str, bool, str | None]:
        url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage"
        payload = {"chat_id": self.telegram_chat_id, "text": f"{subject}\n\n{body}"}
        try:
            response = httpx.post(url, json=payload, timeout=10)
            response.raise_for_status()
        except Exception as exc:
            error = str(exc).replace(self.telegram_bot_token, "***")
            return "telegram", False, error
        return "telegram", True, None

    def _record(
        self,
        run_id: str | None,
        channel: str,
        severity: str,
        subject: str,
        body: str,
        delivered: bool,
        error: str | None,
    ) -> None:
        if not self.meta_url:
            return
        try:
            MetaRepository(self.meta_url).record_alert(
                run_id,
                channel,
                severity,
                subject,
                body,
                delivered,
                error,
            )
        except Exception:
            logger.exception("could not persist alert for %s", subject)


__all__ = [
    "AlertResource",
    "DataHarborResource",
    "DbtBuildResult",
    "DbtCommandError",
    "DbtCommandResult",
    "DbtProjectResource",
    "FileDropResource",
    "changed_files",
    "snapshot_files",
]
