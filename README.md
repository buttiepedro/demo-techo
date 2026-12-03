# Central de Deudores · TECHO

## Desplegar en Railway

1. Creá un proyecto vacío y agregá **PostgreSQL**. Conectá este repositorio
   a dos servicios: `backend` y `frontend`.
2. En `backend`, configurá **Root Directory** `/backend` (usa su Dockerfile) y
   estas variables:
   - `PORT=5000`
   - `DATABASE_URL=${{Postgres.DATABASE_URL}}` (reemplazá `Postgres` por el nombre del servicio de base de datos).
   - `SECRET_KEY` y `JWT_SECRET_KEY`: dos valores largos, aleatorios y distintos.
   - Para la integración, configurá las variables `ODOO_*` e `INDEC_*` necesarias
     según [`.env.example`](.env.example). No subas el `.env` al repositorio.
3. En `frontend`, dejá **Root Directory** en `/`, usá el Dockerfile de la raíz
   y configurá `PORT=8080`, `BACKEND_HOST=${{backend.RAILWAY_PRIVATE_DOMAIN}}` y
   `BACKEND_PORT=5000`. Usá el nombre real del servicio backend en la referencia.
   Generá un dominio público **solo para frontend**.
4. Desplegá primero PostgreSQL y backend; cuando el backend esté listo, desplegá
   frontend. Comprobá `https://<dominio>/api/health`.
5. Para crear el primer administrador en una base vacía, instalá la
   [CLI de Railway](https://docs.railway.com/cli), ejecutá `railway login` y
   `railway link`, y luego:
   ```bash
   railway ssh --service backend
   flask --app run:app crear-admin-inicial
   ```
   El comando pide la contraseña sin mostrarla. Después creá los demás usuarios
   desde la app. No uses `SEED_DEMO_USERS` en producción.

### Procesos automáticos

Creá tres servicios adicionales conectados al mismo repositorio, cada uno con
**Root Directory** `/backend`, una réplica y las mismas variables de backend.
En **Start Command**, respectivamente:

```text
flask --app run:app sincronizar-cotizaciones-odoo --continuo
flask --app run:app devengar-intereses-odoo --continuo
python -c "from app.icc_store import ejecutar_programador; ejecutar_programador()"
```

Iniciá estos procesos después del backend. Los interruptores `ODOO_*_HABILITADOS`
deben activarse **solo después de validar** la configuración contable y la base
Odoo; no reutilices una base de la app vinculada a otra instancia Odoo. Configurá
backups de PostgreSQL. Detalles de funcionamiento y Docker local:
[FUNCIONAMIENTO.md](FUNCIONAMIENTO.md).
