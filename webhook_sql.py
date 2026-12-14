import os
import pyodbc
import requests
from flask import Flask, request, jsonify, render_template_string
from datetime import datetime

app = Flask(__name__)

# === CONFIGURACIÓN DE SQL SERVER (variables de entorno, ver .env.example) ===
CONN_STR = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    f"SERVER={os.environ.get('DB_SERVER', 'localhost')};"
    f"DATABASE={os.environ.get('DB_NAME', 'Monitoreo')};"
    f"UID={os.environ.get('DB_USER', '')};"
    f"PWD={os.environ.get('DB_PASSWORD', '')};"
)

# Endpoint base de tu Prometheus local
PROMETHEUS_URL = os.environ.get('PROMETHEUS_URL', 'http://localhost:9090/api/v1/query')

# === CONFIGURACIÓN DE LA ROTACIÓN PARA LA TV ===
ROTATION_SECONDS = 5  # Segundos que dura cada servidor en pantalla

# Diccionario global en memoria para congelar el último estado conocido si se cae un servidor
ULTIMOS_VALORES_CONOCIDOS = {}

def obtener_metrica_prometheus(instance_ip, query_template):
    """Consulta a Prometheus, ejecuta el cálculo dinámico y devuelve el valor"""
    try:
        query = query_template.replace("$server", instance_ip)
        response = requests.get(PROMETHEUS_URL, params={'query': query}, timeout=3)
        
        if response.status_code == 200:
            data = response.json()
            results = data.get('data', {}).get('result', [])
            if results:
                value = float(results[0]['value'][1])
                return round(value, 2)
    except Exception as e:
        print(f"[WARN] No se pudo obtener métrica de Prometheus: {e}")
    return None

def calcular_tiempo_inactivo(instance_ip):
    """Busca la última caída ('firing') de este servidor para calcular el tiempo"""
    try:
        conn = pyodbc.connect(CONN_STR)
        cursor = conn.cursor()
        query = """
            SELECT TOP 1 fecha_evento 
            FROM historico_caidas 
            WHERE servidor_ip = ? AND estado = 'firing'
            ORDER BY fecha_evento DESC
        """
        cursor.execute(query, (instance_ip,))
        row = cursor.fetchone()
        cursor.close()
        conn.close()
        
        if row:
            fecha_caida = row[0]
            fecha_actual = datetime.now()
            diferencia = fecha_actual - fecha_caida
            minutos_inactivo = diferencia.total_seconds() / 60
            return round(minutos_inactivo, 2)
    except Exception as e:
        print(f"[WARN] No se pudo calcular el tiempo inactivo: {e}")
    return None

# ==========================================
# ENDPOINT EXISTENTE: ALERTAS DESDE GRAFANA
# ==========================================
@app.route('/alertas', methods=['POST'])
def recibir_alerta():
    datos = request.json
    if not datos or 'alerts' not in datos:
        return jsonify({"status": "error", "message": "JSON inválido"}), 400

    for alerta in datos['alerts']:
        status = alerta.get('status', 'unknown')
        labels = alerta.get('labels', {})
        annotations = alerta.get('annotations', {})
        
        instance = labels.get('instance', 'Desconocido')
        summary = annotations.get('summary', 'Sin descripción')
        fecha_evento = datetime.now()

        cpu_val = None
        ram_val = None
        disk_val = None
        carga_disco_val = None
        tiempo_inactivo = None
        
        if instance != 'Desconocido':
            if status == "resolved":
                print(f"\n[INFO] ¡Servidor reconectado! Calculando tiempo de inactividad para: {instance}...")
                tiempo_inactivo = calcular_tiempo_inactivo(instance)
                summary = f"Servidor restablecido. Estuvo inactivo {tiempo_inactivo} min." if tiempo_inactivo else "Servidor restablecido."
            else:
                print(f"\n[INFO] Calculando métricas de caída en Prometheus para: {instance}...")

            query_cpu = '100 - (avg by (instance) (rate(windows_cpu_time_total{mode="idle", instance=~"$server"}[5m])) * 100)'
            query_ram = '100 * (1 - (windows_os_virtual_memory_free_bytes{instance=~"$server"} / windows_os_virtual_memory_bytes{instance=~"$server"}))'
            query_disk = '100 * (1 - (windows_logical_disk_free_bytes{volume="C:", instance=~"$server"} / windows_logical_disk_size_bytes{volume="C:", instance=~"$server"}))'
            query_carga_disco = 'sum(irate(windows_logical_disk_write_bytes_total{instance=~"$server", volume !~"HarddiskVolume.+"}[5m]))'
            
            cpu_val = obtener_metrica_prometheus(instance, query_cpu)
            ram_val = obtener_metrica_prometheus(instance, query_ram)
            disk_val = obtener_metrica_prometheus(instance, query_disk)
            carga_disco_val = obtener_metrica_prometheus(instance, query_carga_disco)

        try:
            conn = pyodbc.connect(CONN_STR)
            cursor = conn.cursor()
            query_sql = """
                INSERT INTO historico_caidas (servidor_ip, fecha_evento, estado, descripcion, porcentaje_cpu, porcentaje_ram, porcentaje_disco, carga_disco, tiempo_inactivo_minutos)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            cursor.execute(query_sql, (instance, fecha_evento, status, summary, cpu_val, ram_val, disk_val, carga_disco_val, tiempo_inactivo))
            conn.commit()
            
            print(f"[OK] Registro [{status.upper()}] guardado en SQL Server para: {instance}")
            cursor.close()
            conn.close()
        except Exception as e:
            print(f"[ERROR SQL] No se pudo escribir en la BD: {e}")

    return jsonify({"status": "procesado"}), 200

# ==========================================
# NUEVOS ENDPOINTS: MONITOREO LIGERO PARA TV
# ==========================================
@app.route('/')
def index():
    try:
        with open("index.html", "r", encoding="utf-8") as f:
            html_content = f.read()
        return render_template_string(html_content)
    except Exception as e:
        return f"Error al cargar index.html: {e}", 500

@app.route('/api/config', methods=['GET'])
def get_config():
    return jsonify({"rotation_seconds": ROTATION_SECONDS})

@app.route('/api/status', methods=['GET'])
def get_status():
    global ULTIMOS_VALORES_CONOCIDOS
    payload = []
    
    query_descubrimiento = 'sum by (instance) (windows_cpu_time_total)'
    try:
        response = requests.get(PROMETHEUS_URL, params={'query': query_descubrimiento}, timeout=3)
        resultados = response.json().get('data', {}).get('result', [])
        servidores_descubiertos = [r['metric']['instance'] for r in resultados if 'instance' in r['metric']]
    except Exception as e:
        print(f"[WARN] Error en autodescubrimiento de Prometheus: {e}")
        servidores_descubiertos = []

    query_cpu = '100 - (avg by (instance) (rate(windows_cpu_time_total{mode="idle", instance=~"$server"}[5m])) * 100)'
    query_ram = '100 * (1 - (windows_os_physical_memory_free_bytes{instance=~"$server"} / windows_os_visible_memory_bytes{instance=~"$server"}))'
    query_disk = '100 * (1 - (windows_logical_disk_free_bytes{volume="C:", instance=~"$server"} / windows_logical_disk_size_bytes{volume="C:", instance=~"$server"}))'
    query_carga_disco = 'sum(irate(windows_logical_disk_write_bytes_total{instance=~"$server", volume !~"HarddiskVolume.+"}[5m]))'
    query_up = 'up{instance=~"$server"}'

    for instance_ip in servidores_descubiertos:
        ip_limpia = instance_ip.split(":")[0]
        
        up_val = obtener_metrica_prometheus(instance_ip, query_up)
        is_up = True if up_val == 1.0 else False

        if is_up:
            # Si el servidor responde, recolectamos métricas frescas de Prometheus
            cpu = obtener_metrica_prometheus(instance_ip, query_cpu) or 0
            ram = obtener_metrica_prometheus(instance_ip, query_ram) or 0
            disco = obtener_metrica_prometheus(instance_ip, query_disk) or 0
            carga = obtener_metrica_prometheus(instance_ip, query_carga_disco) or 0
            
            # Almacenamos este último estado conocido en memoria por si se llega a caer
            ULTIMOS_VALORES_CONOCIDOS[instance_ip] = {
                "cpu": cpu, "ram": ram, "disco": disco, "carga": carga
            }
        else:
            # Si está caído, extrae su último estado conocido guardado para congelar la gráfica
            ultimo = ULTIMOS_VALORES_CONOCIDOS.get(instance_ip, {"cpu": 0, "ram": 0, "disco": 0, "carga": 0})
            cpu = ultimo["cpu"]
            ram = ultimo["ram"]
            disco = ultimo["disco"]
            carga = ultimo["carga"]

        payload.append({
            "instance": instance_ip,
            "name": ip_limpia,
            "up": is_up,
            "cpu_pct": cpu,
            "ram_pct": ram,
            "disco_pct": disco,
            "disco_carga_bps": carga
        })
        
    return jsonify(payload)

if __name__ == '__main__':
    print("Iniciando puente dinámico y servidor TV en el puerto 5000...")
    app.run(host=os.environ.get('HOST', '127.0.0.1'), port=int(os.environ.get('PORT', 5000)))