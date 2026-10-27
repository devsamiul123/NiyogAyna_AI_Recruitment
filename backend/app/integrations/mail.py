import re
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import format_datetime
from email_validator import EmailNotValidError, validate_email
from app.modules.interviews.schedule.invitations.templates import render_body


class MailError(Exception):
    def __init__(self, message, uncertain=False):
        self.message, self.uncertain = message, uncertain
        super().__init__(message)


def mailbox(value):
    if not isinstance(value, str) or re.search(r"[\x00-\x20\x7f]", value):
        raise ValueError("Provide one valid email address")
    try:
        result = validate_email(value, check_deliverability=False).ascii_email
        if not result:
            raise ValueError("Use an email address with an ASCII mailbox name")
        return result
    except EmailNotValidError:
        raise ValueError("Provide one valid email address") from None


def configured(settings):
    try:
        return bool(
            settings.smtp_host.strip()
            and mailbox(settings.smtp_from_email)
            and settings.smtp_security in {"starttls", "ssl"}
            and bool(settings.smtp_username) == bool(settings.smtp_password.get_secret_value())
        )
    except ValueError:
        return False


def invitation_message(state, settings):
    message = EmailMessage(policy=SMTP)
    message["From"] = mailbox(settings.smtp_from_email)
    message["To"] = mailbox(state["recipient"])
    message["Subject"] = "Interview invitation: " + re.sub(r"[\x00-\x1f\x7f]", " ", state["job_title"])
    message["Message-ID"] = f"<invitation-{state['id']}@{settings.smtp_from_email.rsplit('@', 1)[-1]}>"
    message["Date"] = format_datetime(datetime.now(timezone.utc))
    when = state["scheduled_at"].astimezone(timezone.utc).strftime("%d %b %Y at %H:%M UTC")
    if state.get("body_template"):
        message.set_content(render_body(state["body_template"], {"candidate_name": state["candidate_name"] or "Candidate",
            "job_title": state["job_title"], "interview_time": when, "meeting_url": state["meeting_url"]}))
        return message
    body = (
        f"Hello {state['candidate_name'] or 'Candidate'},\n\n"
        f"You are invited to interview for {state['job_title']}.\n\n"
        f"Interview time: {when}\nMeeting link: {state['meeting_url']}\n"
    )
    if state["message"]:
        body += "\n" + state["message"] + "\n"
    message.set_content(body + "\nPlease use the meeting link at the scheduled time.\n\nRecruitment team")
    return message


class Mailer:
    def __init__(self, settings, smtp_factory=None):
        self.settings = settings
        self.factory = smtp_factory

    def send(self, state):
        settings = self.settings
        if not configured(settings):
            raise MailError("Configure SMTP host, sender and TLS settings before sending")
        message = invitation_message(state, settings)
        client, submitting = None, False
        try:
            context = ssl.create_default_context()
            factory = self.factory or (smtplib.SMTP_SSL if settings.smtp_security == "ssl" else smtplib.SMTP)
            options = {"timeout": settings.smtp_timeout_seconds}
            if settings.smtp_security == "ssl":
                options["context"] = context
            client = factory(settings.smtp_host, settings.smtp_port, **options)
            client.ehlo()
            if settings.smtp_security == "starttls":
                client.starttls(context=context)
                client.ehlo()
            if settings.smtp_username:
                client.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            code, _ = client.mail(message["From"])
            if code != 250:
                raise MailError("SMTP server rejected the configured sender")
            code, _ = client.rcpt(message["To"])
            if code not in {250, 251}:
                raise MailError("SMTP server rejected the candidate email address")
            submitting = True
            code, _ = client.data(message.as_bytes())
            if code != 250:
                raise MailError("SMTP server did not accept the invitation")
        except MailError:
            raise
        except smtplib.SMTPDataError:
            raise MailError("SMTP server rejected the invitation") from None
        except (OSError, smtplib.SMTPException):
            if submitting:
                raise MailError("Delivery is uncertain; check the mail server before sending again", uncertain=True) from None
            raise MailError("SMTP connection, TLS or authentication failed; check mail configuration") from None
        finally:
            if client:
                try:
                    client.close()
                except (OSError, smtplib.SMTPException):
                    pass
