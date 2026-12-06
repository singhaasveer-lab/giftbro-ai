# 🎁 GiftBro AI

### Thoughtful gifting, made personal.

GiftBro is a personalised gift-discovery and organisation platform that helps people discover gift ideas, understand recipient preferences, create gift bundles and plan meaningful occasions.

Built with Next.js, React, Python and FastAPI, GiftBro brings conversational discovery and a collection of practical gifting tools into one experience.

<p align="center">
  <img src="screenshots/giftbro-2.0/01-home-light.webp" alt="GiftBro 2.0 homepage" width="900">
</p>

<p align="center">
  <b>Explore the product</b><br>
  <a href="#screenshots">Screenshots</a> •
  <a href="#features">Features</a> •
  <a href="#architecture">Architecture</a> •
  <a href="#getting-started">Run locally</a>
</p>

> **Project status:** GiftBro 2.0 source code is publicly available. A hosted public demo is not yet available. The current deployment is intended for local development and controlled testing.

---

# ✨ What is GiftBro?

Choosing a gift can be surprisingly difficult. You need to understand the recipient, remember their preferences, consider the occasion and stay within a budget.

GiftBro makes that process more organised.

It combines conversational gift discovery with recipient profiles, gift memory, a wishlist, gift history, a gift calendar, a budget-aware bundler and a creative Gift Studio.

The goal is simple: help people find and organise more thoughtful gifts without losing the personal touch.

---

# 📸 Screenshots

Here is a look at the actual GiftBro 2.0 application.

These images were captured from the running production build, not from design mockups.

## 🏠 Homepage

<p align="center">
  <img src="screenshots/giftbro-2.0/02-home-dark.webp" alt="GiftBro homepage in dark mode" width="900">
</p>

## 🎯 Gift Discovery

<p align="center">
  <img src="screenshots/giftbro-2.0/04-discovery-ideas.webp" alt="Conversational gift discovery" width="900">
</p>

GiftBro builds a search brief from recipient details, interests, occasion and budget, then provides personalised gift ideas.

## 🎁 Gift Bundler

<p align="center">
  <img src="screenshots/giftbro-2.0/08-generated-bundle.webp" alt="GiftBro generated gift bundle" width="900">
</p>

Create a collection of complementary gift ideas while keeping the suggested budget allocation under your total budget.

## 🎨 Gift Studio

<p align="center">
  <img src="screenshots/giftbro-2.0/10-studio-concept.webp" alt="GiftBro Studio personalised gift concept" width="900">
</p>

Create personalised gift concepts, DIY plans, gift boxes, messages and experiences.

## 🗓️ Gift Calendar

<p align="center">
  <img src="screenshots/giftbro-2.0/15-gift-calendar.webp" alt="GiftBro occasion calendar" width="900">
</p>

Organise birthdays, anniversaries, festivals and other occasions with optional in-app reminders.

## 📱 Mobile experience

<table>
  <tr>
    <td align="center">
      <img src="screenshots/giftbro-2.0/16-mobile-home.webp" alt="GiftBro mobile homepage" width="260">
      <br><sub>Mobile homepage</sub>
    </td>
    <td align="center">
      <img src="screenshots/giftbro-2.0/17-mobile-discovery.webp" alt="GiftBro mobile discovery" width="260">
      <br><sub>Mobile discovery</sub>
    </td>
    <td align="center">
      <img src="screenshots/giftbro-2.0/18-mobile-dashboard.webp" alt="GiftBro mobile dashboard" width="260">
      <br><sub>Mobile dashboard</sub>
    </td>
  </tr>
</table>

### Explore all 28 screenshots

The complete gallery includes desktop and mobile screenshots in light and dark themes.

👉 **[View the complete GiftBro 2.0 screenshot gallery](screenshots/giftbro-2.0/README.md)**

---

# 🚀 Features

| Feature | Description |
|---|---|
| Gift Discovery | Conversational gift discovery with an editable search brief. |
| Recipient Intelligence | Use saved recipient information after reviewing and approving what will be used. |
| Gift Memory | Save approved recipient preferences, including likes, dislikes and style. |
| Gift History | Keep track of gifts planned, purchased and given. |
| Wishlist | Save gift ideas, concepts and bundles for later. |
| Gift Bundler | Create complementary gift bundles with suggested budget allocations. |
| Gift Studio | Create personalised gifting concepts, DIY plans and messages. |
| Gift Calendar | Organise birthdays, anniversaries, festivals and other occasions. |
| In-app Reminders | Receive reminders within the application for upcoming occasions. |
| Light and Dark Themes | Switch between light, dark and system themes using the vintage pull-chain control. |
| Account Management | Manage recipients, preferences, memories and privacy settings through the dashboard. |

## 🧠 Personalised Discovery

Gift Discovery collects information such as:

- Recipient and relationship
- Occasion
- Interests and personality
- Budget
- Preferred style
- Things to avoid

The conversation builds an editable search brief and generates gift ideas with explanations.

## 🎁 Budget-aware Bundling

Gift Bundler helps organise multiple complementary gift ideas around one overall budget.

Suggested allocations represent shares of the budget, not verified retail prices.

## 🎨 Creative Gift Studio

Gift Studio provides structured ideas for:

- Personalised gift boxes
- DIY gifts
- Handmade concepts
- Memory-based gifts
- Experiences
- Greeting cards and messages
- Wrapping and presentation plans

## 🗓️ Occasion Planning

The Gift Calendar supports birthdays, anniversaries, festivals, milestones and custom occasions.

Reminders are in-app only. E-mail and push notifications are not currently implemented.

---

# 🧩 How GiftBro Works

GiftBro separates the conversational experience from the recommendation and account services.

```text
                  USER
                   │
                   ▼
             NEXT.JS FRONTEND
                   │
                   ▼
              FASTAPI BACKEND
                   │
          ┌────────┼─────────┐
          ▼        ▼         ▼
      DISCOVERY  ACCOUNTS  GIFT TOOLS
          │        │         │
          ▼        ▼         ▼
       GIFT IDEAS  SQLITE   BUNDLER
                           STUDIO
                           CALENDAR
                   │
                   ▼
             PERSONALISATION
```

The legacy catalogue-based recommendation workflow uses TF-IDF similarity and rule-based scoring. Gemini can optionally provide additional personalisation in that workflow.

The new conversational Gift Discovery experience also includes deterministic idea generation and does not require Gemini to produce its basic gift ideas.

---

# 🛠️ Technology Stack

| Technology | Role |
|---|---|
| Next.js | Web application frontend |
| React | Interactive user interface |
| TypeScript | Frontend logic and type safety |
| Python | Backend and recommendation services |
| FastAPI | Backend API |
| SQLite | Local application and account storage |
| TF-IDF | Catalogue-based text similarity |
| Cosine Similarity | Similarity-based ranking |
| Google Gemini | Optional generative personalisation |
| Playwright | Frontend end-to-end testing |
| Python unittest | Backend testing |

---

# ⚠️ Product Scope and Limitations

A few important distinctions:

- Gift ideas are not verified product listings.
- No live retailer provider is currently connected.
- Store buttons open the selected retailer's own search page.
- Prices and stock availability are not verified by GiftBro.
- Mock retailer data is development-only and is not real product data.
- Gift Bundler amounts are suggested budget shares, not retailer prices.
- Payments, checkout, order processing, courier management and delivery tracking are outside the current product scope.
- E-mail and push reminders are not implemented.
- The current source setup uses local SQLite storage. Production hosting and persistent managed-database migration still require separate configuration.

The bundled catalogue used by the legacy Streamlit application is example data, not live retailer inventory.

---

# 🗂️ Project Structure

```text
giftbro-ai/
│
├── accounts/                  # Account and recipient services
├── discovery/                 # Discovery and gifting logic
├── frontend/                  # Next.js application
│   ├── app/
│   ├── components/
│   └── lib/
│
├── ratelimit/                 # Rate-limiting implementation
├── scripts/                   # Development and test scripts
├── tests/                     # Python tests
│
├── screenshots/
│   └── giftbro-2.0/           # 28 product screenshots
│
├── assets/                    # Legacy application assets
├── docs/                      # Public technical documentation
│
├── api.py                     # API application
├── app.py                     # Legacy Streamlit application
├── database.py                # Legacy database services
├── recommender.py              # Legacy recommendation engine
├── requirements.txt
├── requirements.lock
├── README.md
└── DESIGN.md
```

---

# 💻 Getting Started

## Requirements

- Python 3.13
- Node.js and npm
- Git

## 1. Clone the repository

```bash
git clone https://github.com/singhaasveer-lab/giftbro-ai.git
cd giftbro-ai
```

## 2. Set up Python

Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1

python -m pip install pip==26.2.1
pip install -r requirements.lock
```

## 3. Configure the backend

Create a local environment file:

```powershell
Copy-Item .env.example .env
```

Configure the required local values using the comments in `.env.example` and the setup documentation.

Never commit `.env` or expose API keys.

For local testing without Gemini:

```powershell
$env:GIFTBRO_LLM = "0"
```

## 4. Start the backend

From the project root:

```powershell
uvicorn api:app --host 127.0.0.1 --port 8000
```

The API runs at:

`http://127.0.0.1:8000`

## 5. Configure the frontend

Open another terminal:

```powershell
cd frontend
Copy-Item .env.example .env.local
npm ci
```

Configure the server-side frontend API key as described in the environment example.

## 6. Start the frontend

```powershell
npm run dev -- --hostname 127.0.0.1
```

Open:

`http://localhost:3000`

The frontend and backend should both be running for the full experience.

---

# 🧪 Testing

## Python tests

From the project root:

```bash
python -m unittest discover -s tests -v
```

## Frontend end-to-end tests

```bash
cd frontend

npm ci
npm run test:e2e:install
npm run build
npm run test:e2e
```

The browser tests use isolated test services and mock data. They do not require live retailer integrations.

---

# 📚 Documentation

| Document | Description |
|---|---|
| [DESIGN.md](DESIGN.md) | GiftBro visual design system |
| [Accounts documentation](docs/ACCOUNTS.md) | Account functionality and privacy |
| [Rate limiting](docs/RATE_LIMITING.md) | Rate-limit configuration |
| [SMTP setup](docs/SMTP_SETUP.md) | Optional e-mail configuration |
| [Accessibility checklist](docs/ACCESSIBILITY_MANUAL_CHECKLIST.md) | Manual accessibility review |
| [Security policy](SECURITY.md) | Reporting security vulnerabilities |
| [Screenshot gallery index](screenshots/giftbro-2.0/README.md) | Full visual gallery |

---

# 👨‍💻 About the Project

GiftBro AI is an independent software project focused on making gifting more thoughtful through personalisation, organisation and recommendation systems.

**Repository:** [github.com/singhaasveer-lab/giftbro-ai](https://github.com/singhaasveer-lab/giftbro-ai)

Built and maintained by **Aasveer Singh**.

---

<p align="center">
  <b>Gift thoughtfully. Plan beautifully. 🎁</b>
</p>
