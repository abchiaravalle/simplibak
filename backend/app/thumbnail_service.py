import asyncio
import subprocess
from pathlib import Path
from typing import List, Optional
import hashlib
import json

class ThumbnailService:
    """Service for generating video thumbnails using ffmpeg."""
    
    def __init__(self, clips_dir: Path, thumbnails_dir: Path):
        self.clips_dir = clips_dir
        self.thumbnails_dir = thumbnails_dir
        # Create thumbnails directory if it doesn't exist
        self.thumbnails_dir.mkdir(parents=True, exist_ok=True)
    
    def get_thumbnail_path(self, video_filename: str) -> Path:
        """Get path for the thumbnail image for a video."""
        base_name = Path(video_filename).stem
        return self.thumbnails_dir / f"{base_name}_thumb.jpg"
    
    def get_thumbnail_url(self, video_filename: str) -> str:
        """Get URL for the thumbnail image for a video."""
        base_name = Path(video_filename).stem
        return f"/thumbnails/{base_name}_thumb.jpg"
    
    def thumbnail_exists(self, video_filename: str) -> bool:
        """Check if thumbnail exists for a video."""
        thumbnail_path = self.get_thumbnail_path(video_filename)
        return thumbnail_path.exists() and thumbnail_path.stat().st_size > 0
    
    async def get_video_duration(self, video_path: Path) -> Optional[float]:
        """Get video duration in seconds using ffprobe."""
        try:
            cmd = [
                'ffprobe', '-v', 'quiet', '-print_format', 'json',
                '-show_format', str(video_path)
            ]
            
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await process.communicate()
            
            if process.returncode == 0:
                data = json.loads(stdout.decode())
                duration = float(data['format']['duration'])
                return duration
        except Exception as e:
            print(f"Error getting video duration: {e}")
        
        return None
    
    async def generate_thumbnail(self, video_filename: str, date_folder: str) -> bool:
        """Generate a single thumbnail for a video."""
        try:
            # Check if thumbnail already exists
            if self.thumbnail_exists(video_filename):
                return True
            
            video_path = self.clips_dir / date_folder / video_filename
            if not video_path.exists():
                print(f"Video file not found: {video_path}")
                return False
            
            # Get video duration
            duration = await self.get_video_duration(video_path)
            if not duration or duration < 1:  # Need at least 1 second
                print(f"Video too short or duration unknown: {duration}")
                return False
            
            # Get thumbnail from middle of video
            timestamp = duration / 2
            
            # Generate thumbnail
            output_path = self.get_thumbnail_path(video_filename)
            
            cmd = [
                'ffmpeg', '-y',  # Overwrite existing files
                '-i', str(video_path),
                '-ss', str(timestamp),
                '-vframes', '1',
                '-q:v', '2',  # High quality
                '-vf', 'scale=320:180',  # 16:9 aspect ratio, reasonable size
                str(output_path)
            ]
            
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await process.communicate()
            
            if process.returncode != 0:
                print(f"Error generating thumbnail: {stderr.decode()}")
                return False
            
            print(f"Generated thumbnail for {video_filename}")
            return True
            
        except Exception as e:
            print(f"Error generating thumbnail for {video_filename}: {e}")
            return False
    
    async def generate_thumbnails_for_clips(self, clip_records: List) -> None:
        """Generate thumbnails for multiple clips concurrently."""
        tasks = []
        
        for clip in clip_records:
            if not self.thumbnail_exists(clip.filename):
                task = self.generate_thumbnail(clip.filename, clip.date_folder)
                tasks.append(task)
        
        if tasks:
            print(f"Generating thumbnails for {len(tasks)} clips...")
            results = await asyncio.gather(*tasks, return_exceptions=True)
            successful = sum(1 for result in results if result is True)
            print(f"Generated thumbnails for {successful}/{len(tasks)} clips")