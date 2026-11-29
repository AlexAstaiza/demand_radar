Demand Radar
Sistema de inteligencia de tendencias para perfumería.

Objetivo
Detectar perfumes con potencial de crecimiento utilizando señales de mercado y convertir esas señales en oportunidades de compra para vendedores y distribuidores de fragancias.

Estado del proyecto
Versión actual: Arquitectura v5.2

Completado
Arquitectura de base de datos v5.2
Modelo multi-tenant con Row Level Security (RLS)
Sistema de señales temporales versionadas
Clasificación de tendencias
Sistema de oportunidades por cliente
Documentación técnica principal

En desarrollo
Captura de Google Trends
Captura de precios de mayoristas
Construcción de features
Reglas de clasificación de tendencias
Baseline predictivo

Futuro
Modelo XGBoost
API FastAPI
WhatsApp Business
Plataforma SaaS

Componentes principales
Mercado (Global)
fragrances
signals
fragrance_features_daily
fragrance_trend_status
model_predictions

Negocio (Cliente)
inventory
sales_events
buy_recommendations
tenant_opportunities
alerts

Documentación
ARQUITECTURA.md
TABLAS.md
PENDIENTES.md

Tecnologías
PostgreSQL 16
Python
Pandas
XGBoost (planeado)
Git
GitHub

Autor
Alex David Astaiza Cerón