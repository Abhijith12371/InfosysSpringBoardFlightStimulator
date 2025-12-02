# external_apis.py
import random
from datetime import datetime, timedelta
from typing import Optional, List
import schemas

def simulate_airline_api(
    origin: Optional[str] = None,
    destination: Optional[str] = None,
    date: Optional[str] = None
) -> List[schemas.FlightCreate]:
    """Simulate external airline API responses"""
    
    airlines = ["JetBlue", "Delta", "American Airlines", "United", "Southwest"]
    aircraft_types = ["Boeing 737", "Airbus A320", "Boeing 777", "Airbus A350", "Embraer E190"]
    cities = ["New York", "Los Angeles", "Chicago", "Miami", "Dallas", "Seattle", "Atlanta", "Denver"]
    
    flights = []
    base_time = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Generate 5-8 random flights
    for i in range(random.randint(5, 8)):
        dep_city = origin if origin else random.choice(cities)
        arr_city = destination if destination else random.choice([c for c in cities if c != dep_city])
        
        departure_offset = timedelta(hours=random.randint(6, 22))
        duration = random.randint(60, 720)  # 1-12 hours
        
        # Generate random total seats (usually more than available seats)
        total_seats = random.randint(100, 300)
        available_seats = random.randint(int(total_seats * 0.5), total_seats - 10)
        
        flight_data = schemas.FlightCreate(
            airline=random.choice(airlines),
            flight_number=f"{random.choice(['JB', 'DL', 'AA', 'UA', 'SW'])}{random.randint(100, 999)}",
            origin=dep_city,
            destination=arr_city,
            departure_time=base_time + departure_offset,
            arrival_time=base_time + departure_offset + timedelta(minutes=duration),
            price=round(random.uniform(100.0, 1500.0), 2),
            available_seats=available_seats,
            total_seats=total_seats,
            duration_minutes=duration,
            aircraft_type=random.choice(aircraft_types)
        )
        flights.append(flight_data)
    
    return flights