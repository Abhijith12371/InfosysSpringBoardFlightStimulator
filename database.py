from sqlalchemy import create_engine, inspect, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
import os
from dotenv import load_dotenv

load_dotenv()

# Database configuration
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./flight_booking.db")

engine = create_engine(
    DATABASE_URL, 
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def check_and_migrate_database():
    """Check database schema and migrate if needed"""
    from models import Base, Flight
    from sqlalchemy import inspect
    
    inspector = inspect(engine)
    
    # Check if flights table exists
    if 'flights' in inspector.get_table_names():
        # Check if total_seats column exists
        columns = [col['name'] for col in inspector.get_columns('flights')]
        
        if 'total_seats' not in columns:
            print("Migrating database: adding total_seats column to flights table...")
            with engine.connect() as conn:
                # For SQLite
                if DATABASE_URL.startswith('sqlite'):
                    # SQLite has limited ALTER TABLE support
                    conn.execute(text("""
                        CREATE TABLE flights_new (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            airline VARCHAR NOT NULL,
                            flight_number VARCHAR NOT NULL,
                            origin VARCHAR NOT NULL,
                            destination VARCHAR NOT NULL,
                            departure_time DATETIME NOT NULL,
                            arrival_time DATETIME NOT NULL,
                            price FLOAT NOT NULL,
                            available_seats INTEGER NOT NULL,
                            total_seats INTEGER NOT NULL DEFAULT 180,
                            duration_minutes INTEGER NOT NULL,
                            aircraft_type VARCHAR,
                            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                            updated_at DATETIME
                        )
                    """))
                    
                    # Copy data from old table
                    conn.execute(text("""
                        INSERT INTO flights_new (
                            id, airline, flight_number, origin, destination, 
                            departure_time, arrival_time, price, available_seats, 
                            total_seats, duration_minutes, aircraft_type, created_at, updated_at
                        )
                        SELECT 
                            id, airline, flight_number, origin, destination, 
                            departure_time, arrival_time, price, available_seats,
                            180, duration_minutes, aircraft_type, created_at, updated_at
                        FROM flights
                    """))
                    
                    # Drop old table and rename new one
                    conn.execute(text("DROP TABLE flights"))
                    conn.execute(text("ALTER TABLE flights_new RENAME TO flights"))
                    conn.commit()
                else:
                    # For other databases (PostgreSQL, MySQL, etc.)
                    conn.execute(text("ALTER TABLE flights ADD COLUMN total_seats INTEGER DEFAULT 180"))
                    conn.commit()
                
                print("Database migration completed successfully!")
    
    # Create all tables if they don't exist
    Base.metadata.create_all(bind=engine)