from sqlalchemy.orm import Session
from sqlalchemy import and_, or_, func, update
from datetime import datetime, timedelta
from models import (
    Flight, User, Booking, Payment, SeatHold, BookingHistory,
    PaymentStatus, BookingStatus
)
from schemas import (
    FlightCreate, FlightSearch, UserCreate, UserUpdate, 
    BookingCreate, FlightUpdate, PaymentCreate, PaymentUpdate,
    BookingStep1SeatSelection, BookingStep2PassengerInfo,
    BookingStep3Payment, PassengerInfo, BookingCancelRequest,
    SeatHoldRequest, PaymentSimulate, PaymentMethod
)
from typing import List, Optional, Dict, Any
import secrets
import uuid
import random
import time
from contextlib import contextmanager
from sqlalchemy.exc import SQLAlchemyError

# Password hashing
from passlib.context import CryptContext
pwd_context = CryptContext(
    schemes=["sha256_crypt", "md5_crypt"],
    deprecated="auto"
)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except:
        return False

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

# Database transaction context manager for concurrency control
@contextmanager
def transaction(db: Session):
    """Context manager for database transactions with rollback on error"""
    try:
        yield db
        db.commit()
    except Exception as e:
        db.rollback()
        raise e

# Flight CRUD operations
def create_flight(db: Session, flight: FlightCreate):
    db_flight = Flight(**flight.model_dump())
    db.add(db_flight)
    db.commit()
    db.refresh(db_flight)
    return db_flight

def get_flights(db: Session, skip: int = 0, limit: int = 100):
    return db.query(Flight).offset(skip).limit(limit).all()

def search_flights(db: Session, search: FlightSearch):
    query = db.query(Flight)
    
    if search.origin:
        query = query.filter(Flight.origin.ilike(f"%{search.origin}%"))
    if search.destination:
        query = query.filter(Flight.destination.ilike(f"%{search.destination}%"))
    if search.date:
        search_date = datetime.strptime(search.date, '%Y-%m-%d')
        next_day = search_date + timedelta(days=1)
        query = query.filter(
            Flight.departure_time >= search_date,
            Flight.departure_time < next_day
        )
    
    sort_column = getattr(Flight, search.sort_by)
    if search.sort_order == "desc":
        sort_column = sort_column.desc()
    query = query.order_by(sort_column)
    
    return query.all()

def get_flight_by_id(db: Session, flight_id: int):
    return db.query(Flight).filter(Flight.id == flight_id).first()

def get_flight_with_lock(db: Session, flight_id: int):
    """Get flight with row-level lock for concurrency control"""
    return db.query(Flight).filter(Flight.id == flight_id).with_for_update().first()

def update_flight_seats(db: Session, flight_id: int, seat_change: int):
    """Update flight seats atomically with concurrency control"""
    flight = get_flight_with_lock(db, flight_id)
    if not flight:
        return None
    
    if flight.available_seats + seat_change < 0:
        db.rollback()
        return None
    
    flight.available_seats += seat_change
    db.commit()
    return flight

def get_unique_origins(db: Session):
    return [result[0] for result in db.query(Flight.origin).distinct().all()]

def get_unique_destinations(db: Session):
    return [result[0] for result in db.query(Flight.destination).distinct().all()]

# User CRUD operations
def get_user_by_username(db: Session, username: str):
    return db.query(User).filter(User.username == username).first()

def get_user_by_email(db: Session, email: str):
    return db.query(User).filter(User.email == email).first()

def get_user_by_id(db: Session, user_id: int):
    return db.query(User).filter(User.id == user_id).first()

def authenticate_user(db: Session, username: str, password: str):
    user = get_user_by_username(db, username)
    if not user:
        return False
    if not verify_password(password, user.hashed_password):
        return False
    return user

def create_user(db: Session, user: UserCreate):
    hashed_password = get_password_hash(user.password)
    db_user = User(
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        hashed_password=hashed_password,
        role=user.role,
        is_active=user.is_active
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user

def update_user(db: Session, user_id: int, user_update: UserUpdate):
    db_user = db.query(User).filter(User.id == user_id).first()
    if not db_user:
        return None
    
    update_data = user_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_user, field, value)
    
    db.commit()
    db.refresh(db_user)
    return db_user

def change_user_password(db: Session, user_id: int, new_password: str):
    db_user = db.query(User).filter(User.id == user_id).first()
    if not db_user:
        return None
    
    db_user.hashed_password = get_password_hash(new_password)
    db.commit()
    return db_user

def get_users(db: Session, skip: int = 0, limit: int = 100):
    return db.query(User).offset(skip).limit(limit).all()

# Seat Hold operations for concurrency control
def create_seat_hold(db: Session, flight_id: int, user_id: int, seats: List[str], hold_duration_minutes: int = 10):
    """Create a temporary seat hold to prevent concurrent bookings"""
    # Clean up expired holds first
    cleanup_expired_holds(db)
    
    # Check if seats are already held or booked
    existing_holds = db.query(SeatHold).filter(
        SeatHold.flight_id == flight_id,
        SeatHold.expires_at > datetime.utcnow()
    ).all()
    
    booked_seats = db.query(Booking.selected_seats).filter(
        Booking.flight_id == flight_id,
        Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.PAYMENT_PENDING])
    ).all()
    
    # Flatten existing holds and bookings
    held_seats = []
    for hold in existing_holds:
        held_seats.extend(hold.seats)
    
    booked_seats_flat = []
    for booking in booked_seats:
        booked_seats_flat.extend(booking[0])
    
    # Check for conflicts
    for seat in seats:
        if seat in held_seats or seat in booked_seats_flat:
            return None
    
    # Create hold
    hold_ref = f"HOLD{secrets.token_hex(8).upper()}"
    expires_at = datetime.utcnow() + timedelta(minutes=hold_duration_minutes)
    
    seat_hold = SeatHold(
        flight_id=flight_id,
        user_id=user_id,
        seats=seats,
        hold_reference=hold_ref,
        expires_at=expires_at
    )
    
    db.add(seat_hold)
    db.commit()
    db.refresh(seat_hold)
    return seat_hold

def get_seat_hold(db: Session, hold_reference: str):
    """Get seat hold by reference"""
    return db.query(SeatHold).filter(SeatHold.hold_reference == hold_reference).first()

def release_seat_hold(db: Session, hold_reference: str):
    """Release a seat hold"""
    hold = get_seat_hold(db, hold_reference)
    if hold:
        db.delete(hold)
        db.commit()
        return True
    return False

def cleanup_expired_holds(db: Session):
    """Clean up expired seat holds"""
    expired_holds = db.query(SeatHold).filter(
        SeatHold.expires_at <= datetime.utcnow()
    ).all()
    
    for hold in expired_holds:
        db.delete(hold)
    
    if expired_holds:
        db.commit()
    
    return len(expired_holds)

# Booking operations with concurrency control
def generate_pnr():
    """Generate a unique 6-character PNR"""
    return ''.join(random.choices('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789', k=6))

def generate_booking_reference():
    """Generate a unique booking reference"""
    return f"BK{secrets.token_hex(6).upper()}"

def create_booking_with_lock(db: Session, booking_data: Dict[str, Any], user_id: int):
    """Create booking with transaction and row-level locking"""
    try:
        with transaction(db):
            # Get flight with lock
            flight = get_flight_with_lock(db, booking_data['flight_id'])
            if not flight:
                raise ValueError("Flight not found")
            
            # Check seat availability
            if flight.available_seats < booking_data['seats']:
                raise ValueError("Not enough seats available")
            
            # Check if seats are already booked
            existing_bookings = db.query(Booking).filter(
                Booking.flight_id == booking_data['flight_id'],
                Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.PAYMENT_PENDING])
            ).all()
            
            booked_seats = []
            for booking in existing_bookings:
                booked_seats.extend(booking.selected_seats)
            
            for seat in booking_data['selected_seats']:
                if seat in booked_seats:
                    raise ValueError(f"Seat {seat} is already booked")
            
            # Generate PNR and booking reference
            pnr = generate_pnr()
            booking_ref = generate_booking_reference()
            
            # Create booking
            db_booking = Booking(
                user_id=user_id,
                flight_id=booking_data['flight_id'],
                pnr=pnr,
                booking_reference=booking_ref,
                seats=booking_data['seats'],
                selected_seats=booking_data['selected_seats'],
                passenger_details=booking_data.get('passenger_details', []),
                passenger_names=[p['first_name'] + ' ' + p['last_name'] for p in booking_data.get('passenger_details', [])],
                special_requests=booking_data.get('special_requests'),
                total_price=flight.price * booking_data['seats'],
                status=BookingStatus.DRAFT,
                booking_step=1,
                expires_at=datetime.utcnow() + timedelta(minutes=30)  # 30 min expiry for draft bookings
            )
            
            db.add(db_booking)
            db.flush()  # Flush to get booking ID
            
            # Update flight seats
            flight.available_seats -= booking_data['seats']
            
            # Create booking history entry
            history_entry = BookingHistory(
                booking_id=db_booking.id,
                user_id=user_id,
                action="created",
                new_status=BookingStatus.DRAFT.value,
                details={"seats": booking_data['seats'], "selected_seats": booking_data['selected_seats']}
            )
            db.add(history_entry)
            
            db.commit()
            db.refresh(db_booking)
            return db_booking
            
    except Exception as e:
        db.rollback()
        raise e

def update_booking_step(db: Session, booking_id: int, user_id: int, step_data: Dict[str, Any], step: int):
    """Update booking with a specific step"""
    try:
        with transaction(db):
            booking = db.query(Booking).filter(
                Booking.id == booking_id,
                Booking.user_id == user_id
            ).first()
            
            if not booking:
                raise ValueError("Booking not found")
            
            if booking.status == BookingStatus.CANCELLED:
                raise ValueError("Booking is cancelled")
            
            if booking.status == BookingStatus.EXPIRED:
                raise ValueError("Booking has expired")
            
            # Update based on step
            if step == 2:  # Passenger info
                booking.passenger_details = step_data.get('passenger_details', [])
                booking.passenger_names = [p['first_name'] + ' ' + p['last_name'] for p in step_data.get('passenger_details', [])]
                booking.special_requests = step_data.get('special_requests')
                booking.status = BookingStatus.PASSENGER_INFO_ADDED
                booking.booking_step = 2
                
            elif step == 3:  # Ready for payment
                booking.status = BookingStatus.PAYMENT_PENDING
                booking.booking_step = 3
                # Extend expiry for payment
                booking.expires_at = datetime.utcnow() + timedelta(minutes=15)
            
            # Update history
            history_entry = BookingHistory(
                booking_id=booking.id,
                user_id=user_id,
                action=f"step_{step}_completed",
                old_status=booking.status.value,
                new_status=booking.status.value,
                details={"step": step, "updated_fields": list(step_data.keys())}
            )
            db.add(history_entry)
            
            db.commit()
            db.refresh(booking)
            return booking
            
    except Exception as e:
        db.rollback()
        raise e

def complete_booking_payment(db: Session, booking_id: int, user_id: int, payment_data: Dict[str, Any]):
    """Complete booking with payment"""
    try:
        with transaction(db):
            booking = db.query(Booking).filter(
                Booking.id == booking_id,
                Booking.user_id == user_id
            ).first()
            
            if not booking:
                raise ValueError("Booking not found")
            
            if booking.status != BookingStatus.PAYMENT_PENDING:
                raise ValueError("Booking not ready for payment")
            
            if booking.expires_at and booking.expires_at < datetime.utcnow():
                booking.status = BookingStatus.EXPIRED
                db.commit()
                raise ValueError("Booking has expired")
            
            # Simulate payment processing
            payment_success = random.random() < 0.85  # 85% success rate
            
            if payment_success:
                booking.status = BookingStatus.CONFIRMED
                booking.expires_at = None  # Remove expiry for confirmed bookings
                
                # Create payment record
                payment_ref = f"PAY{secrets.token_hex(8).upper()}"
                transaction_id = f"TXN{secrets.token_hex(8).upper()}"
                
                payment = Payment(
                    booking_id=booking.id,
                    user_id=user_id,
                    payment_reference=payment_ref,
                    amount=booking.total_price,
                    currency="USD",
                    payment_method=payment_data.get('payment_method'),
                    payment_status=PaymentStatus.COMPLETED,
                    transaction_id=transaction_id,
                    payment_date=datetime.utcnow()
                )
                db.add(payment)
                
                message = "Payment successful and booking confirmed"
            else:
                # Payment failed - release seats
                flight = get_flight_with_lock(db, booking.flight_id)
                if flight:
                    flight.available_seats += booking.seats
                
                booking.status = BookingStatus.CANCELLED
                booking.cancelled_at = datetime.utcnow()
                booking.cancellation_reason = "Payment failed"
                
                message = "Payment failed. Seats have been released."
            
            # Update history
            history_entry = BookingHistory(
                booking_id=booking.id,
                user_id=user_id,
                action="payment_processed",
                old_status=BookingStatus.PAYMENT_PENDING.value,
                new_status=booking.status.value,
                details={
                    "payment_success": payment_success,
                    "payment_method": payment_data.get('payment_method')
                }
            )
            db.add(history_entry)
            
            db.commit()
            db.refresh(booking)
            
            return {
                "booking": booking,
                "payment_success": payment_success,
                "message": message
            }
            
    except Exception as e:
        db.rollback()
        raise e

def cancel_booking(db: Session, booking_id: int, user_id: int, cancel_reason: Optional[str] = None):
    """Cancel a booking and release seats"""
    try:
        with transaction(db):
            booking = db.query(Booking).filter(
                Booking.id == booking_id,
                Booking.user_id == user_id
            ).first()
            
            if not booking:
                raise ValueError("Booking not found")
            
            if booking.status == BookingStatus.CANCELLED:
                raise ValueError("Booking is already cancelled")
            
            if booking.status == BookingStatus.EXPIRED:
                raise ValueError("Booking has already expired")
            
            # Release seats if booking was confirmed or in payment pending
            if booking.status in [BookingStatus.CONFIRMED, BookingStatus.PAYMENT_PENDING]:
                flight = get_flight_with_lock(db, booking.flight_id)
                if flight:
                    flight.available_seats += booking.seats
            
            # Update booking
            old_status = booking.status
            booking.status = BookingStatus.CANCELLED
            booking.cancelled_at = datetime.utcnow()
            booking.cancellation_reason = cancel_reason
            
            # Refund payment if exists and booking was confirmed
            refund_amount = None
            if old_status == BookingStatus.CONFIRMED:
                payment = db.query(Payment).filter(Payment.booking_id == booking.id).first()
                if payment and payment.payment_status == PaymentStatus.COMPLETED:
                    payment.payment_status = PaymentStatus.REFUNDED
                    refund_amount = booking.total_price
            
            # Update history
            history_entry = BookingHistory(
                booking_id=booking.id,
                user_id=user_id,
                action="cancelled",
                old_status=old_status.value,
                new_status=BookingStatus.CANCELLED.value,
                details={
                    "cancellation_reason": cancel_reason,
                    "refund_amount": refund_amount
                }
            )
            db.add(history_entry)
            
            db.commit()
            db.refresh(booking)
            
            return {
                "booking": booking,
                "refund_amount": refund_amount
            }
            
    except Exception as e:
        db.rollback()
        raise e

def get_user_bookings(db: Session, user_id: int):
    return db.query(Booking).filter(Booking.user_id == user_id).all()

def get_booking_by_id(db: Session, booking_id: int):
    return db.query(Booking).filter(Booking.id == booking_id).first()

def get_booking_by_pnr(db: Session, pnr: str):
    return db.query(Booking).filter(Booking.pnr == pnr).first()

def get_booking_history(db: Session, booking_id: int):
    return db.query(BookingHistory).filter(
        BookingHistory.booking_id == booking_id
    ).order_by(BookingHistory.created_at.desc()).all()

def get_all_bookings(db: Session, skip: int = 0, limit: int = 100):
    return db.query(Booking).offset(skip).limit(limit).all()

# Seat availability operations
def get_seat_availability(db: Session, flight_id: int):
    """Get detailed seat availability for a flight"""
    flight = get_flight_by_id(db, flight_id)
    if not flight:
        return None
    
    # Get all booked seats
    booked_bookings = db.query(Booking).filter(
        Booking.flight_id == flight_id,
        Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.PAYMENT_PENDING])
    ).all()
    
    booked_seats = []
    for booking in booked_bookings:
        booked_seats.extend(booking.selected_seats)
    
    # Generate seat map (simplified - in real app, this would come from aircraft config)
    total_seats = flight.total_seats
    rows = total_seats // 6 + 1  # Assume 6 seats per row
    seat_map = {}
    
    for row in range(1, rows + 1):
        for seat_letter in ['A', 'B', 'C', 'D', 'E', 'F'][:min(6, total_seats - (row-1)*6)]:
            seat_number = f"{row}{seat_letter}"
            seat_map[seat_number] = {
                "available": seat_number not in booked_seats,
                "class": "economy",  # Simplified
                "price": flight.price
            }
    
    available_seat_numbers = [seat for seat, info in seat_map.items() if info["available"]]
    
    return {
        "flight_id": flight_id,
        "available_seats": flight.available_seats,
        "total_seats": flight.total_seats,
        "booked_seats": booked_seats,
        "available_seat_numbers": available_seat_numbers,
        "seat_map": seat_map
    }

# Payment operations
def create_payment(db: Session, payment: PaymentCreate, user_id: int, booking_id: int):
    payment_ref = f"PAY{secrets.token_hex(8).upper()}"
    transaction_id = f"TXN{secrets.token_hex(8).upper()}"
    
    # Get booking to get amount
    booking = get_booking_by_id(db, booking_id)
    if not booking:
        return None
    
    db_payment = Payment(
        booking_id=booking_id,
        user_id=user_id,
        payment_reference=payment_ref,
        amount=booking.total_price,
        currency="USD",
        payment_method=payment.payment_method.value if isinstance(payment.payment_method, PaymentMethod) else payment.payment_method,
        payment_status=PaymentStatus.PENDING,
        transaction_id=transaction_id
    )
    
    db.add(db_payment)
    db.commit()
    db.refresh(db_payment)
    return db_payment

def get_payment_by_id(db: Session, payment_id: int):
    return db.query(Payment).filter(Payment.id == payment_id).first()

def get_user_payments(db: Session, user_id: int):
    return db.query(Payment).filter(Payment.user_id == user_id).all()

def get_booking_payment(db: Session, booking_id: int):
    return db.query(Payment).filter(Payment.booking_id == booking_id).first()

def update_payment_status(db: Session, payment_id: int, payment_update: PaymentUpdate):
    db_payment = get_payment_by_id(db, payment_id)
    if not db_payment:
        return None
    
    update_data = payment_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_payment, field, value)
    
    db.commit()
    db.refresh(db_payment)
    return db_payment

def simulate_payment_processing(db: Session, payment_id: int, success: bool = True, failure_reason: str = None):
    payment = get_payment_by_id(db, payment_id)
    if not payment:
        return None
    
    if success:
        payment.payment_status = PaymentStatus.COMPLETED
        payment.payment_date = datetime.utcnow()
    else:
        payment.payment_status = PaymentStatus.FAILED
    
    db.commit()
    db.refresh(payment)
    return payment

# Cleanup expired bookings (to be run periodically)
def cleanup_expired_bookings(db: Session):
    """Clean up expired draft and payment pending bookings"""
    expired_bookings = db.query(Booking).filter(
        Booking.expires_at <= datetime.utcnow(),
        Booking.status.in_([BookingStatus.DRAFT, BookingStatus.PAYMENT_PENDING])
    ).all()
    
    for booking in expired_bookings:
        # Release seats
        flight = get_flight_with_lock(db, booking.flight_id)
        if flight:
            flight.available_seats += booking.seats
        
        # Update booking status
        booking.status = BookingStatus.EXPIRED
        
        # Add history
        history_entry = BookingHistory(
            booking_id=booking.id,
            user_id=booking.user_id,
            action="expired",
            old_status=booking.status.value,
            new_status=BookingStatus.EXPIRED.value,
            details={"reason": "Booking expired"}
        )
        db.add(history_entry)
    
    if expired_bookings:
        db.commit()
    
    return len(expired_bookings)