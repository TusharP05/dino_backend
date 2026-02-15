from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.schemas import (
    LedgerEntryView,
    TransactionKind,
    TransactionRequest,
    TransactionResponse,
    WalletBalance,
    WalletDetail,
    WalletLedgerResponse,
)
from app.services import wallet_service


router = APIRouter()


def _resolve_idempotency_key(
    body: TransactionRequest, header_key: str | None
) -> str:
    if body.idempotency_key:
        return body.idempotency_key
    if header_key:
        return header_key
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Idempotency key is required (either in body.idempotency_key or Idempotency-Key header).",
    )


@router.get("/{user_id}", response_model=list[WalletBalance], summary="List user wallet balances")
def list_wallets(
    user_id: int,
    db: Session = Depends(get_db),
) -> list[WalletBalance]:
    wallets = wallet_service.get_user_wallets(db, user_id=user_id)
    return [
        WalletBalance(
            asset_code=w.asset_type.code,
            balance=w.balance,
        )
        for w in wallets
    ]


@router.get(
    "/{user_id}/{asset_code}",
    response_model=WalletDetail,
    summary="Get specific wallet balance",
)
def get_wallet(
    user_id: int,
    asset_code: str,
    db: Session = Depends(get_db),
) -> WalletDetail:
    wallet = wallet_service.get_wallet_for_asset(db, user_id=user_id, asset_code=asset_code)
    if not wallet:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Wallet not found")

    return WalletDetail(
        user_id=wallet.user_id,
        asset_code=wallet.asset_type.code,
        balance=wallet.balance,
        updated_at=wallet.updated_at,
    )


@router.post(
    "/topup",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Top up user wallet (purchase with real money)",
)
def topup_wallet(
    payload: TransactionRequest,
    db: Session = Depends(get_db),
    idempotency_key_header: str | None = Header(
        default=None, alias="Idempotency-Key", convert_underscores=False
    ),
) -> TransactionResponse:
    idempotency_key = _resolve_idempotency_key(payload, idempotency_key_header)
    try:
        tx, wallet = wallet_service.topup_wallet(
            db,
            user_id=payload.user_id,
            asset_code=payload.asset_code,
            amount=payload.amount,
            idempotency_key=idempotency_key,
        )
    except wallet_service.UnknownAssetError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except wallet_service.IdempotencyInProgressError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return TransactionResponse(
        transaction_id=tx.id,
        user_id=wallet.user_id,
        asset_code=wallet.asset_type.code,
        amount=tx.amount,
        kind=TransactionKind.TOPUP,
        balance_after=wallet.balance,
    )


@router.post(
    "/bonus",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Issue bonus/incentive credits",
)
def bonus_wallet(
    payload: TransactionRequest,
    db: Session = Depends(get_db),
    idempotency_key_header: str | None = Header(
        default=None, alias="Idempotency-Key", convert_underscores=False
    ),
) -> TransactionResponse:
    idempotency_key = _resolve_idempotency_key(payload, idempotency_key_header)
    try:
        tx, wallet = wallet_service.bonus_wallet(
            db,
            user_id=payload.user_id,
            asset_code=payload.asset_code,
            amount=payload.amount,
            idempotency_key=idempotency_key,
        )
    except wallet_service.UnknownAssetError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except wallet_service.IdempotencyInProgressError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return TransactionResponse(
        transaction_id=tx.id,
        user_id=wallet.user_id,
        asset_code=wallet.asset_type.code,
        amount=tx.amount,
        kind=TransactionKind.BONUS,
        balance_after=wallet.balance,
    )


@router.post(
    "/spend",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Spend wallet credits",
)
def spend_wallet(
    payload: TransactionRequest,
    db: Session = Depends(get_db),
    idempotency_key_header: str | None = Header(
        default=None, alias="Idempotency-Key", convert_underscores=False
    ),
) -> TransactionResponse:
    idempotency_key = _resolve_idempotency_key(payload, idempotency_key_header)
    try:
        tx, wallet = wallet_service.spend_wallet(
            db,
            user_id=payload.user_id,
            asset_code=payload.asset_code,
            amount=payload.amount,
            idempotency_key=idempotency_key,
        )
    except wallet_service.UnknownAssetError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except wallet_service.IdempotencyInProgressError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except wallet_service.InsufficientFundsError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return TransactionResponse(
        transaction_id=tx.id,
        user_id=wallet.user_id,
        asset_code=wallet.asset_type.code,
        amount=tx.amount,
        kind=TransactionKind.SPEND,
        balance_after=wallet.balance,
    )


@router.get(
    "/{user_id}/{asset_code}/ledger",
    response_model=WalletLedgerResponse,
    summary="Get wallet ledger (double-entry audit trail)",
)
def wallet_ledger(
    user_id: int,
    asset_code: str,
    db: Session = Depends(get_db),
) -> WalletLedgerResponse:
    try:
        wallet, entries = wallet_service.get_wallet_ledger(
            db, user_id=user_id, asset_code=asset_code
        )
    except ValueError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Wallet not found")

    return WalletLedgerResponse(
        wallet=WalletDetail(
            user_id=wallet.user_id,
            asset_code=wallet.asset_type.code,
            balance=wallet.balance,
            updated_at=wallet.updated_at,
        ),
        ledger=[
            LedgerEntryView(
                direction=e.direction.value,
                amount=e.amount,
                created_at=e.created_at,
            )
            for e in entries
        ],
    )

