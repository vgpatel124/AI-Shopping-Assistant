# AI Shopping Assistant

An agentic grocery shopping assistant with a Streamlit chat UI. Users describe what they want (or upload a product photo); the agent searches a local product catalog, checks ratings, remembers preferences across sessions, and places orders only after explicit confirmation.

## Features

| Capability | Description |
|------------|-------------|
| **Natural-language shopping** | Search by keywords, price, organic filters, and minimum rating |
| **Product ratings** | Aggregated star ratings from seeded customer reviews |
| **Guided checkout** | Numbered product lists with `(ID:X)`; checkout runs only after the user confirms |
| **Shop by image** | Upload JPG/PNG/WebP; vision model extracts attributes and searches the store |
| **Order history** | Past purchases stored in SQLite and surfaced via agent tools |
| **Persistent preferences** | Rules like “organic only” or “nothing over $20” saved and applied on future searches |
| **Input guardrails** | Off-topic messages (poems, weather, coding, etc.) are blocked before the agent runs |
| **Context-aware guardrails** | Short replies like “yes” or “#2” are allowed when the assistant just showed a product list |

## Tech stack

| Layer | Technology |
|-------|------------|
| **UI** | [Streamlit](https://streamlit.io/) — chat interface + sidebar image upload |
| **Agent framework** | [LangChain](https://www.langchain.com/) — `create_agent` with tool calling |
| **LLM provider** | [Groq](https://groq.com/) via `langchain-groq` |
| **Chat model** | `qwen/qwen3-32b` — main shopping agent and guardrail classifier |
| **Vision model** | `meta-llama/llama-4-scout-17b-16e-instruct` — product image analysis |
| **Database** | SQLite (`store.db`) — products, reviews, orders, user preferences |
| **Config** | `python-dotenv` — API keys from `.env` |
| **Language** | Python 3.11+ (project developed with Python 3.13) |

## Architecture

```mermaid
flowchart TB
    subgraph UI["Streamlit (app.py)"]
        Chat[Chat input]
        Image[Image upload sidebar]
    end

    subgraph Safety["Guardrails (guardrails.py)"]
        Classify[LLM + heuristics: SHOPPING vs OFF_TOPIC]
    end

    subgraph Agent["Shopping agent (shopping_agent.py)"]
        LLM[Groq ChatGroq]
        Tools[LangChain tools]
    end

    subgraph Data["SQLite (store.db)"]
        Products[(products)]
        Reviews[(reviews)]
        Orders[(orders)]
        Prefs[(user_preferences)]
    end

    Chat --> Classify
    Image --> Classify
    Classify -->|on-topic| LLM
    Classify -->|off-topic| Redirect[Redirect message]
    LLM --> Tools
    Tools --> Products
    Tools --> Reviews
    Tools --> Orders
    Tools --> Prefs
    Tools --> Vision[Vision LLM for images]
```

### Request flow

1. User sends text or uploads an image in the Streamlit app.
2. **Guardrails** decide if the message is shopping-related (with special handling for order confirmations and preference updates).
3. **User memory** may parse and save preferences, then inject saved prefs into the agent context.
4. The **LangChain agent** calls tools (`search_products`, `get_rating`, `checkout`, etc.) as needed.
5. The assistant reply is shown in the chat; preference saves get an explicit confirmation when detected.

## Project structure

```
agentic project/
├── app.py              # Streamlit UI (chat + image search)
├── shopping_agent.py   # LangChain agent, Groq models, and tools
├── guardrails.py       # Off-topic filtering and order-confirmation detection
├── user_memory.py      # Order history + persistent preferences
├── reviews_api.py      # Rating aggregation from reviews table
├── setup_db.py         # Creates store.db and seeds products/reviews
├── store.db            # SQLite database (created by setup_db.py)
├── .env                # API keys (not committed — create locally)
└── README.md
```

## Prerequisites

- **Python 3.11+** (3.13 recommended if matching the bundled virtual environment)
- **Groq API key** — [console.groq.com](https://console.groq.com/)

## Local setup

### 1. Clone and enter the project

```bash
cd "/path/to/agentic project"
```

### 2. Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install streamlit python-dotenv langchain langchain-core langchain-groq
```

### 4. Configure environment variables

Create a `.env` file in the project root:

```env
GROQ_API_KEY=your_groq_api_key_here
```

Get a key from the [Groq Console](https://console.groq.com/). Do not commit `.env` to version control.

### 5. Initialize the database

This creates `store.db` with **32 grocery products**, **customer reviews**, and empty `orders` / `user_preferences` tables:

```bash
python setup_db.py
```

Expected output:

```text
Database created at: .../store.db
```

## Run locally

Start the Streamlit app:

```bash
streamlit run app.py
```

Open the URL shown in the terminal (usually `http://localhost:8501`).

### Optional: run the agent from the CLI

```bash
python shopping_agent.py
```

Runs a single sample query (organic honey with rating and price filters) and prints the agent response.

### Optional: test the reviews API

```bash
python reviews_api.py
```

## Usage examples

**Browse and order**

```text
I want organic honey under $15 with at least 4.5 stars
```

After the assistant lists products:

```text
yes
#2
order number 1
```

**Remember preferences**

```text
Remember I only want organic products
Nothing over $20 from now on
```

**Order history**

```text
What did I order before?
Show my past orders
```

**Shop by image**

1. Use the sidebar **Shop by Image** uploader.
2. Click **Find similar products**.
3. The agent analyzes the image, searches the catalog, and returns matches.

## Agent tools

| Tool | Purpose |
|------|---------|
| `search_products` | Keyword search with optional `max_price` and `is_organic` |
| `get_rating` | Average rating and review count for a product ID |
| `checkout` | Place an order (writes to `orders` table) |
| `describe_product_image` | Vision analysis → search query and attributes |
| `get_order_history` | List past orders |
| `get_user_preferences` | Load saved shopping rules |
| `save_user_preference` | Persist `prefer_organic`, `max_price`, etc. |

## Database schema

| Table | Contents |
|-------|----------|
| `products` | id, name, category, price, description, is_organic |
| `reviews` | Per-product ratings and review text (used for averages) |
| `orders` | Completed checkouts with timestamp |
| `user_preferences` | Key/value prefs per user (`default` user in single-user mode) |

**Sample categories:** honey, oils, nuts, grains, tea, coffee, snacks, dairy alternatives.

To reset data, delete `store.db` and run `python setup_db.py` again.

## Models

| Role | Groq model ID |
|------|----------------|
| Shopping agent + guardrails | `qwen/qwen3-32b` |
| Image understanding | `meta-llama/llama-4-scout-17b-16e-instruct` |

Both use `temperature=0` for consistent, tool-friendly behavior.

## Guardrails behavior

- **Blocked:** unrelated topics (poems, weather, jokes, homework, coding help, etc.).
- **Allowed:** product search, checkout confirmations, order history, preference updates, image search.
- **Heuristics:** regex and conversation context (e.g. product list with `(ID:X)`) so short replies like `2` or `yes` still reach the agent.

Off-topic users see:

> I can only help with grocery shopping here — finding products, checking ratings, placing orders, your order history, and saved preferences. What would you like to shop for?

