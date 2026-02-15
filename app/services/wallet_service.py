from typing import Tuple

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AssetType,
    LedgerDirection,
    LedgerEntry,
    Transaction,
    TransactionStatus,
    TransactionType,
    User,
    Wallet,
)


class InsufficientFundsError(Exception):
    pass


class UnknownAssetError(Exception):
    pass


class IdempotencyInProgressError(Exception):
    pass


def _get_or_create_wallet(
    db: Session, user_id: int, asset_type: AssetType, is_system: bool = False
) -> Wallet:
    stmt = (
        select(Wallet)
        .where(
            Wallet.user_id == user_id,
            Wallet.asset_type_id == asset_type.id,
        )
        .with_for_update()
    )
    wallet = db.execute(stmt).scalar_one_or_none()
    if wallet:
        return wallet

    wallet = Wallet(
        user_id=user_id,
        asset_type_id=asset_type.id,
        balance=0,
        is_system=is_system,
    )
    db.add(wallet)
    db.flush()
    # lock the newly created row
    db.refresh(wallet, with_for_update=True)
    return wallet


def _load_asset(db: Session, asset_code: str) -> AssetType:
    asset = db.execute(
        select(AssetType).where(AssetType.code == asset_code)
    ).scalar_one_or_none()
    if not asset:
        raise UnknownAssetError(f"Unknown asset code {asset_code}")
    return asset


def _get_system_user(db: Session) -> User:
    system_user = db.execute(
        select(User).where(User.is_system.is_(True)).limit(1)
    ).scalar_one()
    return system_user


def _create_or_get_transaction(
    db: Session,
    *,
    idempotency_key: str,
    tx_type: TransactionType,
    user_id: int,
    asset_type: AssetType,
    amount: int,
) -> Tuple[Transaction, bool]:
    """
    Returns (transaction, is_new).
    Ensures idempotency using unique constraint on idempotency_key.
    """
    existing = db.execute(
        select(Transaction).where(Transaction.idempotency_key == idempotency_key)
    ).scalar_one_or_none()
    if existing:
        if existing.status == TransactionStatus.PENDING:
            raise IdempotencyInProgressError("Transaction with this key is still in progress")
        return existing, False

    tx = Transaction(
        idempotency_key=idempotency_key,
        type=tx_type,
        status=TransactionStatus.PENDING,
        user_id=user_id,
        asset_type_id=asset_type.id,
        amount=amount,
    )
    db.add(tx)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        # another transaction won the race, reload
        tx = db.execute(
            select(Transaction).where(Transaction.idempotency_key == idempotency_key)
        ).scalar_one()
        if tx.status == TransactionStatus.PENDING:
            raise IdempotencyInProgressError("Transaction with this key is still in progress")
        return tx, False
    return tx, True


def _apply_double_entry(
    db: Session,
    *,
    tx: Transaction,
    debit_wallet: Wallet,
    credit_wallet: Wallet,
    amount: int,
) -> None:
    if debit_wallet.id == credit_wallet.id:
        return

    if debit_wallet.balance < amount:
        raise InsufficientFundsError("Insufficient funds")

    debit_entry = LedgerEntry(
        transaction_id=tx.id,
        wallet_id=debit_wallet.id,
        direction=LedgerDirection.DEBIT,
        amount=amount,
    )
    credit_entry = LedgerEntry(
        transaction_id=tx.id,
        wallet_id=credit_wallet.id,
        direction=LedgerDirection.CREDIT,
        amount=amount,
    )
    db.add_all([debit_entry, credit_entry])

    debit_wallet.balance -= amount
    credit_wallet.balance += amount

    debit_wallet.version += 1
    credit_wallet.version += 1


def topup_wallet(
    db: Session,
    *,
    user_id: int,
    asset_code: str,
    amount: int,
    idempotency_key: str,
) -> Tuple[Transaction, Wallet]:
    asset = _load_asset(db, asset_code)
    system_user = _get_system_user(db)

    tx, is_new = _create_or_get_transaction(
        db,
        idempotency_key=idempotency_key,
        tx_type=TransactionType.TOPUP,
        user_id=user_id,
        asset_type=asset,
        amount=amount,
    )
    if not is_new and tx.status == TransactionStatus.COMPLETED:
        # fetch current wallet balance as idempotent result
        wallet = db.execute(
            select(Wallet).where(
                Wallet.user_id == user_id,
                Wallet.asset_type_id == asset.id,
            )
        ).scalar_one()
        return tx, wallet

    user_wallet = _get_or_create_wallet(db, user_id=user_id, asset_type=asset, is_system=False)
    system_wallet = _get_or_create_wallet(
        db, user_id=system_user.id, asset_type=asset, is_system=True
    )

    # lock in deterministic order to reduce deadlocks
    first, second = sorted([user_wallet, system_wallet], key=lambda w: w.id)
    db.execute(select(Wallet).where(Wallet.id == first.id).with_for_update())
    db.execute(select(Wallet).where(Wallet.id == second.id).with_for_update())

    # system pays user: system debit, user credit
    _apply_double_entry(
        db,
        tx=tx,
        debit_wallet=system_wallet,
        credit_wallet=user_wallet,
        amount=amount,
    )

    tx.status = TransactionStatus.COMPLETED
    db.flush()

    return tx, user_wallet


def bonus_wallet(
    db: Session,
    *,
    user_id: int,
    asset_code: str,
    amount: int,
    idempotency_key: str,
) -> Tuple[Transaction, Wallet]:
    # identical structure to topup, but semantically "bonus" transaction type
    asset = _load_asset(db, asset_code)
    system_user = _get_system_user(db)

    tx, is_new = _create_or_get_transaction(
        db,
        idempotency_key=idempotency_key,
        tx_type=TransactionType.BONUS,
        user_id=user_id,
        asset_type=asset,
        amount=amount,
    )
    if not is_new and tx.status == TransactionStatus.COMPLETED:
        wallet = db.execute(
            select(Wallet).where(
                Wallet.user_id == user_id,
                Wallet.asset_type_id == asset.id,
            )
        ).scalar_one()
        return tx, wallet

    user_wallet = _get_or_create_wallet(db, user_id=user_id, asset_type=asset, is_system=False)
    system_wallet = _get_or_create_wallet(
        db, user_id=system_user.id, asset_type=asset, is_system=True
    )

    first, second = sorted([user_wallet, system_wallet], key=lambda w: w.id)
    db.execute(select(Wallet).where(Wallet.id == first.id).with_for_update())
    db.execute(select(Wallet).where(Wallet.id == second.id).with_for_update())

    _apply_double_entry(
        db,
        tx=tx,
        debit_wallet=system_wallet,
        credit_wallet=user_wallet,
        amount=amount,
    )

    tx.status = TransactionStatus.COMPLETED
    db.flush()

    return tx, user_wallet


def spend_wallet(
    db: Session,
    *,
    user_id: int,
    asset_code: str,
    amount: int,
    idempotency_key: str,
) -> Tuple[Transaction, Wallet]:
    asset = _load_asset(db, asset_code)
    system_user = _get_system_user(db)

    tx, is_new = _create_or_get_transaction(
        db,
        idempotency_key=idempotency_key,
        tx_type=TransactionType.SPEND,
        user_id=user_id,
        asset_type=asset,
        amount=amount,
    )
    if not is_new and tx.status == TransactionStatus.COMPLETED:
        wallet = db.execute(
            select(Wallet).where(
                Wallet.user_id == user_id,
                Wallet.asset_type_id == asset.id,
            )
        ).scalar_one()
        return tx, wallet

    user_wallet = _get_or_create_wallet(db, user_id=user_id, asset_type=asset, is_system=False)
    system_wallet = _get_or_create_wallet(
        db, user_id=system_user.id, asset_type=asset, is_system=True
    )

    first, second = sorted([user_wallet, system_wallet], key=lambda w: w.id)
    db.execute(select(Wallet).where(Wallet.id == first.id).with_for_update())
    db.execute(select(Wallet).where(Wallet.id == second.id).with_for_update())

    # user pays system: user debit, system credit
    _apply_double_entry(
        db,
        tx=tx,
        debit_wallet=user_wallet,
        credit_wallet=system_wallet,
        amount=amount,
    )

    tx.status = TransactionStatus.COMPLETED
    db.flush()

    return tx, user_wallet


def get_user_wallets(db: Session, user_id: int) -> list[Wallet]:
    return (
        db.execute(
            select(Wallet)
            .where(Wallet.user_id == user_id, Wallet.is_system.is_(False))
            .order_by(Wallet.id)
        )
        .scalars()
        .all()
    )


def get_wallet_for_asset(db: Session, user_id: int, asset_code: str) -> Wallet | None:
    asset = db.execute(
        select(AssetType).where(AssetType.code == asset_code)
    ).scalar_one_or_none()
    if not asset:
        return None

    return db.execute(
        select(Wallet).where(
            Wallet.user_id == user_id,
            Wallet.asset_type_id == asset.id,
            Wallet.is_system.is_(False),
        )
    ).scalar_one_or_none()


def get_wallet_ledger(db: Session, user_id: int, asset_code: str) -> Tuple[Wallet, list[LedgerEntry]]:
    wallet = get_wallet_for_asset(db, user_id, asset_code)
    if not wallet:
        raise ValueError("Wallet not found")

    entries = (
        db.execute(
            select(LedgerEntry)
            .where(LedgerEntry.wallet_id == wallet.id)
            .order_by(LedgerEntry.created_at.desc())
        )
        .scalars()
        .all()
    )
    return wallet, entries

