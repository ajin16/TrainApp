import random
from models import (
    AutopayMandate,
    MasterPassenger,
    Wallet,
    WalletTransaction,
    db,
    utcnow_naive,
)


def get_or_create_wallet(user_id: int) -> Wallet:
    """Return user's IRCTC e-Wallet, creating a verified zero-balance wallet if missing."""
    wallet = Wallet.query.filter_by(user_id=user_id).first()
    if wallet:
        return wallet
    wallet = Wallet(
        user_id=user_id,
        ewallet_id=f"IRW{1000000 + int(user_id)}",
        balance=0.0,
        is_verified=True,
    )
    db.session.add(wallet)
    db.session.commit()
    return wallet


def topup_wallet(
    user_id: int, amount: float, description: str = "IRCTC e-Wallet Deposit"
) -> WalletTransaction:
    """Top up user's e-Wallet between ₹1 and ₹50,000."""
    amt = round(float(amount), 2)
    if amt < 1.0 or amt > 50000.0:
        raise ValueError("Top-up amount must be between ₹1 and ₹50,000.")

    wallet = get_or_create_wallet(user_id)
    wallet.balance = round(wallet.balance + amt, 2)
    wallet.updated_at = utcnow_naive()
    tx_ref = f"EW-CR-{user_id}-{int(utcnow_naive().timestamp()) % 100000}-{random.randint(10, 99)}"
    tx = WalletTransaction(
        wallet_id=wallet.id,
        tx_ref=tx_ref,
        tx_type="CREDIT",
        amount=amt,
        description=description,
    )
    db.session.add(tx)
    db.session.commit()
    return tx


def create_autopay_mandate(
    user_id: int,
    upi_id: str,
    bank_name: str,
    max_limit: float = 15000.0,
) -> AutopayMandate:
    """Authorize a new NPCI UPI AutoPay mandate for zero-fee ticket checkout."""
    vpa = (upi_id or "").strip()
    bank = (bank_name or "").strip()
    limit_val = round(float(max_limit), 2)

    if "@" not in vpa or len(vpa) < 5:
        raise ValueError("Please enter a valid UPI ID (e.g., name@okaxis).")
    if not bank:
        raise ValueError("Bank / PSP name is required.")
    if limit_val < 500.0 or limit_val > 100000.0:
        raise ValueError("Mandate limit must be between ₹500 and ₹1,00,000.")

    mandate_ref = f"NPCI-{int(user_id):04d}-{random.randint(1000, 9999)}"
    mandate = AutopayMandate(
        user_id=user_id,
        mandate_ref=mandate_ref,
        upi_id=vpa,
        bank_name=bank,
        max_limit=limit_val,
        is_active=True,
    )
    db.session.add(mandate)
    db.session.commit()
    return mandate


def toggle_autopay_mandate(user_id: int, mandate_id: int) -> AutopayMandate:
    """Toggle active state of a user's UPI AutoPay mandate."""
    mandate = AutopayMandate.query.filter_by(id=mandate_id, user_id=user_id).first()
    if not mandate:
        raise ValueError("AutoPay mandate not found.")
    mandate.is_active = not mandate.is_active
    db.session.commit()
    return mandate


def add_master_passenger(
    user_id: int,
    name: str,
    age: int,
    gender: str,
    berth_preference: str = "No Preference",
    food_preference: str = "Veg",
    id_card_type: str | None = None,
    id_card_number: str | None = None,
) -> MasterPassenger:
    """Save a frequent passenger profile with automatic senior citizen flag (age >= 60)."""
    clean_name = (name or "").strip()
    int_age = int(age)
    if not clean_name or int_age < 1 or int_age > 125:
        raise ValueError("Valid passenger name and age (1–125) are required.")

    mp = MasterPassenger(
        user_id=user_id,
        name=clean_name,
        age=int_age,
        gender=(gender or "Male").strip(),
        berth_preference=(berth_preference or "No Preference").strip(),
        food_preference=(food_preference or "Veg").strip(),
        id_card_type=(id_card_type or "").strip() or None,
        id_card_number=(id_card_number or "").strip() or None,
        is_senior_citizen=(int_age >= 60),
    )
    db.session.add(mp)
    db.session.commit()
    return mp


def delete_master_passenger(user_id: int, mp_id: int) -> bool:
    """Remove a saved Master Passenger owned by user_id."""
    mp = MasterPassenger.query.filter_by(id=mp_id, user_id=user_id).first()
    if not mp:
        return False
    db.session.delete(mp)
    db.session.commit()
    return True
