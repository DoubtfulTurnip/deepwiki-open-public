import hmac

from fastapi import Header, HTTPException

from api.config import WIKI_AUTH_CODE, WIKI_AUTH_MODE


async def require_admin(
    x_deepwiki_auth_code: str | None = Header(default=None),
) -> None:
    """Protect administrative mutations when DeepWiki authentication is enabled."""
    if WIKI_AUTH_MODE and (
        not x_deepwiki_auth_code
        or not hmac.compare_digest(x_deepwiki_auth_code, WIKI_AUTH_CODE)
    ):
        raise HTTPException(
            status_code=401, detail="a valid DeepWiki authorization code is required"
        )
