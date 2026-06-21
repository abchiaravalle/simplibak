import asyncio
import hashlib
from datetime import datetime, timedelta, date
from pathlib import Path
from typing import List, Dict, Optional, Set
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_
from .database import ClipRecord
from .clip_service import ClipService
import json
import aiohttp

class VideoDiscoveryService:
    """Comprehensive video discovery and download service for SimpliSafe API."""
    
    def __init__(self, clips_dir: Path):
        self.clips_dir = clips_dir
        self.discovered_videos: Set[str] = set()
        self.download_queue: List[Dict] = []
        
    async def discover_all_available_videos(self, api, session: AsyncSession) -> Dict[str, any]:
        """Discover all available videos from SimpliSafe API using multiple methods."""
        print("🔍 Starting comprehensive video discovery...")
        
        discovery_results = {
            "total_found": 0,
            "new_videos": 0,
            "existing_videos": 0,
            "methods_used": [],
            "date_range": None,
            "cameras_found": set(),
            "errors": []
        }
        
        try:
            # Method 1: Recent events (last 30 days)
            recent_results = await self._discover_recent_events(api, session)
            discovery_results["methods_used"].append("recent_events")
            discovery_results["total_found"] += recent_results["count"]
            discovery_results["cameras_found"].update(recent_results["cameras"])
            
            # Method 2: Historical events (scan backwards)
            historical_results = await self._discover_historical_events(api, session)
            discovery_results["methods_used"].append("historical_events")
            discovery_results["total_found"] += historical_results["count"]
            discovery_results["cameras_found"].update(historical_results["cameras"])
            
            # Method 3: System-specific video endpoints
            system_results = await self._discover_system_videos(api, session)
            discovery_results["methods_used"].append("system_videos")
            discovery_results["total_found"] += system_results["count"]
            discovery_results["cameras_found"].update(system_results["cameras"])
            
            # Method 4: Camera-specific discovery
            camera_results = await self._discover_camera_videos(api, session)
            discovery_results["methods_used"].append("camera_videos")
            discovery_results["total_found"] += camera_results["count"]
            discovery_results["cameras_found"].update(camera_results["cameras"])
            
            # Check what's new vs existing
            existing_count = await self._count_existing_videos(session)
            discovery_results["new_videos"] = discovery_results["total_found"] - existing_count
            discovery_results["existing_videos"] = existing_count
            
            print(f"Discovery complete: {discovery_results['total_found']} total, {discovery_results['new_videos']} new")
            
        except Exception as e:
            error_msg = f"Error in video discovery: {str(e)}"
            print(f"Error: {error_msg}")
            discovery_results["errors"].append(error_msg)
        
        return discovery_results
    
    async def _discover_recent_events(self, api, session: AsyncSession) -> Dict[str, any]:
        """Discover videos from recent events (last 30 days)."""
        print("🔍 Discovering recent events...")
        
        results = {"count": 0, "cameras": set()}
        
        try:
            systems = await api.async_get_systems()
            if not systems:
                return results
            
            for system_id, system in systems.items():
                print(f"🏠 Checking system: {system.serial}")
                
                # Try multiple date ranges
                for days_back in [7, 14, 30]:
                    try:
                        end_date = datetime.now()
                        start_date = end_date - timedelta(days=days_back)
                        
                        # Try different API endpoints for events
                        events_data = await self._fetch_events_for_period(api, system_id, system, start_date, end_date)
                        
                        if events_data:
                            video_count = await self._process_events_for_videos(events_data, session)
                            results["count"] += video_count
                            print(f"📅 Found {video_count} videos in last {days_back} days")
                            
                    except Exception as e:
                        print(f"Error checking {days_back} days back: {e}")
                        continue
                        
        except Exception as e:
            print(f"Error in recent events discovery: {e}")
        
        return results
    
    async def _discover_historical_events(self, api, session: AsyncSession) -> Dict[str, any]:
        """Discover videos from historical events (scan backwards from today)."""
        print("🔍 Discovering historical events...")
        
        results = {"count": 0, "cameras": set()}
        
        try:
            systems = await api.async_get_systems()
            if not systems:
                return results
            
            # Scan backwards month by month for up to 6 months
            current_date = datetime.now()
            
            for months_back in range(6):
                try:
                    # Calculate date range for this month
                    if months_back == 0:
                        start_date = current_date.replace(day=1)
                        end_date = current_date
                    else:
                        year = current_date.year
                        month = current_date.month - months_back
                        if month <= 0:
                            month += 12
                            year -= 1
                        
                        start_date = datetime(year, month, 1)
                        # Last day of month
                        if month == 12:
                            end_date = datetime(year + 1, 1, 1) - timedelta(days=1)
                        else:
                            end_date = datetime(year, month + 1, 1) - timedelta(days=1)
                    
                    print(f"📅 Scanning {start_date.strftime('%Y-%m')} for historical videos...")
                    
                    for system_id, system in systems.items():
                        events_data = await self._fetch_events_for_period(api, system_id, system, start_date, end_date)
                        if events_data:
                            video_count = await self._process_events_for_videos(events_data, session)
                            results["count"] += video_count
                            
                except Exception as e:
                    print(f"Error checking {months_back} months back: {e}")
                    continue
                    
        except Exception as e:
            print(f"Error in historical discovery: {e}")
        
        return results
    
    async def _discover_system_videos(self, api, session: AsyncSession) -> Dict[str, any]:
        """Try system-specific video endpoints."""
        print("🔍 Discovering system videos...")
        
        results = {"count": 0, "cameras": set()}
        
        try:
            systems = await api.async_get_systems()
            if not systems:
                return results
            
            for system_id, system in systems.items():
                # Try various system-specific endpoints
                endpoints_to_try = [
                    f"subscriptions/{system_id}/events",
                    f"subscriptions/{system_id}/recordings",
                    f"subscriptions/{system_id}/media",
                    f"systems/{system_id}/events",
                    f"systems/{system_id}/recordings",
                    f"systems/{system_id}/cameras/recordings"
                ]
                
                for endpoint in endpoints_to_try:
                    try:
                        print(f"🔗 Trying endpoint: {endpoint}")
                        
                        # Try with different parameters
                        for params in [
                            {},
                            {"limit": 100},
                            {"limit": 100, "offset": 0},
                            {"count": 100},
                            {"pageSize": 100}
                        ]:
                            try:
                                url = f"https://api.simplisafe.com/v1/{endpoint}"
                                headers = {"Authorization": f"Bearer {api.access_token}"}
                                
                                async with api.session.get(url, headers=headers, params=params) as response:
                                    if response.status == 200:
                                        data = await response.json()
                                        video_count = await self._process_api_response_for_videos(data, session)
                                        if video_count > 0:
                                            results["count"] += video_count
                                            print(f"Found {video_count} videos from {endpoint}")
                                            break  # Found videos, no need to try other params
                                    elif response.status == 404:
                                        break  # Endpoint doesn't exist, try next one
                                        
                            except Exception as e:
                                continue
                                
                    except Exception as e:
                        continue
                        
        except Exception as e:
            print(f"Error in system video discovery: {e}")
        
        return results
    
    async def _discover_camera_videos(self, api, session: AsyncSession) -> Dict[str, any]:
        """Discover videos by iterating through each camera."""
        print("🔍 Discovering camera-specific videos...")
        
        results = {"count": 0, "cameras": set()}
        
        try:
            systems = await api.async_get_systems()
            if not systems:
                return results
            
            for system_id, system in systems.items():
                # Get cameras for this system
                cameras = system.cameras if hasattr(system, 'cameras') else {}
                
                for camera_id, camera in cameras.items():
                    print(f"Checking camera: {camera.serial}")
                    results["cameras"].add(camera.serial)
                    
                    # Try camera-specific endpoints
                    camera_endpoints = [
                        f"cameras/{camera_id}/recordings",
                        f"cameras/{camera_id}/events",
                        f"cameras/{camera_id}/media",
                        f"subscriptions/{system_id}/cameras/{camera_id}/recordings"
                    ]
                    
                    for endpoint in camera_endpoints:
                        try:
                            url = f"https://api.simplisafe.com/v1/{endpoint}"
                            headers = {"Authorization": f"Bearer {api.access_token}"}
                            
                            async with api.session.get(url, headers=headers) as response:
                                if response.status == 200:
                                    data = await response.json()
                                    video_count = await self._process_api_response_for_videos(data, session)
                                    if video_count > 0:
                                        results["count"] += video_count
                                        print(f"Found {video_count} videos from camera {camera.serial}")
                                        
                        except Exception as e:
                            continue
                            
        except Exception as e:
            print(f"Error in camera video discovery: {e}")
        
        return results
    
    async def _fetch_events_for_period(self, api, system_id, system, start_date: datetime, end_date: datetime) -> Optional[Dict]:
        """Fetch events for a specific time period."""
        try:
            # Try multiple event endpoints with date filtering
            # Use correct system_id (5313419) instead of system.serial (00412E27)
            endpoints_to_try = [
                f"subscriptions/{system_id}/events",  # Correct endpoint
                f"subscriptions/{system.serial}/events",  # Fallback (will fail with 403)
            ]
            
            for endpoint in filter(None, endpoints_to_try):
                try:
                    url = f"https://api.simplisafe.com/v1/{endpoint}"
                    headers = {"Authorization": f"Bearer {api.access_token}"}
                    
                    # Try different date parameter formats
                    date_params = [
                        {
                            "startDate": start_date.isoformat(),
                            "endDate": end_date.isoformat(),
                            "limit": 1000
                        },
                        {
                            "from": start_date.strftime('%Y-%m-%d'),
                            "to": end_date.strftime('%Y-%m-%d'),
                            "limit": 1000
                        },
                        {
                            "start": int(start_date.timestamp()),
                            "end": int(end_date.timestamp()),
                            "limit": 1000
                        }
                    ]
                    
                    for params in date_params:
                        try:
                            async with api.session.get(url, headers=headers, params=params) as response:
                                if response.status == 200:
                                    return await response.json()
                                elif response.status == 404:
                                    break  # Try next endpoint
                                    
                        except Exception:
                            continue
                            
                except Exception:
                    continue
                    
        except Exception as e:
            print(f"Error fetching events for period: {e}")
        
        return None
    
    async def _process_events_for_videos(self, events_data: Dict, session: AsyncSession) -> int:
        """Process events data to find and queue videos for download."""
        video_count = 0
        
        try:
            # Handle different event data structures
            events = []
            if isinstance(events_data, dict):
                if 'events' in events_data:
                    events = events_data['events']
                elif 'data' in events_data:
                    events = events_data['data']
                elif isinstance(events_data.get('results'), list):
                    events = events_data['results']
                else:
                    events = [events_data]  # Single event
            elif isinstance(events_data, list):
                events = events_data
            
            for event in events:
                if await self._process_single_event_for_video(event, session):
                    video_count += 1
                    
        except Exception as e:
            print(f"Error processing events for videos: {e}")
        
        return video_count
    
    async def _process_api_response_for_videos(self, data: Dict, session: AsyncSession) -> int:
        """Process any API response for video content."""
        return await self._process_events_for_videos(data, session)
    
    async def _process_single_event_for_video(self, event: Dict, session: AsyncSession) -> bool:
        """Process a single event to extract video information."""
        try:
            # Look for video indicators in the event
            has_video = False
            video_url = None
            event_id = None
            
            # Check for video-related fields
            video_fields = ['video', 'media', 'recording', 'clip', 'media_url', 'video_url', 'download_url']
            for field in video_fields:
                if field in event and event[field]:
                    has_video = True
                    break
            
            # Check for _links with video URLs
            if '_links' in event:
                links = event['_links']
                if 'download/mp4' in links:
                    video_url = links['download/mp4'].get('href')
                    has_video = True
                elif 'video' in links:
                    video_url = links['video'].get('href')
                    has_video = True
            
            # Check for nested video structure (SimpliSafe activityCam events)
            if 'video' in event and isinstance(event['video'], dict):
                for camera_id, video_data in event['video'].items():
                    if isinstance(video_data, dict) and '_links' in video_data:
                        links = video_data['_links']
                        if 'download/mp4' in links:
                            video_url = links['download/mp4'].get('href')
                            has_video = True
                            break
                        elif 'playback/flv' in links:
                            video_url = links['playback/flv'].get('href')
                            has_video = True
                            break
            
            # Extract event ID
            event_id = event.get('eventId') or event.get('id') or event.get('event_id')
            
            if has_video and video_url:
                # Check if we already have this video
                existing = await session.execute(
                    select(ClipRecord).where(
                        or_(
                            ClipRecord.download_url == video_url,
                            ClipRecord.simplisafe_event_id == event_id
                        )
                    )
                )
                
                if not existing.scalar_one_or_none():
                    # Queue this video for download
                    await self._queue_video_for_download(event, video_url, session)
                    return True
            
        except Exception as e:
            print(f"Error processing single event: {e}")
        
        return False
    
    async def _queue_video_for_download(self, event: Dict, video_url: str, session: AsyncSession):
        """Queue a video for download with full metadata."""
        try:
            # Extract metadata from event with proper timezone handling
            metadata = ClipService.parse_filename("")  # Get default structure
            
            # Parse timestamp with proper timezone conversion
            recorded_at = None
            if 'eventTimestamp' in event:
                try:
                    # SimpliSafe eventTimestamp is Unix timestamp
                    timestamp_value = event['eventTimestamp']
                    if isinstance(timestamp_value, (int, float)):
                        # Unix timestamp - assume UTC and convert to Eastern
                        from zoneinfo import ZoneInfo
                        recorded_at = datetime.fromtimestamp(timestamp_value, tz=ZoneInfo('UTC')).astimezone(ZoneInfo('America/New_York'))
                    else:
                        # Handle ISO format with timezone (fallback)
                        timestamp_str = str(timestamp_value)
                        if timestamp_str.endswith('Z'):
                            timestamp_str = timestamp_str[:-1] + '+00:00'
                        recorded_at = datetime.fromisoformat(timestamp_str)
                        # Convert to Eastern Time for consistent naming
                        from zoneinfo import ZoneInfo
                        recorded_at = recorded_at.astimezone(ZoneInfo('America/New_York'))
                except Exception as e:
                    print(f"Error parsing eventTimestamp: {e}")
            elif 'timestamp' in event:
                try:
                    # Unix timestamp
                    recorded_at = datetime.fromtimestamp(event['timestamp'])
                    # Assume UTC and convert to Eastern
                    from zoneinfo import ZoneInfo
                    recorded_at = recorded_at.replace(tzinfo=ZoneInfo('UTC')).astimezone(ZoneInfo('America/New_York'))
                except Exception as e:
                    print(f"Error parsing timestamp: {e}")
            
            # Use current Eastern time if no timestamp found
            if not recorded_at:
                from zoneinfo import ZoneInfo
                recorded_at = datetime.now(ZoneInfo('America/New_York'))
            
            metadata['recorded_at'] = recorded_at
            
            # Extract camera name with better cleaning
            camera_name = 'Unknown_Camera'
            if 'sensorName' in event:
                camera_name = event['sensorName']
            elif 'cameraName' in event:
                camera_name = event['cameraName']
            elif 'camera_name' in event:
                camera_name = event['camera_name']
            elif 'name' in event:
                camera_name = event['name']
            
            # Clean camera name for filename
            camera_str = camera_name.replace(' ', '_').replace('-', '_').replace('/', '_')
            # Remove any invalid filename characters
            import re
            camera_str = re.sub(r'[^\w\-_\.]', '', camera_str)
            
            metadata['camera_name'] = camera_name
            
            # Generate filename with Eastern Time
            timestamp_str = recorded_at.strftime('%Y%m%d_%H%M%S')
            filename = f"{timestamp_str}_{camera_str}.mp4"
            
            # Create database record
            date_folder = recorded_at.strftime('%Y-%m-%d')
            clip_record = ClipRecord(
                filename=filename,
                filepath="",  # Will be set after download
                camera_name=metadata['camera_name'],
                recorded_at=metadata['recorded_at'],
                date_folder=date_folder,
                download_status="pending",
                download_url=video_url,
                simplisafe_event_id=event.get('eventId') or event.get('id'),
                is_real_clip=True,
                never_delete=True
            )
            
            session.add(clip_record)
            await session.commit()
            
            print(f"📝 Queued for download: {filename}")
            
        except Exception as e:
            print(f"Error queuing video: {e}")
    
    async def _count_existing_videos(self, session: AsyncSession) -> int:
        """Count existing videos in database."""
        try:
            result = await session.execute(
                select(ClipRecord).where(ClipRecord.is_real_clip == True)
            )
            return len(result.scalars().all())
        except Exception:
            return 0
    
    async def _handle_stuck_and_failed_downloads(self, session: AsyncSession) -> Dict[str, any]:
        """Handle stuck downloads and retries for failed downloads."""
        from datetime import datetime, timedelta
        
        results = {"reset_stuck": 0, "retries_queued": 0}
        
        try:
            # Find stuck downloads (downloading status for more than 10 minutes)
            stuck_threshold = datetime.utcnow() - timedelta(minutes=10)
            stuck_result = await session.execute(
                select(ClipRecord).where(
                    ClipRecord.download_status == "downloading",
                    ClipRecord.last_download_attempt < stuck_threshold
                )
            )
            stuck_clips = stuck_result.scalars().all()
            
            for clip in stuck_clips:
                print(f"Resetting stuck download: {clip.filename}")
                clip.download_status = "pending"
                clip.retry_count += 1
                results["reset_stuck"] += 1
            
            # Find failed downloads that can be retried (max 3 retries, exponential backoff)
            failed_result = await session.execute(
                select(ClipRecord).where(
                    ClipRecord.download_status == "failed",
                    ClipRecord.retry_count < 3
                )
            )
            failed_clips = failed_result.scalars().all()
            
            for clip in failed_clips:
                # Calculate backoff time: 2^retry_count minutes
                backoff_minutes = 2 ** clip.retry_count
                retry_after = clip.last_download_attempt + timedelta(minutes=backoff_minutes) if clip.last_download_attempt else datetime.utcnow()
                
                if datetime.utcnow() >= retry_after:
                    print(f"Queuing retry {clip.retry_count + 1}/3 for: {clip.filename}")
                    clip.download_status = "pending"
                    clip.retry_count += 1
                    clip.download_error = None  # Clear previous error
                    results["retries_queued"] += 1
            
            await session.commit()
            
        except Exception as e:
            print(f"Error handling stuck/failed downloads: {e}")
        
        return results

    async def download_pending_videos(self, api, session: AsyncSession) -> Dict[str, any]:
        """Download all pending videos from the queue."""
        print("Starting download of pending videos...")
        
        # First, handle stuck and failed downloads
        retry_results = await self._handle_stuck_and_failed_downloads(session)
        if retry_results["reset_stuck"] > 0:
            print(f"Reset {retry_results['reset_stuck']} stuck downloads")
        if retry_results["retries_queued"] > 0:
            print(f"Queued {retry_results['retries_queued']} downloads for retry")
        
        results = {
            "attempted": 0,
            "successful": 0,
            "failed": 0,
            "skipped": 0,
            "errors": [],
            "retries_reset": retry_results["reset_stuck"],
            "retries_queued": retry_results["retries_queued"]
        }
        
        try:
            # Get all pending downloads
            pending_result = await session.execute(
                select(ClipRecord).where(ClipRecord.download_status == "pending")
            )
            pending_clips = pending_result.scalars().all()
            
            print(f"📋 Found {len(pending_clips)} videos to download")
            
            for clip in pending_clips:
                results["attempted"] += 1
                
                try:
                    # Update status to downloading
                    clip.download_status = "downloading"
                    clip.download_attempts += 1
                    clip.last_download_attempt = datetime.utcnow()
                    await session.commit()
                    
                    # Download the video
                    success = await self._download_single_video(api, clip, session)
                    
                    if success:
                        results["successful"] += 1
                        print(f"Downloaded: {clip.filename}")
                    else:
                        results["failed"] += 1
                        print(f"Failed: {clip.filename}")
                        
                except Exception as e:
                    results["failed"] += 1
                    error_msg = f"Error downloading {clip.filename}: {str(e)}"
                    results["errors"].append(error_msg)
                    print(f"Error: {error_msg}")
                    
                    # Update error status
                    clip.download_status = "failed"
                    clip.download_error = str(e)
                    await session.commit()
            
            print(f"Download complete: {results['successful']}/{results['attempted']} successful")
            
        except Exception as e:
            error_msg = f"Error in download process: {str(e)}"
            print(f"Error: {error_msg}")
            results["errors"].append(error_msg)
        
        return results
    
    async def _download_single_video(self, api, clip: ClipRecord, session: AsyncSession) -> bool:
        """Download a single video file."""
        try:
            if not clip.download_url:
                clip.download_error = "No download URL available"
                clip.download_status = "failed"
                await session.commit()
                return False
            
            # Determine file path using Eastern Time
            if clip.recorded_at:
                # Ensure we're using Eastern Time for folder organization
                from zoneinfo import ZoneInfo
                if clip.recorded_at.tzinfo is None:
                    # Assume UTC if no timezone info
                    et_time = clip.recorded_at.replace(tzinfo=ZoneInfo('UTC')).astimezone(ZoneInfo('America/New_York'))
                else:
                    et_time = clip.recorded_at.astimezone(ZoneInfo('America/New_York'))
                date_str = et_time.strftime('%Y-%m-%d')
            else:
                date_str = 'unknown'
                
            date_dir = self.clips_dir / date_str
            date_dir.mkdir(parents=True, exist_ok=True)
            
            filepath = date_dir / clip.filename
            
            # Skip if file already exists and has content
            if filepath.exists() and filepath.stat().st_size > 0:
                print(f"File already exists: {clip.filename}")
                clip.download_status = "completed"
                clip.filepath = str(filepath)
                clip.file_size = filepath.stat().st_size
                await session.commit()
                return True
            
            # Download the file with timeout
            headers = {"Authorization": f"Bearer {api.access_token}"}
            timeout = aiohttp.ClientTimeout(total=300)  # 5 minute timeout
            
            async with api.session.get(clip.download_url, headers=headers, timeout=timeout) as response:
                if response.status == 200:
                    print(f"Starting download: {clip.filename}")
                    # Write file
                    with open(filepath, 'wb') as f:
                        total_bytes = 0
                        async for chunk in response.content.iter_chunked(8192):
                            f.write(chunk)
                            total_bytes += len(chunk)
                        print(f"Downloaded {total_bytes} bytes to {filepath}")
                    
                    # Calculate file hash for integrity
                    file_hash = await self._calculate_file_hash(filepath)
                    
                    # Update database
                    clip.download_status = "completed"
                    clip.filepath = str(filepath)
                    clip.file_size = filepath.stat().st_size
                    clip.file_hash = file_hash
                    clip.date_folder = date_str
                    await session.commit()
                    
                    return True
                else:
                    clip.download_error = f"HTTP {response.status}"
                    clip.download_status = "failed"
                    await session.commit()
                    return False
                    
        except Exception as e:
            clip.download_error = str(e)
            clip.download_status = "failed"
            await session.commit()
            return False
    
    async def _calculate_file_hash(self, filepath: Path) -> str:
        """Calculate SHA256 hash of file for integrity checking."""
        try:
            hash_sha256 = hashlib.sha256()
            with open(filepath, 'rb') as f:
                while chunk := f.read(8192):
                    hash_sha256.update(chunk)
            return hash_sha256.hexdigest()
        except Exception:
            return ""