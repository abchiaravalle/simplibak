import re
import os
from datetime import datetime, date
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_
from .database import ClipRecord

class ClipService:
    """Service for managing clip metadata and database operations."""
    
    @staticmethod
    def parse_filename(filename: str) -> Dict[str, Any]:
        """Parse clip filename to extract metadata."""
        # Pattern for SimpliSafe clips: YYYYMMDD_HHMMSS_Camera_Name.mp4
        # Pattern for mock clips: mock_camera_id_HHMMSS.mp4
        
        result = {
            'filename': filename,
            'camera_name': 'unknown',
            'recorded_at': None,
            'is_real_clip': True,
            'event_type': None
        }
        
        # Skip mock files entirely - we only want real SimpliSafe clips
        if filename.startswith('mock_'):
            return None
        
        # Real SimpliSafe clip processing
        # Real SimpliSafe clip pattern
        real_pattern = r'(\d{8})_(\d{6})_(.+)\.mp4'
        match = re.match(real_pattern, filename)
        if match:
            date_str = match.group(1)
            time_str = match.group(2)
            camera_name = match.group(3).replace('_', ' ')
            
            result['camera_name'] = camera_name
            
            try:
                # Parse date and time with proper timezone handling
                date_obj = datetime.strptime(date_str, '%Y%m%d').date()
                time_obj = datetime.strptime(time_str, '%H%M%S').time()
                # SimpliSafe filename timestamps are in UTC, convert to Eastern Time
                from zoneinfo import ZoneInfo
                utc_tz = ZoneInfo('UTC')
                et_tz = ZoneInfo('America/New_York')
                utc_dt = datetime.combine(date_obj, time_obj, tzinfo=utc_tz)
                result['recorded_at'] = utc_dt.astimezone(et_tz)
            except ValueError:
                # Fallback to current Eastern time
                from zoneinfo import ZoneInfo
                et_tz = ZoneInfo('America/New_York')
                result['recorded_at'] = datetime.now(et_tz)
            
            # Infer event type from camera name or other patterns
            if 'door' in camera_name.lower():
                result['event_type'] = 'motion_door'
            elif 'living' in camera_name.lower():
                result['event_type'] = 'motion_indoor'
            else:
                result['event_type'] = 'motion_camera'
        
        return result
    
    @staticmethod
    async def add_or_update_clip(session: AsyncSession, filepath: Path, date_folder: str) -> ClipRecord:
        """Add or update a clip record in the database."""
        filename = filepath.name
        
        # Check if clip already exists
        result = await session.execute(
            select(ClipRecord).where(ClipRecord.filename == filename)
        )
        existing_clip = result.scalar_one_or_none()
        
        if existing_clip:
            # Update existing clip if file exists on disk
            if filepath.exists():
                existing_clip.file_size = filepath.stat().st_size
                existing_clip.download_status = "completed"
                existing_clip.filepath = str(filepath)
                await session.commit()
            return existing_clip
        
        # Parse filename for metadata
        metadata = ClipService.parse_filename(filename)
        
        # Skip mock files
        if metadata is None:
            return None
        
        # Get file size
        file_size = filepath.stat().st_size if filepath.exists() else 0
        
        # Create new clip record
        download_status = "completed" if filepath.exists() and file_size > 0 else "pending"
        
        clip_record = ClipRecord(
            filename=filename,
            filepath=str(filepath),
            camera_name=metadata['camera_name'],
            recorded_at=metadata['recorded_at'],
            file_size=file_size,
            event_type=metadata['event_type'],
            date_folder=date_folder,
            is_real_clip=metadata['is_real_clip'],
            download_status=download_status
        )
        
        session.add(clip_record)
        await session.commit()
        await session.refresh(clip_record)
        
        return clip_record
    
    @staticmethod
    async def get_clips_by_date_range(
        session: AsyncSession, 
        start_date: Optional[date] = None, 
        end_date: Optional[date] = None,
        camera_name: Optional[str] = None
    ) -> List[ClipRecord]:
        """Get clips filtered by date range and optionally by camera."""
        query = select(ClipRecord).order_by(ClipRecord.recorded_at.desc())
        
        conditions = []
        
        if start_date:
            conditions.append(ClipRecord.recorded_at >= datetime.combine(start_date, datetime.min.time()))
        
        if end_date:
            conditions.append(ClipRecord.recorded_at <= datetime.combine(end_date, datetime.max.time()))
        
        if camera_name:
            conditions.append(ClipRecord.camera_name.ilike(f'%{camera_name}%'))
        
        if conditions:
            query = query.where(and_(*conditions))
        
        result = await session.execute(query)
        return result.scalars().all()
    
    @staticmethod
    async def get_clips_paginated(
        session: AsyncSession, 
        page: int = 1, 
        per_page: int = 100,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        camera_name: Optional[str] = None
    ) -> tuple[List[ClipRecord], int]:
        """Get clips with pagination support."""
        # Build query conditions
        conditions = []
        
        if start_date:
            conditions.append(ClipRecord.recorded_at >= datetime.combine(start_date, datetime.min.time()))
        
        if end_date:
            conditions.append(ClipRecord.recorded_at <= datetime.combine(end_date, datetime.max.time()))
        
        if camera_name:
            conditions.append(ClipRecord.camera_name.ilike(f'%{camera_name}%'))
        
        # Base query
        query = select(ClipRecord).order_by(ClipRecord.recorded_at.desc())
        
        if conditions:
            query = query.where(and_(*conditions))
        
        # Get total count
        count_query = select(func.count(ClipRecord.id))
        if conditions:
            count_query = count_query.where(and_(*conditions))
        
        count_result = await session.execute(count_query)
        total = count_result.scalar()
        
        # Apply pagination
        offset = (page - 1) * per_page
        paginated_query = query.offset(offset).limit(per_page)
        
        result = await session.execute(paginated_query)
        clips = result.scalars().all()
        
        return clips, total
    
    @staticmethod
    async def get_available_dates(session: AsyncSession) -> List[str]:
        """Get all dates that have clips, sorted newest first."""
        query = select(func.distinct(ClipRecord.date_folder)).order_by(ClipRecord.date_folder.desc())
        result = await session.execute(query)
        dates = result.scalars().all()
        return [d for d in dates if d is not None]
    
    @staticmethod
    async def get_clips_by_date(session: AsyncSession, target_date: date) -> List[ClipRecord]:
        """Get all clips for a specific date."""
        start_datetime = datetime.combine(target_date, datetime.min.time())
        end_datetime = datetime.combine(target_date, datetime.max.time())
        
        query = select(ClipRecord).where(
            and_(
                ClipRecord.recorded_at >= start_datetime,
                ClipRecord.recorded_at <= end_datetime
            )
        ).order_by(ClipRecord.recorded_at.desc())
        
        result = await session.execute(query)
        return result.scalars().all()
    
    @staticmethod
    async def get_clips_by_date_paginated(
        session: AsyncSession, 
        target_date: date, 
        page: int = 1, 
        per_page: int = 20
    ) -> Tuple[List[ClipRecord], int]:
        """Get paginated clips for a specific date."""
        start_datetime = datetime.combine(target_date, datetime.min.time())
        end_datetime = datetime.combine(target_date, datetime.max.time())
        
        # Get total count
        count_query = select(func.count(ClipRecord.id)).where(
            and_(
                ClipRecord.recorded_at >= start_datetime,
                ClipRecord.recorded_at <= end_datetime
            )
        )
        count_result = await session.execute(count_query)
        total_count = count_result.scalar() or 0
        
        # Get paginated results
        offset = (page - 1) * per_page
        query = select(ClipRecord).where(
            and_(
                ClipRecord.recorded_at >= start_datetime,
                ClipRecord.recorded_at <= end_datetime
            )
        ).order_by(ClipRecord.recorded_at.desc()).offset(offset).limit(per_page)
        
        result = await session.execute(query)
        clips = result.scalars().all()
        
        return clips, total_count
    
    @staticmethod
    async def get_calendar_data(
        session: AsyncSession, 
        year: int, 
        month: int
    ) -> Dict[str, Dict[str, Any]]:
        """Get calendar data with clip counts for each day of the month."""
        # Get first and last day of the month
        start_date = date(year, month, 1)
        if month == 12:
            end_date = date(year + 1, 1, 1)
        else:
            end_date = date(year, month + 1, 1)
        
        # Query clips grouped by date
        query = select(
            func.date(ClipRecord.recorded_at).label('clip_date'),
            func.count(ClipRecord.id).label('clip_count'),
            func.count(func.distinct(ClipRecord.camera_name)).label('camera_count')
        ).where(
            and_(
                ClipRecord.recorded_at >= datetime.combine(start_date, datetime.min.time()),
                ClipRecord.recorded_at < datetime.combine(end_date, datetime.min.time())
            )
        ).group_by(func.date(ClipRecord.recorded_at))
        
        result = await session.execute(query)
        
        calendar_data = {}
        for row in result:
            # Handle both date objects and string representations
            if isinstance(row.clip_date, str):
                date_str = row.clip_date
            else:
                date_str = row.clip_date.strftime('%Y-%m-%d')
                
            calendar_data[date_str] = {
                'clip_count': row.clip_count,
                'camera_count': row.camera_count,
                'has_clips': row.clip_count > 0
            }
        
        return calendar_data
    
    @staticmethod
    async def get_camera_list(session: AsyncSession) -> List[str]:
        """Get list of all unique camera names."""
        query = select(func.distinct(ClipRecord.camera_name)).order_by(ClipRecord.camera_name)
        result = await session.execute(query)
        return [row[0] for row in result if row[0] and row[0] != 'unknown']
    
    @staticmethod
    async def sync_filesystem_to_db(session: AsyncSession, clips_dir: Path):
        """Sync filesystem clips with database records."""
        print("Syncing filesystem clips to database...")
        
        if not clips_dir.exists():
            return
        
        synced_count = 0
        
        # Iterate through date directories
        for date_dir in clips_dir.iterdir():
            if not date_dir.is_dir():
                continue
                
            date_folder = date_dir.name
            
            # Iterate through clip files
            for clip_file in date_dir.iterdir():
                if clip_file.suffix.lower() == '.mp4':
                    try:
                        result = await ClipService.add_or_update_clip(session, clip_file, date_folder)
                        if result is not None:  # Skip mock files
                            synced_count += 1
                    except Exception as e:
                        print(f"Error syncing clip {clip_file.name}: {e}")
        
        print(f"Synced {synced_count} clips to database")
        return synced_count