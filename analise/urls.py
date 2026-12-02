from django.urls import path

from . import views

urlpatterns = [
    path("upload", views.upload),
    path("conversas", views.conversas),
    path("conversas/analisar", views.analisar),
    path("conversas/analisar/<str:tarefa_id>", views.status_analise),
    path("conversas/<int:conversa_id>", views.conversa),
    path("metricas", views.metricas),
    path("fontes", views.fontes),
    path("register", views.create),
    path("login", views.login),
    path("refresh", views.refresh, name="refresh"),
    path("openapi.yaml", views.openapi_spec, name="openapi_spec"),
    path("docs", views.docs, name="docs"),
]
