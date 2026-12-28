# Bar.B.Q Tonight — Restaurant AI Agent

An AI-powered restaurant assistant built with **Pydantic AI, Groq, Pinecone, SQLite, and Streamlit**. The application uses published menu and branch information from Bar.B.Q Tonight, Clifton, Karachi, and provides an interactive restaurant experience with food ordering, table reservations, and customer complaint management.

Developed by **Rafia Najam** as a Generative AI course project.

> **Project notice:** This is an independent academic project, not an official Bar.B.Q Tonight service. Orders, bookings, and complaints are recorded in the application's own database and are not transmitted to the restaurant. Published restaurant information and simulated business rules are kept separate.

## Features

- **AI restaurant assistant:** Conversational support in English, Urdu, and Roman Urdu, powered by Groq and Pydantic AI.
- **Knowledge-grounded answers:** Pinecone RAG retrieves relevant published restaurant information with source references.
- **Interactive menu:** 112 menu records, dish illustrations, category filters, individual dish selection, and order shortcuts.
- **Order management:** Calculate totals, review and confirm an order, track its status, and request eligible cancellations.
- **Table reservations:** Check table availability, review booking details, confirm, track, and cancel reservations.
- **Complaint management:** Validate eligibility, review and register complaints, prevent duplicate complaints, and track their status.
- **Professional interface:** Poppins typography, a looping cooking video, a floating assistant, automatic conversation scrolling, and structured confirmation tables.
- **Admin dashboard:** Password-protected access to orders, reservations, complaints, and allowed status updates; the admin link is not shown in customer navigation.
- **Short reference IDs:** Eight-character random suffixes for new ORD, RES, and CMP references, with database uniqueness checks.
- **Reliability:** Input validation, explicit confirmation before record changes, transactional database writes, and configurable Groq retry/fallback behavior.

## Technology Stack

| Component | Technology |
|---|---|
| Agent framework | Pydantic AI |
| Large language model | Groq (`openai/gpt-oss-20b` by default) |
| Retrieval / vector database | Pinecone Documents API |
| Integrated embedding model | `multilingual-e5-large` |
| Transaction database | SQLite |
| Validation | Pydantic |
| Frontend | Streamlit, HTML, CSS |
| Deployment | Streamlit Community Cloud |

## Architecture

```mermaid
flowchart TD
    U[Customer] --> UI[Streamlit website and assistant]
    UI --> A[Pydantic AI agent]
    A <--> G[Groq LLM]
    A --> R[Knowledge retrieval]
    R --> P[(Pinecone knowledge base)]
    A --> T[Restaurant tools]
    T --> S[(SQLite database)]
    T --> C[Review and confirmation card]
    C -->|Customer confirms| W[Validated database action]
    W --> S
    M[Password-protected admin dashboard] --> S
```

The agent interprets the customer's request and routes it to the appropriate tool. Restaurant facts are retrieved from Pinecone, while menu prices and transaction operations use SQLite. Actions that change records are prepared for review and committed only after explicit customer confirmation.

## Agent Tools

The project provides **13 tools**.

| # | Tool | Purpose |
|---|---|---|
| 1 | `search_knowledge_base` | Retrieve relevant published restaurant facts and sources. |
| 2 | `search_menu` | Search menu items by dish, category, or price. |
| 3 | `calculate_order_total` | Calculate the subtotal, local delivery fee, and total. |
| 4 | `place_order` | Prepare and save an order after confirmation. |
| 5 | `get_order_status` | Look up an existing order by reference. |
| 6 | `cancel_order` | Cancel an eligible order after confirmation. |
| 7 | `check_table_availability` | Find a suitable table for a requested date and time. |
| 8 | `book_table` | Prepare and save a reservation after confirmation. |
| 9 | `get_reservation_status` | Track a reservation by reference. |
| 10 | `cancel_reservation` | Cancel an eligible reservation after confirmation. |
| 11 | `check_complaint_eligibility` | Validate whether an order is eligible for a complaint. |
| 12 | `submit_complaint` | Save a complaint for local manager review after confirmation. |
| 13 | `get_complaint_status` | Retrieve a complaint's description and current status. |

## Project Structure

```text
DineTonight-AI/
├── app.py                    # Streamlit website, assistant and admin dashboard
├── agent.py                  # Pydantic AI agent and tool routing
├── tools.py                  # Restaurant operations and reference generation
├── database.py               # SQLite schema, seed data and connections
├── models.py                 # Pydantic input validation
├── rag.py                    # Pinecone knowledge retrieval
├── ingest.py                 # Knowledge-base indexing and ingestion
├── evaluate.py               # Offline and optional live evaluation
├── requirements.txt          # Python dependencies
├── README.md
├── .gitignore
└── data/
    ├── menu.json             # Published Clifton menu snapshot
    ├── restaurant_info.json  # Branch facts and source URLs
    ├── restaurant_kb.json    # RAG documents
    ├── demo_policies.json    # Simulated business rules
    └── restaurant.db        # Generated locally; do not commit
```

The food illustrations and cooking video are bundled in `app.py`, so a separate media folder is not required.

## Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/Rafia41/DineTonight-AI.git
cd DineTonight-AI
```

### 2. Create a virtual environment

Python 3.12 is recommended because the project was developed using it.

**Windows PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Use the project's tested dependency versions. The Pinecone SDK must support the Documents API, and Streamlit must support the authenticated dashboard and current video/chat widgets.

### 3. Configure environment variables

Create a local `.env` file in the project root. Replace the placeholder values with your own credentials.

```dotenv
GROQ_API_KEY=your_groq_api_key
PINECONE_API_KEY=your_pinecone_api_key
GROQ_MODEL=openai/gpt-oss-20b
PINECONE_INDEX_NAME=dinetonight-kb
PINECONE_NAMESPACE=restaurant-knowledge
ADMIN_PASSWORD=choose_a_strong_private_password
# GROQ_FALLBACK_MODEL=your_optional_supported_groq_model
```

Use the index name and namespace where your knowledge base is actually stored. The existing defaults are shown above; they do not need to change when the website's branding changes.

### 4. Initialize the database

```bash
python database.py
```

The database is created from the provided menu and simulated policy JSON files. The Streamlit app also initializes its database on startup.

### 5. Prepare Pinecone RAG

Run this once if the knowledge base has not already been indexed:

```bash
python ingest.py
```

Test retrieval:

```bash
python rag.py
```

Example question: **What is the price of Chicken Tikka?**

Use the existing document index configured with embedded `chunk_text`, or let the ingestion script create it if absent.

### 6. Run the application

```bash
streamlit run app.py
```

Open **https://dinetonight-ai-app.streamlit.app/** in your browser.

For the terminal-based assistant instead:

```bash
python agent.py
```

## Example Customer Requests

- What is the price of Chicken Tikka?
- Show me grilled dishes under PKR 2,000.
- I would like to order two Chicken Tikkas for delivery in Clifton.
- Reserve a table for four guests tomorrow at 7 PM.
- Track my order using its ORD reference.
- I would like to register a complaint about my order.

References are generated dynamically, for example `ORD-K7M4P2X9`, `RES-B5N8K2P4`, and `CMP-F8K3P7N2`. These examples are not actual stored records.

## Admin Dashboard

Open:

```text
https://dinetonight-ai-app.streamlit.app/?admin=1
```

Enter the password configured in `ADMIN_PASSWORD`.

The dashboard provides record filters, order details, booking and complaint views, permitted status transitions, and explicitly confirmed record cleanup with a local database backup. Signing out returns to the customer website. The separate URL is not a security credential: the password is still required.

## Testing & Evaluation

Run the offline tests without calling Groq or Pinecone:

```bash
python evaluate.py
```

Run the optional 13 live agent tests:

```bash
python evaluate.py --live
```

To retry a particular test:

```bash
python evaluate.py --live --test test_03 --pause 20
```

Each evaluation uses a temporary SQLite database, so it does not write to the application's active customer database. Live tests require valid API credentials and use API quota.

## Deploy on Streamlit Community Cloud

1. Push the source code, requirements file, and reference JSON files to GitHub.
2. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/).
3. Create an app using the repository, your deployed branch (usually `main`), and entry point `app.py`.
4. Select Python 3.12 in Advanced settings.
5. Set the root-level secrets below using your own values:

```toml
GROQ_API_KEY = "your_groq_api_key"
PINECONE_API_KEY = "your_pinecone_api_key"
GROQ_MODEL = "openai/gpt-oss-20b"
PINECONE_INDEX_NAME = "dinetonight-kb"
PINECONE_NAMESPACE = "restaurant-knowledge"
ADMIN_PASSWORD = "your_strong_private_password"
# GROQ_FALLBACK_MODEL = "your_optional_supported_groq_model"
```

6. Save the settings and deploy. Add `?admin=1` to your deployed app URL to reach the admin login screen.

For later updates:

```bash
git add app.py agent.py tools.py
git commit -m "Update restaurant assistant"
git push origin main
```

Your existing Community Cloud app monitors its connected branch for changes. See the [official deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy).

## Data Sources and Credits

The stored Clifton menu snapshot and knowledge base were collected on **26 December 2026**. The dataset contains **112 menu records** and **125 knowledge-base documents**, including simulated-rule records and collection limitations.

- [Bar.B.Q Tonight official website](https://www.barbq-tonight.com/)
- [Official menu](https://www.barbq-tonight.com/menu)
- [Clifton menu, page 1](https://www.barbq-tonight.com/menu/Clifton1.webp)
- [Clifton menu, page 2](https://www.barbq-tonight.com/menu/Clifton2.webp)
- [Official branches](https://www.barbq-tonight.com/branches)
- [Illustrative cooking footage by Nazim Zafri](https://www.pexels.com/video/charcoal-grilling-skewered-meat-barbecues-in-a-street-3135953/) and [Samar Layek](https://www.pexels.com/video/sizzling-grilled-chicken-skewers-over-coals-35594346/), used under the [Pexels license](https://www.pexels.com/license/).

Dish photographs are AI-generated illustrations, and the cooking footage is illustrative stock footage, not official restaurant photography or recordings. Published menu prices exclude applicable SST; live availability, actual fees, and unverified policies are not guaranteed.

## Security & Limitations

- Never commit `.env`, `.streamlit/secrets.toml`, SQLite databases or backups, API keys, or real customer records.
- Use dummy customer details for assignment testing. The shared-password admin login is designed for an academic prototype, not production-grade identity and access management.
- SQLite files on Community Cloud are not guaranteed to persist across restarts or redeployments. A hosted database such as PostgreSQL is recommended for durable production storage.
- Groq and Pinecone requests are subject to their respective service availability and usage limits.
- No real orders, restaurant reservations, payments, refunds, or complaint notifications are sent by this application.

## Future Improvements

- Persistent cloud database and role-based authentication.
- Restaurant-authorized ordering and booking integrations.
- Production monitoring, rate limiting, and stronger customer authorization for record access.
- Verified live menu availability and additional branches.

---

**Rafia Najam** — Generative AI Project
