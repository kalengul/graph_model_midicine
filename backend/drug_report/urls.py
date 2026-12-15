from django.urls import path
from drug_report.views import DrugReportLogsExportView, DrugReportView

app_name = 'drug_report'

urlpatterns = [
    path('drug-report', DrugReportView.as_view(), name='drug-report'),
    path('drug-report/logs/', DrugReportLogsExportView.as_view(), name='drug-report-logs'),
]