from litestar import Litestar, Request, Response
from litestar.config.cors import CORSConfig
from litestar.status_codes import HTTP_400_BAD_REQUEST

from vaccone_score.analytics import AnalyticsError
from vaccone_score.routers import route_handlers


def handle_analytics_error(request: Request, exc: AnalyticsError) -> Response:
    """Map domain validation failures to 400 responses instead of 500s."""
    return Response(
        content={"detail": str(exc)},
        status_code=HTTP_400_BAD_REQUEST,
    )


cors_config = CORSConfig(
    allow_origins=[
        "http://localhost:3000",
        "https://vacconescore.com",
        "https://www.vacconescore.com",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app = Litestar(
    route_handlers=route_handlers,
    cors_config=cors_config,
    exception_handlers={AnalyticsError: handle_analytics_error},
)
