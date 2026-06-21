import os
import asyncio
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, FileResponse
from fastapi.middleware.cors import CORSMiddleware
import re
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from pydantic import BaseModel
from .simplisafe_auth import SimpliSafeAuthManager
from .database import init_database, get_db, ClipRecord
from .clip_service import ClipService
from .video_discovery import VideoDiscoveryService
from .thumbnail_service import ThumbnailService
from typing import Optional, List
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Depends
import logging
from collections import deque
from zoneinfo import ZoneInfo

load_dotenv()

app = FastAPI()

# Allow CORS for the frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SIMPLISAFE_EMAIL = os.getenv("SIMPLISAFE_EMAIL")
SIMPLISAFE_PASSWORD = os.getenv("SIMPLISAFE_PASSWORD")
CLIPS_DIR = Path("clips")
THUMBNAILS_DIR = Path("thumbnails")

# Initialize services
video_discovery = VideoDiscoveryService(CLIPS_DIR)
thumbnail_service = ThumbnailService(CLIPS_DIR, THUMBNAILS_DIR)

class Clip(BaseModel):
    filename: str
    path: str
    date: str
    camera_name: str
    recorded_at: str  # ISO format with timezone
    recorded_at_et: str  # Human-readable Eastern Time
    file_size: int
    event_type: Optional[str] = None
    is_real_clip: bool = True
    is_favorite: bool = False
    thumbnail_url: Optional[str] = None

class CalendarDay(BaseModel):
    date: str
    clip_count: int
    camera_count: int
    has_clips: bool

class PaginatedClipsResponse(BaseModel):
    clips: list[Clip]
    total: int
    page: int
    per_page: int
    total_pages: int
    has_next: bool
    has_prev: bool

class DayPaginatedClipsResponse(BaseModel):
    clips: list[Clip]
    current_date: str
    total_clips: int
    available_dates: list[str]
    has_next_day: bool
    has_prev_day: bool
    next_date: Optional[str] = None
    prev_date: Optional[str] = None

class CalendarResponse(BaseModel):
    year: int
    month: int
    days: dict[str, CalendarDay]

# In-memory log storage for the app
app_logs = deque(maxlen=1000)  # Keep last 1000 log entries

class AppLogHandler(logging.Handler):
    def emit(self, record):
        log_entry = {
            "timestamp": datetime.now(ZoneInfo('America/New_York')).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "module": record.name
        }
        app_logs.append(log_entry)

# Set up logging
logging.basicConfig(level=logging.INFO)
app_log_handler = AppLogHandler()
app_logger = logging.getLogger("simplisafe_app")
app_logger.addHandler(app_log_handler)
app_logger.setLevel(logging.INFO)

auth_manager = SimpliSafeAuthManager()

async def get_simplisafe_client():
    """Initializes and returns a SimpliSafe client."""
    # Try to get API from existing tokens first
    api = await auth_manager.get_api()
    if api:
        return api
    
    # If no tokens, try to authenticate with credentials
    if SIMPLISAFE_EMAIL and SIMPLISAFE_PASSWORD:
        if await auth_manager.authenticate_with_credentials(SIMPLISAFE_EMAIL, SIMPLISAFE_PASSWORD):
            return await auth_manager.get_api()
    
    print("SimpliSafe authentication not available - using mock mode")
    return None

async def download_clips():
    """Comprehensive clip discovery and download from SimpliSafe."""
    print("Starting comprehensive clip discovery and download...")
    app_logger.info("Starting comprehensive clip discovery and download...")
    try:
        api = await get_simplisafe_client()
        if api is None:
            print("SimpliSafe API not available - skipping download")
            app_logger.warning("SimpliSafe API not available - skipping download")
            return
        
        # Get database session
        async for db in get_db():
            try:
                # Phase 1: Discover all available videos
                print("📡 Phase 1: Discovering all available videos...")
                app_logger.info("📡 Phase 1: Discovering all available videos...")
                discovery_results = await video_discovery.discover_all_available_videos(api, db)
                
                print(f"🔍 Discovery Results:")
                print(f"   Total videos found: {discovery_results['total_found']}")
                print(f"   🆕 New videos: {discovery_results['new_videos']}")
                print(f"   Existing videos: {discovery_results['existing_videos']}")
                print(f"   Cameras found: {len(discovery_results['cameras_found'])}")
                print(f"   🔧 Methods used: {', '.join(discovery_results['methods_used'])}")
                
                app_logger.info(f"Discovery: {discovery_results['total_found']} total, {discovery_results['new_videos']} new, {discovery_results['existing_videos']} existing")
                
                if discovery_results['errors']:
                    print(f"   Errors: {len(discovery_results['errors'])}")
                    app_logger.warning(f"Discovery errors: {len(discovery_results['errors'])}")
                    for error in discovery_results['errors'][:3]:  # Show first 3 errors
                        print(f"      - {error}")
                        app_logger.error(f"Discovery error: {error}")
                
                # Phase 2: Download pending videos
                # Check for pending downloads regardless of discovery results
                from sqlalchemy import select
                pending_count_result = await db.execute(
                    select(ClipRecord).where(ClipRecord.download_status == "pending")
                )
                pending_clips = pending_count_result.scalars().all()
                pending_count = len(pending_clips)
                
                if pending_count > 0:
                    print(f"Phase 2: Downloading {pending_count} pending videos...")
                    app_logger.info(f"Phase 2: Downloading {pending_count} pending videos...")
                    download_results = await video_discovery.download_pending_videos(api, db)
                    
                    print(f"Download Results:")
                    print(f"   Successful: {download_results['successful']}")
                    print(f"   Failed: {download_results['failed']}")
                    print(f"   Skipped: {download_results['skipped']}")
                    
                    if download_results['errors']:
                        print(f"   Download errors: {len(download_results['errors'])}")
                        for error in download_results['errors'][:3]:
                            print(f"      - {error}")
                else:
                    print("No pending videos to download")
                
                # No mock clips - only work with real SimpliSafe videos
                
                print("Clip discovery and download complete!")
                
            except Exception as e:
                print(f"Error in database operations: {e}")
                app_logger.error(f"Error in database operations: {e}")
            finally:
                break  # Exit the async generator
                
    except Exception as e:
        print(f"Error in download_clips: {e}")
        app_logger.error(f"Error in download_clips: {e}")

# Mock clip creation removed - only working with real SimpliSafe videos

async def get_recent_events(api, system):
    """Get recent events from SimpliSafe system."""
    try:
        # Try to access events - this may not be directly available in simplipy
        # We'll need to make direct API calls
        headers = {
            "Authorization": f"Bearer {api.access_token}",
            "Content-Type": "application/json"
        }
        
        # Try the events endpoint from the unofficial API docs
        events_url = f"https://api.simplisafe.com/v1/ss3/subscriptions/{system.system_id}/events"
        
        async with api.session.get(events_url, headers=headers) as response:
            if response.status == 200:
                data = await response.json()
                return data.get('events', [])
            else:
                print(f"Events API returned status {response.status}")
                return []
                
    except Exception as e:
        print(f"Error fetching events: {e}")
        return []

async def process_event_for_clips(event, system):
    """Process an event to extract and download clips."""
    try:
        # Check if this event has video data
        if 'video' in event and event['video']:
            print(f"Found video event: {event.get('eventType', 'unknown')}")
            
            for video_id, video_data in event['video'].items():
                if '_links' in video_data and 'download/mp4' in video_data['_links']:
                    clip_url = video_data['_links']['download/mp4']['href']
                    camera_name = video_data.get('cameraName', video_id)
                    timestamp = video_data.get('timestamp', int(datetime.now().timestamp()))
                    
                    print(f"Found clip URL for camera {camera_name}")
                    await download_video_clip(clip_url, camera_name, timestamp, system)
                    
    except Exception as e:
        print(f"Error processing event for clips: {e}")

async def download_video_clip(clip_url, camera_name, timestamp, system):
    """Download a video clip from SimpliSafe."""
    try:
        api = await get_simplisafe_client()
        if not api:
            return
            
        # Create filename based on timestamp and camera
        dt = datetime.fromtimestamp(timestamp)
        date_str = dt.strftime('%Y-%m-%d')
        time_str = dt.strftime('%H%M%S')
        
        # Clean camera name for filename
        clean_camera_name = "".join(c for c in camera_name if c.isalnum() or c in (' ', '-', '_')).rstrip()
        clean_camera_name = clean_camera_name.replace(' ', '_')
        
        filename = f"{dt.strftime('%Y%m%d')}_{time_str}_{clean_camera_name}.mp4"
        
        # Create date directory
        date_dir = CLIPS_DIR / date_str
        date_dir.mkdir(parents=True, exist_ok=True)
        filepath = date_dir / filename
        
        # Skip if file already exists
        if filepath.exists():
            print(f"Clip already exists: {filename}")
            return
            
        print(f"Downloading clip: {filename}")
        
        # Download the video file
        headers = {
            "Authorization": f"Bearer {api.access_token}",
        }
        
        async with api.session.get(clip_url, headers=headers) as response:
            if response.status == 200:
                with open(filepath, 'wb') as f:
                    async for chunk in response.content.iter_chunked(8192):
                        f.write(chunk)
                print(f"Successfully downloaded: {filename}")
                
                # Add to database
                try:
                    async for db in get_db():
                        await ClipService.add_or_update_clip(db, filepath, date_str)
                        break
                except Exception as db_error:
                    print(f"Error adding clip to database: {db_error}")
                    
            else:
                print(f"Failed to download clip: HTTP {response.status}")
                
    except Exception as e:
        print(f"Error downloading video clip: {e}")

async def start_websocket_monitoring():
    """Start websocket monitoring for real-time clip events."""
    try:
        api = await get_simplisafe_client()
        if not api:
            print("Cannot start websocket monitoring - no API connection")
            return
            
        # Initialize websocket if available
        if hasattr(api, 'websocket') and api.websocket:
            print("Starting websocket monitoring for real-time events...")
            
            # Set up event handlers using the correct simplipy API
            async def on_connect():
                print("Websocket connected")
            
            async def on_disconnect():
                print("Websocket disconnected")
                
            async def on_event(event):
                await handle_websocket_event(event)
            
            # Register callbacks
            api.websocket.add_connect_callback(on_connect)
            api.websocket.add_disconnect_callback(on_disconnect)
            api.websocket.add_event_callback(on_event)
            
            # Connect to websocket
            await api.websocket.async_connect()
            print("Websocket connected successfully")
        else:
            print("Websocket not available in current API instance")
            
    except Exception as e:
        print(f"Error starting websocket monitoring: {e}")

async def handle_websocket_event(event):
    """Handle incoming websocket events for clips."""
    try:
        # Check if this event contains media URLs (clips)
        if hasattr(event, 'media_urls') and event.media_urls:
            clip_url = event.media_urls.get('clip_url')
            if clip_url:
                print(f"New clip detected from websocket event!")
                
                # Extract event details
                camera_name = getattr(event, 'sensor_name', 'unknown_camera')
                timestamp = getattr(event, 'timestamp', int(datetime.now().timestamp()))
                
                # Download the clip
                await download_video_clip(clip_url, camera_name, timestamp, None)
                
    except Exception as e:
        print(f"Error handling websocket event: {e}")

@app.on_event("startup")
async def startup_event():
    """Initial download and scheduler setup."""
    # Initialize database
    await init_database()
    print("Database initialized")
    
    if not SIMPLISAFE_EMAIL or not SIMPLISAFE_PASSWORD:
        print("SimpliSafe credentials not found in .env file.")
        return

    CLIPS_DIR.mkdir(exist_ok=True)
    
    # Sync existing clips to database
    async for db in get_db():
        await ClipService.sync_filesystem_to_db(db, CLIPS_DIR)
        break
    
    # Run once on startup
    asyncio.create_task(download_clips())

    # Schedule to run every 2 minutes
    scheduler = AsyncIOScheduler()
    scheduler.add_job(download_clips, 'interval', minutes=2)
    scheduler.start()

    # Start websocket monitoring for real-time clip events
    asyncio.create_task(start_websocket_monitoring())

@app.get("/api/clips", response_model=PaginatedClipsResponse)
async def get_clips(
    page: int = 1,
    per_page: int = 100,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    camera: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    """Returns a list of clips with optional filtering."""
    from datetime import datetime
    
    # Parse date strings if provided
    start_date_obj = None
    end_date_obj = None
    
    if start_date:
        try:
            start_date_obj = datetime.strptime(start_date, '%Y-%m-%d').date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid start_date format. Use YYYY-MM-DD")
    
    if end_date:
        try:
            end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid end_date format. Use YYYY-MM-DD")
    
    # Validate pagination parameters
    if page < 1:
        raise HTTPException(status_code=400, detail="Page must be >= 1")
    if per_page < 1 or per_page > 1000:
        raise HTTPException(status_code=400, detail="Per page must be between 1 and 1000")
    
    # Get clips from database with pagination
    clip_records, total = await ClipService.get_clips_paginated(
        db, page, per_page, start_date_obj, end_date_obj, camera
    )
    
    # Generate thumbnails for clips that don't have them (async, non-blocking)
    asyncio.create_task(thumbnail_service.generate_thumbnails_for_clips(clip_records))
    
    # Calculate pagination metadata
    total_pages = (total + per_page - 1) // per_page  # Ceiling division
    has_next = page < total_pages
    has_prev = page > 1
    
    # Convert to API response format
    clips = []
    for record in clip_records:
        # Ensure timezone-aware datetime
        recorded_at_dt = record.recorded_at
        if recorded_at_dt and recorded_at_dt.tzinfo is None:
            # Assume Eastern Time if no timezone info
            et_tz = ZoneInfo('America/New_York')
            recorded_at_dt = recorded_at_dt.replace(tzinfo=et_tz)
        elif recorded_at_dt and recorded_at_dt.tzinfo:
            # Convert to Eastern Time
            et_tz = ZoneInfo('America/New_York')
            recorded_at_dt = recorded_at_dt.astimezone(et_tz)
        
        # Format for display
        recorded_at_iso = recorded_at_dt.isoformat() if recorded_at_dt else ""
        recorded_at_et = recorded_at_dt.strftime('%b %d, %I:%M %p ET') if recorded_at_dt else ""
        
        # Get thumbnail URL (it may not exist yet, but will be generated)
        thumbnail_url = thumbnail_service.get_thumbnail_url(record.filename) if thumbnail_service.thumbnail_exists(record.filename) else None
        
        clips.append(Clip(
            filename=record.filename,
            path=f"/clips/{record.date_folder}/{record.filename}",
            date=record.date_folder,
            camera_name=record.camera_name,
            recorded_at=recorded_at_iso,
            recorded_at_et=recorded_at_et,
            file_size=record.file_size or 0,
            event_type=record.event_type,
            is_real_clip=record.is_real_clip,
            is_favorite=record.is_favorite or False,
            thumbnail_url=thumbnail_url
        ))
    
    return PaginatedClipsResponse(
        clips=clips,
        total=total,
        page=page,
        per_page=per_page,
        total_pages=total_pages,
        has_next=has_next,
        has_prev=has_prev
    )

@app.get("/thumbnails/{filename}")
async def get_thumbnail_file(filename: str):
    """Serves thumbnail image files."""
    filepath = THUMBNAILS_DIR / filename
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="Thumbnail not found")
    
    return FileResponse(filepath, media_type="image/jpeg")

@app.get("/clips/{date}/{filename}")
async def get_clip_file(date: str, filename: str, request: Request):
    """Serves a specific clip file with range request support for iOS Safari."""
    filepath = CLIPS_DIR / date / filename
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="Clip not found")
    
    # Get file stats
    file_size = filepath.stat().st_size
    
    # Handle range requests for video streaming (required for iOS Safari)
    range_header = request.headers.get('range')
    
    if range_header:
        # Parse range header
        range_match = re.match(r'bytes=(\d+)-(\d*)', range_header)
        if range_match:
            start = int(range_match.group(1))
            end = int(range_match.group(2)) if range_match.group(2) else file_size - 1
            end = min(end, file_size - 1)
            
            # Read the requested range
            with open(filepath, 'rb') as f:
                f.seek(start)
                data = f.read(end - start + 1)
            
            headers = {
                'Content-Range': f'bytes {start}-{end}/{file_size}',
                'Accept-Ranges': 'bytes',
                'Content-Length': str(len(data)),
                'Content-Type': 'video/mp4',
                'Cache-Control': 'no-cache'
            }
            
            return Response(data, status_code=206, headers=headers)
    
    # Serve full file with proper headers for iOS
    headers = {
        'Accept-Ranges': 'bytes',
        'Content-Type': 'video/mp4',
        'Content-Length': str(file_size),
        'Cache-Control': 'no-cache'
    }
    
    from fastapi.responses import FileResponse
    return FileResponse(
        filepath, 
        headers=headers,
        media_type='video/mp4'
    )

@app.post("/api/test/create-sample-clip")
async def create_sample_clip():
    """Creates a sample clip for testing purposes."""
    from datetime import datetime
    import os
    
    # Create test directory
    test_date = datetime.now().strftime('%Y-%m-%d')
    test_dir = CLIPS_DIR / test_date
    test_dir.mkdir(parents=True, exist_ok=True)
    
    # Create a simple test video file (just a text file for now)
    test_filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_test_camera.mp4"
    test_filepath = test_dir / test_filename
    
    # Create a simple test file
    with open(test_filepath, 'w') as f:
        f.write("This is a test video file for demonstration purposes.")
    
    return {"message": "Sample clip created", "filename": test_filename, "date": test_date}

@app.post("/api/test/trigger-simplisafe-download")
async def trigger_simplisafe_download():
    """Manually triggers SimpliSafe clip download for testing."""
    try:
        await download_clips()
        return {"message": "SimpliSafe download triggered successfully"}
    except Exception as e:
        return {"error": f"Download failed: {str(e)}"}

@app.post("/api/clips/download-all")
async def download_all_clips():
    """Download all available clips from SimpliSafe (historical and recent)."""
    try:
        api = await get_simplisafe_client()
        if not api:
            return {"error": "SimpliSafe API not available"}
        
        systems = await api.async_get_systems()
        if not systems:
            return {"error": "No systems found"}
        
        total_downloaded = 0
        results = []
        
        for system_id, system in systems.items():
            print(f"Downloading clips for system: {system.serial}")
            
            # Try multiple approaches to get clips
            system_downloads = 0
            
            # 1. Check recent events
            try:
                events = await get_recent_events(api, system)
                for event in events:
                    await process_event_for_clips(event, system)
                    if 'video' in event and event['video']:
                        system_downloads += len(event['video'])
            except Exception as e:
                print(f"Error with events approach: {e}")
            
            # 2. Try alternative API endpoints for clips
            try:
                clips_downloaded = await try_alternative_clip_endpoints(api, system)
                system_downloads += clips_downloaded
            except Exception as e:
                print(f"Error with alternative endpoints: {e}")
            
            total_downloaded += system_downloads
            results.append({
                "system": system.serial,
                "clips_downloaded": system_downloads
            })
        
        return {
            "message": f"Download completed",
            "total_clips_downloaded": total_downloaded,
            "systems": results
        }
        
    except Exception as e:
        return {"error": f"Download failed: {str(e)}"}

async def try_alternative_clip_endpoints(api, system):
    """Try alternative API endpoints to find clips."""
    clips_found = 0
    
    try:
        headers = {
            "Authorization": f"Bearer {api.access_token}",
            "Content-Type": "application/json"
        }
        
        # Try different potential endpoints
        potential_endpoints = [
            f"https://api.simplisafe.com/v1/ss3/subscriptions/{system.system_id}/recordings",
            f"https://api.simplisafe.com/v1/ss3/subscriptions/{system.system_id}/media",
            f"https://api.simplisafe.com/v1/ss3/subscriptions/{system.system_id}/clips",
            f"https://api.simplisafe.com/v1/subscriptions/{system.system_id}/events",
        ]
        
        for endpoint in potential_endpoints:
            try:
                print(f"Trying endpoint: {endpoint}")
                async with api.session.get(endpoint, headers=headers) as response:
                    if response.status == 200:
                        data = await response.json()
                        print(f"Success! Found data at {endpoint}")
                        print(f"Response keys: {list(data.keys()) if isinstance(data, dict) else 'Not a dict'}")
                        
                        # Process any clips found
                        clips_found += await process_api_response_for_clips(data, system)
                        
                    elif response.status == 404:
                        print(f"Endpoint not found: {endpoint}")
                    else:
                        print(f"Endpoint returned {response.status}: {endpoint}")
                        
            except Exception as e:
                print(f"Error trying endpoint {endpoint}: {e}")
                
    except Exception as e:
        print(f"Error in alternative endpoints: {e}")
    
    return clips_found

async def process_api_response_for_clips(data, system):
    """Process API response data to extract and download clips."""
    clips_processed = 0
    
    try:
        print(f"Processing API response with keys: {list(data.keys()) if isinstance(data, dict) else 'Not a dict'}")
        
        # Handle different response formats
        if isinstance(data, dict):
            # Look for common clip data structures
            for key in ['recordings', 'clips', 'media', 'events', 'data']:
                if key in data and isinstance(data[key], list):
                    print(f"Found {len(data[key])} items in '{key}' array")
                    for i, item in enumerate(data[key]):
                        print(f"Processing item {i+1}: {list(item.keys()) if isinstance(item, dict) else type(item)}")
                        if await process_single_clip_item(item, system):
                            clips_processed += 1
                            
        elif isinstance(data, list):
            # Direct list of items
            print(f"Processing direct list with {len(data)} items")
            for item in data:
                if await process_single_clip_item(item, system):
                    clips_processed += 1
                    
    except Exception as e:
        print(f"Error processing API response: {e}")
    
    return clips_processed

async def process_single_clip_item(item, system):
    """Process a single item that might contain clip data."""
    try:
        if not isinstance(item, dict):
            return False
            
        # Check if this event has video data (SimpliSafe format)
        if 'video' in item and item['video']:
            print(f"Found event with video data: {item.get('eventType', 'unknown')} from {item.get('sensorName', 'unknown')}")
            
            # Process each video in the event
            for video_id, video_data in item['video'].items():
                if isinstance(video_data, dict) and '_links' in video_data:
                    links = video_data['_links']
                    if 'download/mp4' in links:
                        clip_url = links['download/mp4'].get('href')
                        camera_name = video_data.get('cameraName', item.get('sensorName', 'unknown'))
                        timestamp = video_data.get('timestamp', item.get('eventTimestamp', int(datetime.now().timestamp())))
                        
                        print(f"Found clip URL for camera {camera_name}: {clip_url}")
                        await download_video_clip(clip_url, camera_name, timestamp, system)
                        return True
        
        # Also check for other possible clip structures
        clip_url = None
        camera_name = "unknown"
        timestamp = int(datetime.now().timestamp())
        
        # Check different possible structures
        if '_links' in item:
            links = item['_links']
            if 'download/mp4' in links:
                clip_url = links['download/mp4'].get('href')
            elif 'video' in links:
                clip_url = links['video'].get('href')
                
        elif 'url' in item:
            clip_url = item['url']
        elif 'video_url' in item:
            clip_url = item['video_url']
        elif 'media_url' in item:
            clip_url = item['media_url']
            
        # Extract metadata
        if 'cameraName' in item:
            camera_name = item['cameraName']
        elif 'camera_name' in item:
            camera_name = item['camera_name']
        elif 'sensorName' in item:
            camera_name = item['sensorName']
        elif 'name' in item:
            camera_name = item['name']
            
        if 'timestamp' in item:
            timestamp = item['timestamp']
        elif 'eventTimestamp' in item:
            timestamp = item['eventTimestamp']
        elif 'created_at' in item:
            # Handle different timestamp formats
            created_at = item['created_at']
            if isinstance(created_at, str):
                from dateutil import parser
                timestamp = int(parser.parse(created_at).timestamp())
            else:
                timestamp = created_at
                
        if clip_url:
            print(f"Found clip URL in API response: {camera_name}")
            await download_video_clip(clip_url, camera_name, timestamp, system)
            return True
            
    except Exception as e:
        print(f"Error processing clip item: {e}")
        
    return False

@app.post("/api/auth/setup-tokens")
async def setup_tokens(auth_code: str, code_verifier: str):
    """Set up initial OAuth tokens using authorization code and verifier."""
    try:
        from aiohttp import ClientSession
        from simplipy import API
        
        async with ClientSession() as session:
            api = await API.async_from_auth(
                auth_code,
                code_verifier,
                session=session
            )
            
            # Save tokens for future use
            auth_manager.save_tokens(
                api.access_token,
                api.refresh_token,
                str(api.user_id)
            )
            
            return {
                "message": "Tokens saved successfully!",
                "user_id": str(api.user_id)
            }
            
    except Exception as e:
        return {"error": f"Token setup failed: {str(e)}"}

@app.get("/api/auth/status")
async def auth_status():
    """Check authentication status."""
    tokens = auth_manager.load_tokens()
    if tokens:
        return {
            "authenticated": True,
            "user_id": tokens.get("user_id"),
            "has_refresh_token": bool(tokens.get("refresh_token"))
        }
    else:
        return {
            "authenticated": False,
            "setup_required": True
        }

@app.get("/api/calendar/{year}/{month}")
async def get_calendar_data(
    year: int, 
    month: int, 
    db: AsyncSession = Depends(get_db)
):
    """Get calendar data with clip counts for a specific month."""
    if not (1 <= month <= 12):
        raise HTTPException(status_code=400, detail="Month must be between 1 and 12")
    
    if not (2020 <= year <= 2030):
        raise HTTPException(status_code=400, detail="Year must be between 2020 and 2030")
    
    calendar_data = await ClipService.get_calendar_data(db, year, month)
    
    # Convert to CalendarDay objects
    days = {}
    for date_str, data in calendar_data.items():
        days[date_str] = CalendarDay(
            date=date_str,
            clip_count=data['clip_count'],
            camera_count=data['camera_count'],
            has_clips=data['has_clips']
        )
    
    return CalendarResponse(
        year=year,
        month=month,
        days=days
    )

@app.get("/api/clips/by-day", response_model=DayPaginatedClipsResponse)
async def get_clips_by_day(
    date: Optional[str] = None,
    page: int = 1,
    per_page: int = 20,
    db: AsyncSession = Depends(get_db)
):
    """Get clips for a specific day with day-based pagination."""
    from datetime import datetime
    
    # Get all available dates
    available_dates = await ClipService.get_available_dates(db)
    
    if not available_dates:
        return DayPaginatedClipsResponse(
            clips=[],
            current_date="",
            total_clips=0,
            available_dates=[],
            has_next_day=False,
            has_prev_day=False
        )
    
    # If no date specified, use the most recent date
    if not date:
        current_date = available_dates[0]  # Most recent date (sorted desc)
    else:
        try:
            # Validate date format
            datetime.strptime(date, '%Y-%m-%d')
            current_date = date
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
    
    # Get clips for the current date with pagination
    target_date = datetime.strptime(current_date, '%Y-%m-%d').date()
    clip_records, total_clips_in_day = await ClipService.get_clips_by_date_paginated(db, target_date, page, per_page)
    
    # Generate thumbnails for clips that don't have them
    asyncio.create_task(thumbnail_service.generate_thumbnails_for_clips(clip_records))
    
    clips = []
    for record in clip_records:
        # Ensure timezone-aware datetime
        recorded_at_dt = record.recorded_at
        if recorded_at_dt and recorded_at_dt.tzinfo is None:
            # Assume Eastern Time if no timezone info
            et_tz = ZoneInfo('America/New_York')
            recorded_at_dt = recorded_at_dt.replace(tzinfo=et_tz)
        elif recorded_at_dt and recorded_at_dt.tzinfo:
            # Convert to Eastern Time
            et_tz = ZoneInfo('America/New_York')
            recorded_at_dt = recorded_at_dt.astimezone(et_tz)
        
        # Format for display
        recorded_at_iso = recorded_at_dt.isoformat() if recorded_at_dt else ""
        recorded_at_et = recorded_at_dt.strftime('%b %d, %I:%M %p ET') if recorded_at_dt else ""
        
        # Get thumbnail URL (it may not exist yet, but will be generated)
        thumbnail_url = thumbnail_service.get_thumbnail_url(record.filename) if thumbnail_service.thumbnail_exists(record.filename) else None
        
        clips.append(Clip(
            filename=record.filename,
            path=f"/clips/{record.date_folder}/{record.filename}",
            date=record.date_folder,
            camera_name=record.camera_name,
            recorded_at=recorded_at_iso,
            recorded_at_et=recorded_at_et,
            file_size=record.file_size or 0,
            event_type=record.event_type,
            is_real_clip=record.is_real_clip,
            is_favorite=record.is_favorite or False,
            thumbnail_url=thumbnail_url
        ))
    
    # Determine navigation
    current_index = available_dates.index(current_date) if current_date in available_dates else -1
    has_prev_day = current_index > 0
    has_next_day = current_index < len(available_dates) - 1 and current_index >= 0
    prev_date = available_dates[current_index - 1] if has_prev_day else None
    next_date = available_dates[current_index + 1] if has_next_day else None
    
    return DayPaginatedClipsResponse(
        clips=clips,
        current_date=current_date,
        total_clips=total_clips_in_day,
        available_dates=available_dates,
        has_next_day=has_next_day,
        has_prev_day=has_prev_day,
        next_date=next_date,
        prev_date=prev_date
    )

@app.get("/api/clips/date/{date}")
async def get_clips_by_date(
    date: str,
    db: AsyncSession = Depends(get_db)
):
    """Get all clips for a specific date."""
    from datetime import datetime
    
    try:
        target_date = datetime.strptime(date, '%Y-%m-%d').date()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
    
    clip_records = await ClipService.get_clips_by_date(db, target_date)
    
    clips = []
    for record in clip_records:
        # Ensure timezone-aware datetime
        recorded_at_dt = record.recorded_at
        if recorded_at_dt and recorded_at_dt.tzinfo is None:
            # Assume Eastern Time if no timezone info
            et_tz = ZoneInfo('America/New_York')
            recorded_at_dt = recorded_at_dt.replace(tzinfo=et_tz)
        elif recorded_at_dt and recorded_at_dt.tzinfo:
            # Convert to Eastern Time
            et_tz = ZoneInfo('America/New_York')
            recorded_at_dt = recorded_at_dt.astimezone(et_tz)
        
        # Format for display
        recorded_at_iso = recorded_at_dt.isoformat() if recorded_at_dt else ""
        recorded_at_et = recorded_at_dt.strftime('%b %d, %I:%M %p ET') if recorded_at_dt else ""
        
        clips.append(Clip(
            filename=record.filename,
            path=f"/clips/{record.date_folder}/{record.filename}",
            date=record.date_folder,
            camera_name=record.camera_name,
            recorded_at=recorded_at_iso,
            recorded_at_et=recorded_at_et,
            file_size=record.file_size or 0,
            event_type=record.event_type,
            is_real_clip=record.is_real_clip,
            is_favorite=record.is_favorite or False
        ))
    
    return clips

@app.get("/api/cameras")
async def get_cameras(db: AsyncSession = Depends(get_db)):
    """Get list of all cameras."""
    cameras = await ClipService.get_camera_list(db)
    return {"cameras": cameras}

@app.post("/api/sync-clips")
async def sync_clips(db: AsyncSession = Depends(get_db)):
    """Manually sync filesystem clips to database."""
    synced_count = await ClipService.sync_filesystem_to_db(db, CLIPS_DIR)
    return {"message": f"Synced {synced_count} clips to database"}

@app.post("/api/discover-videos")
async def discover_videos(db: AsyncSession = Depends(get_db)):
    """Comprehensive video discovery from SimpliSafe API."""
    try:
        api = await get_simplisafe_client()
        if not api:
            raise HTTPException(status_code=503, detail="SimpliSafe API not available")
        
        discovery_results = await video_discovery.discover_all_available_videos(api, db)
        return {
            "success": True,
            "discovery_results": discovery_results,
            "message": f"Found {discovery_results['total_found']} videos, {discovery_results['new_videos']} new"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Discovery failed: {str(e)}")

@app.post("/api/download-pending")
async def download_pending(db: AsyncSession = Depends(get_db)):
    """Download all pending videos."""
    try:
        api = await get_simplisafe_client()
        if not api:
            raise HTTPException(status_code=503, detail="SimpliSafe API not available")
        
        download_results = await video_discovery.download_pending_videos(api, db)
        return {
            "success": True,
            "download_results": download_results,
            "message": f"Downloaded {download_results['successful']}/{download_results['attempted']} videos"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Download failed: {str(e)}")

@app.get("/api/download-status")
async def get_download_status(db: AsyncSession = Depends(get_db)):
    """Get download status statistics."""
    try:
        from sqlalchemy import func, select
        
        # Count by status
        status_query = select(
            ClipRecord.download_status,
            func.count(ClipRecord.id).label('count')
        ).group_by(ClipRecord.download_status)
        
        result = await db.execute(status_query)
        status_counts = {row.download_status: row.count for row in result}
        
        # Get failed downloads with errors
        failed_query = select(ClipRecord).where(
            ClipRecord.download_status == "failed"
        ).limit(10)
        
        failed_result = await db.execute(failed_query)
        failed_clips = []
        for clip in failed_result.scalars():
            failed_clips.append({
                "filename": clip.filename,
                "error": clip.download_error,
                "attempts": clip.download_attempts,
                "last_attempt": clip.last_download_attempt.isoformat() if clip.last_download_attempt else None
            })
        
        return {
            "status_counts": status_counts,
            "failed_clips": failed_clips,
            "total_clips": sum(status_counts.values()),
            "never_delete_policy": True
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Status check failed: {str(e)}")

@app.post("/api/retry-failed")
async def retry_failed_downloads(db: AsyncSession = Depends(get_db)):
    """Retry failed downloads."""
    try:
        api = await get_simplisafe_client()
        if not api:
            raise HTTPException(status_code=503, detail="SimpliSafe API not available")
        
        # Reset failed downloads to pending
        from sqlalchemy import update, select
        
        await db.execute(
            update(ClipRecord)
            .where(ClipRecord.download_status == "failed")
            .values(download_status="pending", download_error=None)
        )
        await db.commit()
        
        # Download pending videos
        download_results = await video_discovery.download_pending_videos(api, db)
        
        return {
            "success": True,
            "message": f"Retried failed downloads: {download_results['successful']} successful",
            "download_results": download_results
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Retry failed: {str(e)}")

@app.get("/api/logs")
async def get_logs(limit: int = 100):
    """Get recent application logs."""
    app_logger.info("Logs endpoint accessed")
    recent_logs = list(app_logs)[-limit:] if len(app_logs) > limit else list(app_logs)
    return {"logs": recent_logs, "total_count": len(app_logs)}

@app.post("/api/clips/{filename}/favorite")
async def toggle_favorite(filename: str, db: AsyncSession = Depends(get_db)):
    """Toggle favorite status for a clip."""
    try:
        from sqlalchemy import select
        stmt = select(ClipRecord).where(ClipRecord.filename == filename)
        result = await db.execute(stmt)
        clip = result.scalar_one_or_none()
        
        if not clip:
            raise HTTPException(status_code=404, detail="Clip not found")
        
        # Toggle favorite status
        clip.is_favorite = not (clip.is_favorite or False)
        await db.commit()
        
        app_logger.info(f"Toggled favorite for {filename}: {clip.is_favorite}")
        
        return {
            "filename": filename,
            "is_favorite": clip.is_favorite,
            "message": f"Clip {'favorited' if clip.is_favorite else 'unfavorited'}"
        }
        
    except Exception as e:
        app_logger.error(f"Error toggling favorite for {filename}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to toggle favorite: {str(e)}")

@app.get("/clips/{date}/{filename}/download")
async def download_clip_file(date: str, filename: str):
    """Download a specific clip file."""
    filepath = CLIPS_DIR / date / filename
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="Clip not found")
    
    app_logger.info(f"Clip download requested: {filename}")
    
    # Return file for download
    from fastapi.responses import FileResponse
    return FileResponse(
        path=str(filepath),
        filename=filename,
        media_type='video/mp4'
    )

@app.get("/api/archive-stats")
async def get_archive_stats(db: AsyncSession = Depends(get_db)):
    """Get comprehensive archive statistics."""
    try:
        from sqlalchemy import func, distinct, select
        
        # Basic stats
        total_clips = await db.execute(select(func.count(ClipRecord.id)))
        total_count = total_clips.scalar()
        
        real_clips = await db.execute(
            select(func.count(ClipRecord.id)).where(ClipRecord.is_real_clip == True)
        )
        real_count = real_clips.scalar()
        
        # Size stats
        total_size = await db.execute(
            select(func.sum(ClipRecord.file_size)).where(ClipRecord.file_size.isnot(None))
        )
        total_bytes = total_size.scalar() or 0
        
        # Date range
        date_range = await db.execute(
            select(
                func.min(ClipRecord.recorded_at),
                func.max(ClipRecord.recorded_at)
            ).where(ClipRecord.recorded_at.isnot(None))
        )
        min_date, max_date = date_range.first()
        
        # Camera stats
        camera_stats = await db.execute(
            select(
                ClipRecord.camera_name,
                func.count(ClipRecord.id).label('clip_count'),
                func.sum(ClipRecord.file_size).label('total_size')
            ).group_by(ClipRecord.camera_name)
        )
        
        cameras = []
        for row in camera_stats:
            cameras.append({
                "name": row.camera_name,
                "clip_count": row.clip_count,
                "total_size_mb": round((row.total_size or 0) / 1024 / 1024, 2)
            })
        
        return {
            "total_clips": total_count,
            "real_clips": real_count,
            "mock_clips": total_count - real_count,
            "total_size_gb": round(total_bytes / 1024 / 1024 / 1024, 2),
            "date_range": {
                "earliest": min_date.isoformat() if min_date else None,
                "latest": max_date.isoformat() if max_date else None
            },
            "cameras": cameras,
            "never_delete_policy": True,
            "archive_protected": True
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Stats failed: {str(e)}")
