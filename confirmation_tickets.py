"""Branded demo transaction receipts and optional, consent-based delivery.

All ticket values come from a successful database operation, never from the LLM.
Sending is deliberately separate from committing the order/reservation/complaint.
"""
from __future__ import annotations

import base64
import io
import hashlib
import threading
import time
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEMO_NOTICE = ("Independent academic demonstration. This record was saved in the "
               "application only; it is not a real restaurant transaction.")
CHOICES = ("Download only", "Email", "WhatsApp", "Email + WhatsApp")
PKT = timezone(timedelta(hours=5))
_delivery_lock = threading.Lock()
_delivery_attempts = []  # timestamp, channel, hashed recipient; never store contact text here

def _delivery_allowed(channel, recipient):
    """Safe default for a public academic app: test recipients only."""
    if os.getenv("TICKET_DELIVERY_ENABLED", "").strip().lower() != "true":
        raise DeliveryError("External delivery is disabled. Download your ticket instead.")
    if os.getenv("TICKET_ALLOW_PUBLIC_RECIPIENTS", "").strip().lower() != "true":
        allowed = os.getenv("TICKET_TEST_EMAIL" if channel == "email" else "TICKET_TEST_WHATSAPP", "").strip()
        if channel == "whatsapp" and allowed:
            try:
                allowed = normalize_phone(allowed)
            except ValueError:
                allowed = ""
        if not allowed or allowed.casefold() != recipient.casefold():
            raise DeliveryError("This demo only sends to the configured test recipient. Download your ticket instead.")
    now = time.monotonic()
    digest = hashlib.sha256(recipient.casefold().encode()).digest()
    with _delivery_lock:
        _delivery_attempts[:] = [a for a in _delivery_attempts if now - a[0] < 86400]
        if len(_delivery_attempts) >= 30 or sum(a[1] == channel and a[2] == digest and now-a[0] < 3600
                                               for a in _delivery_attempts) >= 3:
            raise DeliveryError("Ticket messaging is temporarily limited. Download your ticket instead.")
        _delivery_attempts.append((now, channel, digest))



def normalize_phone(value):
    """Accept Pakistani mobile format or an explicit international number."""
    value = re.sub(r"[\s()\-]", "", str(value or "").strip())
    if re.fullmatch(r"03\d{9}", value):
        value = "+92" + value[1:]
    elif value.startswith("00"):
        value = "+" + value[2:]
    elif re.fullmatch(r"923\d{9}", value):
        value = "+" + value
    if not re.fullmatch(r"\+[1-9]\d{7,14}", value):
        raise ValueError("Enter a valid WhatsApp number, such as +923XXXXXXXXX.")
    return value[1:]


def validate_preferences(choice, email="", phone="", consent=False):
    if choice not in CHOICES:
        raise ValueError("Choose a ticket delivery method.")
    if choice == "Download only":
        return {}
    if not consent:
        raise ValueError("Please confirm that you own the selected contact details and agree to receive this ticket.")
    result = {}
    if choice in ("Email", "Email + WhatsApp"):
        email = str(email).strip()
        if len(email) > 254 or not re.fullmatch(r"[^\s@<>;,]+@[^\s@<>;,]+\.[^\s@<>;,]+", email):
            raise ValueError("Enter a valid email address.")
        result["email"] = email
    if choice in ("WhatsApp", "Email + WhatsApp"):
        result["whatsapp"] = normalize_phone(phone)
    return result


def _money(value):
    return f"PKR {int(value):,}"


def _when(value):
    try:
        return datetime.fromisoformat(str(value)).astimezone(PKT).strftime("%d %b %Y · %I:%M %p PKT")
    except (ValueError, TypeError):
        return str(value or "—")


def build_ticket(kind, result, customer=None):
    """Build receipt only after the existing transaction reports success."""
    customer = customer or {}
    rows = []
    if kind == "place_order" and result.get("status") == "confirmed":
        ref = result["order_id"]
        title, label, status = "Order confirmed", "Order", "Confirmed"
        rows = [("Order ID", ref)]
        if customer.get("customer_name"):
            rows.append(("Customer", customer["customer_name"]))
        rows += [(f"{i['quantity']} × {i['name']}", _money(i["line_total_pkr"]))
                 for i in result.get("items", [])]
        rows += [("Subtotal", _money(result["subtotal_pkr"])),
                 ("Delivery fee", _money(result["delivery_fee_pkr"])),
                 ("Total", _money(result["total_pkr"])), ("Payment", "Cash on delivery (demo)")]
        if customer.get("area"):
            rows.append(("Delivery area", customer["area"]))
        rows.append(("Recorded", _when(result.get("confirmed_at"))))
    elif kind == "book_table" and result.get("status") == "confirmed":
        ref = result["reservation_id"]
        title, label, status = "Reservation confirmed", "Reservation", "Confirmed"
        table = result["table"]
        rows = [("Reservation ID", ref)]
        if customer.get("customer_name"):
            rows.append(("Customer", customer["customer_name"]))
        rows += [("Selected table", f"T{int(table['table_id']):02d}"),
                 ("Seating area", str(table["location"]).title()), ("Guests", result["guests"]),
                 ("Arrival", _when(result["start_at"])), ("End time", _when(result["end_at"])),
                 ("Booking fee", _money(result.get("booking_fee_pkr", 0)))]
    elif kind == "submit_complaint" and result.get("status") == "submitted":
        ref = result["complaint_id"]
        title, label, status = "Complaint received", "Complaint", "Pending review"
        rows = [("Complaint ID", ref), ("Order ID", result["order_id"]),
                ("Complaint", result.get("description", "")), ("Recorded", _when(result.get("created_at")))]
    else:
        return None
    if not re.fullmatch(r"(?:ORD|RES|CMP)-[A-Z0-9]{6,64}", str(ref)):
        raise ValueError("Invalid saved transaction reference.")
    return {"reference": ref, "title": title, "label": label, "status": status,
            "rows": [(str(k), str(v)) for k, v in rows]}


def ticket_filename(ticket):
    return f"{ticket['reference']}-ticket.pdf"


def ticket_html(ticket):
    """Inline CSS so the same visual language works in HTML email."""
    rows = "".join(
        '<tr><th style="text-align:left;padding:10px 12px;color:#53665a;font-weight:500;'
        'border-bottom:1px solid #e6dfd1;width:42%;vertical-align:top">'
        + escape(k) + '</th><td style="padding:10px 12px;border-bottom:1px solid #e6dfd1;'
        'vertical-align:top;overflow-wrap:anywhere">' + escape(v).replace("\n", "<br>") + "</td></tr>"
        for k, v in ticket["rows"] + [("Status", ticket["status"])]
    )
    return (
        '<div style="background:#f7f4ec;padding:20px;font-family:Arial,sans-serif;color:#253d31">'
        '<div style="max-width:560px;margin:auto;background:#fffdf8;border:1px solid #e6dfd1;border-radius:16px;overflow:hidden">'
        '<div style="background:#253d31;color:white;text-align:center;padding:20px;font-size:21px;font-weight:bold">'
        'Bar.B.Q Tonight<div style="font-size:12px;color:#e8ceaf;margin-top:6px;font-weight:normal">Clifton · Karachi · Academic demo</div></div>'
        '<div style="padding:23px"><div style="color:#386545;text-align:center;font-size:28px">✓</div>'
        '<h2 style="margin:8px 0;text-align:center;font-size:22px">' + escape(ticket["title"]) + '</h2>'
        '<p style="text-align:center;color:#607064;font-size:13px">Please keep your reference for tracking.</p>'
        '<table style="width:100%;border-collapse:collapse;font-size:14px;table-layout:fixed">' + rows + '</table>'
        '<p style="color:#687368;font-size:12px;line-height:1.5">' + escape(DEMO_NOTICE) + '</p>'
        '</div></div></div>'
    )


def ticket_pdf(ticket):
    """Create an in-memory, downloadable PDF; nothing is published at a public URL."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    font = "Helvetica"
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf")):
        if Path(path).is_file():
            try:
                pdfmetrics.registerFont(TTFont("BBQTicketSans", path))
                font = "BBQTicketSans"
                break
            except Exception:
                pass
    ink, green, cream, line = map(colors.HexColor, ("#253d31", "#253d31", "#f7f4ec", "#e6dfd1"))
    normal = ParagraphStyle("TicketBody", fontName=font, fontSize=10, leading=15, textColor=ink,
                            wordWrap="CJK", splitLongWords=True)
    muted = ParagraphStyle("TicketLabel", parent=normal, textColor=colors.HexColor("#53665a"))
    heading = ParagraphStyle("TicketTitle", parent=normal, fontSize=19, leading=25, alignment=TA_CENTER)
    small = ParagraphStyle("TicketSmall", parent=normal, fontSize=8.5, leading=13, textColor=colors.HexColor("#687368"))
    brand = ParagraphStyle("TicketBrand", parent=heading, fontSize=20, leading=27, textColor=colors.white)
    brand_sub = ParagraphStyle("TicketSub", parent=normal, fontSize=9, alignment=TA_CENTER,
                               textColor=colors.HexColor("#e8ceaf"))
    def p(value, style=normal):
        return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=(460, 650), leftMargin=34, rightMargin=34,
                            topMargin=30, bottomMargin=30, title=ticket["title"], author="Bar.B.Q Tonight demo")
    width = 392
    banner = Table([[p("Bar.B.Q Tonight", brand)], [p("Clifton · Karachi · Academic demo", brand_sub)]], colWidths=[width])
    banner.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), green),
                                ("TOPPADDING", (0, 0), (0, 0), 15), ("BOTTOMPADDING", (0, 1), (0, 1), 15)]))
    data = [[p(k, muted), p(v)] for k, v in ticket["rows"] + [("Status", ticket["status"])]]
    table = Table(data, colWidths=[150, 242], splitByRow=1, splitInRow=1)
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, cream]),
                                ("LINEBELOW", (0, 0), (-1, -1), .45, line),
                                ("TOPPADDING", (0, 0), (-1, -1), 8),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                                ("LEFTPADDING", (0, 0), (-1, -1), 10)]))
    doc.build([banner, Spacer(1, 18), p(ticket["title"], heading),
               Spacer(1, 6), p("Thank you. Keep your reference for tracking.", small),
               Spacer(1, 13), table, Spacer(1, 16), p(DEMO_NOTICE, small)])
    return buffer.getvalue()


def _request(url, headers, payload):
    """Return JSON, never print provider bodies or contact details."""
    try:
        with urlopen(Request(url, data=payload, headers=headers, method="POST"), timeout=15) as response:
            data = json.loads(response.read(1_000_000))
        return data
    except HTTPError as exc:
        # Status code only: error bodies can contain personal information.
        raise DeliveryError("Provider rejected the request (HTTP %s)." % exc.code) from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise DeliveryError("Provider response could not be verified; check your inbox before trying again.") from None


class DeliveryError(Exception):
    pass


def _send_email(ticket, pdf, recipient):
    key = os.getenv("RESEND_API_KEY", "").strip()
    sender = os.getenv("TICKET_FROM_EMAIL", "").strip()
    if not key or not sender:
        raise DeliveryError("Email service is not configured.")
    data = {"from": sender, "to": [recipient],
            "subject": f"{ticket['title']} · {ticket['reference']} (demo)",
            "html": ticket_html(ticket),
            "attachments": [{"filename": ticket_filename(ticket),
                             "content": base64.b64encode(pdf).decode("ascii")}]}
    answer = _request("https://api.resend.com/emails",
                      {"Authorization": "Bearer " + key, "Content-Type": "application/json",
                       "Idempotency-Key": "bbq-ticket/" + ticket["reference"]},
                      json.dumps(data).encode("utf-8"))
    if not answer.get("id"):
        raise DeliveryError("Email acceptance could not be verified.")
    return "Accepted by email provider. Check your inbox and spam folder."


def _send_whatsapp(ticket, pdf, recipient):
    token = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
    number = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    version = os.getenv("WHATSAPP_GRAPH_VERSION", "").strip()
    template = os.getenv("WHATSAPP_TICKET_TEMPLATE", "demo_transaction_ticket").strip()
    language = os.getenv("WHATSAPP_TEMPLATE_LANGUAGE", "en_US").strip()
    if not token or not number or not version:
        raise DeliveryError("WhatsApp service is not configured.")
    if not re.fullmatch(r"\d+", number) or not re.fullmatch(r"v\d+\.\d+", version):
        raise DeliveryError("WhatsApp configuration is invalid.")
    root = f"https://graph.facebook.com/{version}/{number}"
    boundary = "ticket-" + uuid.uuid4().hex
    # Upload the PDF privately to Meta; never create a public customer document URL.
    parts = []
    for field, value in (("messaging_product", "whatsapp"), ("type", "application/pdf")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode())
    parts += [f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{ticket_filename(ticket)}"\r\nContent-Type: application/pdf\r\n\r\n'.encode(),
              pdf, f"\r\n--{boundary}--\r\n".encode()]
    auth = {"Authorization": "Bearer " + token}
    media = _request(root + "/media", {**auth, "Content-Type": "multipart/form-data; boundary=" + boundary}, b"".join(parts))
    if not media.get("id"):
        raise DeliveryError("WhatsApp PDF upload could not be verified.")
    # Approved utility template: DOCUMENT header and TWO positional body variables.
    data = {"messaging_product": "whatsapp", "to": recipient, "type": "template",
            "template": {"name": template, "language": {"code": language},
                         "components": [
                             {"type": "header", "parameters": [{"type": "document", "document": {
                                 "id": str(media["id"]), "filename": ticket_filename(ticket)}}]},
                             {"type": "body", "parameters": [{"type": "text", "text": ticket["label"]},
                                                               {"type": "text", "text": ticket["reference"]}]}
                         ]}}
    answer = _request(root + "/messages", {**auth, "Content-Type": "application/json"}, json.dumps(data).encode())
    if not answer.get("messages") or not answer["messages"][0].get("id"):
        raise DeliveryError("WhatsApp message acceptance could not be verified.")
    return "Accepted by WhatsApp. Check your WhatsApp conversation."


def deliver_ticket(ticket, pdf, preferences):
    """Return separate channel outcomes. No retries after uncertain acceptance."""
    outcomes = {}
    for channel, recipient in preferences.items():
        try:
            _delivery_allowed(channel, recipient)
            if channel == "email":
                message = _send_email(ticket, pdf, recipient)
            elif channel == "whatsapp":
                message = _send_whatsapp(ticket, pdf, recipient)
            else:
                continue
            outcomes[channel] = {"ok": True, "message": message}
        except DeliveryError as exc:
            outcomes[channel] = {"ok": False, "message": str(exc)}
        except Exception:
            outcomes[channel] = {"ok": False, "message": "Delivery could not be verified. Download your ticket instead."}
    return outcomes
