"""Where the page lives: one place for the ports. The phone's hostname is a setting in the data file (settings.tailnetHost)."""
PORT = 3120
TAILNET_PORT = 8441  # daybeam uses 8443


def tailnet_url(host):
    return f"https://{host}:{TAILNET_PORT}" if host else None
