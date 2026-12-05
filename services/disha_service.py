"""
Ask Disha 2.0: Database-Backed AI Virtual Assistant for IRCTC
Supports Voice & Text queries for PNR Status, Train Search / Ticket Booking,
Cancellations, Refund Status Tracking, Wallet/Loyalty Balance, and Ecosystem Services.
Every turn is persisted in MySQL `assistant_logs`.
"""
import json
import re
from datetime import date, datetime, timedelta
from models import db, Booking, Passenger, Wallet, WalletTransaction, UserLoyaltyAccount, AssistantLog
from services.booking_service import search_trains, resolve_station
from services.ticket_service import get_ticket_summary


def process_disha_query(user_message, user_id=None, session_token='anon'):
    """
    Analyze natural language query against live MySQL database state and persist conversation log.
    Returns structured dict with reply text, intent, quick_links, and live DB data cards.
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
            reply = f"I checked the central MySQL reservation database, and no active record was found for PNR '{pnr}'. Please verify the 10-digit PNR."
            links.append({'label': "Open PNR Enquiry", 'url': "/pnr"})

    # 2. Refund Status Tracking
    elif any(k in msg_lower for k in ['refund', 'money back', 'credited', 'return']):
        intent = 'REFUND_TRACK'
        if not user_id:
            reply = "Please log in to track your live refund status across your cancelled rail tickets and e-Wallet ledger."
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
                links.append({'label': "Check My Bookings", 'url': "/my-bookings"})
                links.append({'label': "Check e-Wallet Ledger", 'url': "/wallet"})
            else:
                reply = "You have no cancelled tickets or pending refund transactions in our database."
                links.append({'label': "My Bookings", 'url': "/my-bookings"})

    # 3. Ticket Cancellation Guidance
    elif any(k in msg_lower for k in ['cancel', 'cancellation']):
        intent = 'CANCELLATION'
        if not user_id:
            reply = "To cancel an e-Ticket safely, please log in first so I can fetch your active bookings from the database."
            links.append({'label': "Login", 'url': "/login"})
        else:
            active_bookings = Booking.query.filter(
                Booking.user_id == user_id,
                Booking.status != 'CANCELLED',
                Booking.chart_prepared == False
            ).order_by(Booking.journey_date.asc()).limit(4).all()
            if active_bookings:
                reply = f"You have {len(active_bookings)} active booking(s) eligible for cancellation before chart preparation:"
                for b in active_bookings:
                    links.append({'label': f"Cancel PNR {b.pnr} ({b.train.train_number})", 'url': f"/cancel/{b.id}"})
            else:
                reply = "No cancellable (pre-chart) active bookings found under your account."

    # 4. Natural Language Train Search / Ticket Booking
    elif any(k in msg_lower for k in ['train', 'book', 'search', 'from ', 'ticket', 'available', 'availability']):
        intent = 'TRAIN_SEARCH'
        # Attempt to parse "from <X> to <Y>" or "<X> to <Y>"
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
                    reply = f"Found {len(results)} train(s) from {from_st.name} ({from_st.code}) to {to_st.name} ({to_st.code}) for {j_date.strftime('%d-%b-%Y')}:"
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
                reply = "I can search live trains for you! Try asking like: 'Trains from MAS to CBE tomorrow' or 'Book New Delhi to Kanpur'."
                links.append({'label': "Go to Train Search", 'url': "/"})
        else:
            reply = "Ready to help you book tickets (Regular, Tatkal, Premium Tatkal, or Current Booking)! Tell me your source and destination, e.g. 'Trains from Chennai to Madurai tomorrow'."
            links.append({'label': "Search Trains", 'url': "/"})
            links.append({'label': "Live Chart Vacancy", 'url': "/chart-vacancy"})

    # 5. Wallet / AutoPay / Loyalty Inquiry
    elif any(k in msg_lower for k in ['wallet', 'balance', 'autopay', 'loyalty', 'points', 'card', 'credit']):
        intent = 'WALLET_LOYALTY'
        if not user_id:
            reply = "Log in to inspect your IRCTC e-Wallet balance, UPI AutoPay mandates, and Co-branded Credit Card Loyalty Points."
            links.append({'label': "Login", 'url': "/login"})
        else:
            wallet = Wallet.query.filter_by(user_id=user_id).first()
            loyalty = UserLoyaltyAccount.query.filter_by(user_id=user_id).first()
            bal = wallet.balance if wallet else 0.0
            pts = loyalty.points_balance if loyalty else 0
            passes = loyalty.complimentary_lounge_passes if loyalty else 0
            reply = f"Your live account summary — IRCTC e-Wallet Balance: ₹{bal:.2f} (Zero PG Fee) | Loyalty Reward Points: {pts} pts | Complimentary Lounge Passes: {passes}."
            links.append({'label': "Manage e-Wallet & AutoPay", 'url': "/wallet"})
            links.append({'label': "Co-branded Cards & Loyalty", 'url': "/loyalty"})

    # 6. Catering / Food / Stays / Tourism / Rail Madad
    elif any(k in msg_lower for k in ['food', 'meal', 'eat', 'catering', 'pantry', 'water', 'rail neer']):
        intent = 'CATERING'
        reply = "Order FSSAI-approved meals directly to your seat with E-Catering (Food on Track), Onboard Pantry combos on Vande Bharat/Rajdhani, Jan Ahaar & Rail Neer!"
        links.append({'label': "Open E-Catering & Pantry", 'url': "/catering"})
    elif any(k in msg_lower for k in ['room', 'lounge', 'stay', 'dormitory', 'sleep', 'hotel']):
        intent = 'STAYS_HOTELS'
        reply = "Book hourly/daily AC Retiring Rooms & Dormitories using your PNR, airport-style Executive Lounges, or Budget-to-Luxury Hotels across India."
        links.append({'label': "Retiring Rooms & Lounges", 'url': "/stays"})
        links.append({'label': "IRCTC Hotels", 'url': "/hotels"})
    elif any(k in msg_lower for k in ['flight', 'air', 'bus', 'tour', 'package', 'maharaja', 'golden chariot', 'bharat gaurav', 'ramayana', 'jyotirlinga']):
        intent = 'TOURISM_MULTIMODAL'
        reply = "Explore Flights (with ₹50 Lakh free travel insurance), Intercity Buses, Bharat Gaurav pilgrimage trains (Ramayana & Jyotirlinga), and Luxury Trains (Maharajas' Express & Golden Chariot)."
        links.append({'label': "IRCTC Air & Bus", 'url': "/air-bus"})
        links.append({'label': "Tour Packages & Luxury Trains", 'url': "/tourism"})
    elif any(k in msg_lower for k in ['help', 'complaint', 'madad', 'emergency', 'rpf', 'police', 'medical']):
        intent = 'RAIL_MADAD'
        reply = "Need urgent assistance on board or at a station? Access 24/7 Rail Madad grievance & RPF/Medical emergency response right away."
        links.append({'label': "Open Rail Madad (24/7)", 'url': "/rail-madad"})
    elif any(k in msg_lower for k in ['vikalp', 'alternate', 'chart', 'vacan']):
        intent = 'VIKALP_CHART'
        reply = "You can opt into VIKALP for automatic zero-cost shift to alternate trains on WL bookings, or book last-minute vacant berths after charting via Live Chart Vacancy."
        links.append({'label': "Live Chart Vacancy", 'url': "/chart-vacancy"})
    else:
        intent = 'GREETING'
        reply = (
            "Namaste! I am Ask Disha 2.0, your AI-powered IRCTC Voice & Chat Assistant connected live to our database. "
            "Ask me to search trains ('Trains from MAS to CBE tomorrow'), check a 10-digit PNR, track refunds, check e-Wallet balance, order Food on Track, or book Retiring Rooms & Flights!"
        )
        links = [
            {'label': "Search Trains", 'url': "/"},
            {'label': "Chart Vacancy", 'url': "/chart-vacancy"},
            {'label': "E-Catering", 'url': "/catering"},
            {'label': "Rail Madad", 'url': "/rail-madad"}
        ]

    # Persist interaction into MySQL assistant_logs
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
