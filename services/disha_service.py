"""
Ask Disha 2.0: Database-Backed AI Virtual Assistant for IRCTC Train Reservations
Supports Voice & Text queries for Train Search, PNR Status Check, Cancellations,
Refund Tracking, Vikalp / Chart Vacancy guidance, and IRCTC e-Wallet balance.
Every turn is persisted in MySQL `assistant_logs`.
"""
import json
import re
from datetime import date, timedelta
from models import db, Booking, Passenger, Wallet, AssistantLog
from services.booking_service import search_trains, resolve_station
from services.ticket_service import get_ticket_summary


def process_disha_query(user_message, user_id=None, session_token='anon'):
    """
    Analyze natural language train booking queries against live MySQL database state
    and persist conversation history.
    """
    msg = (user_message or '').strip()
    msg_lower = msg.lower()
    intent = 'GENERAL_HELP'
    links = []
    cards = []
    reply = ""

    # 1. Detect 10-digit PNR enquiry
    pnr_match = re.search(r'\b([2468]\d{9}|\d{10})\b', msg)
    if pnr_match or ('pnr' in msg_lower and any(ch.isdigit() for ch in msg)):
        pnr = pnr_match.group(1) if pnr_match else re.sub(r'\D', '', msg)[:10]
        intent = 'PNR_CHECK'
        booking = Booking.query.filter_by(pnr=pnr).first() if pnr else None
        if booking:
            summary = get_ticket_summary(booking)
            pax_statuses = ", ".join([f"{p['name']} ({p['current_status_text']} {p['seat_display']})" for p in summary['passengers']])
            chart_txt = "Prepared" if summary['chart_prepared'] else "Not Prepared Yet"
            reply = (
                f"PNR {pnr}: Train {summary['train_number']} - {summary['train_name']} "
                f"({summary['from_station_code']} -> {summary['to_station_code']}) on {summary['journey_date']}. "
                f"Booking Status: {summary['status']} | Chart: {chart_txt}. Passengers: {pax_statuses}."
            )
            links.append({'label': f"View E-Ticket ({pnr})", 'url': f"/pnr?pnr={pnr}"})
            if booking.status != 'CANCELLED' and not booking.chart_prepared and booking.user_id == user_id:
                links.append({'label': "Cancel Ticket", 'url': f"/cancel/{booking.id}"})
        else:
            reply = f"I checked the reservation database, and no active record was found for PNR '{pnr}'. Please verify your 10-digit PNR."
            links.append({'label': "Open PNR Enquiry", 'url': "/pnr"})

    # 2. Refund Status Tracking
    elif any(k in msg_lower for k in ['refund', 'money back', 'credited', 'return']):
        intent = 'REFUND_TRACK'
        if not user_id:
            reply = "Please log in to track live refund status across your cancelled rail tickets and IRCTC e-Wallet."
            links.append({'label': "Login Now", 'url': "/login"})
        else:
            cancelled_pax = (
                db.session.query(Passenger, Booking)
                .join(Booking, Passenger.booking_id == Booking.id)
                .filter(Booking.user_id == user_id, Passenger.is_cancelled == True)
                .order_by(Passenger.cancelled_at.desc())
                .limit(5)
                .all()
            )
            if cancelled_pax:
                lines = []
                total_rfd = 0.0
                for p, b in cancelled_pax:
                    total_rfd += p.refund_amount
                    lines.append(f"PNR {b.pnr} ({p.name}): ₹{p.refund_amount:.2f} [{b.payment_method}]")
                reply = f"Found {len(cancelled_pax)} recent cancellation refund record(s) totaling ₹{total_rfd:.2f}: " + " | ".join(lines)
                links.append({'label': "My Bookings", 'url': "/my-bookings"})
                links.append({'label': "e-Wallet Ledger", 'url': "/wallet"})
            else:
                reply = "You have no cancelled train tickets or pending refund transactions."
                links.append({'label': "My Bookings", 'url': "/my-bookings"})

    # 3. Ticket Cancellation Guidance
    elif any(k in msg_lower for k in ['cancel', 'cancellation']):
        intent = 'CANCELLATION'
        if not user_id:
            reply = "To cancel a train ticket safely, please log in first so I can load your active reservations."
            links.append({'label': "Login", 'url': "/login"})
        else:
            active_bookings = Booking.query.filter(
                Booking.user_id == user_id,
                Booking.status != 'CANCELLED',
                Booking.chart_prepared == False
            ).order_by(Booking.journey_date.asc()).limit(4).all()
            if active_bookings:
                reply = f"You have {len(active_bookings)} active train booking(s) eligible for cancellation before charting:"
                for b in active_bookings:
                    links.append({'label': f"Cancel PNR {b.pnr} ({b.train.train_number})", 'url': f"/cancel/{b.id}"})
            else:
                reply = "No pre-chart cancellable bookings found under your account."

    # 4. Natural Language Train Search / Ticket Booking
    elif any(k in msg_lower for k in ['train', 'book', 'search', 'from ', 'ticket', 'available', 'availability', 'tatkal']):
        intent = 'TRAIN_SEARCH'
        route_match = re.search(
            r'([a-zA-Z][a-zA-Z\s\.]{1,50}?)\s+to\s+([a-zA-Z][a-zA-Z\s\.]{1,50}?)(?:\s+(?:tomorrow|today|on|for|next|in)\b|$)',
            msg,
            re.IGNORECASE
        )
        if route_match:
            raw_from = re.sub(
                r'^(?:.*?\b(?:from|search|find|book|trains?|tickets?|show|me|available|check)\s+)+',
                '', route_match.group(1), flags=re.I
            ).strip()
            raw_to = re.sub(r'\s+(tomorrow|today|on|for|next).*$', '', route_match.group(2), flags=re.I).strip()
            j_date = date.today() + timedelta(days=1) if 'tomorrow' in msg_lower else date.today() + timedelta(days=2)
            from_st = resolve_station(raw_from)
            to_st = resolve_station(raw_to)
            if from_st and to_st and from_st.id != to_st.id:
                results, _, _ = search_trains(from_st.code, to_st.code, j_date, quota='GN')
                if results:
                    reply = f"Found {len(results)} train(s) from {from_st.name} ({from_st.code}) to {to_st.name} ({to_st.code}) on {j_date.strftime('%d-%b-%Y')}:"
                    for item in results[:4]:
                        t = item['train']
                        cards.append({
                            'train_number': t.train_number,
                            'train_name': t.name,
                            'dep': item['src_route'].departure_time,
                            'arr': item['dst_route'].arrival_time,
                            'distance': item['distance_km'],
                            'book_url': f"/search?from_station={from_st.code}&to_station={to_st.code}&journey_date={j_date.strftime('%Y-%m-%d')}"
                        })
                    links.append({'label': f"View All Trains ({from_st.code} -> {to_st.code})", 'url': f"/search?from_station={from_st.code}&to_station={to_st.code}&journey_date={j_date.strftime('%Y-%m-%d')}"})
                else:
                    reply = f"No direct trains found between {from_st.name} and {to_st.name} on {j_date.strftime('%d-%b-%Y')}."
                    links.append({'label': "Search Another Date", 'url': "/"})
            else:
                reply = "Try asking like: 'Trains from MAS to SBC tomorrow' or 'Trains from CLT to TVC'."
                links.append({'label': "Search Trains", 'url': "/"})
        else:
            reply = "I can help search trains across Regular (GN), Tatkal (TQ), Premium Tatkal (PT), and Current Booking (CB)! Example: 'Trains from MAS to CBE tomorrow'."
            links.append({'label': "Search Trains", 'url': "/"})
            links.append({'label': "Live Chart Vacancy", 'url': "/chart-vacancy"})

    # 5. e-Wallet & AutoPay Balance Inquiry
    elif any(k in msg_lower for k in ['wallet', 'balance', 'autopay', 'pay', 'upi']):
        intent = 'WALLET_CHECK'
        if not user_id:
            reply = "Log in to check your IRCTC e-Wallet balance (Zero PG Fee) and manage NPCI UPI AutoPay mandates."
            links.append({'label': "Login", 'url': "/login"})
        else:
            wallet = Wallet.query.filter_by(user_id=user_id).first()
            bal = wallet.balance if wallet else 0.0
            reply = f"Your IRCTC e-Wallet Balance is ₹{bal:.2f} (Zero Gateway Fee & instant rail cancellation refunds)."
            links.append({'label': "Manage e-Wallet & AutoPay", 'url': "/wallet"})
            links.append({'label': "Master Passenger List", 'url': "/master-passengers"})

    # 6. Vikalp & Chart Vacancy
    elif any(k in msg_lower for k in ['vikalp', 'alternate', 'chart', 'vacan', 'berth', 'seat', 'schedule']):
        intent = 'VIKALP_CHART'
        reply = "You can opt into VIKALP for automatic zero-cost shift to alternate route trains on WL bookings, or book vacant seats directly via Live Chart Vacancy after charting."
        links.append({'label': "Live Chart Vacancy", 'url': "/chart-vacancy"})
        links.append({'label': "Train Schedules", 'url': "/train-schedule"})
    else:
        intent = 'GREETING'
        reply = (
            "Namaste! I am Ask Disha 2.0, your IRCTC Rail Ticketing Assistant connected live to MySQL. "
            "Ask me to find trains ('Trains from MAS to SBC tomorrow'), check a 10-digit PNR, track refunds, check e-Wallet balance, or inspect Chart Vacancy!"
        )
        links = [
            {'label': "Search Trains", 'url': "/"},
            {'label': "Chart Vacancy", 'url': "/chart-vacancy"},
            {'label': "PNR Status", 'url': "/pnr"},
            {'label': "e-Wallet", 'url': "/wallet"}
        ]

    try:
        log = AssistantLog(
            user_id=user_id,
            session_token=str(session_token)[:80],
            user_message=msg,
            bot_reply=reply,
            detected_intent=intent,
            action_payload=json.dumps({'links': links, 'cards': cards})
        )
        db.session.add(log)
        db.session.commit()
    except Exception:
        db.session.rollback()

    return {
        'reply': reply,
        'intent': intent,
        'links': links,
        'cards': cards
    }


def get_disha_history(user_id=None, session_token=None, limit=15):
    query = AssistantLog.query
    if user_id:
        query = query.filter_by(user_id=user_id)
    elif session_token:
        query = query.filter_by(session_token=str(session_token))
    else:
        return []
    logs = query.order_by(AssistantLog.created_at.asc()).limit(limit).all()
    history = []
    for l in logs:
        payload = {}
        try:
            payload = json.loads(l.action_payload or '{}')
        except Exception:
            pass
        history.append({
            'user_message': l.user_message,
            'bot_reply': l.bot_reply,
            'intent': l.detected_intent,
            'links': payload.get('links', []),
            'cards': payload.get('cards', []),
            'time': l.created_at.strftime('%H:%M') if l.created_at else '--:--'
        })
    return history
