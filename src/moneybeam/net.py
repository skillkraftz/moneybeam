"""Where the page lives: one place for the ports and the phone address."""
PORT = 3120
TAILNET_PORT = 8441  # daybeam uses 8443
TAILNET_HOST = "xps-1.tail9babd7.ts.net"
TAILNET_URL = f"https://{TAILNET_HOST}:{TAILNET_PORT}"
LOCAL_HOSTS = ("127.0.0.1", "localhost", TAILNET_HOST)  # the only names a request may be addressed to
