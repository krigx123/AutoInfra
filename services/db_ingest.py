"""
AutoInfra: Database Ingestion Facade
Delegates prediction CSV ingestion to database.seed_data.
"""

from database.seed_data import CSV_PATH, ingest_data

__all__ = ["CSV_PATH", "ingest_data"]

if __name__ == "__main__":
    ingest_data()
