-- =====================================================================
-- ESQUEMA COMPLETO — CobranzaFlow 360
-- Ejecuta esto en Supabase → SQL Editor → Run
--
-- Si ya ejecutaste una versión anterior, este script la actualiza
-- sin perder datos existentes.
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ---------------------------------------------------------------
-- Paso 0: Eliminar la vista vieja antes de modificar las tablas
-- (Supabase no permite ALTER TABLE en columnas que usa una vista)
-- ---------------------------------------------------------------
DROP VIEW IF EXISTS vista_admin_usuarios;

-- ---------------------------------------------------------------
-- Tabla 1: Usuarios y Licencias de Acceso
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS usuarios_acceso (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    email_cliente       TEXT        NOT NULL,
    token               TEXT        UNIQUE NOT NULL,
    fecha_creacion      TIMESTAMPTZ DEFAULT NOW(),
    fecha_expiracion    TIMESTAMPTZ NOT NULL,
    limite_dispositivos INTEGER     DEFAULT 1,
    activo              BOOLEAN     DEFAULT TRUE,
    ultimo_acceso       TIMESTAMPTZ,
    notas               TEXT,
    permisos            JSONB       DEFAULT '{"modos_habilitados":["1","2","3","4","5","6","7"],"puede_editar_plantillas":true,"modo_ejecucion":"ambos"}'::jsonb,
    plantillas_custom   JSONB       DEFAULT '{"asuntos_email":[],"cuerpos_email":[],"mensajes_sms":[]}'::jsonb,
    credenciales_smtp   JSONB       DEFAULT '{}'::jsonb
);

-- Agregar columnas nuevas a tabla existente (seguro si ya existe)
ALTER TABLE usuarios_acceso
    ADD COLUMN IF NOT EXISTS permisos          JSONB DEFAULT '{"modos_habilitados":["1","2","3","4","5","6","7"],"puede_editar_plantillas":true,"modo_ejecucion":"ambos"}'::jsonb,
    ADD COLUMN IF NOT EXISTS plantillas_custom JSONB DEFAULT '{"asuntos_email":[],"cuerpos_email":[],"mensajes_sms":[]}'::jsonb,
    ADD COLUMN IF NOT EXISTS credenciales_smtp JSONB DEFAULT '{}'::jsonb;

CREATE INDEX IF NOT EXISTS idx_usuarios_token
    ON usuarios_acceso(token);
CREATE INDEX IF NOT EXISTS idx_usuarios_activo_exp
    ON usuarios_acceso(activo, fecha_expiracion);

-- ---------------------------------------------------------------
-- Tabla 2: Dispositivos y Sesiones Activas
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dispositivos_vinculados (
    id               UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id       UUID        NOT NULL REFERENCES usuarios_acceso(id) ON DELETE CASCADE,
    device_id        TEXT        NOT NULL,
    device_name      TEXT,
    ip_address       TEXT,
    conectado        BOOLEAN     DEFAULT TRUE,
    ultima_actividad TIMESTAMPTZ DEFAULT NOW(),
    fecha_vinculacion TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT uq_usuario_dispositivo UNIQUE(usuario_id, device_id)
);

CREATE INDEX IF NOT EXISTS idx_dispositivos_usuario
    ON dispositivos_vinculados(usuario_id);
CREATE INDEX IF NOT EXISTS idx_dispositivos_actividad
    ON dispositivos_vinculados(ultima_actividad);

-- ---------------------------------------------------------------
-- Tabla 3: Ejecuciones de Automatización
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ejecuciones_cobranza (
    id             UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id     UUID        NOT NULL REFERENCES usuarios_acceso(id) ON DELETE CASCADE,
    modo           TEXT        NOT NULL,
    estado         TEXT        NOT NULL DEFAULT 'en_proceso',
    total_clientes INTEGER     DEFAULT 0,
    exitosos       INTEGER     DEFAULT 0,
    omitidos       INTEGER     DEFAULT 0,
    fallidos       INTEGER     DEFAULT 0,
    fecha_inicio   TIMESTAMPTZ DEFAULT NOW(),
    fecha_fin      TIMESTAMPTZ,
    resumen        TEXT
);

CREATE INDEX IF NOT EXISTS idx_ejecuciones_usuario
    ON ejecuciones_cobranza(usuario_id);

-- ---------------------------------------------------------------
-- Tabla 4: Logs de Auditoría
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS logs_actividad (
    id           UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id   UUID        NOT NULL REFERENCES usuarios_acceso(id) ON DELETE CASCADE,
    ejecucion_id UUID        REFERENCES ejecuciones_cobranza(id) ON DELETE CASCADE,
    fecha_hora   TIMESTAMPTZ DEFAULT NOW(),
    nivel        TEXT        NOT NULL DEFAULT 'INFO',
    mensaje      TEXT        NOT NULL,
    cliente_id   TEXT,
    detalles     JSONB
);

CREATE INDEX IF NOT EXISTS idx_logs_ejecucion
    ON logs_actividad(ejecucion_id);
CREATE INDEX IF NOT EXISTS idx_logs_usuario
    ON logs_actividad(usuario_id);

-- ---------------------------------------------------------------
-- Desactivar RLS en todas las tablas
-- (el backend con service_role ya controla el acceso; sin esto
--  la anon key bloquearía todas las operaciones de admin)
-- ---------------------------------------------------------------
ALTER TABLE usuarios_acceso        DISABLE ROW LEVEL SECURITY;
ALTER TABLE dispositivos_vinculados DISABLE ROW LEVEL SECURITY;
ALTER TABLE ejecuciones_cobranza    DISABLE ROW LEVEL SECURITY;
ALTER TABLE logs_actividad           DISABLE ROW LEVEL SECURITY;

-- ---------------------------------------------------------------
-- Vista para el panel de administración
-- (se recreó después del DROP al inicio)
-- ---------------------------------------------------------------
CREATE VIEW vista_admin_usuarios AS
SELECT
    u.id,
    u.email_cliente,
    u.token,
    u.fecha_creacion,
    u.fecha_expiracion,
    u.limite_dispositivos,
    u.activo,
    u.ultimo_acceso,
    u.notas,
    u.permisos,
    u.plantillas_custom,
    u.credenciales_smtp,
    ROUND(EXTRACT(EPOCH FROM (u.fecha_expiracion - NOW())))          AS segundos_restantes,
    ROUND(EXTRACT(EPOCH FROM (u.fecha_expiracion - NOW())) / 86400, 1) AS dias_restantes,
    CASE
        WHEN u.activo = FALSE            THEN 'Desactivado'
        WHEN u.fecha_expiracion <= NOW() THEN 'Expirado'
        ELSE 'Activo'
    END AS estado_suscripcion,
    COUNT(DISTINCT d.id)                                                                          AS total_dispositivos_registrados,
    COUNT(DISTINCT CASE WHEN d.ultima_actividad >= NOW() - INTERVAL '60 seconds' THEN d.id END)  AS dispositivos_online,
    CASE
        WHEN COUNT(DISTINCT CASE WHEN d.ultima_actividad >= NOW() - INTERVAL '60 seconds' THEN d.id END) > 0
        THEN TRUE ELSE FALSE
    END AS esta_conectado
FROM usuarios_acceso u
LEFT JOIN dispositivos_vinculados d ON u.id = d.usuario_id
GROUP BY u.id;
