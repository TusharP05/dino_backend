## Dino Ventures – Wallet Service

This is a FastAPI-based internal wallet service for a high-traffic application. It supports:

- **Wallet top-up (purchase)**
- **Bonus/incentive credits**
- **Spend/purchase flow**
- **Double-entry ledger** with audit trail
- **Idempotent APIs** and **concurrency-safe** balance updates using database transactions and row-level locking.

### Tech Stack

- **Language**: Python 3.12
- **Framework**: FastAPI
- **Database**: PostgreSQL
- **ORM**: SQLAlchemy 2.x
- **Containerization**: Docker & docker-compose

### Running with Docker (Recommended)

1. **Prerequisites**
   - Docker
   - docker-compose

2. **Start the stack**

   ```bash
   docker compose up --build
   ```

   This will:

   - Start PostgreSQL (`db` service)
   - Run `db/seed.sql` once to create schema and seed data (`seed` service)
   - Start the FastAPI app on port `8000` (`app` service)

3. **API Docs**

   Once the stack is up, open:

   - Swagger UI: `http://localhost:8000/docs`
   - ReDoc: `http://localhost:8000/redoc`

### Database Seeding & Setup

- The `db/seed.sql` script:
  - Creates the necessary schema (`users`, `asset_types`, `wallets`, `transactions`, `ledger_entries`, enums).
  - Seeds:
    - **Asset Types**: `GOLD` ("Gold Coins"), `DIAMOND` ("Diamonds"), `POINT` ("Loyalty Points")
    - **System Account**: `System Treasury` user with a large `GOLD` balance
    - **User Accounts**:
      - `Alice` with initial `GOLD` balance
      - `Bob` with initial `POINT` balance

You can re-run the seed script manually if needed:

```bash
docker compose run --rm seed
```

### Core Endpoints

Base path: `/api/v1`

- **Health**
  - `GET /health` – simple health check.

- **Wallets**
  - `GET /wallets/{user_id}` – list balances for all assets for a user.
  - `GET /wallets/{user_id}/{asset_code}` – get balance for a specific asset.
  - `GET /wallets/{user_id}/{asset_code}/ledger` – double-entry ledger for that wallet.

- **Transactions**
  - `POST /wallets/topup`
  - `POST /wallets/bonus`
  - `POST /wallets/spend`

Request body for transaction endpoints:

```json
{
  "user_id": 1,
  "asset_code": "GOLD",
  "amount": 100,
  "idempotency_key": "client-unique-key-123" // optional if using header
}
```

You can also pass the idempotency key via header:

- `Idempotency-Key: client-unique-key-123`

### Concurrency Strategy

- **Row-level locking**:
  - Each transactional operation (top-up, bonus, spend) runs inside a **single DB transaction**.
  - Wallet rows are locked with `SELECT ... FOR UPDATE` via SQLAlchemy.
  - For transfers between two wallets (user & system), rows are always locked in a **deterministic order** (sorted by wallet ID) to minimize deadlocks.

- **Optimistic versioning**:
  - Wallets maintain a `version` column incremented on each change (useful for debugging and possible future optimistic-lock patterns).

### Idempotency Strategy

- A `transactions` table stores:
  - `idempotency_key` (unique)
  - `type` (TOPUP, BONUS, SPEND)
  - `status` (PENDING, COMPLETED, FAILED)
  - `amount`, `user_id`, `asset_type_id`

- Flow:
  - On each mutation request:
    - Look up an existing transaction with the same `idempotency_key`.
    - If found with `COMPLETED`, return the original result (including final balance).
    - If `PENDING`, return `409 Conflict` to signal in-flight processing.
    - If not found, create a new row with `PENDING` and proceed with wallet & ledger updates.
  - On success, mark the transaction as `COMPLETED`.

### Deadlock Avoidance

- All operations involving two wallets (user + system) **always lock wallets in ascending ID order**, which prevents cyclic locking patterns.
- Transactions are kept **small and focused**:
  - Load asset and system user.
  - Lock relevant wallets.
  - Apply double-entry ledger entries.
  - Update balances and commit.

### Running Locally without Docker (Optional)

1. Create and activate a virtual environment.
2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Start a local PostgreSQL instance and set:

   ```bash
   export DATABASE_URL="postgresql+psycopg://wallet_user:wallet_pass@localhost:5432/wallet_db"
   ```

4. Apply schema & seed:

   ```bash
   psql -h localhost -U wallet_user -d wallet_db -f db/seed.sql
   ```

5. Run the app:

   ```bash
   uvicorn app.main:app --reload
   ```

