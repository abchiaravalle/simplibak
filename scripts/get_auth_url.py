#!/usr/bin/env python3
"""
Generate a SimpliSafe Auth0 login URL + matching PKCE code_verifier.

SimpliSafe uses Auth0 OAuth2 with PKCE. The code_verifier produced here MUST be
the same one you use when exchanging the authorization code for tokens, so this
script saves it to ./verifier.txt and prints the login URL.

Usage:
    pip install simplisafe-python
    python3 scripts/get_auth_url.py

Then:
    1. Open the printed URL, log in, complete MFA.
    2. Copy the code= value from the com.simplisafe.mobile://...?code=XXXX redirect
       (the browser will show a "can't open page" error -- that's expected).
    3. Exchange it against the running backend:
         CODE='...'; VERIFIER="$(cat verifier.txt)"
         curl -X POST "http://localhost:8001/api/auth/setup-tokens?auth_code=$CODE&code_verifier=$VERIFIER"
"""
from simplipy.util.auth import (
    get_auth0_code_challenge,
    get_auth0_code_verifier,
    get_auth_url,
)


def main() -> None:
    verifier = get_auth0_code_verifier()
    challenge = get_auth0_code_challenge(verifier)
    with open("verifier.txt", "w") as fh:
        fh.write(verifier)
    print("Saved code_verifier to ./verifier.txt\n")
    print("Open this URL, log in, and complete MFA:\n")
    print(get_auth_url(challenge))


if __name__ == "__main__":
    main()
