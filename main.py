from fastapi import FastAPI, Depends, HTTPException, Query, status, BackgroundTasks
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta
import uvicorn
from fastapi.middleware.cors import CORSMiddleware
from jose import JWTError, jwt
from passlib.context import CryptContext
import os
from dotenv import load_dotenv
from contextlib import asynccontextmanager
import random
import time
import secrets
import asyncio
import threading

# Import local modules
import crud
import models
import schemas
from database import SessionLocal, engine, check_and_migrate_database

try:
    from external_apis import airline_simulator
    EXTERNAL_APIS_AVAILABLE = True
except ImportError:
    EXTERNAL_APIS_AVAILABLE = False
    print("Warning: external_apis module not found. External API features disabled.")

# Load environment variables
load_dotenv()

# JWT Configuration
SECRET_KEY = os.getenv("SECRET_KEY", "your-super-secret-key-change-in-production-for-security")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30
REFRESH_TOKEN_EXPIRE_DAYS = 7

# Payment simulation settings
PAYMENT_SUCCESS_RATE = 0.85
FAKE_PAYMENT_DELAY = 2

# Booking settings
BOOKING_EXPIRY_MINUTES = 30
PAYMENT_EXPIRY_MINUTES = 15
SEAT_HOLD_DURATION = 10

# Password hashing
pwd_context = CryptContext(
    schemes=["sha256_crypt", "md5_crypt"],
    deprecated="auto"
)
security = HTTPBearer()

# Cleanup function
def cleanup_expired_data():
    """Cleanup expired bookings and seat holds"""
    db = SessionLocal()
    try:
        # Cleanup expired bookings
        expired_bookings = crud.cleanup_expired_bookings(db)
        if expired_bookings > 0:
            print(f"Cleaned up {expired_bookings} expired bookings")
        
        # Cleanup expired seat holds
        expired_holds = crud.cleanup_expired_holds(db)
        if expired_holds > 0:
            print(f"Cleaned up {expired_holds} expired seat holds")
    except Exception as e:
        print(f"Error during cleanup: {e}")
    finally:
        db.close()

# Simple scheduler using threading
class SimpleScheduler:
    def __init__(self, interval_minutes=5):
        self.interval_minutes = interval_minutes
        self.timer = None
        self.running = False
    
    def start(self):
        if not self.running:
            self.running = True
            self._schedule()
            print(f"Cleanup scheduler started (running every {self.interval_minutes} minutes)")
    
    def stop(self):
        self.running = False
        if self.timer:
            self.timer.cancel()
        print("Cleanup scheduler stopped")
    
    def _schedule(self):
        if self.running:
            cleanup_expired_data()
            self.timer = threading.Timer(self.interval_minutes * 60, self._schedule)
            self.timer.start()

scheduler = SimpleScheduler(interval_minutes=5)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup and shutdown events"""
    # Startup
    print("Starting up Flight Booking API with multi-step booking flow...")
    
    # Check and migrate database
    check_and_migrate_database()
    
    # Start cleanup scheduler
    scheduler.start()
    
    db = SessionLocal()
    try:
        # Create default admin user
        admin_user = crud.get_user_by_username(db, username="admin")
        if not admin_user:
            admin_data = schemas.UserCreate(
                username="admin",
                email="admin@flightbooking.com",
                password="admin123",
                full_name="System Administrator",
                role="admin"
            )
            crud.create_user(db, admin_data)
            print("Default admin user created")
        
        # Create test user
        test_user = crud.get_user_by_username(db, username="testuser")
        if not test_user:
            test_user_data = schemas.UserCreate(
                username="testuser",
                email="test@flightbooking.com",
                password="test123",
                full_name="Test User",
                role="user"
            )
            crud.create_user(db, test_user_data)
            print("Test user created")
        
        # Check if database is empty
        if db.query(models.Flight).count() == 0:
            print("Populating database with sample flight data...")
            sample_flights = []
            
            if EXTERNAL_APIS_AVAILABLE:
                try:
                    sample_flights = airline_simulator.simulate_airline_api()
                    print(f"Generated {len(sample_flights)} sample flights from external API simulator")
                except Exception as e:
                    print(f"Error generating sample flights from external API: {e}")
                    # Fallback to manual creation
                    sample_flights = []
            
            # If external API failed or not available, create sample flights manually
            if not sample_flights:
                base_time = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
                
                sample_flights_data = [
                    {
                        "airline": "Airline One",
                        "flight_number": "AO101",
                        "origin": "New York",
                        "destination": "London",
                        "departure_time": base_time + timedelta(hours=8),
                        "arrival_time": base_time + timedelta(hours=16),
                        "price": 450.0,
                        "available_seats": 150,
                        "total_seats": 200,
                        "duration_minutes": 480,
                        "aircraft_type": "Boeing 777"
                    },
                    {
                        "airline": "SkyJet",
                        "flight_number": "SJ202",
                        "origin": "London",
                        "destination": "Paris",
                        "departure_time": base_time + timedelta(hours=10),
                        "arrival_time": base_time + timedelta(hours=11, minutes=30),
                        "price": 120.0,
                        "available_seats": 80,
                        "total_seats": 100,
                        "duration_minutes": 90,
                        "aircraft_type": "Airbus A320"
                    },
                    {
                        "airline": "Global Airways",
                        "flight_number": "GA303",
                        "origin": "Tokyo",
                        "destination": "Sydney",
                        "departure_time": base_time + timedelta(hours=14),
                        "arrival_time": base_time + timedelta(hours=22),
                        "price": 650.0,
                        "available_seats": 200,
                        "total_seats": 250,
                        "duration_minutes": 480,
                        "aircraft_type": "Boeing 787"
                    },
                    {
                        "airline": "Oceanic Airlines",
                        "flight_number": "OA404",
                        "origin": "Dubai",
                        "destination": "Singapore",
                        "departure_time": base_time + timedelta(hours=18),
                        "arrival_time": base_time + timedelta(hours=23),
                        "price": 380.0,
                        "available_seats": 120,
                        "total_seats": 180,
                        "duration_minutes": 300,
                        "aircraft_type": "Airbus A380"
                    },
                    {
                        "airline": "Metro Air",
                        "flight_number": "MA505",
                        "origin": "Hong Kong",
                        "destination": "Tokyo",
                        "departure_time": base_time + timedelta(hours=20),
                        "arrival_time": base_time + timedelta(hours=23, minutes=30),
                        "price": 220.0,
                        "available_seats": 90,
                        "total_seats": 150,
                        "duration_minutes": 210,
                        "aircraft_type": "Boeing 737"
                    }
                ]
                
                for flight_data in sample_flights_data:
                    try:
                        flight_create = schemas.FlightCreate(**flight_data)
                        sample_flights.append(flight_create)
                    except Exception as e:
                        print(f"Error creating flight from data {flight_data}: {e}")
            
            # Create flights in database
            created_count = 0
            for flight_data in sample_flights:
                try:
                    crud.create_flight(db, flight_data)
                    created_count += 1
                except Exception as e:
                    print(f"Error saving flight to database: {e}")
            
            print(f"Sample data populated successfully! Added {created_count} flights.")
    except Exception as e:
        print(f"Error during startup: {e}")
    finally:
        db.close()
    
    yield
    
    # Shutdown
    print("Shutting down Flight Booking API...")
    scheduler.stop()

app = FastAPI(
    title="Flight Booking API",
    description="Multi-step flight booking API with concurrency control and payment processing",
    version="3.0.0",
    lifespan=lifespan
)

# CORS Configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5176",
        "http://localhost:5173",
        "http://localhost:3000",
        "http://localhost:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Auth utilities
def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except:
        return False

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def create_refresh_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({"exp": expire, "type": "refresh"})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        token = credentials.credentials
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    user = crud.get_user_by_username(db, username=username)
    if user is None:
        raise credentials_exception
    return user

async def get_current_active_user(current_user: models.User = Depends(get_current_user)):
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user

def get_current_admin(current_user: models.User = Depends(get_current_active_user)):
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required"
        )
    return current_user

@app.get("/")
async def root():
    return {
        "message": "Flight Booking API",
        "status": "running",
        "version": "3.0.0",
        "features": [
            "multi_step_booking",
            "concurrency_control",
            "payment_processing",
            "pnr_generation",
            "booking_history"
        ],
        "docs": "/docs",
        "redoc": "/redoc"
    }

@app.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}

# Flight endpoints
@app.get("/flights/", response_model=List[schemas.FlightResponse])
def get_all_flights(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db)
):
    flights = crud.get_flights(db, skip=skip, limit=limit)
    return flights

@app.post("/flights/search/", response_model=List[schemas.FlightResponse])
def search_flights(
    search: schemas.FlightSearch,
    db: Session = Depends(get_db)
):
    flights = crud.search_flights(db, search)
    return flights

@app.get("/flights/{flight_id}", response_model=schemas.FlightResponse)
def get_flight_by_id(flight_id: int, db: Session = Depends(get_db)):
    flight = crud.get_flight_by_id(db, flight_id)
    if flight is None:
        raise HTTPException(status_code=404, detail="Flight not found")
    return flight

@app.get("/flights/{flight_id}/seats", response_model=Dict[str, Any])
def get_seat_availability(
    flight_id: int,
    db: Session = Depends(get_db)
):
    """Get detailed seat availability for a flight"""
    seat_availability = crud.get_seat_availability(db, flight_id)
    if seat_availability is None:
        raise HTTPException(status_code=404, detail="Flight not found")
    return seat_availability

# Authentication endpoints
@app.post("/auth/register/", response_model=schemas.User, status_code=status.HTTP_201_CREATED)
def register_user(user: schemas.UserCreate, db: Session = Depends(get_db)):
    db_user = crud.get_user_by_username(db, username=user.username)
    if db_user:
        raise HTTPException(status_code=400, detail="Username already registered")
    
    db_user_email = crud.get_user_by_email(db, email=user.email)
    if db_user_email:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    return crud.create_user(db, user)

@app.post("/auth/login/")
def login(form_data: schemas.UserLogin, db: Session = Depends(get_db)):
    user = crud.authenticate_user(db, form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.username, "role": user.role},
        expires_delta=access_token_expires
    )
    
    refresh_token = create_refresh_token(
        data={"sub": user.username}
    )
    
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user": schemas.User.model_validate(user)
    }

@app.get("/auth/me/", response_model=schemas.User)
def read_users_me(current_user: models.User = Depends(get_current_active_user)):
    return current_user

# Seat hold endpoints (for concurrency control)
@app.post("/seats/hold/", response_model=schemas.SeatHoldResponse)
def hold_seats(
    hold_request: schemas.SeatHoldRequest,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Temporarily hold seats to prevent concurrent bookings"""
    # Validate flight exists
    flight = crud.get_flight_by_id(db, hold_request.flight_id)
    if not flight:
        raise HTTPException(status_code=404, detail="Flight not found")
    
    # Validate seat count
    if len(hold_request.seats) > flight.available_seats:
        raise HTTPException(status_code=400, detail="Not enough seats available")
    
    # Create seat hold
    seat_hold = crud.create_seat_hold(
        db, 
        hold_request.flight_id, 
        current_user.id, 
        hold_request.seats,
        hold_request.hold_duration_minutes
    )
    
    if not seat_hold:
        raise HTTPException(status_code=409, detail="Seats are already taken")
    
    return {
        "hold_reference": seat_hold.hold_reference,
        "flight_id": seat_hold.flight_id,
        "seats": seat_hold.seats,
        "expires_at": seat_hold.expires_at,
        "created_at": seat_hold.created_at,
        "message": f"Seats held for {hold_request.hold_duration_minutes} minutes"
    }

@app.post("/seats/release/")
def release_seats(
    release_request: schemas.SeatReleaseRequest,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Release held seats"""
    seat_hold = crud.get_seat_hold(db, release_request.hold_reference)
    if not seat_hold:
        raise HTTPException(status_code=404, detail="Seat hold not found")
    
    if seat_hold.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to release these seats")
    
    success = crud.release_seat_hold(db, release_request.hold_reference)
    
    if not success:
        raise HTTPException(status_code=400, detail="Could not release seat hold")
    
    return {"message": "Seats released successfully"}

# Multi-step booking endpoints
@app.post("/bookings/start/", response_model=schemas.BookingStepResponse)
def start_booking(
    step1: schemas.BookingStep1SeatSelection,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Step 1: Start booking with flight and seat selection"""
    try:
        # Validate flight exists
        flight = crud.get_flight_by_id(db, step1.flight_id)
        if not flight:
            raise HTTPException(status_code=404, detail="Flight not found")
        
        # Validate seat availability
        if flight.available_seats < step1.seats:
            raise HTTPException(status_code=400, detail="Not enough seats available")
        
        # Create booking with concurrency control
        booking_data = {
            "flight_id": step1.flight_id,
            "seats": step1.seats,
            "selected_seats": step1.selected_seats
        }
        
        booking = crud.create_booking_with_lock(db, booking_data, current_user.id)
        
        return {
            "booking_id": booking.id,
            "pnr": booking.pnr,
            "booking_reference": booking.booking_reference,
            "step": 1,
            "status": booking.status,
            "message": "Seats selected successfully. Please proceed to passenger information.",
            "next_step": 2,
            "expires_at": booking.expires_at
        }
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error creating booking: {str(e)}")

@app.put("/bookings/{booking_id}/passengers", response_model=schemas.BookingStepResponse)
def add_passenger_info(
    booking_id: int,
    step2: schemas.BookingStep2PassengerInfo,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Step 2: Add passenger information"""
    try:
        # Validate passenger count matches seat count
        booking = crud.get_booking_by_id(db, booking_id)
        if not booking or booking.user_id != current_user.id:
            raise HTTPException(status_code=404, detail="Booking not found")
        
        if len(step2.passenger_details) != booking.seats:
            raise HTTPException(
                status_code=400,
                detail=f"Number of passenger details ({len(step2.passenger_details)}) must match number of seats ({booking.seats})"
            )
        
        # Update booking with passenger info
        update_data = {
            "passenger_details": [p.model_dump() for p in step2.passenger_details],
            "special_requests": step2.special_requests
        }
        
        updated_booking = crud.update_booking_step(db, booking_id, current_user.id, update_data, 2)
        
        return {
            "booking_id": updated_booking.id,
            "pnr": updated_booking.pnr,
            "booking_reference": updated_booking.booking_reference,
            "step": 2,
            "status": updated_booking.status,
            "message": "Passenger information added. Please proceed to payment.",
            "next_step": 3,
            "expires_at": updated_booking.expires_at
        }
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error updating booking: {str(e)}")

@app.post("/bookings/{booking_id}/pay", response_model=Dict[str, Any])
def process_booking_payment(
    booking_id: int,
    step3: schemas.BookingStep3Payment,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Step 3: Process payment for booking"""
    try:
        # First, mark booking as ready for payment
        update_data = {}
        updated_booking = crud.update_booking_step(db, booking_id, current_user.id, update_data, 3)
        
        # Then process payment
        payment_data = {
            "payment_method": step3.payment_method
        }
        
        if step3.payment_method in [schemas.PaymentMethod.CREDIT_CARD, schemas.PaymentMethod.DEBIT_CARD]:
            payment_data["card_details"] = {
                "card_number": step3.card_number,
                "card_holder": step3.card_holder,
                "expiry_month": step3.expiry_month,
                "expiry_year": step3.expiry_year,
                "cvv": step3.cvv
            }
        
        result = crud.complete_booking_payment(db, booking_id, current_user.id, payment_data)
        
        if result["payment_success"]:
            return {
                "booking_id": result["booking"].id,
                "pnr": result["booking"].pnr,
                "booking_reference": result["booking"].booking_reference,
                "status": result["booking"].status,
                "message": result["message"],
                "total_price": result["booking"].total_price,
                "payment_success": True,
                "next_steps": ["Download e-ticket", "Add to calendar"]
            }
        else:
            return {
                "booking_id": result["booking"].id,
                "pnr": result["booking"].pnr,
                "status": result["booking"].status,
                "message": result["message"],
                "payment_success": False,
                "next_steps": ["Try again with different payment method", "Contact support"]
            }
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing payment: {str(e)}")

# Complete booking in one step (alternative)
@app.post("/bookings/complete/", response_model=Dict[str, Any])
def complete_booking(
    booking_request: schemas.BookingCreate,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Complete booking in one step (alternative to multi-step)"""
    try:
        # Step 1: Create booking with seat selection
        booking_data = {
            "flight_id": booking_request.flight_id,
            "seats": booking_request.seats,
            "selected_seats": booking_request.selected_seats,
            "passenger_details": [p.model_dump() for p in booking_request.passenger_details],
            "special_requests": booking_request.special_requests
        }
        
        booking = crud.create_booking_with_lock(db, booking_data, current_user.id)
        
        # Step 2: Mark as passenger info added
        update_data = {
            "passenger_details": [p.model_dump() for p in booking_request.passenger_details],
            "special_requests": booking_request.special_requests
        }
        updated_booking = crud.update_booking_step(db, booking.id, current_user.id, update_data, 2)
        
        # Step 3: Process payment
        payment_data = {
            "payment_method": booking_request.payment_method
        }
        
        if booking_request.card_details:
            payment_data["card_details"] = booking_request.card_details
        
        result = crud.complete_booking_payment(db, booking.id, current_user.id, payment_data)
        
        return {
            "booking": schemas.BookingResponse.model_validate(result["booking"]),
            "payment_success": result["payment_success"],
            "message": result["message"],
            "next_steps": ["Download e-ticket", "Add to calendar"] if result["payment_success"] else ["Try again"]
        }
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error completing booking: {str(e)}")

# Booking management endpoints
@app.get("/bookings/", response_model=List[schemas.BookingResponse])
def get_user_bookings(
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get all bookings for current user"""
    bookings = crud.get_user_bookings(db, current_user.id)
    return [schemas.BookingResponse.model_validate(booking) for booking in bookings]

@app.get("/bookings/{booking_id}", response_model=schemas.BookingResponse)
def get_booking(
    booking_id: int,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get specific booking by ID"""
    booking = crud.get_booking_by_id(db, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    
    if booking.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized to view this booking")
    
    return schemas.BookingResponse.model_validate(booking)

@app.get("/bookings/pnr/{pnr}", response_model=schemas.BookingResponse)
def get_booking_by_pnr(
    pnr: str,
    db: Session = Depends(get_db)
):
    """Get booking by PNR (public endpoint, no auth required)"""
    booking = crud.get_booking_by_pnr(db, pnr)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    return schemas.BookingResponse.model_validate(booking)

@app.post("/bookings/{booking_id}/cancel", response_model=schemas.BookingCancelResponse)
def cancel_booking(
    booking_id: int,
    cancel_request: schemas.BookingCancelRequest,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Cancel a booking"""
    try:
        result = crud.cancel_booking(db, booking_id, current_user.id, cancel_request.cancellation_reason)
        
        return {
            "booking_id": result["booking"].id,
            "pnr": result["booking"].pnr,
            "status": result["booking"].status,
            "cancelled_at": result["booking"].cancelled_at,
            "cancellation_reason": result["booking"].cancellation_reason,
            "refund_amount": result.get("refund_amount"),
            "message": "Booking cancelled successfully" + (f" with refund of ${result.get('refund_amount'):.2f}" if result.get('refund_amount') else "")
        }
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error cancelling booking: {str(e)}")

@app.get("/bookings/{booking_id}/history", response_model=schemas.BookingHistoryResponse)
def get_booking_history(
    booking_id: int,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get booking history/audit trail"""
    booking = crud.get_booking_by_id(db, booking_id)
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    
    if booking.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized to view this booking's history")
    
    history = crud.get_booking_history(db, booking_id)
    
    return {
        "booking_id": booking_id,
        "pnr": booking.pnr,
        "history": [schemas.BookingHistoryEntry.model_validate(h) for h in history]
    }

# Payment endpoints
@app.get("/payments/user/me", response_model=List[schemas.PaymentResponse])
def get_my_payments(
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    payments = crud.get_user_payments(db, current_user.id)
    return [schemas.PaymentResponse.model_validate(p) for p in payments]

# Admin endpoints
@app.get("/admin/bookings/", response_model=List[schemas.BookingResponse])
def get_all_bookings_admin(
    skip: int = 0,
    limit: int = 100,
    status: Optional[schemas.BookingStatus] = None,
    current_user: models.User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get all bookings (admin only)"""
    query = db.query(models.Booking)
    
    if status:
        query = query.filter(models.Booking.status == status)
    
    bookings = query.offset(skip).limit(limit).all()
    return [schemas.BookingResponse.model_validate(booking) for booking in bookings]

@app.get("/admin/stats/bookings")
def get_booking_stats(
    current_user: models.User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Get booking statistics (admin only)"""
    from sqlalchemy import func
    
    total_bookings = db.query(models.Booking).count()
    total_revenue = db.query(func.sum(models.Booking.total_price)).filter(
        models.Booking.status == models.BookingStatus.CONFIRMED
    ).scalar() or 0
    
    status_counts = {}
    for status in models.BookingStatus:
        count = db.query(models.Booking).filter(
            models.Booking.status == status
        ).count()
        status_counts[status.value] = count
    
    return {
        "total_bookings": total_bookings,
        "total_revenue": total_revenue,
        "status_counts": status_counts,
        "success_rate": f"{(status_counts.get('confirmed', 0) / total_bookings * 100) if total_bookings > 0 else 0:.1f}%"
    }

# Test endpoints
@app.get("/test/cleanup")
def test_cleanup(
    current_user: models.User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Test cleanup function (admin only)"""
    expired_bookings = crud.cleanup_expired_bookings(db)
    expired_holds = crud.cleanup_expired_holds(db)
    
    return {
        "expired_bookings_cleaned": expired_bookings,
        "expired_holds_cleaned": expired_holds,
        "message": "Cleanup completed"
    }

# Database migration endpoint
@app.post("/admin/migrate-database")
def migrate_database(
    current_user: models.User = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """Manually trigger database migration (admin only)"""
    try:
        check_and_migrate_database()
        return {"message": "Database migration completed successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Migration failed: {str(e)}")

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )