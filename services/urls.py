from django.urls import path

from . import views


app_name = "services"

# Under /api/v1/vendors/<vendor_id>/services/
urlpatterns = [
    path("", views.ServiceListView.as_view(), name="list"),
    path("<uuid:service_id>/", views.ServiceDetailView.as_view(), name="detail"),
]
