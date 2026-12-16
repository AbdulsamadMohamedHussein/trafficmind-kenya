"""Seed the knowledge base with traffic safety and Kenyan road rules documents.

Run from the project root:
    backend/.venv/Scripts/python.exe -m app.jobs.seed_knowledge_base

Documents are idempotent by document_name.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from app.database import SessionLocal
from app.models import KnowledgeDocument
from app.services.knowledge import KnowledgeService

DOCUMENTS: list[dict] = [
    {
        "name": "Kenya Speed Limits by Road Type",
        "source": "Kenya Traffic Act, Cap 403",
        "publication_date": date(2010, 1, 1),
        "content": (
            "In Kenya the general speed limits are 50 km/h in built-up areas, "
            "80 km/h on rural roads, and 110 km/h on motorways. School zones "
            "have a 30 km/h limit. Drivers must always adapt speed to weather "
            "and road conditions; wet surfaces greatly increase stopping distance."
        ),
    },
    {
        "name": "Nairobi Expressway Toll and Lane Rules",
        "source": "Nairobi Expressway Operator Guidelines",
        "publication_date": date(2022, 5, 14),
        "content": (
            "The Nairobi Expressway is a tolled 27.1 km elevated road between "
            "Mlolongo and James Gichuru. The speed limit is 80 km/h. Only "
            "vehicles with a minimum speed capability of 60 km/h may enter. "
            "Pedestrians, bicycles, and motorcycles below 500 cc are prohibited. "
            "Payment is via the M-Pesa EXpress card or cash at toll plazas."
        ),
    },
    {
        "name": "Defensive Driving in Heavy Rain",
        "source": "TrafficMind Kenya Safety Brief",
        "publication_date": date(2025, 1, 1),
        "content": (
            "During the long rains (March-May) and short rains (October-December) "
            "Kenyan roads become slippery. Reduce speed by at least one third, "
            "increase following distance to at least four seconds, avoid sudden "
            "braking, and turn on headlights. Hydroplaning is common on the "
            "Mombasa Road and Thika Road during downpours."
        ),
    },
    {
        "name": "Traffic Congestion Hotspots in Nairobi",
        "source": "TrafficMind Kenya Observation Notes",
        "publication_date": date(2025, 6, 1),
        "content": (
            "Nairobi experiences peak congestion between 07:00-09:00 and "
            "17:00-19:00 on weekdays. The worst corridors are Mombasa Road "
            "near the CBD, Uhuru Highway, and Thika Road. Average speeds can "
            "drop below 15 km/h. The Nairobi Expressway and Southern Bypass "
            "offer faster alternatives during peak hours."
        ),
    },
    {
        "name": "Driving Under the Influence of Alcohol in Kenya",
        "source": "Kenya Traffic (Amendment) Act 2014",
        "publication_date": date(2014, 1, 1),
        "content": (
            "The legal blood alcohol concentration limit in Kenya is 0.05 mg "
            "per 100 ml of breath. Penalties for driving under the influence "
            "include fines of up to KSh 100,000, imprisonment for up to two "
            "years, and licence suspension. Public service vehicle drivers "
            "have a zero-tolerance limit."
        ),
    },
    {
        "name": "Seat Belt and Child Restraint Requirements",
        "source": "Kenya Traffic Act Cap 403",
        "publication_date": date(2010, 1, 1),
        "content": (
            "All occupants of a motor vehicle must wear seat belts where fitted. "
            "Children under 135 cm tall must use an appropriate child restraint "
            "seat. Drivers and front-seat passengers are required to wear "
            "seat belts at all times. Public service vehicles must display "
            "seat belt availability notices."
        ),
    },
]


def main() -> None:
    session = SessionLocal()
    service = KnowledgeService()
    try:
        inserted = 0
        for doc in DOCUMENTS:
            existing = session.execute(
                select(KnowledgeDocument.id).where(
                    KnowledgeDocument.document_name == doc["name"]
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            service.ingest(
                session,
                name=doc["name"],
                content=doc["content"],
                source=doc["source"],
                publication_date=doc["publication_date"],
            )
            inserted += 1
        # Embed the whole corpus together (also backfills pgvector for documents
        # seeded before the vector column existed).
        reindexed = service.reindex(session)
        print(
            f"Knowledge base seeded: {inserted} new document(s) added, "
            f"{reindexed} document(s) re-embedded."
        )
    finally:
        # Closing rolls back an interrupted run and releases its row locks
        # immediately, instead of waiting for the process to exit.
        session.close()


if __name__ == "__main__":
    main()
