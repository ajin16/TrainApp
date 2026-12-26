import json
import re
from datetime import timedelta

from models import AssistantLog, Booking, Station, Wallet, WalletTransaction, db
from services.booking_service import get_ist_now, resolve_station, search_trains


def _log_turn(
    user_id: int | None,
    session_token: str,
    user_message: str,
    bot_reply: str,
    detected_intent: str,
    action_payload: dict | None = None,
) -> None:
    db.session.add(
        AssistantLog(
            user_id=user_id,
            session_token=session_token,
            user_message=user_message,
            bot_reply=bot_reply,
            detected_intent=detected_intent,
            action_payload=json.dumps(action_payload) if action_payload else None,
        )
    )
    db.session.commit()


def process_disha_query(
    user_id: int | None,
    session_token: str,
    message: str,
) -> dict:
    """Rule-based NLP query router for Ask Disha 2.0 Rail Assistant."""
    text = (message or "").strip()
    lower = text.lower()
    payload: dict = {}

    if not text:
        reply = "Namaste! I am Ask Disha 2.0. Ask me about PNR status, train routes, refunds, wallet balance, Tatkal timings, or Vikalp."
        _log_turn(user_id, session_token, "", reply, "GREETING", payload)
        return {"intent": "GREETING", "reply": reply, "action": payload}

    # 1. PNR Check (explicit 10-digit PNR or 'pnr')
    pnr_match = re.search(r"\b(\d{10})\b", text)
    if pnr_match or "pnr" in lower:
        intent = "PNR_CHECK"
        if pnr_match:
            pnr = pnr_match.group(1)
            booking = Booking.query.filter_by(pnr=pnr).first()
            if booking:
                pax_summary = ", ".join(
                    f"{p.name}: {p.current_status}"
                    + (f" ({p.coach_no}-{p.seat_no})" if p.seat_no else "")
                    for p in booking.passengers
                )
                reply = (
                    f"PNR {pnr} — Train {booking.train.train_number} ({booking.train.name}) "
                    f"from {booking.from_station.code} to {booking.to_station.code} on "
                    f"{booking.journey_date.strftime('%d-%b-%Y')} [{booking.travel_class}/{booking.quota}]. "
                    f"Status: {booking.status}. Passengers: {pax_summary}."
                )
                payload = {"url": f"/pnr?pnr={pnr}", "pnr": pnr}
            else:
                reply = f"No booking record found for PNR {pnr}. Please verify the 10-digit number."
                payload = {"url": "/pnr"}
        else:
            reply = "Please share your 10-digit PNR number (for example: 4510000001) and I will fetch live berth & charting status."
            payload = {"url": "/pnr"}
        _log_turn(user_id, session_token, text, reply, intent, payload)
        return {"intent": intent, "reply": reply, "action": payload}

    # 2. Refund tracking
    if any(k in lower for k in ("refund", "money back", "credited")):
        intent = "REFUND_TRACK"
        if user_id:
            wallet = Wallet.query.filter_by(user_id=user_id).first()
            refunds = (
                WalletTransaction.query.filter_by(
                    wallet_id=wallet.id, tx_type="REFUND"
                )
                .order_by(WalletTransaction.created_at.desc())
                .limit(3)
                .all()
                if wallet
                else []
            )
            if refunds:
                items = "; ".join(
                    f"₹{r.amount:.2f} (PNR {r.reference_pnr or 'N/A'})" for r in refunds
                )
                reply = f"Your recent instant e-Wallet refunds: {items}. Current e-Wallet balance is ₹{wallet.balance:.2f}."
            else:
                reply = "No e-Wallet refund transactions found yet. Cancellations paid via IRCTC e-Wallet receive instant refunds."
            payload = {"url": "/wallet"}
        else:
            reply = "Sign in to track your instant e-Wallet refunds or check cancelled PNR status."
            payload = {"url": "/login"}
        _log_turn(user_id, session_token, text, reply, intent, payload)
        return {"intent": intent, "reply": reply, "action": payload}

    # 3. Wallet & AutoPay
    if any(k in lower for k in ("wallet", "ewallet", "e-wallet", "balance", "autopay")):
        intent = "WALLET_CHECK"
        if user_id:
            wallet = Wallet.query.filter_by(user_id=user_id).first()
            bal = wallet.balance if wallet else 0.0
            reply = f"Your IRCTC e-Wallet balance is ₹{bal:.2f} (₹0 gateway fee on ticket checkouts & instant cancellation refunds)."
            payload = {"url": "/wallet"}
        else:
            reply = "Please log in to view your IRCTC e-Wallet balance and UPI AutoPay mandates."
            payload = {"url": "/login"}
        _log_turn(user_id, session_token, text, reply, intent, payload)
        return {"intent": intent, "reply": reply, "action": payload}

    # 4. Cancellation rules
    if any(k in lower for k in ("cancel", "cancellation")):
        intent = "CANCELLATION"
        reply = (
            "Pre-chart cancellation charges per passenger: ₹240 (1A), ₹180 (2A/3A/CC), "
            "₹120 (SL), ₹60 (2S/RAC/WL). Cancellations automatically trigger RAC → CNF and WL → RAC upgrades. "
            "Once the T-8h chart is prepared, tickets cannot be cancelled online."
        )
        payload = {"url": "/my-bookings"}
        _log_turn(user_id, session_token, text, reply, intent, payload)
        return {"intent": intent, "reply": reply, "action": payload}

    # 5. Vikalp / Chart / Tatkal / ARP
    if any(k in lower for k in ("vikalp", "chart", "tatkal", "arp", "30 day")):
        intent = "VIKALP_CHART"
        reply = (
            "Key IRCTC policies: (1) Advance Reservation Period (ARP) is 30 days. "
            "(2) Tatkal & Premium Tatkal open daily at 10:00 AM IST for tomorrow's departures (30% quota). "
            "(3) Reservation charts auto-prepare T-8 hours before departure. "
            "(4) VIKALP transfers waitlisted bookings to alternate corridor trains at ₹0 extra fare."
        )
        payload = {"url": "/chart-vacancy"}
        _log_turn(user_id, session_token, text, reply, intent, payload)
        return {"intent": intent, "reply": reply, "action": payload}

    # 6. Train Search (detect "from X to Y" or station names/codes)
    if any(
        k in lower
        for k in (
            "train",
            "search",
            "book",
            "seat",
            "trivandrum",
            "thiruvananthapuram",
            "mangalore",
            "mangaluru",
            "bangalore",
            "bengaluru",
            "chennai",
            "kochi",
            "ernakulam",
            "coimbatore",
            "tvc",
            "mas",
            "sbc",
            "maq",
            "ers",
            "cbe",
            " to ",
        )
    ):
        intent = "TRAIN_SEARCH"
        from_to = re.search(
            r"(?:from\s+)?([A-Za-z]{3,20})\s+to\s+([A-Za-z]{3,20})", text, re.IGNORECASE
        )
        if from_to:
            s_from = resolve_station(from_to.group(1))
            s_to = resolve_station(from_to.group(2))
            if s_from and s_to:
                tomorrow = get_ist_now().date() + timedelta(days=1)
                search_res = search_trains(s_from.code, s_to.code, tomorrow, "GN")
                found = search_res.get("results", [])
                if found:
                    names = ", ".join(
                        f"{r['train'].train_number} {r['train'].name} (Dep {r['departure_time']})"
                        for r in found
                    )
                    reply = f"Found {len(found)} train(s) from {s_from.name} ({s_from.code}) to {s_to.name} ({s_to.code}): {names}."
                else:
                    reply = f"No direct corridor train found from {s_from.code} to {s_to.code} on {tomorrow.strftime('%d-%b-%Y')}."
                payload = {
                    "url": f"/search?from_station={s_from.code}&to_station={s_to.code}&journey_date={tomorrow.isoformat()}&quota=GN"
                }
                _log_turn(user_id, session_token, text, reply, intent, payload)
                return {"intent": intent, "reply": reply, "action": payload}

        reply = (
            "We currently operate 3 flagship Express corridors connecting Trivandrum (TVC), "
            "Mangalore (MAQ), Bengaluru (SBC), and Chennai (MAS) across 34 stations: "
            "12624 TVC–MAS Mail, 16316 TVC–SBC Express, and 16603 MAQ–TVC Maveli Express."
        )
        payload = {"url": "/"}
        _log_turn(user_id, session_token, text, reply, intent, payload)
        return {"intent": intent, "reply": reply, "action": payload}

    # 7. Greeting / fallback
    intent = "GREETING"
    reply = (
        "Namaste! I am Ask Disha 2.0. You can ask me to check a 10-digit PNR, "
        "search trains (e.g. 'trains from TVC to MAS'), check your e-Wallet balance, "
        "track cancellation refunds, or explain Tatkal / Vikalp / T-8h charting rules."
    )
    payload = {"url": "/"}
    _log_turn(user_id, session_token, text, reply, intent, payload)
    return {"intent": intent, "reply": reply, "action": payload}
