
# main.py
"""P08 - Hotel booking: HTTP API, PostgreSQL and search measurement.

python main.py          -> API on http://localhost:5080
python main.py --demo   -> P06 demo using in-memory storage
python main.py --race   -> reproduce the double-booking race
"""

from __future__ import annotations

import os
import sys
import threading
import time

from contextlib import contextmanager
from datetime import date

import uvicorn

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from hotel_booking.api import (
    create_app,
    Stats,
    CountingReservationStore,
)

from hotel_booking.notifications.internal import EmailNotificationSender

from hotel_booking.reservations import (
    BookingResult,
    BookingService,
    DateRange,
    Guest,
)

from hotel_booking.reservations.internal import (
    InMemoryReservationStore,
    PostgresReservationStore,
)

from hotel_booking.rooms import Room

from hotel_booking.rooms.internal import (
    InMemoryRoomCatalog,
    PostgresRoomCatalog,
)


R7 = Room("R7", "Standard")
R8 = Room("R8", "Deluxe")

MAYA = Guest("Maya", "maya@example.com")
OMAR = Guest("Omar", "omar@example.com")
NORA = Guest("Nora", "nora@example.com")


# The wiring: the only app code that imports the internal modules.
CATALOG = InMemoryRoomCatalog([R7, R8])


def nov(check_in: int, check_out: int) -> DateRange:
    return DateRange(date(2026, 11, check_in), date(2026, 11, check_out))


def names(rooms: list[Room]) -> str:
    return ", ".join(room.number for room in rooms)


def run_demo() -> None:
    store = InMemoryReservationStore()
    email = EmailNotificationSender()

    service = BookingService(CATALOG.all(), store, email)

    print(f"Free rooms 12-14 Nov: {names(service.find_free_rooms(nov(12, 14)))}")
    print(f"Maya books R7 12-14 Nov: {service.reserve(MAYA, R7, nov(12, 14))}")
    print(f"Omar books R7 13-15 Nov: {service.reserve(OMAR, R7, nov(13, 15))}")
    print(f"Nora books R7 14-16 Nov: {service.reserve(NORA, R7, nov(14, 16))}")
    print(f"Omar books R8 15-15 Nov: {service.reserve(OMAR, R8, nov(15, 15))}")
    print(f"Free rooms 12-14 Nov: {names(service.find_free_rooms(nov(12, 14)))}")
    print(f"Maya cancels R101: {service.cancel('R101')}")
    print(f"Free rooms 12-14 Nov: {names(service.find_free_rooms(nov(12, 14)))}")
    print(f"Confirmation emails sent: {email.sent}")


def run_race() -> None:
    store = InMemoryReservationStore()

    service = BookingService(
        CATALOG.all(),
        store,
        EmailNotificationSender(),
        slow_step_seconds=0.5,
    )

    stay = nov(12, 14)
    results: dict[str, BookingResult] = {}

    print("Maya and Omar both book R7 for 12-14 Nov at the same moment...")

    maya_request = threading.Thread(
        target=lambda: results.update(
            Maya=service.reserve(MAYA, R7, stay)
        )
    )

    omar_request = threading.Thread(
        target=lambda: results.update(
            Omar=service.reserve(OMAR, R7, stay)
        )
    )

    maya_request.start()
    time.sleep(0.1)
    omar_request.start()

    maya_request.join()
    omar_request.join()

    print(f"Maya: {results['Maya']}")
    print(f"Omar: {results['Omar']}")

    confirmed = store.count_confirmed(R7, stay)

    print(f"Confirmed reservations for R7 on 12-14 Nov: {confirmed}")

    print(
        "Double booking! Both requests checked before either one saved."
        if confirmed > 1
        else "Only one guest has R7."
    )


def run_api() -> None:
    # PostgreSQL connection
    engine = create_engine(
        "postgresql+psycopg://hotel:hotel@127.0.0.1:5433/hotel"
    )



    rooms = PostgresRoomCatalog(engine).all()
    email = EmailNotificationSender()

    # P08: statistics counters
    stats = Stats()

    @contextmanager
    def unit_of_work():
        # One request = one database session
        with Session(engine) as session:

            # Original PostgreSQL store
            store = PostgresReservationStore(session, rooms)

            # P08: count every store operation
            counting_store = CountingReservationStore(store, stats)

            # Business logic receives the counting wrapper
            yield BookingService(
                rooms,
                counting_store,
                email,
            )

            # Save changes to PostgreSQL
            store.save_changes()

    # P08: pass Stats to the API
    app = create_app(rooms, unit_of_work, stats)

    uvicorn.run(
        app,
        host="localhost",
        port=5080,
    )


if __name__ == "__main__":
    if "--race" in sys.argv:
        run_race()

    elif "--demo" in sys.argv:
        run_demo()

    else:
        run_api()
