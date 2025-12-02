from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean, ForeignKey, JSON, Enum, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from datetime import datetime
import enum

Base = declarative_base()

class PaymentStatus(enum.Enum):
    """Payment status enumeration"""
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    REFUNDED = "refunded"
    CANCELLED = "cancelled"

class BookingStatus(enum.Enum):
    """Booking status enumeration"""
    DRAFT = "draft"
    SEAT_SELECTED = "seat_selected"
    PASSENGER_INFO_ADDED = "passenger_info_added"
    PAYMENT_PENDING = "payment_pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"

class Flight(Base):
    __tablename__ = "flights"
    
    id = Column(Integer, primary_key=True, index=True)
    airline = Column(String, nullable=False)
    flight_number = Column(String, nullable=False)
    origin = Column(String, nullable=False)
    destination = Column(String, nullable=False)
    departure_time = Column(DateTime, nullable=False)
    arrival_time = Column(DateTime, nullable=False)
    price = Column(Float, nullable=False)
    available_seats = Column(Integer, nullable=False)
    total_seats = Column(Integer, nullable=False, default=180)  # Default value
    duration_minutes = Column(Integer, nullable=False)
    aircraft_type = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, onupdate=datetime.utcnow)
    
    # Relationships
    bookings = relationship("Booking", back_populates="flight")
    seat_holds = relationship("SeatHold", back_populates="flight")

class User(Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String)
    hashed_password = Column(String, nullable=False)
    role = Column(String, default="user")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, onupdate=datetime.utcnow)
    
    # Relationships
    bookings = relationship("Booking", back_populates="user")
    payments = relationship("Payment", back_populates="user")
    seat_holds = relationship("SeatHold", back_populates="user")

class Booking(Base):
    __tablename__ = "bookings"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    flight_id = Column(Integer, ForeignKey("flights.id"), nullable=False)
    pnr = Column(String, unique=True, index=True)  # Passenger Name Record
    seats = Column(Integer, nullable=False)
    selected_seats = Column(JSON)  # List of seat numbers selected
    passenger_names = Column(JSON)  # List of passenger names
    passenger_details = Column(JSON)  # Detailed passenger info (name, age, gender, passport)
    special_requests = Column(String, nullable=True)
    booking_reference = Column(String, unique=True, index=True)
    total_price = Column(Float)
    status = Column(Enum(BookingStatus), default=BookingStatus.DRAFT)
    booking_step = Column(Integer, default=1)  # 1:seat, 2:passenger, 3:payment
    expires_at = Column(DateTime)  # Booking expiration time
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, onupdate=datetime.utcnow)
    cancelled_at = Column(DateTime, nullable=True)
    cancellation_reason = Column(String, nullable=True)
    
    # Relationships
    user = relationship("User", back_populates="bookings")
    flight = relationship("Flight", back_populates="bookings")
    payment = relationship("Payment", uselist=False, back_populates="booking")

class Payment(Base):
    __tablename__ = "payments"
    
    id = Column(Integer, primary_key=True, index=True)
    booking_id = Column(Integer, ForeignKey("bookings.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    payment_reference = Column(String, unique=True, index=True)
    amount = Column(Float, nullable=False)
    currency = Column(String, default="USD")
    payment_method = Column(String)
    payment_status = Column(Enum(PaymentStatus), default=PaymentStatus.PENDING)
    transaction_id = Column(String, unique=True, nullable=True)
    payment_date = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, onupdate=datetime.utcnow)
    
    # Relationships
    booking = relationship("Booking", back_populates="payment")
    user = relationship("User", back_populates="payments")

class SeatHold(Base):
    """Temporary seat holds to prevent concurrent bookings"""
    __tablename__ = "seat_holds"
    
    id = Column(Integer, primary_key=True, index=True)
    flight_id = Column(Integer, ForeignKey("flights.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    booking_id = Column(Integer, ForeignKey("bookings.id"), nullable=True)
    seats = Column(JSON)  # List of seat numbers being held
    hold_reference = Column(String, unique=True, index=True)
    expires_at = Column(DateTime, nullable=False)  # Hold expiration time
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    flight = relationship("Flight", back_populates="seat_holds")
    user = relationship("User", back_populates="seat_holds")
    booking = relationship("Booking")

class BookingHistory(Base):
    """Audit trail for booking changes"""
    __tablename__ = "booking_history"
    
    id = Column(Integer, primary_key=True, index=True)
    booking_id = Column(Integer, ForeignKey("bookings.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    action = Column(String)  # created, updated, cancelled, payment_processed, etc.
    old_status = Column(String, nullable=True)
    new_status = Column(String, nullable=True)
    details = Column(JSON, nullable=True)  # Additional details about the change
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    booking = relationship("Booking")
    user = relationship("User")