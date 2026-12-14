from app.api.routes.academic import router as academic_router
from app.api.routes.attendance import router as attendance_router
from app.api.routes.auth import router as auth_router
from app.api.routes.catalog import router as catalog_router
from app.api.routes.circulation import router as circulation_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.health import router as health_router
from app.api.routes.import_export import router as import_export_router
from app.api.routes.inventory import router as inventory_router
from app.api.routes.labels import router as labels_router
from app.api.routes.patrons import router as patrons_router
from app.api.routes.staff import router as staff_router

__all__ = [
    "academic_router",
    "attendance_router",
    "auth_router",
    "catalog_router",
    "circulation_router",
    "dashboard_router",
    "health_router",
    "import_export_router",
    "inventory_router",
    "labels_router",
    "patrons_router",
    "staff_router",
]