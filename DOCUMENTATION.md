# IRCTC Railway Reservation & Operations System — Technical Architecture Documentation

**Release:** Version 2.12.2  
**Project:** IRCTC RailCloud Train Reservation & Operations Platform (`TrainApp`)  
**Technology Stack:** Python 3.12, Flask, SQLAlchemy ORM, Flask-Migrate (Alembic), Aiven Cloud MySQL 8.0+, Jinja2, Bootstrap 5, Gunicorn  
**Environment:** Render Cloud Web Service + Aiven Cloud MySQL 8.0 (100% Cloud MySQL Persistence — Zero local `.db`/SQLite/SQL files)  

---

## 1. Executive Summary & Project Evolution

### 1.1 Project Objective
The `TrainApp` project is an enterprise-grade railway ticketing, seat inventory allocation, and administrative operations management system inspired by the Indian Railway Catering and Tourism Corporation (**IRCTC**). The application serves two primary user classes:
1. **Passengers / Public Users:** Train search between any two stations on a route, multi-class quota seat availability checking (`1A`, `2A`, `3A`, `SL`, `CC`, `2S`), intelligent berth allocation, booking within the 14-day Advance Reservation Period (ARP), Tatkal bookings opening at 10:00 AM, ticket cancellation with automatic promotion, and visual coach bay layout inspection.
2. **Railway Operations Administrators:** Real-time revenue and passenger metrics, train and route schedule management, coach capacity configuration, global PNR tracking, and automated 12-hour reservation chart creation.

### 1.2 Evolution & Milestones
- **Phase 1: Baseline Architecture & Train Schedules:** Initial implementation of stations, multi-stop routes, schedule lookups, and basic ticketing.
- **Phase 2: Cloud Deployment & Security Hardening:** Containerized deployment configuration for **Aiven Apps / Aiven Runtime** (`Dockerfile`, `compose.yaml`, `.dockerignore`), `.gitignore` shielding, removal of hardcoded credentials, `ProxyFix` TLS proxy middleware, and `python-dotenv` environment configuration.
- **Phase 3: Database Modernization & Aiven Cloud MySQL Integration:** Transitioned from ephemeral SQLite to remote high-availability MySQL 8.0 on Aiven Cloud with SSL/TLS enforcement and connection pooling.
- **Phase 4: Data Loss Prevention & Alembic Migrations:** Resolved deployment data-loss bugs caused by destructive ORM initialization by introducing safe migrations via Flask-Migrate / Alembic, disabling `db.drop_all()` guards, and implementing idempotent database startup checks (`seed_if_empty`).
- **Phase 5: IRCTC Core Business Engine Implementation:**
  - **14-Day Advance Reservation Period (ARP):** Strict date restriction blocking journey dates beyond 14 days.
  - **5-Day Transaction Retention Policy:** Automatic archiving and retention filtering for user booking history older than 5 days.
  - **10:00 AM Tatkal Booking System:** Time-gated quota system opening daily at 10:00 AM server time strictly for next-day travel with distance-based Tatkal surcharges.
  - **Cascading Cancellation & Promotion Engine:** Automatic promotion of RAC passengers to CNF and Waiting List (WL) passengers to RAC upon cancellations.
- **Phase 6: Admin Console Overhaul & T-12 Hours Automated Charting:**
  - Built an automated background daemon and synchronous triggers to generate reservation charts 12 hours before train origin departure.
  - Station reservation chart slips with printable layouts for CNF, RAC, and auto-cancelled WL passengers with automated refund calculation.
- **Phase 7: Pan-Indian Scale Seed Data & Schema Standardization:**
  - Cleaned redundant scripts and authored comprehensive DDL (`schema.sql`) and idempotent DML (`seed.sql`).
  - Seeded 59 national stations, 30 iconic trains, 202 route halts, 82 coach quotas, and over 113 bookings and 205 passengers across the 14-day booking window while preserving existing user accounts.
- **Phase 8: Version 2 Release — Advanced IRCTC Rail Engine & Operations Hardening:**
  - **Automatic 5-Day Booking History Purge:** Automated daemon and CLI jobs permanently purging expired bookings and cascading passenger records older than 5 days.
  - **T-8 Hours Automated Reservation Charting:** Transitioned charting window to IRCTC's 8-hour origin departure standard (`AUTO_CHART_HOURS_BEFORE = 8`), auto-finalizing RAC seat allocations and auto-refunding remaining waitlists.
  - **30% Tatkal Quota Reservation:** Strict mathematical partitioning reserving 30% of confirmed coach berths exclusively for Tatkal bookings (`TQ`), with the remaining 70% serving General quota (`GN`).
  - **Complete Database Refresh & Idempotency:** Total database wipe and re-seeding with high-occupancy 2-week waitlists (`WL 1` through `WL 5`) and Tatkal waitlists (`TQWL`).
  - **Interactive 1-Click Login Autofill:** Visual account selector and quick-fill buttons on the login portal for Chief Admin (`admin`), Southern Rail Admin (`south_admin`), and passenger test accounts.
  - **Security Standardization:** Hardened Chief and Regional Administrator account passwords strictly to `"qwertyuiop"`.
  - **5-Minute Inactivity Auto-Logout Policy:** Dual-layer security enforcing server-side session expiry and client-side JavaScript activity tracking that logs out inactive users after 300 seconds (5 minutes).
  - **Expanded South Indian Rail Network:** Scaled master inventory to 90 stations and 50 realistic Southern Railway, South Western Railway, and South Central Railway express/superfast/Vande Bharat routes.

---

## 2. System Architecture & High-Level Design

### 2.1 Architecture Topology
The platform follows a layered, service-oriented monolithic architecture with clean decoupling between presentation, business domain services, data persistence, and asynchronous background daemons.

```mermaid
flowchart TD
    subgraph ClientLayer["Client & User Interface"]
        UI_Web["Browser (Desktop / Mobile Responsive)"]
        UI_Admin["Admin Operations Console"]
        UI_Print["Station Chart Print Slip"]
    end

    subgraph PresentationLayer["Presentation Layer (Flask Blueprints)"]
        AuthBP["Auth Blueprint (/auth)"]
        UserBP["User Blueprint (/)"]
        AdminBP["Admin Blueprint (/admin)"]
    end

    subgraph ServiceLayer["Domain Services Layer"]
        BookSvc["Booking Service\n(ARP, Fare, Seat Allocation)"]
        CancelSvc["Cancellation Service\n(Refund, RAC/WL Cascade)"]
        ChartSvc["Charting Service\n(T-12h Auto-Chart, Station Slips)"]
        TatkalSvc["Tatkal Engine\n(10:00 AM Gatekeeper, Next-Day Rule)"]
        TicketSvc["Ticket Summary & Coach Bay Visualizer"]
    end

    subgraph BackgroundLayer["Background Tasks & Jobs"]
        Daemon["AutoChartDaemon (app.py)\nThread checks departures every 60s"]
        CLI_Archive["flask archive-transactions --days 5"]
        CLI_Chart["flask auto-chart --hours 12"]
    end

    subgraph DataLayer["Data Access & Persistence Layer"]
        SQLA["SQLAlchemy ORM + Flask-Migrate"]
        MySQL[("Aiven Cloud MySQL 8.0\n(SSL Encrypted, Pooled)")]
    end

    UI_Web --> PresentationLayer
    UI_Admin --> PresentationLayer
    UI_Print --> PresentationLayer

    AuthBP --> SQLA
    UserBP --> ServiceLayer
    AdminBP --> ServiceLayer

    ServiceLayer --> SQLA
    BackgroundLayer --> ServiceLayer
    SQLA --> MySQL
```

### 2.2 Security Architecture
1. **Credential Decoupling:** Database credentials (`MYSQL_HOST`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_PORT`, `MYSQL_DATABASE`) and application secrets (`SECRET_KEY`) are loaded strictly from environment variables via `python-dotenv`.
2. **Password Cryptography:** User passwords are encrypted using `scrypt` hashing via `werkzeug.security.generate_password_hash` with random salts.
3. **Role-Based Access Control (RBAC):** Custom Python function decorators (`@admin_required`, `@login_required`) guard administrative endpoints and sensitive passenger data.
4. **Data Protection Guards:** Destructive actions (`drop_all`) require explicit override flags (`ALLOW_DROP_ALL=true`) and are forbidden in remote production database environments.

---

## 3. Database Schema & Data Models

### 3.1 Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    users ||--o{ bookings : "places"
    stations ||--o{ trains : "origin / destination"
    stations ||--o{ route_stations : "halt station"
    trains ||--o{ route_stations : "has timetable stops"
    trains ||--o{ coach_quota_configs : "has class quotas"
    trains ||--o{ bookings : "carries"
    trains ||--o{ chart_logs : "records charting"
    stations ||--o{ bookings : "boarding station"
    stations ||--o{ bookings : "destination station"
    bookings ||--o{ passengers : "contains"

    users {
        int id PK
        string username UK
        string email UK
        string password_hash
        string full_name
        string phone
        string role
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
```

### 3.2 Data Dictionary & Table Specifications

#### 1. `users`
- Stores user accounts and administrators.
- Keys: `id` (PK), `uq_users_username` (UNIQUE), `uq_users_email` (UNIQUE).
- Roles: `'user'` (general passenger) or `'admin'` (system administrator).

#### 2. `stations`
- Master directory of railway stations across Indian zones.
- Keys: `id` (PK), `code` (UNIQUE, e.g., `MAS`, `SBC`, `NDLS`).

#### 3. `trains`
- Master train inventory, operational days, and active flags.
- Keys: `id` (PK), `train_number` (UNIQUE, e.g., `20607`, `12624`).
- Constraints: Foreign keys to `stations(id)` for source and destination.

#### 4. `route_stations`
- Defines the sequential timetable halts of a train.
- Attributes: `stop_number` (sequence order: 1, 2, 3...), `distance_km` (cumulative distance from origin), `arrival_time`, `departure_time`, `day_number`.
- Cascade: `ON DELETE CASCADE` on `train_id`.

#### 5. `coach_quota_configs`
- Configures class-wise inventory parameters for each train.
- Constraint: `uq_train_class` UNIQUE(`train_id`, `travel_class`).
- Capacities: `total_cnf_seats`, `total_rac_seats`, `total_wl_seats`, and `base_fare_per_km`.

#### 6. `bookings`
- Booking header record with a 10-digit random unique PNR.
- Attributes: `journey_date`, `travel_class`, `quota` (`GN`, `TQ`, `LD`, `SS`), `total_fare`, `status` (`BOOKED`, `CANCELLED`, `PARTIALLY_CANCELLED`), `chart_prepared` (boolean lock), and `is_archived` (5-day retention flag).

#### 7. `passengers`
- Individual passenger berths, real-time statuses, and cancellation histories.
- Statuses: `CNF` (Confirmed), `RAC` (Reservation Against Cancellation), `WL` (Waiting List), `CANCELLED`, `AUTO_CANCELLED_WL`.
- Allocation: `coach_no` (`A1`, `B1`, `S1`, etc.), `seat_no` (1-72), `berth_type` (`Lower`, `Middle`, `Upper`, `Side Lower`, `Side Upper`, `Window`, `Aisle`).

#### 8. `chart_logs`
- Audit log of completed reservation charting operations.
- Tracks execution timestamp, passenger breakdown, and count of auto-cancelled waitlist tickets.

---

## 4. End-to-End System Workflows

### 4.1 Passenger Booking Workflow

```mermaid
sequenceDiagram
    autonumber
    actor User as Passenger / User
    participant Router as User Routes (/book)
    participant Validator as Booking Service
    participant Allocator as Berth Allocation Engine
    participant DB as MySQL Database

    User->>Router: Submit Booking Request (Train, Date, Class, Quota, Passenger Details)
    Router->>Validator: validate_advance_reservation_period(journey_date)
    alt Date > Today + 14 Days
        Validator-->>User: 400 Error: ARP Violation (Max 14 days)
    end

    alt Quota == 'TQ' (Tatkal)
        Router->>Validator: validate_tatkal_eligibility(journey_date, quota, server_now)
        alt Journey Date != Tomorrow OR Server Time < 10:00 AM
            Validator-->>User: 400 Error: Tatkal closed or invalid date
        end
    end

    Router->>Validator: get_class_availability(train_id, journey_date, travel_class)
    Validator->>DB: Query non-cancelled passengers
    DB-->>Validator: Active CNF, RAC, WL counts

    Router->>Validator: calculate_fare(distance_km, travel_class, quota)
    Validator-->>Router: Fare breakdown (Base + Res Fee + SF + Tatkal + GST)

    Router->>Allocator: Allocate Seats sequentially
    loop For each passenger
        alt CNF seats available
            Allocator->>Allocator: Match Berth Preference (Lower, Window, Senior Citizen)
            Allocator-->>Router: Status: CNF, Coach: B1, Seat: 24, Berth: Lower
        else RAC slots available
            Allocator-->>Router: Status: RAC, Coach: RAC, Berth: Side Lower (Shared)
        else WL slots available
            Allocator-->>Router: Status: WL, Berth: None
        else All quotas exhausted
            Allocator-->>User: 400 Error: REGRET / Train Full
        end
    end

    Router->>DB: INSERT into bookings (PNR, total_fare) & passengers
    DB-->>Router: Commit Transaction
    Router-->>User: Redirect to Payment / Ticket Confirmation Summary (PNR)
```

### 4.2 Cancellation & Automatic Promotion Workflow

```mermaid
sequenceDiagram
    autonumber
    actor User as Passenger
    participant CancelRoute as Cancellation Route (/cancel)
    participant CancelEngine as Cancellation Service
    participant DB as MySQL Database

    User->>CancelRoute: Select Passenger IDs to cancel
    CancelRoute->>CancelEngine: cancel_passengers(booking_id, passenger_ids)
    CancelEngine->>DB: Check if chart_prepared == True
    alt Chart Already Prepared
        CancelEngine-->>User: Cancellation Forbidden: Chart already prepared
    end

    CancelEngine->>CancelEngine: calculate_cancellation_refund(class, status, fare)
    CancelEngine->>DB: Mark passenger status = 'CANCELLED', set refund_amount

    CancelEngine->>CancelEngine: promote_rac_and_wl(train_id, journey_date, class)
    Note over CancelEngine: 1. Vacant CNF berth promotes RAC 1 -> CNF<br/>2. Vacant RAC slot promotes WL 1 -> RAC<br/>3. Re-index remaining RAC/WL numbers

    CancelEngine->>DB: UPDATE promoted passengers with new coaches/seats/statuses
    DB-->>CancelEngine: Commit Transaction
    CancelEngine-->>User: Success: Refund processed, PNR statuses updated
```

### 4.3 12-Hour Automated Charting Workflow

```mermaid
sequenceDiagram
    autonumber
    participant Daemon as AutoChartDaemon (Background Thread)
    participant AdminRoute as Admin Console / Trigger
    participant ChartEngine as Charting Service
    participant DB as MySQL Database

    Note over Daemon: Runs every 60 seconds<br/>Scans departures within next 12 hours
    Daemon->>ChartEngine: check_and_auto_prepare_charts(hours_before=12)

    loop For each active train running on today / tomorrow
        ChartEngine->>ChartEngine: Calculate hours to departure: (dep_time - now)
        alt dep_time <= now + 12h AND not charted yet
            ChartEngine->>DB: Lock bookings (chart_prepared = True)
            ChartEngine->>DB: Finalize RAC passengers (allocate Side Lower berths)
            ChartEngine->>DB: Auto-cancel WL passengers (status = AUTO_CANCELLED_WL)
            ChartEngine->>DB: Compute automated refund = (fare_share - Rs. 60)
            ChartEngine->>DB: INSERT into chart_logs (audit record)
            DB-->>ChartEngine: Commit Transaction
        end
    end

    AdminRoute->>AdminRoute: View Station Printable Chart Slip (/admin/chart/view/<id>)
    AdminRoute-->>AdminRoute: Display Confirmed, RAC, and Auto-Refunded WL tables
```

---

## 5. Core Algorithms & Computational Logic

### 5.1 Advance Reservation Period (ARP) Validation
- **Rule:** Indian Railways restricts advance booking to a designated booking horizon. In this platform, `MAX_ADVANCE_BOOKING_DAYS = 14`.
- **Validation Function:** `validate_advance_reservation_period(journey_date, max_days=14)`
- **Mathematical Bound:**
  $$\text{today} \le \text{journey\_date} \le (\text{today} + 14\text{ days})$$
- Any date outside this range raises an `ARP violation` exception.

### 5.2 Tatkal 10:00 AM Gatekeeper Algorithm
- **Rule 1 (Time Barrier):** Tatkal booking opens daily at exactly `10:00:00 AM` local server time.
- **Rule 2 (Travel Horizon Barrier):** Tatkal booking is permitted **strictly for travel on the immediate next day** ($\text{today} + 1\text{ day}$).
- **Logic Implementation:**
  ```python
  def validate_tatkal_eligibility(journey_date, quota, server_now=None):
      if quota != 'TQ':
          return True, None
      if server_now is None:
          server_now = datetime.now()
      today = date.today()
      tomorrow = today + timedelta(days=1)
      if journey_date != tomorrow:
          return False, f"Tatkal bookings permitted ONLY for tomorrow's travel ({tomorrow})."
      if server_now.time() < time(10, 0, 0):
          return False, "Tatkal booking opens daily at exactly 10:00 AM server time."
      return True, None
  ```

### 5.3 Fare Calculation Matrix
Fares are dynamically calculated using cumulative route distances, class multipliers, reservation fees, superfast charges, Tatkal surcharges, and GST:

$$\text{Base Fare} = \max\left(50.0,\, \text{round}(\text{Distance}_{\text{km}} \times \text{Multiplier}_{\text{class}},\, 2)\right)$$

| Component | 1A | 2A | 3A | CC | SL | 2S |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Distance Multiplier** | 3.5 | 2.5 | 1.8 | 1.5 | 1.0 | 0.6 |
| **Reservation Fee** | ₹40 | ₹40 | ₹40 | ₹20 | ₹20 | ₹20 |
| **Superfast Charge** | ₹45 | ₹45 | ₹45 | ₹30 | ₹30 | ₹30 |
| **Tatkal Surcharge** | 30% (min ₹400) | 30% (min ₹400) | 30% (min ₹300) | 30% (min ₹300) | 20% (min ₹100) | 10% (min ₹15) |
| **GST** | 5% | 5% | 5% | 5% | Exempt (0%) | Exempt (0%) |

$$\text{Total Fare} = (\text{Base} + \text{ResFee} + \text{SF} + \text{Tatkal}) \times (1 + \text{GST Rate})$$

### 5.4 Sequential Seat Allocation & Berth Preference Matching
1. **Capacity Resolution:**
   - Active confirmed count: $C_{\text{act}} = \sum \text{CNF}$
   - Active RAC count: $R_{\text{act}} = \sum \text{RAC}$
   - Active WL count: $W_{\text{act}} = \sum \text{WL}$
2. **Quota Tiering:**
   - If $C_{\text{act}} < \text{Quota}_{\text{CNF}} \implies$ Allocate **`CNF`**
   - Else if $R_{\text{act}} < \text{Quota}_{\text{RAC}} \implies$ Allocate **`RAC`**
   - Else if $W_{\text{act}} < \text{Quota}_{\text{WL}} \implies$ Allocate **`WL`**
   - Else $\implies$ Reject booking (`REGRET`)
3. **Intelligent Preference Matcher:**
   - For `CNF` seats, inspect the passenger's age and requested berth (`Lower`, `Upper`, `Middle`, `Side Lower`, `Side Upper`, `Window`).
   - If `age >= 60` (Senior Citizen), automatically target `Lower` berth.
   - Look ahead across the next 16 modular seat candidates. If a matching berth layout matches the target, allocate that seat; otherwise, fall back sequentially.

### 5.5 Cascading Cancellation & Promotion Engine
When a ticket or passenger is cancelled:
1. Cancellation fee is deducted based on confirmation status and class:
   - Confirmed AC (`1A`, `2A`, `3A`, `CC`): ₹240 / ₹180 fee.
   - Confirmed Sleeper (`SL`): ₹120 fee.
   - RAC / WL: Flat ₹60 clerkage fee.
2. Net refund credited to passenger: $\text{Refund} = \max(0,\, \text{Fare} - \text{Fee})$.
3. **Cascade Phase 1 (RAC $\rightarrow$ CNF):**
   - While $\text{Count}(\text{CNF}) < \text{Quota}_{\text{CNF}}$ and $\text{Queue}_{\text{RAC}}$ is not empty:
     - Pop `RAC 1`. Promote to `CNF`. Allocate coach prefix and seat number.
4. **Cascade Phase 2 (WL $\rightarrow$ RAC):**
   - While $\text{Count}(\text{RAC}) < \text{Quota}_{\text{RAC}}$ and $\text{Queue}_{\text{WL}}$ is not empty:
     - Pop `WL 1`. Promote to `RAC`. Assign shared Side Lower berth.
5. **Cascade Phase 3 (Re-indexing):**
   - Loop over all remaining RAC passengers; update `rac_wl_number = 1, 2, 3...`
   - Loop over all remaining WL passengers; update `rac_wl_number = 1, 2, 3...`

### 5.6 5-Day Transaction Retention & Archiving Policy
- **User Booking Filter:** Users accessing `/my_bookings` only see records where $\text{booking\_time} \ge (\text{now} - 5\text{ days})$ and `is_archived == False`.
- **Background Archival Job:**
  ```python
  def archive_or_purge_old_transactions(retention_days=5, purge=False):
      cutoff = datetime.utcnow() - timedelta(days=retention_days)
      old_bookings = Booking.query.filter(Booking.booking_time < cutoff, Booking.is_archived == False).all()
      for b in old_bookings:
          b.is_archived = True
          b.archived_at = datetime.utcnow()
      db.session.commit()
  ```
- Accessible via CLI: `flask archive-transactions --days 5`.

---

## 6. Admin Console & Operations Control Center

### 6.1 Operations Dashboard (`/admin/dashboard`)
The administrative console provides an executive summary of railway operations:
- **Financial & Volume Metrics:** Total Revenue, Active Bookings, Active Trains, System Users.
- **Real-Time Passenger Breakdown:** Live badge counts of CNF, RAC, and WL passengers across all trains.
- **T-12 Hours Departure Radar:** Real-time countdown clock monitoring upcoming departures for the next 48 hours. Visual status flags:
  - `Chart Prepared` (Green badge with direct link to view chart).
  - `Due for Charting (<12h)` (Red pulsing badge with 1-click `Chart Now` action).
  - `Auto-Charts in Xh` (Yellow indicator showing time remaining until automated trigger).
- **1-Click Auto-Chart Trigger:** Header action button to force an instant charting sweep.

### 6.2 Station Reservation Chart Slip (`/admin/chart/view/<id>`)
Generates official, print-ready reservation slips conforming to Indian Railways station notice board standards:
1. **Header:** Train Number, Train Name, Origin, Destination, Journey Date, and Timestamp of Chart Preparation.
2. **Section 1 — Confirmed Passengers:** Grouped hierarchically by Coach (`H1`, `A1`, `B1`, `S1`, `C1`, `D1`) and ordered by seat number.
3. **Section 2 — Finalized RAC Passengers:** Displays shared Side-Lower seat assignments.
4. **Section 3 — Auto-Cancelled Waitlist (WL):** Itemizes passenger names, PNRs, and refund amounts computed and queued for disbursement.

---

## 7. Testing, Verification & Quality Assurance

### 7.1 Automated Unit & Integration Test Suite (`tests/test_irctc_engine.py`)
All core rail engine workflows and 5-pillar ecosystem features are validated directly against an isolated **MySQL 8.0 Test Database** (`TrainApp_test` on Aiven Cloud — zero SQLite used anywhere):

```bash
$ python -m unittest discover tests -v
```

*(See `tests/test_irctc_engine.py` for full coverage spanning Regular/Tatkal/PT/CB ticketing, Vikalp transfers, Chart Vacancy seat selection, e-Wallet/AutoPay, Travel Insurance, 11-language i18n, Ask Disha 2.0, E-Catering/Pantry/Rail Neer, Stays/Lounges, Air/Bus/Hotels/Luxury Trains, Co-branded Loyalty Cards, and Rail Madad.)*

### 7.2 Test Case Specifications

| Test Case Name | Target Feature | Validation Criteria |
| :--- | :--- | :--- |
| `test_search_trains` | Route search | Verifies correct distance calculation (630 km) and class availability between stations. |
| `test_fare_calculation` | Fare engine | Asserts base fare, distance scaling, reservation charges, and GST accuracy. |
| `test_seat_allocation_cnf_rac_wl_sequence` | Inventory quotas | Confirms sequential assignment from CNF into RAC and WL. |
| `test_berth_preference_matching` | Berth allocator | Asserts Senior Citizen priority assignment of Lower berths. |
| `test_visual_coach_bay_matrix` | Visual bay layout | Asserts 8-seat bay structure and accurate seat allocation flagging. |
| `test_cancellation_and_auto_promotion_cascade` | Cascade engine | Verifies that cancelling a CNF ticket promotes RAC 1 to CNF and WL 1 to RAC, re-indexing queues. |
| `test_train_schedule_lookup` | Timetable lookup | Verifies timetable stops, cumulative distances, and arrival/departure times. |
| `test_14_day_advance_reservation_period` | ARP 14-day limit | Validates success within 14 days and rejection at 15+ days or past dates. |
| `test_tatkal_quota_rules` | Tatkal engine | Validates rejection before 10:00 AM, rejection for non-tomorrow dates, and success at 10:05 AM with surcharge. |
| `test_5_day_transaction_retention_and_archiving` | Retention policy | Asserts bookings > 5 days are correctly flagged `is_archived = True`. |
| `test_auto_chart_creation_12_hours_before_departure` | T-12h auto-charting | Verifies train departing in 10h is charted; train in 18h is skipped; idempotency guaranteed. |
| `test_get_full_passenger_chart_and_admin_views` | Station chart slip | Validates generation of CNF, RAC, and auto-refunded WL passenger groupings and HTTP 200 views. |

---

## 8. Database Seeding & Master Inventory

### 8.1 Stations Network (Kerala, Tamil Nadu & Karnataka)
The cloud MySQL database is populated with 97 authentic IRCTC railway stations spanning Southern Railway (SR), South Western Railway (SWR), and Konkan coastal corridors across **Kerala** (`TVC`, `TVCN`, `QLN`, `ALLP`, `KTYM`, `ERS`, `ERN`, `TCR`, `GUV`, `SRR`, `PGT`, `CLT`, `CAN`, `KGQ`), **Tamil Nadu** (`MAS`, `MS`, `TBM`, `KPD`, `JTJ`, `VM`, `TPJ`, `DG`, `MDU`, `CBE`, `SA`, `ED`, `TUP`, `MTP`, `TEN`, `NCJ`, `CAPE`, `TN`, `KKDI`, `RMM`), and **Karnataka** (`SBC`, `YPR`, `SMVB`, `BNC`, `MYS`, `HAS`, `SMET`, `TLGP`, `DVG`, `UBL`, `DWR`, `BGM`, `MAQ`, `MAJN`, `UD`, `KAWR`).

### 8.2 Authentic IRCTC Express Roster (106 Trains Across KL / TN / KA)
Includes all flagship pairs across Kerala, Tamil Nadu, and Karnataka:
- **Vande Bharat, Shatabdi & Tejas:** `20607/20608` (MAS-MYS), `20643/20644` (MAS-CBE), `20641/20642` (BNC-CBE), `20631/20632` & `20633/20634` (KGQ-TVC), `20661/20662` (SBC-DWR), `12007/12008` (MAS-MYS Shatabdi), `22671/22672` (MS-MDU Tejas)
- **Kerala Expresses:** `12075/12076` & `12081/12082` Jan Shatabdi, `16301/16302` Venad, `16303/16304` Vanchinad, `16305/16306` ERS-CAN Intercity, `16341/16342` GUV-TVC Intercity, `16603/16604` Maveli, `16605/16606` Ernad, `16629/16630` Malabar, `16347/16348` Mangaluru, `16649/16650` Parasuram
- **Tamil Nadu Expresses:** `12675/12676` Kovai, `12679/12680` CBE Intercity, `12673/12674` Cheran, `12671/12672` Nilgiri, `12635/12636` Vaigai, `12637/12638` Pandian, `12631/12632` Nellai, `12633/12634` Kanyakumari, `12693/12694` Pearl City, `12605/12606` Pallavan, `22661/22662` Sethu, `12653/12654` Rockfort
- **Karnataka & Inter-State KL/TN/KA Corridors:** `12623/12624` Trivandrum Mail, `12695/12696` MAS-TVC SF, `12601/12602` & `12685/12686` & `22637/22638` Mangaluru / West Coast Express, `16127/16128` Guruvayur Express, `16101/16102` Tambaram-Kollam, `12677/12678` SBC-ERS Intercity, `16525/16526` Island Express, `16315/16316` Mysuru-Kochuveli, `16527/16528` YPR-Kannur, `16517/16518` SBC-Kannur (via MAQ), `16515/16516` YPR-Karwar, `12609/12610` SBC Intercity, `12607/12608` Lalbagh, `12639/12640` Brindavan, `16021/16022` Kaveri, `12613/12614` Wodeyar, `16595/16596` Panchaganga, `16589/16590` Rani Chennamma, `12725/12726` Siddhaganga, `16205/16206` Talguppa-Mysuru Intercity.

### 8.3 Default Admin & Passenger Accounts

| Username | Password | Role | Full Name | Email | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `admin` | `qwertyuiop` | `admin` | IRCTC Chief Administrator | `admin@irctc.gov.in` | Global Operations Control (Strict Admin Privileges Only) |
| `south_admin` | `qwertyuiop` | `admin` | Southern Railway Operations Manager | `admin.sr@indianrail.gov.in` | Zonal Operations & Charting (Strict Admin Privileges Only) |
| `anand` | `user123` | `user` | Anand Subramanian | `anand.s@gmail.com` | Passenger User |
| `karthik` | `user123` | `user` | Karthik Ramanathan | `karthik.r@gmail.com` | Passenger User |
| `lakshmi` | `user123` | `user` | Lakshmi Nair | `lakshmi.nair@gmail.com` | Passenger User |
| `passenger` | `user123` | `user` | Rahul Sharma | `user@gmail.com` | Passenger User |
| `priya` | `user123` | `user` | Priya Verma | `priya.v@gmail.com` | Passenger User |

---

## 9. Operations & Deployment Guide

### 9.1 Local Development Setup
1. Clone the repository and navigate to root:
   ```bash
   cd "TrainApp"
   ```
2. Create and activate a Python virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate  # Windows: venv\Scripts\activate
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Configure `.env` file (copied from `.env.example`):
   ```env
   SECRET_KEY=your-secure-flask-secret-key
   MYSQL_HOST=mysql-185c820f-ajin-sql.h.aivencloud.com
   MYSQL_USER=ajin
   MYSQL_PASSWORD=your_password
   MYSQL_PORT=26919
   MYSQL_DATABASE=TrainApp
   MYSQL_SSL_DISABLED=False
   ```
5. Apply database migrations and idempotent MySQL seeding:
   ```bash
   # Apply Alembic schema migrations
   flask db upgrade
   # Idempotently seed railway master & full IRCTC ecosystem data in MySQL
   python seed_data.py
   ```
6. Launch application server:
   ```bash
   python app.py
   ```

### 9.2 Render Cloud Deployment (`render.yaml`, `build.sh`, `Procfile`)
The repository is optimized natively for **Render Web Services**:
- **`render.yaml`:** Render Blueprint defining Python runtime, `buildCommand: "./build.sh"`, `startCommand: "gunicorn --config gunicorn.conf.py app:app"`, `healthCheckPath: /health`, and tuned worker/pool environment variables (`WEB_CONCURRENCY=2`, `GUNICORN_THREADS=4`, `DB_POOL_SIZE=4`).
- **`build.sh` & `.python-version`:** Pins Python `3.12.8`, installs dependencies, runs `flask db upgrade`, and performs idempotent database seed verification at build time (`DISABLE_AUTO_CHART=1 AUTO_SEED=0 AUTO_MIGRATE=0`) so Gunicorn workers boot fast without startup race conditions.
- **`gunicorn.conf.py` & `app.py`:** Binds `$PORT` (`10000` default), serves with `ProxyFix`, uses `fcntl` worker leader locking for the T-8h auto-chart daemon on Linux, and caches station/i18n lookups to minimize DB round-trips.
- **Database Wiring (`config.py`):** Automatically normalizes `DATABASE_URL` or `MYSQL_*` credentials (`mysql://.../defaultdb?ssl-mode=REQUIRED`) into `mysql+mysqlconnector://` with TLS (`ssl_disabled=False`) pointing to `TrainApp`.

#### Deployment Steps in Render Dashboard:
1. Open **Render Dashboard** $\rightarrow$ **New +** $\rightarrow$ **Blueprint** (or **Web Service**) and connect GitHub repository `ajin16/TrainApp` (`main` branch).
2. Configure environment variables (or let `render.yaml` prompt for the sync:false secrets):
   - `MYSQL_HOST`, `MYSQL_PORT` (`26919`), `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE` (`TrainApp`), and `MYSQL_SSL_DISABLED=False` (or `DATABASE_URL`).
   - `SECRET_KEY` (auto-generated by `render.yaml`).
3. Deploy — Render executes `./build.sh`, verifies `/health`, and starts serving the modern train-booking portal and Admin OCC.

---

## 10. Summary & Maintenance Checklist

| Area | Status | Verification & Notes |
| :--- | :---: | :--- |
| **Render Optimization** | Active | `render.yaml`, `build.sh`, `Procfile`, `.python-version`, `gunicorn.conf.py` tuned for fast boots & `$PORT=10000`. |
| **Database Migrations** | Stable | Managed via Flask-Migrate & Alembic (`c4e8a92b1d7f`); clean 17-table train schema in Aiven MySQL. |
| **14-Day ARP & Quotas** | Active | Enforced in `validate_advance_reservation_period`; supports `GN`, `TQ` (10:00 AM), `PT`, `CB`, `LD`, `SS`. |
| **Chart Vacancy & Vikalp**| Active | Interactive coach berth matrix, ₹10L rail insurance, Master Passenger List, and ₹0 Vikalp alternate train shifts. |
| **Ask Disha 2.0 & Wallet**| Active | Streamlined solely for PNR checks, train search, e-Wallet ₹0 fee checkout, and UPI AutoPay mandates. |
| **Automated Tests** | Verified | Run `python -m unittest discover tests -v` against `TrainApp_test` MySQL. |
