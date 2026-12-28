# Digital Confirmation Tickets — setup guide

The website generates an on-screen confirmation ticket and downloadable PDF for every successfully saved order, reservation or complaint. Customers may opt into Email, WhatsApp, or both before confirming. Sending is separate from saving the transaction, so a failed delivery does not undo an order or booking.

## 1. Install the update

- Replace `app.py` in the project root.
- Place `confirmation_tickets.py` alongside it.
- Update `requirements.txt` (preserve any additional dependencies already in your file).
- Run `python -m pip install -r requirements.txt` in your activated virtual environment.
- Run `streamlit run app.py`.

With no messaging configuration, the PDF and on-screen confirmation still work. External messaging is disabled by default.

## 2. Email — Resend

1. Create an account at [Resend](https://resend.com/).
2. Add and verify a domain you own in Resend. For arbitrary customer recipients you need a verified sender domain; a provider test sender may be restricted to your own email.
3. Create a sending-only API key.
4. Choose a sender address from that domain (for example, `Rafia's Restaurant Demo <tickets@your-verified-domain.com>`). Do not imply that the demo is the official restaurant.

See [Resend email API](https://resend.com/docs/api-reference/emails/send-email).

## 3. WhatsApp — Meta WhatsApp Business Platform

1. Open [Meta for Developers](https://developers.facebook.com/) and configure a WhatsApp Business Platform app.
2. In WhatsApp setup, locate the **phone number ID**, access token with the required messaging permission, and the Graph API version shown for your app. A phone number ID is not your personal phone number.
3. For testing, configure an eligible recipient using the Meta test setup. For general customer delivery, configure a supported business sender and satisfy Meta onboarding and messaging requirements.
4. In WhatsApp Manager, create a **Utility** message template with the name `demo_transaction_ticket`, language English (US), and these components:
   - Header: **Document** (provide a sample PDF when submitting it).
   - Body: `Your demo {{1}} ticket is attached. Reference: {{2}}. This is an academic demonstration, not a real restaurant transaction.`
   - Provide sample body variables: `Reservation` and `RES-EXAMPLE1`.
   - No buttons or additional variables.
5. Submit and wait for approval. The configured template must match the two positional body parameters and document header exactly. If its name or language differs, update the secret settings accordingly.
6. For continued use, create an appropriately scoped token according to Meta's guidance; temporary test access tokens may expire.

The app uploads the PDF directly to Meta and submits an approved document-header template. It does not publish private PDF URLs. Business-initiated messages must follow Meta's applicable opt-in, template and account requirements; charges or quotas may apply.

References: [WhatsApp Business Platform](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview), [Meta's template media API example](https://www.postman.com/meta/whatsapp-business-platform/request/2qbotrb/send-message-template-media).

## 4. Add settings

For Streamlit Cloud, open your app settings and add the following **root-level TOML** entries to existing Secrets. Keep your existing Groq, Pinecone and admin-password settings. The values below are placeholders, not real credentials.

```toml
TICKET_DELIVERY_ENABLED = "true"
TICKET_ALLOW_PUBLIC_RECIPIENTS = "false"
TICKET_TEST_EMAIL = "your-own-test-email@example.com"
TICKET_TEST_WHATSAPP = "+923XXXXXXXXX"

RESEND_API_KEY = "your_resend_sending_key"
TICKET_FROM_EMAIL = "Rafia Restaurant Demo <tickets@your-verified-domain.com>"

WHATSAPP_ACCESS_TOKEN = "your_meta_access_token"
WHATSAPP_PHONE_NUMBER_ID = "your_meta_phone_number_id"
WHATSAPP_GRAPH_VERSION = "vXX.X"
WHATSAPP_TICKET_TEMPLATE = "demo_transaction_ticket"
WHATSAPP_TEMPLATE_LANGUAGE = "en_US"
```

Set `WHATSAPP_GRAPH_VERSION` to the actual supported version shown in your Meta dashboard, not the placeholder. In your local `.env`, use the same variable names and values (KEY=value). Never commit real credentials.

## 5. Test safely

1. Make a new demo reservation, order or eligible complaint using fictional details.
2. Choose **Email + WhatsApp**, enter your own test email and number, and explicitly consent to receiving the ticket.
3. Confirm the transaction. The branded dialog shows the reference and PDF download.
4. Review each channel's status separately. "Accepted" means the provider accepted the API request; it does not prove final delivery. Check your own inbox and WhatsApp conversation.
5. Verify that the record appears in the admin dashboard, even if one or both messaging services fail.

The test-recipient restriction prevents arbitrary public users from using your messaging credentials. The code also limits delivery attempts per running process. Only consider setting `TICKET_ALLOW_PUBLIC_RECIPIENTS` to `"true"` after introducing reliable recipient verification and production abuse controls, reviewing applicable messaging policies and costs, and obtaining appropriate customer consent. Rate limits reset on process restart and are not a substitute for production controls.

If a delivery failed or its status is unknown, use the PDF download. Do not submit a duplicate order or reservation just to retry messaging. No automatic resends are triggered on reruns or reopening a confirmation.

## 6. Push to GitHub

```powershell
git add app.py confirmation_tickets.py requirements.txt TICKET_SETUP.md
git commit -m "Add digital confirmation tickets with email and WhatsApp"
git push origin main
```

Do not push your `.env` or `.streamlit/secrets.toml`. Setup requires provider accounts and credentials; live delivery cannot be enabled from the Python code alone.
