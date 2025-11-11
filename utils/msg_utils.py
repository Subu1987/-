import os
import re
from html import unescape
import extract_msg
from email import policy
from email.parser import BytesParser
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import email

UPLOAD_DIR = os.path.join(os.getcwd(), "uploads")

# ============================================================
# 🧠 Safe Decode Helpers
# ============================================================
def safe_decode(value):
    """Convert Outlook/bytes/list into a clean UTF-8 string."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        for enc in ("utf-8", "utf-16le", "windows-1252", "latin1"):
            try:
                decoded = value.decode(enc)
                return remove_weird_chars(decoded)
            except Exception:
                continue
        return remove_weird_chars(value.decode("utf-8", errors="replace"))
    if isinstance(value, list):
        return ", ".join(safe_decode(v) for v in value)
    try:
        return remove_weird_chars(str(value))
    except Exception:
        return repr(value)


def remove_weird_chars(text: str) -> str:
    """Clean invisible or invalid Outlook characters (U+FFFD, \x00, etc)."""
    if not text:
        return ""
    text = text.replace("\x00", "")        # remove null bytes
    text = text.replace("\uFFFD", "")      # remove replacement chars
    text = text.replace("\xad", "")        # remove soft hyphens
    text = text.replace("\xa0", " ")       # replace non-breaking spaces
    text = text.replace("​", "")           # zero-width space
    text = re.sub(r"[\u200B-\u200D\uFEFF]", "", text)
    return text.strip()

# ============================================================
# 📨 Read .MSG or .EML
# ============================================================
def read_msg(filepath):
    """Read a .msg or .eml file and extract clean HTML/text body."""
    try:
        msg = extract_msg.Message(filepath)

        subject = safe_decode(getattr(msg, "subject", ""))
        sender = safe_decode(
            getattr(msg, "sender", "")
            or getattr(msg, "senderEmail", "")
            or getattr(msg, "sender_email", "")
        )
        to_val = getattr(msg, "to", None)
        if to_val and not isinstance(to_val, str):
            to_val = ", ".join([safe_decode(x) for x in to_val])
        to_field = safe_decode(to_val)
        date_field = safe_decode(getattr(msg, "date", ""))

        # ✅ Prefer true HTML body if present
        body_html = safe_decode(getattr(msg, "htmlBody", "")) or safe_decode(
            getattr(msg, "bodyHTML", "")
        )
        body_text = safe_decode(getattr(msg, "body", ""))

        if body_html.strip():
            body = clean_html_keep_structure(body_html)
        else:
            # Fallback: plain text formatted as HTML
            body = text_to_html_preserve_spacing(body_text)

        return {
            "subject": subject,
            "sender": sender,
            "to": to_field,
            "date": date_field,
            "body": body,
        }

    except Exception as e:
        print(f"⚠️ extract_msg failed, fallback to EML parse: {e}")

    # Fallback for EML files
    try:
        with open(filepath, "rb") as f:
            em = BytesParser(policy=policy.default).parse(f)

        subject = safe_decode(em.get("Subject", ""))
        sender = safe_decode(em.get("From", ""))
        to_field = safe_decode(em.get("To", ""))
        date_field = safe_decode(em.get("Date", ""))

        body = extract_body_from_email_message(em)
        body = clean_html_keep_structure(body)

        return {
            "subject": subject,
            "sender": sender,
            "to": to_field,
            "date": date_field,
            "body": body,
        }

    except Exception as e2:
        print(f"❌ EML fallback failed: {e2}")
        return {"subject": "", "sender": "", "to": "", "date": "", "body": ""}

# ============================================================
# 💾 Create Edited .EML (RFC-Compliant HTML)
# ============================================================
def create_msg(data, original_filename):
    """Save the edited mail as a proper MIME .eml with preserved formatting."""
    name = os.path.splitext(original_filename)[0]
    output_filename = f"edited_{name}.eml"
    output_path = os.path.join(UPLOAD_DIR, output_filename)

    # Clean and ensure proper HTML structure
    body = data.get("body", "") or "(No body content)"
    body = clean_html_keep_structure(body)
    body = ensure_html_structure(body)

    # --- Create MIME-compliant message ---
    msg = MIMEMultipart("alternative")
    msg["From"] = safe_decode(data.get("sender", ""))
    msg["To"] = safe_decode(data.get("to", ""))
    msg["Subject"] = safe_decode(data.get("subject", ""))
    msg["Date"] = safe_decode(data.get("date", ""))

    # Plain text fallback
    plain_body = re.sub("<[^<]+?>", "", body)
    plain_part = MIMEText(plain_body, "plain", "utf-8")
    html_part = MIMEText(body, "html", "utf-8")

    msg.attach(plain_part)
    msg.attach(html_part)

    # ✅ Write RFC 5322-compliant email (with CRLF endings)
    with open(output_path, "wb") as f:
        f.write(msg.as_bytes(policy=email.policy.SMTP))

    return output_filename

# ============================================================
# ⚙️ Helper Functions
# ============================================================
def extract_body_from_email_message(em):
    """Return HTML body if available, otherwise text/plain."""
    if em.is_multipart():
        for part in em.walk():
            ctype = part.get_content_type()
            if ctype == "text/html":
                try:
                    return part.get_content()
                except Exception:
                    payload = part.get_payload(decode=True) or b""
                    return safe_decode(payload)
        # fallback plain text
        for part in em.walk():
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True) or b""
                return text_to_html_preserve_spacing(safe_decode(payload))
    else:
        payload = em.get_payload(decode=True) or b""
        return text_to_html_preserve_spacing(safe_decode(payload))

def text_to_html_preserve_spacing(text):
    """Convert plain text (with Outlook-style double newlines) into structured HTML."""
    if not text:
        return ""
    text = remove_weird_chars(text)
    text = text.replace("\r\n", "\n")
    paragraphs = [f"<p>{p.strip()}</p>" for p in text.split("\n\n") if p.strip()]
    html = "<html><body style='font-family:Segoe UI,Arial;font-size:14px;line-height:1.6;'>"
    html += "\n".join(paragraphs)
    html += "</body></html>"
    return html

def clean_html_keep_structure(body):
    """Clean HTML without breaking layout."""
    if not body:
        return ""
    body = unescape(body)
    body = body.replace("=3D", "=").replace("=20", " ")
    body = re.sub(r"(?i)<meta[^>]+charset=[^>]+>", "", body)
    body = re.sub(r"[^\x09\x0A\x0D\x20-\x7E\u00A0-\uFFFF]", "", body)
    body = remove_weird_chars(body)
    return body.strip()

def ensure_html_structure(body: str) -> str:
    """Wrap plain text body in proper HTML if needed."""
    if re.search(r"<(html|body|p|div)[\s>]", body, re.IGNORECASE):
        return body  # already HTML
    body = body.replace("\r\n", "\n")
    paragraphs = [f"<p>{p.strip()}</p>" for p in body.split("\n\n") if p.strip()]
    return (
        "<html><body style='font-family:Segoe UI,Arial;font-size:14px;line-height:1.6;'>"
        + "\n".join(paragraphs)
        + "</body></html>"
    )
# ============================================================
# End of File