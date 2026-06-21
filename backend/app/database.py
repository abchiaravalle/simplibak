from sqlalchemy import create_engine, Column, Integer, String, DateTime, Float, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from datetime import datetime
import os

# Database URL
DATABASE_URL = "sqlite+aiosqlite:///./clips.db"

# Create async engine
engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

Base = declarative_base()

class ClipRecord(Base):
    """Database model for storing clip metadata."""
    __tablename__ = "clips"
    
    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String, unique=True, index=True)
    filepath = Column(String)
    camera_name = Column(String, index=True)
    recorded_at = Column(DateTime, index=True)
    file_size = Column(Integer)
    duration = Column(Float, nullable=True)
    event_type = Column(String, nullable=True)
    date_folder = Column(String, index=True)  # e.g., "2025-08-03"
    created_at = Column(DateTime, default=datetime.utcnow)
    is_real_clip = Column(Boolean, default=True)  # False for mock clips
    
    # Download tracking fields
    download_status = Column(String, default="pending")  # pending, downloading, completed, failed
    download_url = Column(String, nullable=True)  # Original URL from SimpliSafe
    simplisafe_event_id = Column(String, nullable=True, index=True)  # SimpliSafe event ID
    download_attempts = Column(Integer, default=0)
    retry_count = Column(Integer, default=0)
    last_download_attempt = Column(DateTime, nullable=True)
    download_error = Column(String, nullable=True)
    file_hash = Column(String, nullable=True)  # For integrity checking
    never_delete = Column(Boolean, default=True)  # Protection flag
    is_favorite = Column(Boolean, default=False)  # User favorite flag
    
    def __repr__(self):
        return f"<ClipRecord(filename='{self.filename}', camera='{self.camera_name}', recorded_at='{self.recorded_at}')>"

async def init_database():
    """Initialize the database tables."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

async def get_db():
    """Get database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()