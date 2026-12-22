from django.urls import path
from learning import event_views as v

urlpatterns = [
    path("availability/", v.WinterAvailabilityView.as_view()),
    path("options/", v.WinterOptionsView.as_view()),
    path("teacher/", v.WinterTeacherView.as_view()),
    path("teacher/preview/", v.WinterPreviewView.as_view()),
    path("teacher/<int:event_id>/", v.WinterTeacherDetailView.as_view()),
    path("teacher/<int:event_id>/export/", v.WinterExportView.as_view()),
    path("teacher/<int:event_id>/participants/<int:participant_id>/", v.WinterTeacherParticipantView.as_view()),
    path("teacher/<int:event_id>/participants/<int:participant_id>/extra-attempts/", v.WinterGrantAttemptsView.as_view()),
    path("student/", v.WinterStudentView.as_view()),
    path("student/<int:participant_id>/", v.WinterStudentDetailView.as_view()),
    path("student/<int:participant_id>/place/", v.WinterPlaceView.as_view()),
    path("student/<int:participant_id>/tasks/<int:outcome_id>/start/", v.WinterStartAttemptView.as_view()),
    path("attempts/<int:attempt_id>/", v.WinterAttemptView.as_view()),
    path("attempts/<int:attempt_id>/submit/", v.WinterSubmitView.as_view()),
    path("attempts/<int:attempt_id>/images/<int:image_id>/", v.WinterImageView.as_view()),
]
