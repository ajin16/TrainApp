"""
Passenger Rail Checkout Helpers Service:
Master Passenger List (for fast Tatkal / Regular ticket checkout),
IRCTC e-Wallet (zero PG fee payments & instant rail cancellation refunds),
and UPI AutoPay Mandates.
"""
import random
import string
from datetime import datetime
from models import db, MasterPassenger, Wallet, WalletTransaction, AutopayMandate


def _gen_ref(prefix):
    suffix = ''.join(random.choices(string.ascii_uppercase + string.digits, k=7))
    return f"{prefix}-{datetime.now().strftime('%y%m%d')}-{suffix}"


def get_master_passengers(user_id):
    return MasterPassenger.query.filter_by(user_id=user_id).order_by(MasterPassenger.name).all()


def add_master_passenger(user_id, name, age, gender, berth_preference, id_card_type, id_card_number, food_preference='No Preference'):
    age_int = max(1, min(120, int(age)))
    mp = MasterPassenger(
        user_id=user_id,
        name=name.strip(),
        age=age_int,
        gender=gender,
        berth_preference=berth_preference or 'No Preference',
        food_preference=food_preference or 'No Preference',
        id_card_type=id_card_type or 'Aadhaar',
        id_card_number=(id_card_number or '').strip(),
        is_senior_citizen=(age_int >= 60)
    )
    db.session.add(mp)
    db.session.commit()
    return mp


def delete_master_passenger(user_id, mp_id):
    mp = MasterPassenger.query.filter_by(id=mp_id, user_id=user_id).first()
    if not mp:
        return False
    db.session.delete(mp)
    db.session.commit()
    return True


def get_or_create_wallet(user_id, initial_balance=0.0):
    wallet = Wallet.query.filter_by(user_id=user_id).first()
    if not wallet:
        ew_id = f"IRW{1000000 + user_id}"
        wallet = Wallet(
            user_id=user_id,
            ewallet_id=ew_id,
            balance=round(float(initial_balance), 2),
            is_verified=True
        )
        db.session.add(wallet)
        db.session.flush()
        if initial_balance > 0:
            db.session.add(WalletTransaction(
                wallet_id=wallet.id,
                tx_ref=_gen_ref('INI'),
                tx_type='CREDIT',
                amount=round(float(initial_balance), 2),
                description="Initial IRCTC e-Wallet Activation Deposit"
            ))
        db.session.commit()
    return wallet


def topup_wallet(user_id, amount, description="Wallet Top-up via UPI/NetBanking"):
    amt = round(float(amount), 2)
    if amt <= 0 or amt > 50000:
        return False, "Top-up amount must be between ₹1 and ₹50,000.", None
    wallet = get_or_create_wallet(user_id)
    wallet.balance = round(wallet.balance + amt, 2)
    tx = WalletTransaction(
        wallet_id=wallet.id,
        tx_ref=_gen_ref('TOP'),
        tx_type='CREDIT',
        amount=amt,
        description=description
    )
    db.session.add(tx)
    db.session.commit()
    return True, f"₹{amt:.2f} added to IRCTC e-Wallet! Current balance: ₹{wallet.balance:.2f}", wallet


def debit_wallet(user_id, amount, description, reference_pnr=None):
    amt = round(float(amount), 2)
    wallet = Wallet.query.filter_by(user_id=user_id).first()
    if not wallet or wallet.balance < amt:
        bal = wallet.balance if wallet else 0.0
        return False, f"Insufficient e-Wallet balance (Available: ₹{bal:.2f}, Required: ₹{amt:.2f})."
    wallet.balance = round(wallet.balance - amt, 2)
    db.session.add(WalletTransaction(
        wallet_id=wallet.id,
        tx_ref=_gen_ref('DEB'),
        tx_type='DEBIT',
        amount=amt,
        description=description,
        reference_pnr=reference_pnr
    ))
    return True, "Debited cleanly."


def create_autopay_mandate(user_id, upi_id, bank_name, max_limit=15000.0):
    upi_id = (upi_id or '').strip()
    if '@' not in upi_id:
        return False, "Please enter a valid UPI VPA (e.g., name@okaxis).", None
    mandate = AutopayMandate(
        user_id=user_id,
        mandate_ref=_gen_ref('UPIAP'),
        upi_id=upi_id,
        bank_name=(bank_name or 'NPCI UPI AutoPay').strip(),
        max_limit=max(500.0, float(max_limit)),
        is_active=True
    )
    db.session.add(mandate)
    db.session.commit()
    return True, f"UPI AutoPay Mandate {mandate.mandate_ref} activated for {upi_id}!", mandate


def toggle_autopay_mandate(user_id, mandate_id):
    mandate = AutopayMandate.query.filter_by(id=mandate_id, user_id=user_id).first()
    if not mandate:
        return False
    mandate.is_active = not mandate.is_active
    db.session.commit()
    return True
