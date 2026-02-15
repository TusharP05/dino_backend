-- Schema and seed data for Dino Ventures Wallet Service

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    is_system BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS asset_types (
    id SERIAL PRIMARY KEY,
    code VARCHAR(50) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS wallets (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    asset_type_id INTEGER NOT NULL REFERENCES asset_types(id),
    balance BIGINT NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 0,
    is_system BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_wallet_user_asset UNIQUE (user_id, asset_type_id),
    CONSTRAINT ck_wallet_balance_non_negative CHECK (balance >= 0)
);

CREATE TYPE transaction_type AS ENUM ('TOPUP', 'BONUS', 'SPEND');
CREATE TYPE transaction_status AS ENUM ('PENDING', 'COMPLETED', 'FAILED');

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'transaction_type') THEN
        CREATE TYPE transaction_type AS ENUM ('TOPUP', 'BONUS', 'SPEND');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'transaction_status') THEN
        CREATE TYPE transaction_status AS ENUM ('PENDING', 'COMPLETED', 'FAILED');
    END IF;
END$$;

CREATE TABLE IF NOT EXISTS transactions (
    id BIGSERIAL PRIMARY KEY,
    idempotency_key VARCHAR(128) NOT NULL,
    type transaction_type NOT NULL,
    status transaction_status NOT NULL DEFAULT 'PENDING',
    user_id INTEGER NOT NULL REFERENCES users(id),
    asset_type_id INTEGER NOT NULL REFERENCES asset_types(id),
    amount BIGINT NOT NULL,
    metadata JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_transactions_idempotency_key UNIQUE (idempotency_key)
);

CREATE TYPE ledger_direction AS ENUM ('DEBIT', 'CREDIT');

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'ledger_direction') THEN
        CREATE TYPE ledger_direction AS ENUM ('DEBIT', 'CREDIT');
    END IF;
END$$;

CREATE TABLE IF NOT EXISTS ledger_entries (
    id BIGSERIAL PRIMARY KEY,
    transaction_id BIGINT NOT NULL REFERENCES transactions(id),
    wallet_id INTEGER NOT NULL REFERENCES wallets(id),
    direction ledger_direction NOT NULL,
    amount BIGINT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ledger_wallet_id ON ledger_entries (wallet_id);
CREATE INDEX IF NOT EXISTS idx_ledger_transaction_id ON ledger_entries (transaction_id);

-- Seed data

INSERT INTO users (name, is_system)
VALUES ('System Treasury', TRUE)
ON CONFLICT DO NOTHING;

INSERT INTO users (name, is_system)
VALUES ('Alice', FALSE),
       ('Bob', FALSE)
ON CONFLICT DO NOTHING;

INSERT INTO asset_types (code, name)
VALUES ('GOLD', 'Gold Coins'),
       ('DIAMOND', 'Diamonds'),
       ('POINT', 'Loyalty Points')
ON CONFLICT (code) DO NOTHING;

-- Create initial wallets with balances
WITH sys AS (
    SELECT id AS user_id FROM users WHERE is_system = TRUE LIMIT 1
),
u1 AS (
    SELECT id AS user_id FROM users WHERE is_system = FALSE ORDER BY id LIMIT 1
),
u2 AS (
    SELECT id AS user_id FROM users WHERE is_system = FALSE ORDER BY id OFFSET 1 LIMIT 1
),
gold AS (
    SELECT id AS asset_type_id FROM asset_types WHERE code = 'GOLD'
),
point AS (
    SELECT id AS asset_type_id FROM asset_types WHERE code = 'POINT'
)
INSERT INTO wallets (user_id, asset_type_id, balance, version, is_system)
SELECT sys.user_id, gold.asset_type_id, 1000000, 0, TRUE FROM sys, gold
ON CONFLICT (user_id, asset_type_id) DO NOTHING;

WITH u1 AS (
    SELECT id AS user_id FROM users WHERE is_system = FALSE ORDER BY id LIMIT 1
),
u2 AS (
    SELECT id AS user_id FROM users WHERE is_system = FALSE ORDER BY id OFFSET 1 LIMIT 1
),
gold AS (
    SELECT id AS asset_type_id FROM asset_types WHERE code = 'GOLD'
),
point AS (
    SELECT id AS asset_type_id FROM asset_types WHERE code = 'POINT'
)
INSERT INTO wallets (user_id, asset_type_id, balance, version, is_system)
SELECT u1.user_id, gold.asset_type_id, 500, 0, FALSE FROM u1, gold
ON CONFLICT (user_id, asset_type_id) DO NOTHING;

WITH u1 AS (
    SELECT id AS user_id FROM users WHERE is_system = FALSE ORDER BY id LIMIT 1
),
u2 AS (
    SELECT id AS user_id FROM users WHERE is_system = FALSE ORDER BY id OFFSET 1 LIMIT 1
),
point AS (
    SELECT id AS asset_type_id FROM asset_types WHERE code = 'POINT'
)
INSERT INTO wallets (user_id, asset_type_id, balance, version, is_system)
SELECT u2.user_id, point.asset_type_id, 300, 0, FALSE FROM u2, point
ON CONFLICT (user_id, asset_type_id) DO NOTHING;

