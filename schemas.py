from pydantic import BaseModel, Field, field_validator
from datetime import datetime, date
from typing import Optional, List, Dict, Any
from enum import Enum

# Payment status enumeration
class PaymentStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    REFUNDED = "refunded"
    CANCELLED = "cancelled"

# Booking status enumeration
class BookingStatus(str, Enum):
    DRAFT = "draft"
    SEAT_SELECTED = "seat_selected"
    PASSENGER_INFO_ADDED = "passenger_info_added"
    PAYMENT_PENDING = "payment_pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"

# Payment method enumeration
class PaymentMethod(str, Enum):
    CREDIT_CARD = "credit_card"
    DEBIT_CARD = "debit_card"
    PAYPAL = "paypal"
    BANK_TRANSFER = "bank_transfer"
    WALLET = "wallet"

# Gender enumeration
class Gender(str, Enum):
    MALE = "male"
    FEMALE = "female"
    OTHER = "other"

# Flight schemas
class FlightBase(BaseModel):
    airline: str
    flight_number: str
    origin: str
    destination: str
    departure_time: datetime
    arrival_time: datetime
    price: float = Field(..., gt=0)
    available_seats: int = Field(..., ge=0)
    total_seats: int = Field(..., gt=0)
    duration_minutes: int = Field(..., gt=0)
    aircraft_type: Optional[str] = None

class FlightCreate(FlightBase):
    pass

class FlightUpdate(BaseModel):
    available_seats: Optional[int] = Field(None, ge=0)

class FlightResponse(FlightBase):
    id: int
    
    class Config:
        from_attributes = True

class FlightSearch(BaseModel):
    origin: Optional[str] = None
    destination: Optional[str] = None
    date: Optional[str] = None
    sort_by: Optional[str] = "price"
    sort_order: Optional[str] = "asc"
    
    @field_validator('date')
    @classmethod
    def validate_date_format(cls, v):
        if v is not None:
            try:
                datetime.strptime(v, '%Y-%m-%d')
            except ValueError:
                raise ValueError('Date must be in YYYY-MM-DD format')
        return v

# User schemas
class UserBase(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: str = Field(..., pattern=r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$')
    full_name: Optional[str] = None
    role: Optional[str] = "user"
    is_active: Optional[bool] = True

class UserCreate(UserBase):
    password: str = Field(..., min_length=6)

class UserUpdate(BaseModel):
    email: Optional[str] = Field(None, pattern=r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$')
    full_name: Optional[str] = None
    is_active: Optional[bool] = None

class UserLogin(BaseModel):
    username: str
    password: str

class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=6)

# Rename UserResponse to User for consistency
class User(UserBase):
    id: int
    created_at: datetime
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

# Passenger schemas
class PassengerInfo(BaseModel):
    first_name: str = Field(..., min_length=2, max_length=50)
    last_name: str = Field(..., min_length=2, max_length=50)
    date_of_birth: date
    gender: Gender
    nationality: str = Field(..., min_length=2, max_length=50)
    passport_number: Optional[str] = None
    passport_expiry: Optional[date] = None
    email: str = Field(..., pattern=r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$')
    phone: Optional[str] = None
    
    @field_validator('passport_expiry')
    @classmethod
    def validate_passport_expiry(cls, v):
        if v and v < date.today():
            raise ValueError('Passport has expired')
        return v

# Multi-step booking schemas
class BookingStep1SeatSelection(BaseModel):
    """Step 1: Flight and seat selection"""
    flight_id: int
    seats: int = Field(..., gt=0, le=10)  # Max 10 seats per booking
    selected_seats: List[str] = Field(..., min_length=1, max_length=10)
    
    @field_validator('selected_seats')
    @classmethod
    def validate_seat_count(cls, v, info):
        if 'seats' in info.data and len(v) != info.data['seats']:
            raise ValueError('Number of selected seats must match number of seats')
        return v

class BookingStep2PassengerInfo(BaseModel):
    """Step 2: Passenger information"""
    passenger_details: List[PassengerInfo]
    special_requests: Optional[str] = None

class BookingStep3Payment(BaseModel):
    """Step 3: Payment information"""
    payment_method: PaymentMethod
    card_number: Optional[str] = None
    card_holder: Optional[str] = None
    expiry_month: Optional[int] = None
    expiry_year: Optional[int] = None
    cvv: Optional[str] = None
    
    @field_validator('card_number')
    @classmethod
    def validate_card_number(cls, v, info):
        if info.data.get('payment_method') in [PaymentMethod.CREDIT_CARD, PaymentMethod.DEBIT_CARD]:
            if not v or len(v.replace(" ", "")) != 16:
                raise ValueError('Card number must be 16 digits')
        return v

# Complete booking flow schemas
class BookingCreate(BaseModel):
    """Complete booking in one go"""
    flight_id: int
    seats: int = Field(..., gt=0, le=10)
    selected_seats: List[str]
    passenger_details: List[PassengerInfo]
    special_requests: Optional[str] = None
    payment_method: PaymentMethod
    card_details: Optional[Dict[str, Any]] = None
    
    @field_validator('passenger_details')
    @classmethod
    def validate_passenger_count(cls, v, info):
        if 'seats' in info.data and len(v) != info.data['seats']:
            raise ValueError('Number of passenger details must match number of seats')
        return v

class BookingResponse(BaseModel):
    """Booking response with all details"""
    id: int
    user_id: int
    flight_id: int
    pnr: str
    booking_reference: str
    seats: int
    selected_seats: List[str]
    passenger_details: List[Dict[str, Any]]
    special_requests: Optional[str] = None
    total_price: float
    status: BookingStatus
    booking_step: int
    expires_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    flight: FlightResponse
    
    class Config:
        from_attributes = True

class BookingStepResponse(BaseModel):
    """Response for each booking step"""
    booking_id: int
    pnr: str
    booking_reference: str
    step: int
    status: BookingStatus
    message: str
    next_step: Optional[int] = None
    expires_at: Optional[datetime] = None

# Payment schemas
class PaymentCreate(BaseModel):
    booking_id: int
    payment_method: PaymentMethod
    card_details: Optional[Dict[str, Any]] = None

class PaymentResponse(BaseModel):
    id: int
    booking_id: int
    user_id: int
    payment_reference: str
    amount: float
    currency: str
    payment_method: str
    payment_status: PaymentStatus
    transaction_id: Optional[str] = None
    payment_date: Optional[datetime] = None
    created_at: datetime
    
    class Config:
        from_attributes = True

class PaymentUpdate(BaseModel):
    payment_status: Optional[PaymentStatus] = None
    transaction_id: Optional[str] = None

class PaymentSimulate(BaseModel):
    payment_id: int
    success: bool = True
    failure_reason: Optional[str] = None

# Combined booking and payment schemas
class BookingPaymentCreate(BaseModel):
    booking: BookingCreate
    payment: PaymentCreate

class BookingPaymentResponse(BaseModel):
    booking: BookingResponse
    payment: PaymentResponse

# Cancellation schemas
class BookingCancelRequest(BaseModel):
    cancellation_reason: Optional[str] = None

class BookingCancelResponse(BaseModel):
    booking_id: int
    pnr: str
    status: BookingStatus
    cancelled_at: datetime
    cancellation_reason: Optional[str] = None
    refund_amount: Optional[float] = None
    message: str

# History schemas
class BookingHistoryEntry(BaseModel):
    id: int
    booking_id: int
    user_id: int
    action: str
    old_status: Optional[str] = None
    new_status: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
    created_at: datetime
    
    class Config:
        from_attributes = True

class BookingHistoryResponse(BaseModel):
    booking_id: int
    pnr: str
    history: List[BookingHistoryEntry]

# Seat availability schemas
class SeatAvailability(BaseModel):
    flight_id: int
    available_seats: int
    total_seats: int
    booked_seats: List[str]
    available_seat_numbers: List[str]
    seat_map: Dict[str, Any]

# Token schemas
class Token(BaseModel):
    access_token: str
    token_type: str
    refresh_token: Optional[str] = None

class TokenData(BaseModel):
    username: Optional[str] = None
    role: Optional[str] = None

# Seat hold schemas
class SeatHoldRequest(BaseModel):
    flight_id: int
    seats: List[str]
    hold_duration_minutes: int = Field(..., ge=1, le=30)

class SeatHoldResponse(BaseModel):
    hold_reference: str
    flight_id: int
    seats: List[str]
    expires_at: datetime
    created_at: datetime
    message: str

class SeatReleaseRequest(BaseModel):
    hold_reference: str