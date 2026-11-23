# Empaquetado y Distribución — CobranzaFlow 360

## Arquitectura

```
┌─────────────────────────────────────────────┐
│ VM Azure (siempre encendida, Docker)         │
│  ┌───────────────────────────────────────┐  │
│  │ Python Server (puerto 8000)            │  │
│  │ - API /api/email/send (SMTP)           │  │
│  │ - Panel admin y cliente (web)          │  │
│  │ - local_db.json (datos de usuarios)    │  │
│  └───────────────────────────────────────┘  │
└─────────────────────────────────────────────┘
        ▲                          ▲
        │ HTTP API                 │ HTTP API
        │                          │
┌───────┴──────────┐    ┌──────────┴──────────┐
│ COMPUTADORA      │    │ ANDROID              │
│ Chrome/Brave/Edge│    │ Firefox + Tampermonkey│
│ + Tampermonkey   │    │ + userscript         │
│ + userscript     │    │                      │
│ + dbaifin abierto│    │ + dbaifin abierto    │
└──────────────────┘    └──────────────────────┘
```

No necesitas ejecutar nada localmente. Todo va a la VM.

---

## Distribución para Computadoras (Windows, Mac, Linux)

### Paso 1: Instalar Tampermonkey

| Navegador | URL de instalación |
|---|---|
| Chrome | https://chrome.google.com/webstore/detail/tampermonkey/dhdgffkkebhmkfjojejmpbldmpobfkfo |
| Brave | Misma tienda de Chrome |
| Edge | https://microsoftedge.microsoft.com/addons/detail/tampermonkey/iikmkjmpaadaobahmlepeloendndfphd |
| Firefox | https://addons.mozilla.org/firefox/addon/tampermonkey/ |

### Paso 2: Instalar el userscript

1. Abrir Tampermonkey → **Crear nuevo script**
2. Pegar el contenido de `cobranzaflow.user.js`
3. Guardar (Ctrl+S)
4. Ir a `brmgr.dbaifin.com` — aparece el panel flotante

### Paso 3: Configurar

En el panel flotante:
- **Backend URL**: `http://TU_IP_PUBLICA:8000`
- **Token**: el token del usuario (lo creas en el panel admin)
- Elegir modo y máximo de clientes
- Clic en **Iniciar**

---

## Distribución para Android

Chrome de Android NO soporta extensiones. Tienes dos opciones:

### Opción A — Firefox para Android (recomendada)

Firefox es el único navegador Android que soporta extensiones de escritorio.

1. Instalar **Firefox** desde Google Play
2. Ir a `https://addons.mozilla.org/firefox/addon/tampermonkey/`
3. Instalar Tampermonkey
4. Abrir Tampermonkey → **Crear nuevo script** → pegar `cobranzaflow.user.js`
5. Ir a `brmgr.dbaifin.com` en Firefox
6. Aparece el panel flotante (puede que necesites rotar el teléfono o hacer scroll)
7. Configurar igual que en computadora

### Opción B — Ki Browser

Ki Browser soporta extensiones de Chrome Store en Android:

1. Instalar **Ki Browser** desde Google Play
2. Ir a Chrome Web Store → instalar Tampermonkey
3. Instalar el userscript igual que en computadora

---

## Panel Web (admin y cliente) — Mobile-ready

Los paneles web ya son responsivos con Tailwind CSS:

- **Panel cliente**: `http://TU_IP:8000/?token=TOKEN` — funciona en móvil
- **Panel admin**: `http://TU_IP:8000/admin` — funciona en móvil

No necesitas crear una app nativa. Los paneles se adaptan a cualquier pantalla.

---

## Para el administrador — cómo distribuir a un nuevo usuario

1. Crear acceso en `http://TU_IP:8000/admin`
2. Copiar el enlace generado (`http://TU_IP:8000/?token=XXXX`)
3. Si el usuario necesita su propio correo SMTP:
   - Clic en **⚙️ Permisos** del usuario
   - Llenar **Correo Gmail** y **Contraseña de aplicación**
   - Guardar
4. Enviar al usuario:
   - El enlace del panel
   - Las instrucciones de Tampermonkey
   - El userscript (`cobranzaflow.user.js`)

---

## Checklist de distribución

- [ ] VM corriendo con Docker (`docker compose ps` = up)
- [ ] Puerto 8000 abierto en Azure
- [ ] `.env` con credenciales SMTP correctas
- [ ] Panel admin accesible (`http://TU_IP:8000/admin`)
- [ ] Usuario creado con token válido
- [ ] Tampermonkey instalado en el navegador
- [ ] Userscript v1.2+ instalado y activado
- [ ] Backend URL configurado en el panel flotante
- [ ] dbaifin.com abierto y con sesión iniciada
