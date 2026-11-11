# 🚀 Plan Maestro: Doxeo SaaS Pro (Supabase + Simple Stack)
## Arquitectura Escalable, Monetizable y Fácil de Administrar

Este plan define la estructura técnica definitiva para convertir el script de cobranza en una plataforma profesional utilizando **Supabase** como núcleo de datos y una interfaz sencilla pero potente.

---

## 1. Stack Tecnológico Seleccionado (Sencillo y Escalable)

*   **Base de Datos y Auth:** **Supabase**. 
    *   Gestiona usuarios, sesiones y permisos sin configurar servidores.
    *   Base de datos PostgreSQL real y escalable.
    *   *Real-time* para ver quién está conectado.
*   **Frontend & Herramienta:** **Streamlit**. 
    *   Permite crear tanto la interfaz de usuario como el **Panel de Admin** usando solo Python.
    *   Muy fácil de desplegar y mantener.
*   **Backend de Automatización:** **Playwright (Python)**. 
    *   Ejecución directa de la lógica de [automatizacion_cobranza.py](file:///home/hack4/Universidad/Startup/doxeo/automatizacion_cobranza.py).

---

## 2. Base de Datos en Supabase (Estructura)

Crearemos 3 tablas principales para el control total:

1.  **`usuarios_acceso`**: 
    *   `token_id` (PK), `email_cliente`, `fecha_expiracion`, `limite_dispositivos`, `activo` (bool).
2.  **`dispositivos_vinculados`**: 
    *   `id`, `token_id` (FK), `fingerprint_navegador`, `ultima_ip`.
3.  **`logs_actividad`**: 
    *   `id`, `token_id`, `accion` (ej. "Envío SMS"), `cliente_id_procesado`, `fecha_hora`.

---

## 3. Panel de Administración (Tu Centro de Control)

Como administrador, tendrás una sección protegida (`/admin`) donde podrás:

*   **Dashboard de Usuarios:** Lista de todas las URLs de acceso activas.
*   **Generador de Accesos:** 
    *   Formulario para poner el email del cliente y los días de acceso (ej. 30 días).
    *   Generación automática de la URL: `doxeo.app/?token=XYZ`.
*   **Monitor en Tiempo Real:** Ver una lista de quién está usando el sistema en ese momento y qué IDs de cobranza están procesando.
*   **Botón de Pánico:** Desactivar cualquier token instantáneamente si detectas mal uso.

---

## 4. Flujo del Usuario y Seguridad

1.  **Entrada:** El usuario accede vía URL con token.
2.  **Validación Supabase:** El sistema consulta en Supabase si el token existe, si no ha expirado y si el dispositivo es válido.
3.  **Control de Dispositivo:** Si es un dispositivo nuevo y no ha superado el límite (ej. 2 dispositivos), Supabase lo registra automáticamente. Si supera el límite, bloquea la entrada.
4.  **Ejecución:** El usuario elige el modo de cobranza y el script [automatizacion_cobranza.py](file:///home/hack4/Universidad/Startup/doxeo/automatizacion_cobranza.py) se ejecuta, reportando cada paso a la tabla de `logs_actividad`.

---

## 5. Ventajas de este Enfoque

*   **Sencillez:** Todo el código (Frontend, Backend y Admin) se mantiene en Python.
*   **Monetización Lista:** La lógica de expiración en Supabase te permite vender suscripciones con fechas exactas.
*   **Escalabilidad:** Supabase aguanta miles de registros sin despeinarse.
*   **Bajo Costo:** Supabase tiene un plan gratuito muy generoso y Streamlit se puede hospedar por poco dinero.

---

## 6. Roadmap de Implementación

1.  **Semana 1:** Configuración de tablas en Supabase y creación de la interfaz de Login por Token.
2.  **Semana 2:** Integración de la lógica de cobranza y el sistema de Logs en tiempo real.
3.  **Semana 3:** Creación del **Panel de Admin** para la gestión de clientes y tokens.
4.  **Semana 4:** Despliegue en servidor y pruebas de seguridad de dispositivos.

---
**Doxeo SaaS Pro ahora combina la potencia de tu script con la seguridad y escalabilidad de una base de datos profesional, manteniendo la simplicidad técnica.**
