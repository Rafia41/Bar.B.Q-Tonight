# Bar.B.Q Tonight — AI Restaurant Assistant

**Good food. Great evenings. Smarter service.**

A restaurant website with an AI assistant that helps customers explore food, place orders, reserve tables, and get customer support — all in one place.

[![Try the Live Website](https://img.shields.io/badge/Try%20the%20Live%20Website-253D31?style=for-the-badge&logo=streamlit&logoColor=white)](https://dinetonight-ai-app.streamlit.app/)

**[Visit the live website](https://dinetonight-ai-app.streamlit.app/)**

> Developed by **Rafia Najam** as a Generative AI course project inspired by Bar.B.Q Tonight, Clifton, Karachi.

---

## What is this project?

Imagine visiting a restaurant website and being able to talk to a digital restaurant assistant, just as you would talk to a staff member.

You can ask what food is available, find prices, choose what to order, reserve your preferred table, and get help if something goes wrong with your order.

The assistant does not simply answer questions. It can also perform actions, such as saving an order or checking whether a table is available, after you confirm your details.

## Why was this project created?

Restaurant customers often need to call or message staff to ask about menu items, prices, table availability, or order updates.

This project demonstrates how artificial intelligence can make those tasks easier for both customers and restaurant staff:

- Customers can get assistance without navigating several different systems.
- Restaurant staff can see requests in one organized dashboard.
- Routine questions and tasks can be handled through a single conversation.

## What can customers do?

| Feature | What it means for you |
|---|---|
| **Explore the menu** | Browse 112 menu entries with food pictures and prices. |
| **Talk to the AI assistant** | Ask questions in English, Urdu, or Roman Urdu. |
| **Order food** | Choose dishes, review the estimated bill, and confirm a demo order. |
| **Track an order** | Use your order reference to check its current status. |
| **Reserve a table** | Choose a date, time, number of guests, and available table from a visual seating map. |
| **Manage reservations** | Review, track, or request cancellation of a booking. |
| **Get customer support** | Register an eligible complaint and track its progress. |

The website is designed for both mobile and desktop users.

## How does it work?

A customer asks a question or makes a request. The AI understands the request, checks the appropriate information, and responds. If the customer wants to create or change a record, the application first asks for confirmation.

```mermaid
flowchart TD
    A[Customer asks a question or makes a request] --> B[AI understands the request]
    B --> C{What does the customer need?}
    C -->|Information| D[Find menu or restaurant details]
    C -->|Action| E[Check availability or calculate details]
    E --> F[Customer reviews and confirms]
    F --> G[Save the record]
    D --> H[Show the answer]
    G --> H
    G --> I[Update the admin dashboard]
```

### Example: Reserving a table

1. A customer opens the website and selects **Reserve a table**.
2. They choose a date, arrival time, and number of guests.
3. The seating map shows which tables are available in the project's Indoor, Family Hall, and Private Room areas.
4. The customer selects their preferred table and reviews their details.
5. After confirmation, the application saves the reservation and displays a thank-you message with a unique reservation reference.
6. The reservation is visible in the restaurant's demo admin dashboard.

### Example: Ordering food through the assistant

A customer can type:

> I would like to order two Chicken Tikkas.

The assistant can help find the dish, ask for the information needed to complete the order, calculate the estimated cost, and present a review. After the customer confirms, the demo order is saved and a reference is generated for tracking.

## What makes this AI assistant different?

A regular chatbot mainly provides answers. This assistant combines three abilities:

- **Finding information:** It searches stored restaurant knowledge instead of relying entirely on the AI model's memory.
- **Understanding requests:** It recognizes what the customer wants, whether that is information, an order, a booking, or support.
- **Taking action:** It uses dedicated functions to check information and save confirmed requests in the application's database.

This approach is known as an **AI agent with Retrieval-Augmented Generation (RAG) and tool calling**.

## Restaurant Admin Dashboard

The password-protected dashboard helps the administrator manage restaurant operations from one place.

The administrator can:

- View incoming orders and update their statuses.
- Review confirmed reservations, including the selected table and seating area.
- Monitor customer complaints and their progress.
- View summary statistics and refresh the latest records.

The dashboard is designed to refresh its records automatically every 10 seconds.

## Technology behind the project

You do not need to understand programming to use the website. Here is what each technology does in simple terms:

| Technology | Its role |
|---|---|
| **Python** | Runs the instructions and connects the different parts of the project. |
| **Streamlit** | Builds and displays the website. |
| **Groq** | Provides the AI model that understands customer questions. |
| **Pydantic AI** | Helps the assistant select the right action or tool. |
| **Pinecone** | Finds relevant information from the restaurant knowledge base. |
| **SQLite** | Stores menu data, demo orders, reservations, and complaints. |
| **Streamlit Community Cloud** | Hosts the website so people can access it online. |
| **GitHub** | Stores the project's source code. |

## Try it yourself

Open the **[live website](https://dinetonight-ai-app.streamlit.app/)** and try asking:

- What BBQ platters are available?
- Show me all desserts.
- I want to order food.
- Reserve a table for four guests.
- How can I track my order?

## For developers

The source code is available in the [GitHub repository](https://github.com/Rafia41/DineTonight-AI).

To run locally, clone the repository, create a Python 3.12 virtual environment, install the requirements (including a Pinecone SDK compatible with the Documents API), and configure a local `.env` with your own Groq API key, Pinecone API key, and admin password. Use the configured Pinecone index and namespace, and run `python ingest.py` if the knowledge base needs to be populated.

Start the app:

```bash
streamlit run app.py
```

Keep credentials and customer records private. Never commit them to GitHub.

## Important note

This is an **independent academic demonstration**, not an official Bar.B.Q Tonight service.

The menu information is based on a published Clifton menu snapshot. Food pictures are AI-generated illustrations, and the seating map represents simulated table inventory. Orders, reservations, and complaints are saved only within the application; no real restaurant transactions or payments take place.

Local database records may be lost if the cloud application restarts or is redeployed. Connecting a permanent cloud database is a possible future improvement.

---

**Developed by Rafia Najam**  
Generative AI Course Project · [GitHub Profile](https://github.com/Rafia41)
