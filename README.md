<p align="center">
  <img src="static/assets/branding/logo/paisaflow-primary-logo.png" alt="PaisaFlow Logo" width="220" />
</p>

# PaisaFlow — Personal Expense Tracker & Wealth Intelligence Suite

An institutional-grade personal expense, cash flow, and wealth analytics web application built with **Python 3.11+**, **Django 5.1+**, **Tailwind CSS**, **Alpine.js**, **Chart.js**, and **Lucide Icons**. Engineered for the Indian financial ecosystem with native INR (`₹`) formatting (`Lakhs` / `Crores`), UPI payment rails, multi-account passbooks, credit card billing cycles, multi-period spend analytics, and strict per-user data isolation.

<div align="center">
  <img src="static/assets/branding/paisaflow-hero.svg" width="100%" alt="PaisaFlow Animated Hero Banner" />
</div>

> [!NOTE]
> All application routes enforce authentication via Django's `LoginRequiredMiddleware`, and every query, export, reset control, and API response is strictly scoped to the signed-in user.

---

## 📑 Table of Contents

- [Product Screenshots](#screenshots)
- [Highlights & Key Capabilities](#highlights)
- [Architecture & Tech Stack](#architecture)
- [Repository Structure](#structure)
- [Getting Started](#getting-started)
- [Configuration](#configuration)
- [Key Routes & Modules](#routes)
- [Keyboard Shortcuts](#shortcuts)
- [Testing & Quality Checks](#testing)
- [Author](#author)
- [License](#license)

---

<a id="screenshots"></a>
## 🖼️ Product Screenshots

**Executive Financial Dashboard (`/`)** — Live monthly consumption pace, remaining safe-to-spend allowance, SIP wealth tracking, net liquidity, and interactive Chart.js cash flow analytics:

<p align="center">
  <img src="static/assets/branding/screens/Screenshot%202026-12-02%20at%2012.53.40%E2%80%AFPM.png" alt="PaisaFlow Executive Dashboard" width="100%" />
</p>

<table>
  <tr>
    <td width="50%" valign="top">
      <p align="center"><strong>Sign-In &amp; Multi-Account Preview (<code>/accounts/login/</code>)</strong></p>
      <img src="static/assets/branding/screens/Screenshot%202026-12-02%20at%2012.53.15%E2%80%AFPM.png" alt="PaisaFlow Login Terminal" width="100%" />
    </td>
    <td width="50%" valign="top">
      <p align="center"><strong>Accounts, Credit Card Cycles &amp; Privacy Blur (<code>/accounts/</code>)</strong></p>
      <img src="static/assets/branding/screens/Screenshot%202026-12-02%20at%201.00.32%E2%80%AFPM.png" alt="PaisaFlow Accounts & Credit Cards with Privacy Mode" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <p align="center"><strong>Categories &amp; Payment Rails Directory (<code>/categories/</code>)</strong></p>
      <img src="static/assets/branding/screens/Screenshot%202026-12-02%20at%2012.54.32%E2%80%AFPM.png" alt="PaisaFlow Categories & Payment Methods" width="100%" />
    </td>
    <td width="50%" valign="top">
      <p align="center"><strong>Profile, Financial Benchmarks &amp; Controls (<code>/profile/</code>)</strong></p>
      <img src="static/assets/branding/screens/Screenshot%202026-12-02%20at%201.01.27%E2%80%AFPM.png" alt="PaisaFlow Profile & Account Controls" width="100%" />
    </td>
  </tr>
</table>

---

<a id="highlights"></a>
## ✨ Highlights & Key Capabilities

<div align="center">
  <img src="static/assets/branding/paisaflow-capabilities.svg" width="100%" alt="PaisaFlow Capabilities Constellation" />
</div>

### 🔐 Multi-User Authentication & Workspace Isolation
- **Login, Sign Up & Password Recovery:** Custom authentication views at `/accounts/login/` (with 14-day **Remember Me** session persistence), `/accounts/signup/`, and self-service password reset (`/accounts/password-reset/`).
- **Zero-Touch Workspace Provisioning:** New signups automatically run `provision_default_user_workspace()` to initialize profile defaults, standard Indian expense/savings categories, payment methods, and starter accounts.
- **Strict Ownership Enforcement:** Every account, transaction, transfer, recurring template, budget, notification, and JSON/CSV export is scoped to `request.user` (`404` on unauthorized object access).

### 📊 Executive Dashboard (`/`)
- **4 Executive KPI Cards:** Total Consumption Spend, Remaining Budget & Daily Safe-to-Spend allowance, Investments & SIPs (separated from consumption limits), and Top Spend Category.
- **Net Liquidity Banner:** Live rollup of Bank + Cash balances minus Credit Card liabilities.
- **3 Interactive Visualizations:** Category Allocation Donut, Daily Cumulative Spend vs. Linear Pace Line, and 6-Month Rolling Spend vs. Savings Bar (`Chart.js` with auto Light/Dark palette sync).
- **Recurring Bills & Budget Health:** Track category utilization bars and generate pending monthly bills in one click.

### 📈 Spend Analytics & Reports (`/analytics/`)
- **Flexible Period Presets:** Analyze spending across `This Cycle`, `3M`, `6M`, Indian Financial Year (`FY`), `12M`, `All Time`, or any `Custom Range` (`start_date`–`end_date`), further filterable by **Category Type** (`All Outflows`, `Consumption Only`, `Savings & SIPs Only`) and individual **Account**.
- **Automated Smart Insights:** Narrative callouts highlighting top category concentration, peak spending day, Fixed vs. Discretionary split, and primary payment rail.
- **4 Multi-Period Charts:** Monthly Cash Flow Trajectory (`Income Inflow`, `Consumption Spend`, `Savings & SIPs`), Top Category Mix Donut, Mon–Sun Day-of-Week Spending Rhythm (weekday vs. weekend share), and Payment Rail horizontal distribution.
- **Deep Leaderboards & Portability:** Clickable Category Leaderboard (drills into filtered ledger), Outflows by Account (links to Account Passbook), Top 10 Payees/Merchants, `#Tag` spend breakdown, Print Report (`window.print()`), and date-scoped CSV Export.

<div align="center">
  <img src="static/assets/branding/paisaflow-cycle-walkthrough.svg" width="100%" alt="PaisaFlow Monthly Cash-Flow Cycle Walkthrough" />
</div>

### 🏦 Multi-Account Engine & Running Passbooks (`/accounts/`, `/accounts/<pk>/`)
- **Account Types:** Real-time balance tracking across **Bank Accounts**, **Credit Cards**, **Cash Wallets**, and **Digital Wallets / UPI Lite**.
- **Credit Card Billing Cycle Intelligence:** Tracks statement closing dates, payment due countdowns, utilization ratios (`<30%` optimal, `30–70%` warning, `>70%` critical), and billed vs. unbilled splits.
- **Zero Double-Counting Invariant:** Credit card bill settlements (`CC_BILL_PAYMENT`) reduce bank cash and card debt without inflating monthly consumption spend or budget bars.
- **Running Passbook Statements (`/accounts/<pk>/`):** Chronological statement view combining deposits, transfers, card settlements, and expenses with row-by-row running balances and type/search filters.
- **1-Click Cash Flow Modals:** Deposit/Income, Self Transfer, and Pay Card Bill workflows.

### 🧾 Transactions Ledger & Statement Portability (`/transactions/`, `/import-export/`)
- **Executive Summary Strip:** Real-time Filtered Total, Consumption Spend, Savings & SIPs, and Average Ticket / Recurring summary for the active query.
- **2-Tier Command Filter Bar:** Keyword search (`title`, `notes`, `#tags`, `receipt_ref`), segmented date mode (`Cycle` / `All Time` / `Custom`), Account, Consumption/Savings Type, Sort selector, and a collapsible **Filters** drawer (Payment Rail, Min/Max `₹`, Multi-select Categories, `Recurring Bills Only`).
- **Desktop Table & Mobile Cards:** Respects user table density (`comfortable` vs. `compact`), renders clickable `#tag` filters and Account Passbook links, supports bulk select/delete, and adapts cleanly to mobile cards.
- **CSV Statement Import & Export:** Upload bank/card CSV statements with keyword auto-categorization (e.g., Swiggy/Zomato, Shell/HPCL, Zerodha/Groww), interactive review preview (`import_preview.html`), and UTF-8 BOM CSV exports (`/export/csv/`).

### ⚙️ Profile, Live Alerts & Data Governance (`/profile/`)
- **Financial & Display Preferences:** Configurable salary cycle start day (`1–28`), monthly income & savings target calculator, budget alert threshold, upcoming bill reminder window, table density, default Light/Dark theme, and default Privacy Blur.
- **Live Notification Bell:** Header popover driven by `get_user_notifications()` alerting on budget thresholds, upcoming/overdue recurring bills, and high credit card utilization.
- **Security & Scoped Resets:** In-app password change (session-preserving), 1-click workspace JSON backup (`/profile/backup-json/`), Scoped Month Reset (`RESET MONTH`), and Danger Zone Account Reset (`ledger_only` or `full_workspace` with `RESET ACCOUNT` + password check).

### ⚡ Ergonomics & Command Palette
- **Instant Privacy Mask:** Header toggle immediately blurs monetary amounts (`₹ •••••`).
- **`⌘K` / `Ctrl+K` Command Palette:** Jump to any page, account passbook, quick action, or trigger a ledger search directly from the keyboard.

---

<a id="architecture"></a>
## 🏗️ Architecture & Tech Stack

<div align="center">
  <img src="static/assets/branding/paisaflow-architecture.svg" width="100%" alt="PaisaFlow Architecture Walkthrough" />
</div>

```mermaid
flowchart LR
    UI["Browser UI<br/>(Tailwind CSS + Alpine.js + Chart.js)"] --> MW["Django Auth & Security<br/>(LoginRequiredMiddleware + CSRF)"]
    MW --> Views["Views & JSON Endpoints<br/>(tracker/views.py)"]
    Views --> Services["Domain & Analytics Engine<br/>(tracker/services.py)"]
    Services --> ORM["Django ORM<br/>(tracker/models.py)"]
    ORM --> DB[("SQLite DB<br/>(db.sqlite3)")]
```

| Layer | Technologies | Notes |
|---|---|---|
| **Backend** | Python 3.11+, Django >= 5.1.0 | Uses `LoginRequiredMiddleware` & strict per-user ORM scoping |
| **Config** | `python-dotenv >= 1.0.1` | Loads environment variables from `.env` in `core/settings.py` |
| **Styling & Theme** | Tailwind CSS (CDN), Inter & Plus Jakarta Sans | Light/Dark mode persisted via `localStorage` & `UserProfile` |
| **Client Reactivity** | Alpine.js 3.x | Slide-over Quick Add/Edit drawer, Command Palette, modals, privacy mode |
| **Data Visualizations** | Chart.js 4.x | Safe `|json_script` serialization + live `theme-changed` re-rendering |
| **Icons** | Lucide Icons | Vector iconography across navigation, alerts, and cards |

---

<a id="structure"></a>
## 📁 Repository Structure

```text
paisaflow/
├── core/
│   ├── settings.py                 # Env loading, Asia/Kolkata timezone, LoginRequiredMiddleware, SQLite config
│   ├── urls.py                     # Admin, login/signup/password-reset auth routes, and tracker include
│   ├── wsgi.py / asgi.py
├── tracker/
│   ├── models.py                   # Account, AccountTransfer, UserProfile, Expense, Category, PaymentMethod, MonthlyBudget, RecurringTemplate
│   ├── services.py                 # Account balances, CC cycle math, passbook ledger, multi-period analytics, alerts, resets, JSON backup
│   ├── forms.py                    # Auth, Expense, Account, Transfer, Budget, Recurring, Category, CSV & Profile forms
│   ├── views.py                    # Dashboard, Analytics, Accounts & Passbook, Transactions, Budgets, Recurring, CSV & Profile views
│   ├── urls.py                     # App URL patterns (`app_name = 'tracker'`)
│   ├── context_processors.py       # Global nav year/month cycle dates, UserProfile, & live notifications context
│   ├── templatetags/
│   │   └── currency_tags.py        # `inr_currency`, `inr_raw`, `inr_compact`, `percentage`, `clamp_percent`
│   ├── management/commands/
│   │   └── seed_data.py            # Management command to seed sample accounts, categories, budgets & history
│   ├── migrations/                 # Schema migrations (0001–0004)
│   └── tests.py                    # Unit & integration test suite (41 tests)
├── templates/
│   ├── base.html                   # App shell, Dark Mode, Privacy Mask, keyboard shortcuts & toasts
│   ├── components/
│   │   ├── header.html             # Sticky header: Month Navigator, search trigger, Notifications popover, Privacy & Theme toggles
│   │   ├── sidebar.html            # Desktop sidebar, mobile drawer, and mobile bottom nav
│   │   ├── command_palette.html    # Cmd/Ctrl+K quick navigation & ledger search modal
│   │   ├── expense_slideover.html  # Slide-over Quick Add & Edit transaction drawer
│   │   └── toast.html              # Toast notification stack
│   ├── registration/               # Branded auth layout, login, signup & password reset templates
│   └── tracker/                    # Dashboard, Analytics, Accounts, Account Detail, Transactions, Budgets, Recurring, Categories, Import/Export, Profile
├── static/assets/branding/         # Favicons, icons, logos, and product screenshots (`screens/`)
├── manage.py
├── requirements.txt
├── .env.example
└── README.md
```

---

<a id="getting-started"></a>
## 🚀 Getting Started

### 1. Prerequisites
- **Python 3.11+** (`python3 --version`)

### 2. Create & Activate a Virtual Environment

**macOS / Linux:**
```bash
python3 -m venv venv
source venv/bin/activate
```

**Windows (Command Prompt):**
```cmd
python -m venv venv
venv\Scripts\activate.bat
```

**Windows (PowerShell):**
```powershell
python -m venv venv
venv\Scripts\Activate.ps1
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables
```bash
cp .env.example .env
```
Edit `.env` if needed (see [Configuration](#configuration)).

### 5. Apply Database Migrations
```bash
python manage.py migrate
```

### 6. Seed Sample Financial Data (Optional)
Populate realistic Indian accounts, credit cards, categories, budgets, recurring templates, and multi-month transactions for a demo user:
```bash
# Default user: username='demo', password='paisaflow123'
python manage.py seed_data

# Or specify a custom username and password:
python manage.py seed_data --username demo --password paisaflow123
```
*(Alternatively, start the server and register a fresh isolated workspace at `/accounts/signup/`.)*

### 7. Start the Development Server
```bash
python manage.py runserver
```
Open **[http://127.0.0.1:8000/](http://127.0.0.1:8000/)** in your browser.

---

<a id="configuration"></a>
## ⚙️ Configuration

Environment variables read by [`core/settings.py`](core/settings.py) via `python-dotenv`:

| Variable | Default / `.env.example` | Description |
|---|---|---|
| `SECRET_KEY` | Dev fallback key | Django cryptographic secret key |
| `DEBUG` | `True` | Enables debug mode when `true`, `1`, or `yes` |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated list of allowed hostnames |
| `EMAIL_BACKEND` | `django.core.mail.backends.console.EmailBackend` | Password reset email backend (console in local dev, swappable to SMTP) |
| `DEFAULT_FROM_EMAIL` | `PaisaFlow Security <security@paisaflow.local>` | Sender header for password reset emails |

> [!TIP]
> `.env.example` includes `DATABASE_URL=sqlite:///db.sqlite3` as a placeholder, while `core/settings.py` currently configures `django.db.backends.sqlite3` at `BASE_DIR / 'db.sqlite3'` directly (`TIME_ZONE = 'Asia/Kolkata'`, `LANGUAGE_CODE = 'en-in'`).

---

<a id="routes"></a>
## 🗺️ Key Routes & Modules

| Route | URL Name / View | Purpose |
|---|---|---|
| `/` | `tracker:dashboard` | Monthly executive dashboard, 4 KPIs, 3 Chart.js charts, budget & bill status |
| `/analytics/` | `tracker:analytics` | Multi-period spend analytics, insights, 4 charts, category/merchant/`#tag` leaderboards |
| `/transactions/` | `tracker:transactions` | Searchable ledger, KPI strip, advanced filter drawer, bulk delete, mobile cards |
| `/accounts/` | `tracker:accounts` | Bank, wallet & credit card balances, utilization, deposit/transfer/pay-card actions |
| `/accounts/<pk>/` | `tracker:account_detail` | Running-balance chronological passbook statement for a single account |
| `/budgets/` | `tracker:budgets` | Category budget limits, monthly cap & 1-click previous month clone |
| `/recurring/` | `tracker:recurring` | Recurring bill templates, active toggle & 1-click monthly bill generation |
| `/categories/` | `tracker:categories` | Expense/Savings categories and payment rail management |
| `/import-export/` | `tracker:import_export` | CSV statement upload, keyword auto-categorization preview & commit |
| `/export/csv/` | `tracker:csv_export` | UTF-8 BOM CSV export of filtered transactions |
| `/profile/` | `tracker:profile` | Cycle settings, targets, password change, JSON backup & scoped resets |
| `/profile/backup-json/` | `tracker:export_backup_json` | Instant 1-click JSON workspace backup download |
| `/api/accounts/<pk>/info/` | `tracker:api_account_info` | Real-time JSON balance & credit card utilization endpoint for UI drawers |
| `/accounts/login/` | `login` | Sign in with Remember Me persistence |
| `/accounts/signup/` | `signup` | Self-service user registration with isolated workspace provisioning |
| `/accounts/password-reset/` | `password_reset` | Self-service password recovery flow |

---

<a id="shortcuts"></a>
## ⌨️ Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| **`N`** | Open Quick Add Expense slide-over drawer (when not focused in an input) |
| **`Cmd + K`** / **`Ctrl + K`** | Open the global Command Palette (`command_palette.html`) |
| **`Esc`** | Close active Command Palette or Quick Add/Edit drawer |

---

<a id="testing"></a>
## 🧪 Testing & Quality Checks

The automated suite in [`tracker/tests.py`](tracker/tests.py) contains **41 tests** covering INR formatting, account balances, credit card cycles, zero double-counting card payments, budget pacing, savings vs. consumption separation, idempotent recurring bill generation, CSV statement parsing, user auth & multi-user isolation, profile controls, live notifications, account passbooks, spend analytics, and the redesigned transactions ledger.

Run Django system checks and the full test suite:
```bash
# With venv active:
python manage.py check && python manage.py test

# Or directly via the workspace venv:
./venv/bin/python manage.py check && ./venv/bin/python manage.py test
```

---

<a id="author"></a>
## ✍️ Author

**Shreesha Gundmi**

---

<a id="license"></a>
## 📄 License

This project is licensed under the MIT License.
