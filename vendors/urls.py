from django.urls import path

from . import views


app_name = "vendors"
MEMBER = "<uuid:vendor_id>/members/<uuid:member_id>/"

urlpatterns = [
    path("", views.VendorListView.as_view(), name="list"),
    # Received by the current user
    path("invitations/", views.MyInvitationListView.as_view(), name="my-invitations"),
    path("invitations/<uuid:invitation_id>/accept/", views.AcceptInvitationView.as_view(), name="invitation-accept"),
    path("invitations/<uuid:invitation_id>/decline/", views.DeclineInvitationView.as_view(), name="invitation-decline"),
    # One business
    path("<uuid:vendor_id>/", views.VendorDetailView.as_view(), name="detail"),
    path("<uuid:vendor_id>/verification/", views.VerificationView.as_view(), name="verification"),
    path("<uuid:vendor_id>/history/", views.VendorHistoryView.as_view(), name="history"),
    path("<uuid:vendor_id>/export/", views.VendorExportView.as_view(), name="export"),
    path("<uuid:vendor_id>/transfer-ownership/", views.TransferOwnershipView.as_view(), name="transfer-ownership"),
    path("<uuid:vendor_id>/invitations/", views.InvitationListView.as_view(), name="invitations"),
    path("<uuid:vendor_id>/invitations/<uuid:invitation_id>/", views.InvitationDetailView.as_view(), name="invitation"),
    path("<uuid:vendor_id>/members/", views.MemberListView.as_view(), name="members"),
    path(MEMBER, views.MemberDetailView.as_view(), name="member"),
    path(MEMBER + "role/", views.MemberRoleView.as_view(), name="member-role"),
    path(MEMBER + "suspend/", views.SuspendMemberView.as_view(), name="member-suspend"),
    path(MEMBER + "restore/", views.RestoreMemberView.as_view(), name="member-restore"),
    path(MEMBER + "working-hours/", views.WorkingHoursView.as_view(), name="working-hours"),
    path(MEMBER + "time-off/", views.TimeOffListView.as_view(), name="time-off"),
    path(MEMBER + "time-off/<uuid:time_off_id>/", views.TimeOffDetailView.as_view(), name="time-off-detail"),
]
