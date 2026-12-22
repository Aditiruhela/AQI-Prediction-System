from django.urls import path

from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('predict/', views.predict, name='predict'),
    path('forecast/', views.forecast, name='forecast'),
    path('disease/', views.disease, name='disease'),
    path('health/', views.disease, name='health_assessment'),
    path('industrial/', views.industrial, name='industrial'),
    path('result/', views.result, name='result'),
    path('compare/', views.result, name='compare'),
    path('models/', views.model_insights, name='model_insights'),
    path('about/', views.about, name='about'),
    path('contact/', views.contact, name='contact'),
    path('api/geocode/', views.api_geocode, name='api_geocode'),
    path('healthz/', views.healthz, name='healthz'),
]
