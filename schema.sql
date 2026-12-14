-- Tabla de ejemplo para SQL Server, reconstruida a partir de webhook_sql.py
CREATE TABLE historico_caidas (
    id                      INT IDENTITY PRIMARY KEY,
    servidor_ip             NVARCHAR(100) NOT NULL,
    fecha_evento            DATETIME2     NOT NULL,
    estado                  NVARCHAR(20)  NOT NULL,   -- 'firing' (caído) o 'resolved' (restablecido)
    descripcion             NVARCHAR(500) NULL,
    porcentaje_cpu          FLOAT NULL,
    porcentaje_ram          FLOAT NULL,
    porcentaje_disco        FLOAT NULL,
    carga_disco             FLOAT NULL,               -- bytes por segundo
    tiempo_inactivo_minutos FLOAT NULL                -- solo en eventos 'resolved'
);
