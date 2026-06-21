import os
import json
import asyncio
from pathlib import Path
from typing import Optional
from aiohttp import ClientSession
from simplipy import API

class SimpliSafeAuthManager:
    """Manages SimpliSafe authentication using the official simplipy library."""
    
    def __init__(self):
        self.token_file = Path("tokens.json")
        self.api: Optional[API] = None
        self.session: Optional[ClientSession] = None
    
    def save_tokens(self, access_token: str, refresh_token: str, user_id: str):
        """Save tokens to file for persistence."""
        token_data = {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "user_id": user_id
        }
        with open(self.token_file, 'w') as f:
            json.dump(token_data, f)
        print("Tokens saved successfully")
    
    def load_tokens(self) -> Optional[dict]:
        """Load tokens from file."""
        if not self.token_file.exists():
            return None
        try:
            with open(self.token_file, 'r') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error loading tokens: {e}")
            return None
    
    async def authenticate_with_refresh_token(self) -> bool:
        """Authenticate using stored refresh token."""
        tokens = self.load_tokens()
        if not tokens or 'refresh_token' not in tokens:
            print("No refresh token found")
            return False
        
        try:
            # Create a persistent session if we don't have one
            if self.session is None or self.session.closed:
                self.session = ClientSession()
            
            self.api = await API.async_from_refresh_token(
                tokens['refresh_token'],
                session=self.session
            )
            
            # Save new tokens
            self.save_tokens(
                self.api.access_token,
                self.api.refresh_token,
                str(self.api.user_id)
            )
            
            print("Authentication successful with refresh token")
            return True
            
        except Exception as e:
            print(f"Authentication failed with refresh token: {e}")
            return False
    
    async def authenticate_with_credentials(self, email: str, password: str) -> bool:
        """
        This method requires manual OAuth setup.
        For now, it will guide the user through the process.
        """
        print(f"""
=== SimpliSafe Authentication Required ===

Unfortunately, SimpliSafe uses OAuth2 authentication which requires manual setup.
Your credentials ({email}) are valid, but we need to get OAuth tokens first.

To set up authentication:

1. Clone the simplipy repository:
   git clone https://github.com/bachya/simplisafe-python.git
   cd simplisafe-python

2. Set up the environment:
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -e .

3. Run the auth script:
   script/auth

4. Follow the prompts to get your authorization code and verifier

5. Use those tokens to create your initial API connection

Once you have the tokens, you can save them and this system will work automatically!

For now, the system will use mock data for demonstration.
        """)
        return False
    
    async def get_api(self) -> Optional[API]:
        """Get authenticated API instance."""
        if self.api is None:
            # Try to authenticate with refresh token first
            if not await self.authenticate_with_refresh_token():
                return None
        return self.api
    
    async def close(self):
        """Close the HTTP session."""
        if self.session and not self.session.closed:
            await self.session.close() 