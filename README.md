# Monitoreo de servidores

Servicio que vigila el estado de servidores Windows: recibe las alertas de Grafana, consulta sus métricas en Prometheus, registra cada caída y cada recuperación en SQL Server, y muestra un tablero que rota entre los servidores con su estado en vivo.

> **Versión de muestra.** Es una versión pública del proyecto que desarrollé durante mi servicio social. Se eliminaron credenciales y direcciones internas. La conexión se configura con variables de entorno.

## Qué hace

- **Recibe alertas** de Grafana en `POST /alertas`. Cuando un servidor cae (`firing`), consulta en Prometheus su CPU, memoria, uso de disco y carga de disco, y lo guarda en la base de datos junto con la descripción de la alerta.
- **Calcula el tiempo de inactividad.** Cuando el servidor se restablece (`resolved`), busca la caída anterior y registra cuántos minutos estuvo fuera de línea.
- **Descubre los servidores solos.** El endpoint `GET /api/status` consulta Prometheus, detecta las instancias monitoreadas y devuelve su estado y métricas actuales.
- **Conserva el último estado conocido.** Si un servidor cae, el tablero congela sus últimos valores de CPU, RAM y disco en lugar de mostrar ceros.
- **Tablero web** (`index.html`) que rota entre los servidores, muestra sus gráficas y destaca los que están fuera de línea.

## Tecnologías

| Área | Herramientas |
| --- | --- |
| Backend | Python, Flask, requests |
| Monitoreo | Prometheus (con windows_exporter) y Grafana (alertas por webhook) |
| Base de datos | SQL Server (pyodbc) |
| Frontend | HTML5, CSS3, JavaScript |

## Cómo funciona

```
Servidores Windows ──► Prometheus ──► Grafana (reglas de alerta)
                           ▲                    │ webhook
                           │ consulta métricas  ▼
                       webhook_sql.py ──► SQL Server (historico_caidas)
                           │
                           └──► Tablero web (GET /api/status)
```

## Cómo ejecutarlo

Requiere Python 3.10 o superior, el controlador ODBC Driver 17 para SQL Server, una instancia de Prometheus con windows_exporter y Grafana.

1. Crea una base de datos y ejecuta `schema.sql`.
2. Instala las dependencias y configura las variables:

```bash
pip install -r requirements.txt
cp .env.example .env          # y exporta esas variables en tu terminal
python webhook_sql.py
```

3. En Grafana, crea un punto de contacto de tipo *webhook* hacia `http://<host>:5000/alertas`.
4. Abre `http://localhost:5000` para ver el tablero.

Ejecuta el servicio desde esta carpeta, porque lee `index.html` de la ruta actual.
