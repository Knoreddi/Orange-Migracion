import msal


class AuthenticationError(RuntimeError):
    pass


def acquire_token(tenant_id: str, client_id: str, client_secret: str) -> str:
    try:
        app = msal.ConfidentialClientApplication(
            client_id=client_id,
            authority=f"https://login.microsoftonline.com/{tenant_id}",
            client_credential=client_secret,
        )
        result = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    except Exception as exc:
        raise AuthenticationError("Microsoft Graph authentication failed. Check tenant, application and network configuration.") from None
    if not isinstance(result, dict) or not result.get("access_token"):
        raise AuthenticationError("Microsoft Graph authentication failed. Check app credentials and administrator consent.")
    return result["access_token"]
