from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView,
    )

from services.public import FreeTimesView, PublicVendorView

urlpatterns = [
    path("admin/", admin.site.urls),
    
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    # Optional UI:
    path(
        'api/schema/swagger-ui/', 
        SpectacularSwaggerView.as_view(url_name='schema'), 
        name='swagger-ui'
        ),
    path(
        'api/schema/redoc/', 
        SpectacularRedocView.as_view(url_name='schema'), 
        name='redoc'
        ),


    path("api/v1/auth/", include("users.urls")),
    path("api/v1/vendors/", include("vendors.urls")),
    path("api/v1/vendors/<uuid:vendor_id>/services/", include("services.urls")),
    path("api/v1/public/vendors/<uuid:vendor_id>/", PublicVendorView.as_view(), name="public-vendor"),
    path(
        "api/v1/public/vendors/<uuid:vendor_id>/services/<uuid:service_id>/free-times/",
        FreeTimesView.as_view(), name="free-times",
    ),
        
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
