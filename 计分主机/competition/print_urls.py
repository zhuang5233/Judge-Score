"""Shared report routes for the main console and the venue print station."""
from django.urls import path

from . import certificates, meetings, report_center
from .book import frozen_book

urlpatterns = [
    path("event/<int:pk>/reports/", report_center.output),
    path("book/<int:pk>.pdf", frozen_book),
    path("meet/<int:pk>/book/", meetings.combined),
    path("round/<int:pk>/certificates/data/", certificates.data),
    path("round/<int:pk>/certificates/print/", certificates.print_records),
    path("event/<int:pk>/certificate-templates/", certificates.templates),
    path("certificate-template/<int:pk>/background/", certificates.background),
    path("certificate-template/<int:pk>/delete/", certificates.remove_template),
]
