# IRCTC RailCloud Reservation & Operations Platform — Complete Technical Documentation

**Release:** Version `2.12.2`  
**Repository:** `TrainApp` (`https://github.com/ajin16/TrainApp`)  
**Stack:** Python `3.12.8`, Flask `3.1.3`, Flask-SQLAlchemy `3.1.1`, SQLAlchemy `2.0.52`, Werkzeug `3.1.8`, Flask-Migrate `4.1.0` (Alembic), `psycopg2-binary`, `python-dotenv`, Gunicorn `23.0.0`, Jinja2, Bootstrap `5.3.2`, Font Awesome `6.5.1`  
**Deployment Target:** Render Cloud Web Service + Aiven Cloud PostgreSQL 18.7 (`sslmode=require`, zero local `.db`, `.sqlite`, or `.sql` database files in runtime).

---

## 1. Executive Summary & Evolution

### 1.1 Platform Purpose
`TrainApp` (**IRCTC RailCloud**) is a full-stack Indian Railways ticket reservation, seat allocation, and operations control platform modeled closely on **IRCTC** workflows and backed strictly by remote Cloud PostgreSQL. It enforces clean role separation between two workspaces:

1. **Passenger Portal (`user_bp`, `tools_bp`):**
   - Point-to-point & **intermediate-station** train search across flagship South Indian express corridors connecting **Trivandrum, Mangalore, Bengaluru, and Chennai** plus intermediate halts.
   - **30-Day Advance Reservation Period (`ARP`):** Bookings allowed from `today` through `today + 30 days`.
   - Six IRCTC quotas: General (`GN`), Tatkal (`TQ`), Premium Tatkal (`PT`), Current Booking (`CB`), Ladies (`LD`), and Senior Citizen / Lower Berth (`SS`).
   - Coach-by-coach **Live Chart Vacancy** explorer with exact berth selection (`preferred_seat_no`).
   - **Master Passenger List** (`1-tap` Tatkal/Regular form autofill), **IRCTC e-Wallet** (`₹0` gateway fee + instant cancellation refunds), **UPI AutoPay mandates** (`₹0` gateway fee), **Optional Travel Insurance** (`₹10,00,000` accidental cover at `₹0.45/passenger`), and **VIKALP Alternate Train Scheme** (automatic `₹0` transfer of waitlisted bookings at charting).
   - **12-Language UI (`en` + 11 Indian Languages)** stored in PostgreSQL (`languages`, `ui_translations`), **IRCTC Rail Connect Mobile UI** (`/rail-connect`), and **Ask Disha 2.0 Rail Assistant** (`/api/ask-disha/chat`).

2. **Railway Operations Control Center (`admin_bp`):**
   - Strict admin isolation: administrator accounts have **no user booking, wallet, or master passenger privileges** (blocked at routes & navbars) and focus exclusively on railway network operations.
   - Real-time KPI summary (revenue, CNF/RAC/WL headcounts, active fleet, station count).
   - **T-8 Hours Departure & Charting Radar** monitoring departures over the next 48 hours, with automated 60-second background daemon sweeping, manual charting triggers, printable station chart slips, train/route timetable builder, coach quota editor, global PNR ledger, and 5-day retention policy triggers.

### 1.2 Project Evolution Milestones
- **Core Booking & Cascade Engine:** Implemented station halts, distance scaling, class fare calculation, CNF/RAC/WL allocation, and cascading ticket cancellations (`RAC → CNF`, `WL → RAC`).
- **Cloud PostgreSQL & Migration Hardening:** Migrated from local files / legacy drivers exclusively to TLS-encrypted Aiven Cloud PostgreSQL (`sslmode=require`, `psycopg2-binary`), with Alembic baseline revision (`c4e8a92b1d7f`), destructive-action guards (`SKIP_CREATE_ALL`), and idempotent `seed_if_empty()`.
- **T-8 Hours Automated Charting & 5-Day Retention:** Transitioned automated chart preparation to `AUTO_CHART_HOURS_BEFORE = 8`, enforced 30% Tatkal quota segregation, added 5-day booking archival/purge CLI & UI controls, and enforced 5-minute (`300s`) session inactivity timeout.
- **Train-Only Streamlining & Render Optimization (`v2.12.2`):** Removed legacy non-train modules (catering, stays, air/bus, hotels, tours, loyalty cards, Rail Madad, container manifests), redesigned `static/css/style.css` and templates, and added `render.yaml`, `build.sh`, `Procfile`, `.python-version`, `gunicorn.conf.py`, plus `APP_VERSION = '2.12.2'`.
- **PostgreSQL Corridor Dataset & `Admin` OCC Setup (`Current`):** Expanded ARP to **30 days** (`MAX_ADVANCE_BOOKING_DAYS = 30`), curated `3` flagship Express trains (`12624`, `16316`, `16603`) across `34` stations connecting **Trivandrum, Mangalore, Bengaluru, and Chennai** with intermediate stops, provisioned privileged `Admin` (`admin@123`) plus `9` passenger profiles, and prioritized `DB_*` / `DATABASE_URL` and Render Secret Files (`/etc/secrets/.env` and `/etc/secrets/.env.render`).

---

## 2. Complete Project Structure

| File / Directory | Role & Responsibility |
| :--- | :--- |
| `app.py` | Flask application factory (`create_app`), `ProxyFix`, global context injection (`120s` station cache, i18n `t()`, `arp_max_days`), security & static cache headers, `/health` endpoint, CLI commands, smart schema bootstrap (`_run_safe_schema_sync`), `fcntl` leader-locked `AutoChartDaemon`. |
| `config.py` | Loads `.env` / `.env.render` and Render Secret Files (`/etc/secrets/.env`, `/etc/secrets/.env.render` with `override=True`), resolves PostgreSQL URI (`_extract_pg_env`, `resolve_database_uri`), creates target DB if missing (`ensure_database_exists`), sets SQLAlchemy pool options & session cookie policy. |
| `models.py` | SQLAlchemy ORM definitions for all **17 tables**, composite indexes, foreign keys, cascades, and password helpers. |
| `routes/auth_routes.py` | `auth_bp`: Login (`/login`), Registration (`/register`), Logout & inactivity timeout handling (`/logout`). |
| `routes/user_routes.py` | `user_bp`: Search, Chart Vacancy, Multi-step Booking & Payment checkout, Vikalp opt-in, PNR enquiry, My Bookings (`5-day` retention filter), E-Ticket (ERS), Passenger Cancellation, Train Schedule lookup, Rail Connect mobile view. |
| `routes/rail_tools_routes.py` | `tools_bp`: 12-language switcher, Web/Mobile channel toggle, Master Passenger List CRUD, e-Wallet top-up & UPI AutoPay mandate management, Ask Disha 2.0 JSON chat/history endpoints. |
| `routes/admin_routes.py` | `admin_bp` (`/admin`): Operations Dashboard, Fleet & Route Timetable CRUD, Coach Quota configurator, Station Master CRUD, T-8h Charting Operations & Printable Chart Slips, Global Bookings Ledger, PNR Cancellation Auditor, User Registry, System Policies Console. |
| `services/booking_service.py` | Core constants (`MAX_ADVANCE_BOOKING_DAYS = 30`, `TATKAL_OPEN_TIME = 10:00`, `INSURANCE_SUM_INSURED = 1000000.0`), ARP/TQ/PT/CB validators, fare & surge calculators, SQL `RouteStation` self-join search, berth preference matcher, `book_ticket()`, `get_chart_vacancies()`, `find_alternate_trains_for_route()`, 5-day retention jobs. |
| `services/cancellation_service.py` | Cancellation fee calculator, `promote_rac_and_wl()` cascade engine, instant e-Wallet refund credits, and linked Insurance policy cancellation. |
| `services/chart_service.py` | `AUTO_CHART_HOURS_BEFORE = 8`, Vikalp zero-cost transfer engine (`_try_vikalp_transfer_wl_booking`), idempotent `prepare_reservation_chart()`, T-8h departure radar (`get_upcoming_train_chart_statuses()`), `get_full_passenger_chart()`. |
| `services/ticket_service.py` | PNR/passenger badge formatter, visual bay matrix generator (`get_coach_bay_matrix()`), ERS slip summary builder (`get_ticket_summary()`). |
| `services/wallet_service.py` | `MasterPassenger`, `Wallet`, `WalletTransaction`, and `AutopayMandate` CRUD and balance debit/credit helpers. |
| `services/disha_service.py` | Rule-based NLP query router for Ask Disha 2.0 (`PNR_CHECK`, `REFUND_TRACK`, `CANCELLATION`, `TRAIN_SEARCH`, `WALLET_CHECK`, `VIKALP_CHART`, `GREETING`) with persistent `AssistantLog` history. |
| `services/i18n_service.py` | PostgreSQL-backed `30s` TTL cache (`_lang_cache`) delivering `English + 11 Indian languages` translations with graceful fallback. |
| `seed_data.py` | CLI `--reset` / startup `seed_if_empty()` seeder for `10` default users (`Admin` + `9` passengers), `34` KL/TN/KA stations, `3` corridor express trains (`12624`, `16316`, `16603`; `53` halts, `11` class configs), and `49` real-world bookings across Days `0..30`. |
| `seed_support.py` | Idempotent seeder for `12` languages, `144` UI translations, demo e-Wallets, NPCI UPI AutoPay mandates, and Master Passengers. |
| `static/css/style.css` | Self-contained modern design system (navy `#071226`, cobalt `#1d5bd6`, saffron `#f97316`, SVG mesh hero, pill tabs, coach berth chips, print media stylesheet). |
| `static/js/main.js` | Station swap handler and dynamic 1–6 passenger row builder on booking form. |
| `templates/` | Jinja2 views under `base.html`, `auth/`, `user/` (`13` views), `admin/` (`10` views), and `errors/` (`404.html`, `500.html`). |
| `migrations/` | Flask-Migrate/Alembic repository with clean baseline revision `c4e8a92b1d7f`. |
| `tests/test_irctc_engine.py` | **27 automated tests** executed against an isolated PostgreSQL `trainapp_test` database. |
| `render.yaml`, `build.sh`, `Procfile`, `.python-version`, `gunicorn.conf.py` | Render deployment blueprint, Unix LF build script, Gunicorn worker/thread config (`$PORT=10000`, `2` workers × `4` `gthread` threads). |

---

## 3. System Architecture & Security Model

### 3.1 High-Level Component Topology

```mermaid
flowchart TD
    subgraph ClientLayer["Client & Channels"]
        UI_Web["Desktop Web Browser"]
        UI_Mob["Rail Connect Mobile UI (/rail-connect)"]
        UI_Admin["Admin Operations Center (/admin)"]
        UI_Disha["Ask Disha 2.0 Chat Widget"]
    end

    subgraph PresentationLayer["Flask Blueprints (ProxyFix + Security Headers)"]
        AuthBP["auth_bp (/login, /register, /logout)"]
        UserBP["user_bp (Search, Vacancy, Book, Pay, PNR, Cancel, Schedule)"]
        ToolsBP["tools_bp (/set-language, /channel-mode, /master-passengers, /wallet, /api/ask-disha/*)"]
        AdminBP["admin_bp (/admin/dashboard, trains, stations, chart, bookings, users, policies)"]
    end

    subgraph ServiceLayer["Domain Services Layer"]
        BookSvc["booking_service.py (ARP, TQ/PT/CB, Search, Fare, Seats)"]
        CancelSvc["cancellation_service.py (Refunds, RAC->CNF, WL->RAC)"]
        ChartSvc["chart_service.py (T-8h Auto-Chart, Vikalp Transfer, Chart Slip)"]
        TicketSvc["ticket_service.py (ERS Summary, Visual Coach Bay Matrix)"]
        WalletSvc["wallet_service.py (e-Wallet, AutoPay, Master List)"]
        DishaSvc["disha_service.py (NLP Intent Router + Logs)"]
        I18nSvc["i18n_service.py (12 Languages, 30s TTL Cache)"]
    end

    subgraph BackgroundAndConfig["Runtime, Config & Background Jobs"]
        Cfg["config.py (DB_* / /etc/secrets/.env* / DATABASE_URL)"]
        Daemon["AutoChartDaemon (60s poll, T-8h chart + 5d purge, fcntl lock)"]
        CLI["Flask CLI (auto-chart, archive-transactions, delete-old-history)"]
    end

    subgraph Persistence["Aiven Cloud PostgreSQL 18.7 (TLS sslmode=require)"]
        DB[("defaultdb Schema (17 Tables + alembic_version)\nSQLAlchemy QueuePool: size=4, overflow=4, LIFO, recycle=280s")]
    end

    UI_Web --> UserBP
    UI_Web --> ToolsBP
    UI_Mob --> UserBP
    UI_Disha --> ToolsBP
    UI_Admin --> AdminBP

    AuthBP --> DB
    UserBP --> BookSvc
    UserBP --> CancelSvc
    UserBP --> TicketSvc
    UserBP --> WalletSvc
    ToolsBP --> WalletSvc
    ToolsBP --> DishaSvc
    AdminBP --> ChartSvc
    AdminBP --> CancelSvc
    AdminBP --> BookSvc

    ServiceLayer --> DB
    Daemon --> ChartSvc
    Daemon --> BookSvc
    CLI --> ServiceLayer
    Cfg --> DB
```

### 3.2 Security & Concurrency Controls
1. **Password Hashing:** `werkzeug.security.generate_password_hash` (`scrypt`) & `check_password_hash`.
2. **Role-Based Access & Strict Workspace Separation:**
   - `@login_required` protects booking, payment, Vikalp, ticket details, cancellation, Master Passengers, and e-Wallet pages.
   - Ticket access (`/ticket/<id>`, `/cancel/<id>`, `/vikalp/<id>`) enforces ownership (`booking.user_id == session['user_id'] or session.get('role') == 'admin'`).
   - `@admin_required` enforces `session.get('role') == 'admin'` on every `/admin/*` route.
   - Admin accounts calling passenger booking (`/book/<id>`), payment (`/payment`), Master Passenger (`/master-passengers`), or Wallet (`/wallet`) routes are redirected back to `/admin/dashboard`.
3. **5-Minute Inactivity Auto-Timeout (`@app.before_request`):**
   - `PERMANENT_SESSION_LIFETIME = timedelta(minutes=5)`.
   - Every authenticated non-static, non-`/health` request checks `time.time() - session['last_activity'] > 300`; expired sessions are cleared via `session.clear()` and redirected to `/login?reason=timeout`.
4. **HTTP Security & Static Caching Headers (`@app.after_request`):**
   - `X-Content-Type-Options: nosniff`
   - `X-Frame-Options: SAMEORIGIN`
   - `X-XSS-Protection: 1; mode=block`
   - `Referrer-Policy: strict-origin-when-cross-origin`
   - Static `/static/*` responses include `Cache-Control: public, max-age=86400` (`SEND_FILE_MAX_AGE_DEFAULT = 86400`).
   - `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = 'Lax'`, and `SESSION_COOKIE_SECURE = True` automatically when `RENDER` env var is truthy.
5. **Proxy & Worker Coordination:**
   - `ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)` honors Render's edge HTTPS headers.
   - `_acquire_daemon_leader_lock()` uses Linux `fcntl.flock(..., LOCK_EX | LOCK_NB)` on `/tmp/trainapp_autochart.lock` so only **one** Gunicorn worker runs the `AutoChartDaemon` loop (60s interval, `8s` startup delay).

---

## 4. Complete Database Schema (17 Tables)

All tables use remote Cloud PostgreSQL 18.7 with UTF-8 encoding. No SQLite, `.db`, or MySQL drivers are allowed (`resolve_database_uri` explicitly raises `RuntimeError` if `sqlite` or `mysql` URLs are supplied).

### 4.1 Full Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ bookings : "places"
    users ||--o{ master_passengers : "saves"
    users ||--o| wallets : "owns"
    users ||--o{ autopay_mandates : "authorizes"
    users ||--o{ insurance_policies : "holds"
    users ||--o{ assistant_logs : "chats"

    stations ||--o{ trains : "origin / destination"
    stations ||--o{ route_stations : "halt station"
    stations ||--o{ bookings : "from / to station"

    trains ||--o{ route_stations : "timetable"
    trains ||--o{ coach_quota_configs : "class capacity"
    trains ||--o{ bookings : "reserved on"
    trains ||--o{ chart_logs : "charted run"
    trains ||--o{ vikalp_selections : "alternate option"

    bookings ||--o{ passengers : "includes"
    bookings ||--o{ vikalp_selections : "opts into"
    bookings ||--o| insurance_policies : "covered by"

    wallets ||--o{ wallet_transactions : "records"
    languages ||--o{ ui_translations : "localizes"

    users {
        int id PK
        string username UK
        string email UK
        string password_hash
        string full_name
        string phone
        string role
        string preferred_language
        datetime created_at
    }
    stations {
        int id PK
        string code UK
        string name
        string city
        string state
    }
    trains {
        int id PK
        string train_number UK
        string name
        int source_station_id FK
        int destination_station_id FK
        string operating_days
        boolean is_active
        datetime created_at
    }
    route_stations {
        int id PK
        int train_id FK
        int station_id FK
        int stop_number
        float distance_km
        string arrival_time
        string departure_time
        int day_number
    }
    coach_quota_configs {
        int id PK
        int train_id FK
        string travel_class
        int total_cnf_seats
        int total_rac_seats
        int total_wl_seats
        float base_fare_per_km
    }
    bookings {
        int id PK
        string pnr UK
        int user_id FK
        int train_id FK
        int from_station_id FK
        int to_station_id FK
        date journey_date
        string travel_class
        string quota
        float total_fare
        datetime booking_time
        string status
        boolean chart_prepared
        boolean is_archived
        datetime archived_at
        string booking_channel
        string payment_method
        float gateway_fee
        boolean vikalp_opted
        string vikalp_transferred_from_pnr
        boolean travel_insurance_opted
        float insurance_premium
    }
    passengers {
        int id PK
        int booking_id FK
        string name
        int age
        string gender
        string berth_preference
        string booking_status
        string current_status
        string coach_no
        int seat_no
        string berth_type
        int rac_wl_number
        boolean is_cancelled
        float refund_amount
        datetime cancelled_at
    }
    chart_logs {
        int id PK
        int train_id FK
        date journey_date
        datetime prepared_at
        int total_passengers
        int cnf_count
        int rac_count
        int wl_count
        int auto_cancelled_wl_count
    }
    languages {
        int id PK
        string code UK
        string name
        string native_name
        boolean is_active
        int display_order
    }
    ui_translations {
        int id PK
        string language_code FK
        string trans_key
        string trans_value
    }
    vikalp_selections {
        int id PK
        int booking_id FK
        int alternate_train_id FK
        date alternate_journey_date
        string status
        string transferred_pnr
        datetime created_at
    }
    master_passengers {
        int id PK
        int user_id FK
        string name
        int age
        string gender
        string berth_preference
        string food_preference
        string id_card_type
        string id_card_number
        boolean is_senior_citizen
        datetime created_at
    }
    wallets {
        int id PK
        int user_id UK
        string ewallet_id UK
        float balance
        boolean is_verified
        datetime updated_at
    }
    wallet_transactions {
        int id PK
        int wallet_id FK
        string tx_ref UK
        string tx_type
        float amount
        string description
        string reference_pnr
        datetime created_at
    }
    autopay_mandates {
        int id PK
        int user_id FK
        string mandate_ref UK
        string upi_id
        string bank_name
        float max_limit
        boolean is_active
        datetime created_at
    }
    insurance_policies {
        int id PK
        string policy_number UK
        int booking_id UK
        int user_id FK
        string provider_name
        float sum_insured
        float premium_amount
        int insured_passengers_count
        string nominee_name
        string status
        datetime issued_at
    }
    assistant_logs {
        int id PK
        int user_id FK
        string session_token
        text user_message
        text bot_reply
        string detected_intent
        text action_payload
        datetime created_at
    }
```

### 4.2 Data Dictionary & Constraints

1. `users`: `username` (`UNIQUE`, indexed), `email` (`UNIQUE`, indexed), `password_hash` (`256`), `role` (`'user'` / `'admin'`), `preferred_language` (default `'en'`). Cascades delete-orphan to `master_passengers`, `wallet`, `autopay_mandates`.
2. `stations`: `code` (`UNIQUE`, indexed), `name` (indexed), `city`, `state`.
3. `trains`: `train_number` (`UNIQUE`, indexed), `source_station_id`, `destination_station_id`, `operating_days` (e.g. `'Daily'` or `'Mon,Tue,Thu,Fri,Sat,Sun'`), `is_active` (indexed). Cascades delete-orphan to `routes` & `configs`.
4. `route_stations`: Sequential stops (`stop_number`, `distance_km`, `arrival_time`, `departure_time`, `day_number`). Composite index `idx_route_train_station (train_id, station_id)`.
5. `coach_quota_configs`: Per-train, per-class inventory caps (`total_cnf_seats`, `total_rac_seats`, `total_wl_seats`, `base_fare_per_km`). Unique constraint `_train_class_uc (train_id, travel_class)`.
6. `bookings`: Unique 10-digit `pnr` (`[2,4,6,8] + 9 digits`), `status` (`BOOKED`, `CANCELLED`, `PARTIALLY_CANCELLED`, `VIKALP_SHIFTED`), `quota` (`GN`, `TQ`, `PT`, `CB`, `LD`, `SS`), `chart_prepared`, `is_archived`, `booking_channel` (`WEB`, `RAIL_CONNECT_APP`, `ASK_DISHA`), `payment_method` (`UPI`, `UPI_AUTOPAY`, `EWALLET`, `CARD`), `gateway_fee`, `vikalp_opted`, `vikalp_transferred_from_pnr`, `travel_insurance_opted`, `insurance_premium`. Composite index `idx_booking_train_date_class (train_id, journey_date, travel_class)`.
7. `passengers`: `booking_status`, `current_status` (`CNF`, `RAC`, `WL`, `CANCELLED`, `AUTO_CANCELLED_WL`, `VIKALP_SHIFTED`), `coach_no`, `seat_no`, `berth_type`, `rac_wl_number`, `is_cancelled`, `refund_amount`, `cancelled_at`. Composite index `idx_passenger_status_cancelled (current_status, is_cancelled)`.
8. `chart_logs`: Audit record per charted `(train_id, journey_date)` pair (`idx_chart_train_date`), storing passenger counts & `auto_cancelled_wl_count`.
9. `languages` & `ui_translations`: Unique constraint `_lang_key_uc (language_code, trans_key)`. Stores active UI languages and localized keys.
10. `vikalp_selections`: Links waitlisted `booking_id` to candidate `alternate_train_id` on `alternate_journey_date` with `status` (`OPTED`, `TRANSFERRED`, `REJECTED`) and resulting `transferred_pnr`.
11. `master_passengers`: Saved frequent traveler templates (`name`, `age`, `gender`, `berth_preference`, `food_preference`, `id_card_type`, `id_card_number`, `is_senior_citizen`).
12. `wallets` & `wallet_transactions`: One-to-one `Wallet` (`ewallet_id = IRW{1000000 + user_id}`, `balance`) and ledger `WalletTransaction` (`tx_ref`, `tx_type` in `CREDIT`, `DEBIT`, `REFUND`, `reference_pnr`).
13. `autopay_mandates`: Authorized UPI AutoPay VPA (`mandate_ref`, `upi_id`, `bank_name`, `max_limit`, `is_active`).
14. `insurance_policies`: 1-to-1 travel insurance policy (`policy_number`, `booking_id` `UNIQUE`, `sum_insured = 1000000.0`, `premium_amount = 0.45 * pax`, `nominee_name`, `status` in `ACTIVE`, `CANCELLED`).
15. `assistant_logs`: Ask Disha 2.0 conversation history (`session_token`, `user_id`, `user_message`, `bot_reply`, `detected_intent`, JSON `action_payload`).

### 4.3 Alembic Migration Chain
1. `06b304215926` — `add_archived_fields_to_booking`: adds `is_archived` and `archived_at` to `bookings`.
2. `986de6eec09a` — `Add IRCTC ecosystem tables and extended booking columns`: adds `booking_channel`, `payment_method`, `gateway_fee`, `vikalp_*`, `travel_insurance_opted`, `insurance_premium` on `bookings` and `preferred_language` on `users`.
3. `c4e8a92b1d7f` (`head`) — `Remove non-train booking tables and loyalty columns`: idempotently drops legacy 16 non-train tables and `bookings.loyalty_points_used` / `bookings.loyalty_points_earned`.

---

## 5. Complete Routes & Endpoints Reference

### 5.1 System, Auth & Rail Tools Routes
| Route | Methods | Guard | Purpose |
| :--- | :---: | :---: | :--- |
| `/health` | `GET` | Public | Executes `SELECT 1` against PostgreSQL; returns `200` JSON (`status`, `database`, `platform`, `version: 2.12.2`, `timestamp`) or `503`. |
| `/login` | `GET, POST` | Public | Authenticates username or email, sets 5-min session, redirects admins to `/admin/dashboard` and users to `/`. |
| `/register` | `GET, POST` | Public | Creates new `'user'` role account with unique username/email validation. |
| `/logout` | `GET` | Public | Clears session; preserves timeout flash banner if `reason=timeout`. |
| `/set-language/<lang_code>` | `GET` | Public | Updates `session['lang']` and persists `user.preferred_language` in PostgreSQL. |
| `/channel-mode/<mode>` | `GET` | Public | Switches between `'WEB'` (`/`) and `'RAIL_CONNECT_APP'` (`/rail-connect`). |
| `/master-passengers` | `GET, POST` | Login (User) | Add/delete saved travelers (`is_senior_citizen = age >= 60`); blocks admins. |
| `/wallet` | `GET, POST` | Login (User) | View wallet balance & ledger (`25` tx), top up (`₹1–₹50,000`), authorize/toggle UPI AutoPay mandates; blocks admins. |
| `/api/ask-disha/chat` | `POST` | Public/Session | Processes JSON `{"message": "..."}` via `process_disha_query()`, persists `AssistantLog`. |
| `/api/ask-disha/history` | `GET` | Public/Session | Returns up to `15` historical Ask Disha turns for current user or `disha_token`. |

### 5.2 Passenger Portal Routes (`user_bp`)
| Route | Methods | Guard | Purpose |
| :--- | :---: | :---: | :--- |
| `/` | `GET` | Public | Main modern search homepage with ARP window (`30 Days`) and daily 10:00 AM Tatkal badge. |
| `/rail-connect` | `GET` | Public | Companion mobile app view showing language pills, e-Wallet balance, quick search, and last 3 PNRs. |
| `/search` | `GET` | Public | Validates ARP & Tatkal rules, searches trains including intermediate boarding/deboarding halts. |
| `/chart-vacancy` | `GET` | Public | Coach-by-coach live vacant seat matrix with optional lower-berth/window filter (`only_lower=1`). |
| `/book/<train_id>` | `GET, POST` | Login (User) | Multi-passenger form (`1–6 pax`), Master List chips, exact seat selector, ₹10L Insurance & Vikalp options -> stores `session['pending_booking']`. |
| `/payment` | `GET, POST` | Login (User) | Payment method selector (`EWALLET`, `UPI_AUTOPAY`, `UPI`, `CARD`), runs `book_ticket()`. |
| `/vikalp/<booking_id>` | `POST` | Login + Owner | Post-booking opt-in for Waitlisted PNRs into up to 3 same-route alternate trains at ₹0 cost. |
| `/pnr` | `GET, POST` | Public | Live PNR lookup displaying passenger statuses, coach bay layouts, and post-booking Vikalp banner if WL. |
| `/my-bookings` | `GET` | Login (User) | Booking history defaulting to 5-day active window (`recent`), plus `archived` and `all` tabs. |
| `/ticket/<booking_id>` | `GET` | Login + Owner | Official print-ready Electronic Reservation Slip (ERS) with QR placeholder, fare, insurance, Vikalp, and coach bays. |
| `/cancel/<booking_id>` | `GET, POST` | Login + Owner | Displays per-passenger refund previews pre-chart; executes `cancel_passengers()`. |
| `/train-schedule`, `/train-schedule/<num>` | `GET` | Public | Complete station-by-station timetable, halt durations (`diff min`), distances, and day numbers. |

### 5.3 Admin Operations Control Center Routes (`admin_bp`, Prefix `/admin`)
| Route | Methods | Guard | Purpose |
| :--- | :---: | :---: | :--- |
| `/admin/dashboard` | `GET` | `@admin_required` | Auto-runs T-8h chart sweep, shows KPIs, CNF/RAC/WL counts, upcoming departure radar, recent bookings & charts. |
| `/admin/auto-chart` | `GET, POST` | `@admin_required` | Manual instant trigger of the T-8h charting engine. |
| `/admin/chart` | `GET, POST` | `@admin_required` | View 48h upcoming departure monitor (`30` recent logs) and manually chart any `(train_id, journey_date)`. |
| `/admin/chart/view/<chart_log_id>` | `GET` | `@admin_required` | Printable Station Reservation Chart Slip separated into Confirmed, RAC, Auto-Cancelled WL, and Other Cancelled sections. |
| `/admin/trains` | `GET, POST` | `@admin_required` | Search fleet (`limit 150`), create new train with initial stop 1–2 route + default `3A`/`SL` quotas. |
| `/admin/train/<train_id>` | `GET, POST` | `@admin_required` | Append route halts (`add_route`) and add/update class capacities & fares (`save_quota`). |
| `/admin/train/<train_id>/toggle-status` | `POST` | `@admin_required` | Activate or deactivate a train without losing booking history. |
| `/admin/stations` | `GET, POST` | `@admin_required` | Filter stations by code/name/city/state and add new stations to network master. |
| `/admin/bookings` | `GET` | `@admin_required` | Filter global ledger by PNR, booking status, or class (`limit 150`). |
| `/admin/booking/<booking_id>` | `GET, POST` | `@admin_required` | Inspect full booking summary and perform administrative passenger cancellations pre-chart. |
| `/admin/users` | `GET` | `@admin_required` | Filter user/admin registry by role/search with aggregated per-user booking counts (`limit 150`). |
| `/admin/policies` | `GET, POST` | `@admin_required` | Monitor & trigger `run_auto_chart`, `run_retention_archive`, and `run_retention_purge` (>5 days). |

---

## 6. End-to-End Business Workflows

### 6.1 Search, Intermediate-Halt Matching & 30-Day Ticket Booking Flow

```mermaid
sequenceDiagram
    autonumber
    actor Pax as Passenger
    participant UI as Search & Book UI
    participant Route as User Routes (/search, /book, /payment)
    participant Svc as booking_service.py
    participant DB as Aiven Cloud PostgreSQL

    Pax->>UI: Select From/To Station, Journey Date (0..30d), Quota
    UI->>Route: GET /search
    Route->>Svc: validate_advance_reservation_period(journey_date, 30)
    alt date < today OR date > today + 30 days
        Svc-->>Pax: Reject with ARP violation flash
    end
    Route->>Svc: search_trains(from_code, to_code, journey_date, quota)
    Svc->>DB: resolve_station() + SQL RouteStation self-join (stop_from < stop_to)
    DB-->>Svc: Active matching trains (origin-to-dest AND intermediate segments)
    Svc->>Svc: Filter operating_days, compute distance, duration & quota availability/fares
    Svc-->>UI: Sorted results by departure_time

    Pax->>Route: GET/POST /book/<train_id> (1-6 Pax, Pref/Exact Seat, Insurance, Vikalp)
    Route->>Route: Store session['pending_booking'], redirect to /payment
    Pax->>Route: POST /payment (EWALLET | UPI_AUTOPAY | UPI | CARD)
    Route->>Svc: book_ticket(...)
    Svc->>Svc: Re-verify ARP + TQ/PT (10:00 AM & tomorrow) + CB (ChartLog exists)
    Svc->>Svc: Validate Wallet balance / AutoPay mandate limit BEFORE insert
    loop Each passenger
        Svc->>Svc: Allocate CNF (within 70% GN or 30% TQ pool) -> RAC -> WL
    end
    Svc->>DB: COMMIT Booking, Passengers, WalletTransaction, InsurancePolicy, VikalpSelection
    Svc-->>Pax: Redirect to Official E-Ticket (/ticket/<id>) with unique 10-digit PNR
```

### 6.2 Cancellation, Refund & Cascading Promotion Flow (`promote_rac_and_wl`)

```mermaid
sequenceDiagram
    autonumber
    actor User as Passenger / Admin
    participant Route as /cancel/<id> or /admin/booking/<id>
    participant CancelSvc as cancellation_service.py
    participant DB as Aiven Cloud PostgreSQL

    User->>Route: POST selected passenger_ids
    Route->>CancelSvc: cancel_passengers(booking_id, passenger_ids)
    CancelSvc->>DB: Load Booking; reject if booking.chart_prepared == True
    loop Each active selected passenger
        CancelSvc->>CancelSvc: calculate_cancellation_refund(class, status, fare_share)
        CancelSvc->>DB: Mark is_cancelled=True, current_status='CANCELLED', seat_no=None
    end
    CancelSvc->>DB: Set Booking CANCELLED (and Insurance CANCELLED) or PARTIALLY_CANCELLED
    alt Original payment_method == 'EWALLET' AND total_refund > 0
        CancelSvc->>DB: Credit Wallet.balance += total_refund & insert WalletTransaction(REFUND)
    end
    CancelSvc->>CancelSvc: promote_rac_and_wl(train_id, journey_date, travel_class)
    Note over CancelSvc: 1. While active CNF < total_cnf_seats and RAC queue non-empty: promote RAC 1 -> CNF & assign vacated berth<br/>2. While active RAC < total_rac_seats and WL queue non-empty: promote WL 1 -> RAC (Side Lower shared)<br/>3. Re-index remaining RAC & WL positions 1, 2, 3...
    CancelSvc->>DB: Commit & return refund summary
```

### 6.3 T-8 Hours Automated Charting & Vikalp Zero-Cost Transfer Flow

```mermaid
sequenceDiagram
    autonumber
    participant Daemon as AutoChartDaemon (60s) / Admin Trigger
    participant ChartSvc as chart_service.py
    participant DB as Aiven Cloud PostgreSQL

    Daemon->>ChartSvc: check_and_auto_prepare_charts(hours_before=8)
    ChartSvc->>DB: Bulk query existing ChartLogs (today..today+2) & active Trains
    loop Each operating train run within diff_hours <= 8 and diff_hours >= -48
        ChartSvc->>ChartSvc: prepare_reservation_chart(train_id, journey_date)
        ChartSvc->>DB: Set booking.chart_prepared = True on all train-date bookings
        alt booking.vikalp_opted AND has WL passengers
            ChartSvc->>ChartSvc: _try_vikalp_transfer_wl_booking()
            alt Alternate opted train has CNF >= WL count
                ChartSvc->>DB: Create zero-fare CNF Booking (total_fare=0.0, vikalp_transferred_from_pnr), shift passengers to 'VIKALP_SHIFTED'
            end
        end
        ChartSvc->>DB: Finalize RAC shared Side-Lower assignments
        ChartSvc->>DB: Set remaining WL -> 'AUTO_CANCELLED_WL', compute refund = max(0, fare_share - 60)
        alt payment_method == 'EWALLET'
            ChartSvc->>DB: Credit Wallet & log WalletTransaction(REFUND)
        end
        ChartSvc->>DB: Insert ChartLog audit summary & commit
    end
```

---

## 7. Core Algorithms, Rules & Formulas

### 7.1 Advance Reservation Period (`30` Days)
Defined in [booking_service.py](file:///c:/Users/USER/OneDrive/Documents/Antigravity%20Projects/TrainApp/services/booking_service.py#L25):
- `MAX_ADVANCE_BOOKING_DAYS = 30`
- Valid condition verified by `validate_advance_reservation_period()`:
  $$\text{today} \le \text{journey\_date} \le \text{today} + 30\text{ days}$$
- Past dates return `"cannot be in the past"`; dates beyond 30 days return `"Advance Reservation Period (ARP) violation: Bookings are restricted up to 30 days in advance."`

### 7.2 Intermediate Station Search & Multi-Day Duration Math
In `search_trains()`:
1. `resolve_station()` matches stations across `"Name (CODE)"` parentheses regex, exact station `code`, exact name (`ilike`), or prefix/substring on `name`/`city`.
2. SQL self-join on `RouteStation` (`rs_from.train_id == rs_to.train_id`, `rs_from.stop_number < rs_to.stop_number`) matches **any** intermediate boarding or deboarding station pair, not just origin-to-destination.
3. Segment distance: `max(1.0, round(dst_route.distance_km - src_route.distance_km, 1))`.
4. Journey duration uses day offsets:
   $$\text{mins} = (\text{day} - 1) \times 1440 + \text{HH} \times 60 + \text{MM}$$
   $$\Delta = \text{arr\_mins} - \text{dep\_mins} \quad (\text{if } \Delta < 0,\; \Delta \mathrel{+}= 1440)$$
5. Trains are filtered against `operating_days` (`Daily` or 3-letter/full weekday match) and sorted ascending by boarding `departure_time`.

### 7.3 Quota Partitioning (`GN` vs `TQ` vs `PT` vs `CB`)
Every `(train_id, travel_class)` inventory in `CoachQuotaConfig` is strictly partitioned in `get_class_availability()`:

- **Tatkal Pool Allocation (30%):**
  $$\text{tatkal\_cnf\_seats} = \max\left(1,\, \text{round}(\text{total\_cnf\_seats} \times 0.30)\right)$$
  $$\text{tatkal\_wl\_seats} = \max\left(1,\, \text{round}(\text{total\_wl\_seats} \times 0.30)\right)$$
  $$\text{general\_cnf\_seats} = \max\left(0,\, \text{total\_cnf\_seats} - \text{tatkal\_cnf\_seats}\right)$$

- **Quota Enforcement Matrix:**
  | Quota | Eligible Date | Time / State Lock | Inventory Pool | RAC / WL Behavior | Seat Number Range |
  | :--- | :--- | :--- | :--- | :--- | :--- |
  | `GN`, `LD`, `SS` | `0..30` days | None | `general_cnf_seats` (`70%`) | `CNF → RAC → WL → NAV` | `1 .. general_cnf_seats` |
  | `TQ` (Tatkal) | `today + 1` **only** | `server_now.time() >= 10:00:00` | `tatkal_cnf_seats` (`30%`) | `CNF → TQWL → NAV` (no RAC) | `(general_cnf_seats + 1) .. total_cnf_seats` |
  | `PT` (Prem. Tatkal) | `today + 1` **only** | `server_now.time() >= 10:00:00` | `tatkal_cnf_seats` (`30%`) | **CNF only** (no RAC/WL; surge factor `1.5..2.0`) | `(general_cnf_seats + 1) .. total_cnf_seats` |
  | `CB` (Current) | `0..30` days | Requires `ChartLog` exists | Unoccupied of full `total_cnf_seats` | **CNF only** (`CURR_AVBL` leftover vacant) | `1 .. total_cnf_seats` |

### 7.4 Fare, Surcharge, GST, Insurance & Gateway Fee Matrix
Computed in `calculate_fare()` and `book_ticket()`:

$$\text{Base} = \max\left(50.0,\, \text{round}(\text{Distance}_{\text{km}} \times \text{Multiplier}_{\text{class}},\, 2)\right)$$

| Component | `1A` | `2A` | `3A` | `CC` | `SL` | `2S` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Distance Multiplier** | `3.5` | `2.5` | `1.8` | `1.5` | `1.0` | `0.6` |
| **Reservation Fee** | `₹40` | `₹40` | `₹40` | `₹20` | `₹20` | `₹20` |
| **Superfast Charge** | `₹45` | `₹45` | `₹45` | `₹30` | `₹30` | `₹30` |
| **Tatkal (`TQ`)** | `max(₹400, 30%)` | `max(₹400, 30%)` | `max(₹300, 30%)` | `max(₹300, 30%)` | `max(₹100, 20%)` | `max(₹15, 10%)` |
| **Prem. Tatkal (`PT`)** | `max(₹400, 35%) * f` | `max(₹400, 35%) * f` | `max(₹400, 35%) * f` | `max(₹400, 35%) * f` | `max(₹150, 25%) * f` | `max(₹150, 25%) * f` |
| **GST** | `5%` | `5%` | `5%` | `5%` | `0%` | `0%` |

*(Where Premium Tatkal surge factor $f = 1.5 + \frac{\text{cnf\_count}}{\max(1,\, \text{total\_cnf})} \times 0.5$ when seats exist, default `1.5`.)*

- **Travel Insurance (`travel_insurance_opted=True`):** `₹0.45 × passengers` (`₹10,00,000` coverage policy issued immediately in `insurance_policies`).
- **Gateway Fees:** `₹0.00` for `EWALLET`, `UPI_AUTOPAY`, and `UPI`; `₹17.70` flat fee for `CARD`.
- **Total Checkout Fare:**
  $$\text{Total Fare} = \text{FarePerPax} \times \text{Passengers} + \text{InsurancePremium} + \text{GatewayFee}$$

### 7.5 Berth Layout Patterns, Preference Matching & Bay Matrix
1. **Coach Prefix Map:** `1A -> H`, `2A -> A`, `3A -> B`, `SL -> S`, `CC -> C`, `2S -> D`.
2. **Coach Number:** `((seat_no - 1) // 72) + 1` (`B1`, `B2`, `S1`, etc.).
3. **Berth Sequence Cycles (`assign_berth_type`):**
   - `3A` / `SL` (8-berth bay): `Lower`, `Middle`, `Upper`, `Lower`, `Middle`, `Upper`, `Side Lower`, `Side Upper`.
   - `2A` (6-berth bay): `Lower`, `Upper`, `Lower`, `Upper`, `Side Lower`, `Side Upper`.
   - `CC` / `2S` (5-seat row): `Window`, `Middle`, `Aisle`, `Aisle`, `Window`.
   - `1A`: `Cabin` (odd seats), `Coupe` (even seats).
4. **Collision-Free Allocation (`find_available_seat_number`):**
   - Honors explicitly selected vacant seat `preferred_seat_no` if free in `1..500`.
   - Senior Citizens (`age >= 60`) with `No Preference` or `Lower` automatically target `Lower`.
   - Scans unoccupied seats within quota bounds `[min_seat, max_seat]` for a berth matching preference; falls back to the lowest available free seat.

### 7.6 Cancellation Charges, Refunds & Cascade Rules
In `services/cancellation_service.py`:
- **Cancellation Charges per Passenger (`calculate_cancellation_refund`):**
  - Confirmed `1A`: `₹240.00`
  - Confirmed `2A`, `3A`, `CC`: `₹180.00`
  - Confirmed `SL`: `₹120.00`
  - Confirmed `2S` / Any `RAC` / Any `WL`: `₹60.00`
- **Refund:** `max(0.0, round(fare_share - fee, 2))` — automatically credited with a `REFUND` entry in `wallet_transactions` when `booking.payment_method == 'EWALLET'`.
- Blocked if `booking.chart_prepared == True`.

### 7.7 5-Day Retention Policy, Caching & UI Architecture
- **5-Day Transaction Retention:** `/my-bookings` defaults to `booking_time >= now - 5 days` and `is_archived == False`; `archive_or_purge_old_transactions(retention_days=5, purge=False|True)` supports soft archival or hard purge.
- **Caching:** Station list cached for `120s` in `app.py`; `Language` + `UiTranslation` cached for `30s` in `i18n_service.py` (excluding synthetic `l0*`/`l1*`/`trans_key_*` rows).
- **UI & Mobile Mode:** Responsive Bootstrap 5 + custom CSS variables (`static/css/style.css`), self-contained inline-SVG hero mesh (no external hero image dependency), Desktop/Mobile mode switcher (`/channel-mode/<mode>`), print CSS rules hiding navigation bars when printing Official E-Tickets or Station Charts.

---

## 8. Admin Control Center & CLI Commands

### 8.1 Admin Operations Features
- **T-8 Hours Departure Radar (`get_upcoming_train_chart_statuses`):** Aggregates active runs for `[today, today+1, today+2]` via bulk SQL counts:
  - `CHARTED` (`ChartLog` exists) → Green badge + printable Chart Slip link.
  - `DUE_NOW` (`-12h <= time_until_dep_hours <= 8h`) → Yellow/warning badge + instant **Chart Now** button.
  - `SCHEDULED` (`time_until_dep_hours > 8h`) → Cyan countdown badge (`Auto-Charts in Xh Ym`).
  - `DEPARTED` (`time_until_dep_hours < -12h`) → Secondary badge.
- **Fleet & Route Editor (`/admin/trains`, `/admin/train/<id>`):** Create trains, append intermediate halts, edit per-class capacities & `base_fare_per_km`, toggle `is_active`.
- **Printable Reservation Charts (`/admin/chart/view/<id>`):** Separates Confirmed passengers (sorted by coach & seat), Finalized RAC passengers, and Auto-Cancelled WL passengers with exact computed refunds.

### 8.2 Flask CLI Commands
- `flask auto-chart --hours 8` — Triggers the automated charting scan once (`check_and_auto_prepare_charts`).
- `flask archive-transactions --days 5 [--purge]` — Archives (or permanently deletes with `--purge`) bookings older than N days.
- `flask delete-old-history --days 5` — Permanently purges booking records older than N days.

---

## 9. Seeded Inventory & Default Credentials (Verified on Aiven PostgreSQL)

Verified table row counts in live `defaultdb` PostgreSQL database (`pg-2682a2d2-ajin-sql.a.aivencloud.com`):

| Table | Count | Notes |
| :--- | :---: | :--- |
| `users` | `10` | `Admin` (`admin@123`) + `9` Passenger accounts |
| `stations` | `34` | Intermediate & hub stops across Kerala, Tamil Nadu & Karnataka |
| `trains` | `3` | `12624` (`TVC`→`MAS`, 19 stops), `16316` (`TVC`→`SBC`, 16 stops), `16603` (`MAQ`→`TVC`, 18 stops); `53` `route_stations`, `11` `coach_quota_configs` |
| `bookings` | `49` | Occupancy spanning Day `0` through Day `+30` + Vikalp waitlist booking (`4599000001`) |
| `passengers` | `49` | `48` CNF + `1` WL (`3` finalized Day-0 `chart_logs`) |
| `insurance_policies` | `49` | Active ₹10L policies linked to seeded bookings |
| `vikalp_selections` | `1` | Alternate train (`16316`) linked to waitlisted booking `4599000001` |
| `languages` / `ui_translations` | `12` / `144` | English + 11 Indian languages (`hi`, `ta`, `te`, `kn`, `ml`, `bn`, `mr`, `gu`, `pa`, `or`, `as`) |
| `master_passengers` | `18` | `2` saved travelers per active passenger profile (`9` profiles) |
| `wallets` / `wallet_transactions` / `autopay_mandates` | `9` / `9` / `9` | Initialized balances & `NPCI-*-AUTO` mandates |

### 9.1 Curated 3-Train Corridor Network (`Trivandrum`, `Mangalore`, `Bengaluru`, `Chennai`)
- **`12624` Thiruvananthapuram Central – MGR Chennai Central Mail (`Daily`):** `TVC → VAK → QLN → KYJ → CNGR → TRVL → KTYM → ERS → AWY → TCR → PGT → CBE → TUP → ED → SA → JTJ → KPD → AJJ → MAS`.
- **`16316` Thiruvananthapuram Central – KSR Bengaluru Express (`Daily`):** `TVC → QLN → KYJ → ALLP → ERS → AWY → TCR → PGT → CBE → TUP → ED → SA → BWT → KJM → BNC → SBC`.
- **`16603` Mangaluru Central – Thiruvananthapuram Central Maveli Express (`Daily`):** `MAQ → KGQ → KZE → PAY → CAN → TLY → BDJ → CLT → TIR → SRR → TCR → AWY → ERS → ALLP → KYJ → QLN → VAK → TVC`.

### 9.2 Default Seeded Accounts
| Username | Password | Role | Full Name |
| :--- | :--- | :--- | :--- |
| `Admin` | `admin@123` | `admin` | IRCTC Chief Administrator (All Admin Privileges) |
| `anand` | `user123` | `user` | Anand Subramanian |
| `karthik` | `user123` | `user` | Karthik Ramanathan |
| `lakshmi` | `user123` | `user` | Lakshmi Nair |
| `passenger` | `user123` | `user` | Rahul Sharma |
| `priya` | `user123` | `user` | Priya Verma |
| `suresh`, `divya`, `venkat`, `meena` | `user123` | `user` | Seeded regional passengers |

---

## 10. Automated Test Suite (`tests/test_irctc_engine.py`)

Executed against an isolated remote PostgreSQL database (`trainapp_test`, leaving `defaultdb` untouched) via:
```bash
python -m unittest discover tests -v
```

| # | Test Method | Coverage Verified |
| :---: | :--- | :--- |
| 1 | `test_01_render_config_and_postgres_uri_normalization` | Render `$PORT`/LIFO pool defaults, `postgres://` → `postgresql://` + `sslmode=require` normalization, and rejecting `sqlite://` & `mysql://`. |
| 2 | `test_02_health_endpoint_returns_connected_postgres` | `/health` JSON schema validates connected PostgreSQL (`200`). |
| 3 | `test_03_intermediate_station_search_ndls_to_cnb_and_cnb_to_pryj` | Matches intermediate station halts with recalculated distance & flags. |
| 4 | `test_04_five_south_corridor_search_pairs` | Corridor search pairs across `TVC`, `ERS`, `MAS`, `SBC`, `MAQ`. |
| 5 | `test_05_booking_arp_max_30_days_allowed_and_day_31_blocked` | Day `0..+30` allowed; Day `+31` and `-1` rejected with ARP message. |
| 6 | `test_06_tatkal_10am_and_tomorrow_enforcement` | Time gate (`<10:00 AM` rejected, `>=10:00 AM` allowed) & tomorrow-only lock. |
| 7 | `test_07_quota_70_general_30_tatkal_split` | Verifies 30% CNF seat segregation exclusively for `TQ`/`PT`. |
| 8 | `test_08_premium_tatkal_dynamic_fare_multiplier` | `PT` surge pricing & 5% AC GST calculation. |
| 9 | `test_09_current_booking_post_chart_enforcement` | `CB` blocked pre-chart and open post-chart. |
| 10 | `test_10_cnf_to_rac_to_wl_waterfall_progression` | Sequential `CNF → RAC → WL` transition under General quota. |
| 11 | `test_11_senior_citizen_auto_lower_berth_priority` | Senior citizen (`age >= 60`) automatic Lower berth priority allocation. |
| 12 | `test_12_partial_cancellation_refund_and_rac_wl_cascade_promotion` | Cancellation refund + cascading `RAC → CNF` & `WL → RAC` queue promotion. |
| 13 | `test_13_vikalp_alternate_train_auto_shift_on_chart_preparation` | Opting WL booking into Vikalp auto-shifts to alternate train `CNF` at `₹0` cost. |
| 14 | `test_14_manual_chart_preparation_auto_refunds_unshifted_wl` | Manual chart auto-cancels unshifted WL and refunds to e-Wallet. |
| 15 | `test_15_auto_chart_8_hours_before_departure` | T-8h trigger prepares trains departing inside `8h`, skips later runs. |
| 16 | `test_16_chart_vacancy_seat_selection_and_lower_berth_filter` | Vacant berth matrix accuracy & booking an explicit `preferred_seat_no`. |
| 17 | `test_17_optional_travel_insurance_10l_policy` | ₹10L travel insurance issuance (`₹0.45/pax`) & cancellation lifecycle. |
| 18 | `test_18_ewallet_topup_zero_gateway_fee_and_debit_refund` | e-Wallet top-up, zero gateway fee debit vs `₹17.70` Card fee. |
| 19 | `test_19_upi_autopay_mandate_limit_and_toggle` | UPI AutoPay mandate limit enforcement and active toggle. |
| 20 | `test_20_master_passenger_list_crud_and_senior_flag` | Master List senior flag (`age >= 60`) and CRUD persistence. |
| 21 | `test_21_multilingual_12_languages_and_rail_connect_ui` | DB language count (`12`), `/set-language/hi` persistence, `/rail-connect` UI render. |
| 22 | `test_22_ask_disha_2_0_nlp_pnr_train_wallet_refund_intents` | `/api/ask-disha/chat` intents (`PNR_CHECK`, `TRAIN_SEARCH`, `WALLET_CHECK`, `REFUND_TRACK`) + `AssistantLog`. |
| 23 | `test_23_five_day_retention_archive_and_purge_lifecycle` | Archiving and purging bookings older than 5 days. |
| 24 | `test_24_five_minute_inactivity_session_timeout` | Auto-logout and session clear after `>300s` inactivity. |
| 25 | `test_25_admin_operations_only_rbac_no_booking` | Admin RBAC Isolation (`/admin/*` HTTP `200`, blocked from passenger `/book/*`). |
| 26 | `test_26_removed_non_train_routes_return_404` | All 8 removed legacy ecosystem routes return HTTP `404`. |
| 27 | `test_27_flask_cli_commands_and_coach_bay_matrix` | Coach bay layouts (`3A`, `2A`, `CC`) and Flask CLI runner commands. |

---

## 11. Configuration, Bootstrap & Render Deployment Guide

### 11.1 Database URI & Secret Resolution Priority (`config.py`)
1. On startup, loads local `.env` (or `.env.render` if `.env` absent).
2. If running on Render (`RENDER` env var set) or if Secret Files exist inside `/etc/secrets/` (e.g., `/etc/secrets/.env` or `/etc/secrets/.env.render`), loads them with `override=True` while preserving Render's injected `$PORT`.
3. Resolves SQLAlchemy PostgreSQL URI in strict order:
   1. Explicit `DB_HOST` + `DB_USER` + `DB_PASSWORD` (with `DB_PORT`, `DB_NAME` defaulting to `'defaultdb'`, and `DB_SSLMODE` defaulting to `'require'`).
   2. URL variables (`DATABASE_URL`, `POSTGRES_URL`, `POSTGRESQL_URL`, `DATABASE_URI`, `SQLALCHEMY_DATABASE_URI`), normalizing `postgres://` → `postgresql://` and enforcing `sslmode=require`.
   3. Individual `PGHOST` / `PGUSER` / `PGPASSWORD` fallback (`sqlite://` and `mysql://` URLs raise `RuntimeError`).
4. Connection pool defaults tuned for Aiven PostgreSQL (`connection limit: 20`) and Render workers (`DB_POOL_SIZE=4`, `DB_MAX_OVERFLOW=4`, `DB_POOL_TIMEOUT=30`, `DB_POOL_RECYCLE=280`, `DB_CONNECT_TIMEOUT=10`, `pool_pre_ping=True`, `pool_use_lifo=True`).

### 11.2 Local Setup
```bash
python -m venv venv
venv\Scripts\activate      # Linux/macOS: source venv/bin/activate
pip install -r requirements.txt
# Configure gitignored .env (from .env.example) with DATABASE_URL / DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME, DB_SSLMODE, SECRET_KEY
python -c "from app import bootstrap_database; bootstrap_database()"
python seed_data.py
python app.py
```

### 11.3 Render Production Deployment (`render.yaml` / `build.sh`)
- **Python Version:** `3.12.8` ([.python-version](file:///c:/Users/USER/OneDrive/Documents/Antigravity%20Projects/TrainApp/.python-version))
- **Build Command:** `chmod +x build.sh && ./build.sh` (installs dependencies, creates schema cleanly via `bootstrap_database()`, and idempotently runs `seed_data.py` with `DISABLE_AUTO_CHART=1`).
- **Start Command:** `gunicorn --config gunicorn.conf.py app:app` (`0.0.0.0:$PORT`, `2` workers × `4` `gthread` threads, `preload_app = False`).
- **Health Check Path:** `/health` (HTTP `200` validating live PostgreSQL connectivity).
- **Environment Configuration:** Upload [.env.render](file:///c:/Users/USER/OneDrive/Documents/Antigravity%20Projects/TrainApp/.env.render) via Render **Environment Variables → Add from .env** or **Secret Files** (`/etc/secrets/.env` or `/etc/secrets/.env.render`).
