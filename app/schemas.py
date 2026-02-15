from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class TransactionKind(str, Enum):
    TOPUP = "TOPUP"
    BONUS = "BONUS"
    SPEND = "SPEND"


class WalletBalance(BaseModel):
    asset_code: str
    balance: int


class WalletDetail(BaseModel):
    user_id: int
    asset_code: str
    balance: int
    updated_at: datetime


class TransactionRequest(BaseModel):
    user_id: int
    asset_code: str
    amount: int = Field(gt=0)
    idempotency_key: Optional[str] = Field(
        default=None,
        description="Optional client-provided idempotency key. If missing, server will require Idempotency-Key header.",
    )


class TransactionResponse(BaseModel):
    transaction_id: int
    user_id: int
    asset_code: str
    amount: int
    kind: TransactionKind
    balance_after: int


class LedgerEntryView(BaseModel):
    direction: str
    amount: int
    created_at: datetime


class WalletLedgerResponse(BaseModel):
    wallet: WalletDetail
    ledger: list[LedgerEntryView]

