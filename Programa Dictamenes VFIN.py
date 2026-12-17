import copy
import math
from datetime import datetime
import json
import os
import random
import re
import subprocess
import sys
import shutil
import textwrap
import threading
import queue
import uuid
import unicodedata
import tkinter as tk
from tkinter import filedialog, messagebox, ttk, colorchooser
from tkinter import font as tkfont

try:
    import tempfile
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageGrab, ImageOps
    PIL_DISPONIBLE = True
except ImportError:
    PIL_DISPONIBLE = False

try:
    import pytesseract
    OCR_DISPONIBLE = True
except ImportError:
    OCR_DISPONIBLE = False

# ---------------------------------------------------------------------------
# Rutas portables: recursos de la aplicación y datos persistentes del usuario.
# En el EXE, los recursos se leen desde _MEIPASS; los datos nunca se guardan allí.
# ---------------------------------------------------------------------------
def _ruta_recurso(*partes: str) -> str:
    """Resuelve un archivo incluido por PyInstaller o situado junto al .py."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *partes)


def _directorio_aplicacion() -> str:
    """Carpeta del EXE o, al ejecutar como .py, carpeta del código fuente."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _directorio_datos_usuario() -> str:
    """Carpeta escribible y estable para historiales, preferencias y configuración del perfil limpio."""
    if os.name == "nt":
        raiz = os.environ.get("LOCALAPPDATA") or os.path.join(
            os.path.expanduser("~"), "AppData", "Local"
        )
    else:
        raiz = os.environ.get("XDG_DATA_HOME") or os.path.join(
            os.path.expanduser("~"), ".local", "share"
        )
    # Perfil nuevo y limpio para esta distribución. Los datos de versiones previas
    # quedan intactos en %LOCALAPPDATA%\BomberosHonduras (sin migración automática).
    return os.path.join(raiz, "BomberosHonduras", "Datos")


# Antigua ruta fija: se conserva únicamente para migrar datos existentes sin sobrescribirlos.
CARPETA_BASE_ANTERIOR = r"C:\Users\Jose Gomez\Downloads\progrtam"
CARPETA_BASE = _directorio_datos_usuario()
CARPETA_DICTAMENES = os.path.join(CARPETA_BASE, "dictamenes")
CARPETA_ETIQUETAS = os.path.join(CARPETA_DICTAMENES, "etiquetas_caja")
CARPETA_IMAGENES_APARATO = os.path.join(CARPETA_DICTAMENES, "etiquetas_aparato")
ARCHIVO_DICTAMENES_APARATO = os.path.join(CARPETA_DICTAMENES, "dictamenes_por_aparato.json")
ARCHIVO_HISTORIAL_OBSERVACIONES = os.path.join(CARPETA_DICTAMENES, "historial_observaciones.json")

# Configuración persistente: queda fuera del EXE y de la carpeta temporal de PyInstaller.
ARCHIVO_CONFIG_DIRECTORIOS = os.path.join(CARPETA_BASE, "config_directorios.json")
ARCHIVO_CONFIG_APARIENCIA = os.path.join(CARPETA_BASE, "config_apariencia.json")


def _copiar_archivo_si_falta(origen: str, destino: str) -> None:
    """Migra un archivo sin sobrescribir nunca la versión que ya exista."""
    if os.path.isfile(origen) and not os.path.exists(destino):
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        shutil.copy2(origen, destino)


def _migrar_datos_anteriores() -> None:
    """Copia historiales/configuración de la ruta antigua a AppData sin reemplazar datos."""
    try:
        os.makedirs(CARPETA_BASE, exist_ok=True)
    except OSError:
        return

    legacy = os.path.normcase(os.path.abspath(CARPETA_BASE_ANTERIOR))
    actual = os.path.normcase(os.path.abspath(CARPETA_BASE))
    if legacy == actual or not os.path.isdir(CARPETA_BASE_ANTERIOR):
        # Aún puede existir una configuración visual junto al ejecutable/código anterior.
        _copiar_archivo_si_falta(
            os.path.join(_directorio_aplicacion(), "config_apariencia.json"),
            ARCHIVO_CONFIG_APARIENCIA,
        )
        return

    # Copiar el árbol de dictámenes, preservando cada archivo ya migrado o creado.
    origen_dictamenes = os.path.join(CARPETA_BASE_ANTERIOR, "dictamenes")
    if os.path.isdir(origen_dictamenes):
        for raiz, _directorios, archivos in os.walk(origen_dictamenes):
            relativo = os.path.relpath(raiz, origen_dictamenes)
            destino_raiz = CARPETA_DICTAMENES if relativo == "." else os.path.join(CARPETA_DICTAMENES, relativo)
            os.makedirs(destino_raiz, exist_ok=True)
            for nombre in archivos:
                _copiar_archivo_si_falta(os.path.join(raiz, nombre), os.path.join(destino_raiz, nombre))

    _copiar_archivo_si_falta(
        os.path.join(CARPETA_BASE_ANTERIOR, "config_directorios.json"),
        ARCHIVO_CONFIG_DIRECTORIOS,
    )
    # La apariencia antiguamente se guardaba junto al archivo .py/.exe.
    _copiar_archivo_si_falta(
        os.path.join(_directorio_aplicacion(), "config_apariencia.json"),
        ARCHIVO_CONFIG_APARIENCIA,
    )
    _copiar_archivo_si_falta(
        os.path.join(CARPETA_BASE_ANTERIOR, "config_apariencia.json"),
        ARCHIVO_CONFIG_APARIENCIA,
    )


def _remapear_ruta_antigua(ruta: str) -> str:
    """Reubica rutas predeterminadas antiguas si ya no existen en este ordenador."""
    try:
        ruta_abs = os.path.normcase(os.path.abspath(os.path.expandvars(ruta)))
        base_abs = os.path.normcase(os.path.abspath(CARPETA_BASE_ANTERIOR))
        if os.path.commonpath([base_abs, ruta_abs]) == base_abs and not os.path.exists(ruta):
            relativo = os.path.relpath(ruta_abs, base_abs)
            return os.path.join(CARPETA_BASE, relativo)
    except (OSError, ValueError):
        pass
    return ruta
DIRECTORIOS_DEFAULT = {
    "imagenes_caja": CARPETA_ETIQUETAS,
    "imagenes_aparato": CARPETA_IMAGENES_APARATO,
    "dictamenes": CARPETA_DICTAMENES,
}
TITULOS_DIRECTORIOS = {
    "imagenes_caja": "Imágenes de caja",
    "imagenes_aparato": "Imágenes de dictamen por aparato",
    "dictamenes": "Dictámenes (.TXT)",
}

# Datos institucionales y valores por defecto
INSTITUCION_DEFAULT = "HEROICO Y BENMERITO CUERPO DE BOMBEROS DE HONDURAS"
UBICACION_DEFAULT = "CENTRAL BOMBEROS TEGUCIGALPA"
TECNICO_DEFAULT = "SARGENTO II JOSE ANGEL GOMEZ ROMERO"
ENCARGADO_BIENES_DEFAULT = "TENIENTE LARY AGUILERA"
GERENTE_ADMIN_DEFAULT = "lic,"
FECHA_DEFAULT = "30/11/2026"

OPCIONES_ESTADO = ["Bien", "Intermedio", "Malo", "Irreparable"]

OPCIONES_COLOR = [
    ("NEGRO", "#0a0d14", "#ffffff"),
    ("BLANCO", "#ffffff", "#090d16"),
    ("GRIS", "#475569", "#ffffff"),
    ("PLATEADO", "#cbd5e1", "#090d16"),
    ("ROJO", "#dc2626", "#ffffff"),
    ("AZUL", "#2563eb", "#ffffff"),
    ("VERDE", "#16a34a", "#ffffff"),
    ("AMARILLO", "#eab308", "#090d16"),
    ("NARANJA", "#ea580c", "#ffffff"),
    ("CAFÉ", "#78350f", "#ffffff"),
    ("BEIGE", "#e7dcc8", "#090d16"),
]

OPCIONES_TONO_OBS = [
    "Directo / Operativo",
    "Técnico Formal",
    "Administrativo / Descargo",
    "Detallado / Preventivo",
]

OPCIONES_LONGITUD_OBS = ["Corta", "Media", "Larga", "Extensa", "Muy extensa"]

# Opciones del generador de dictamen técnico por aparato (más amplias que las de observaciones)
OPCIONES_TONO_DICT = OPCIONES_TONO_OBS + ["Narrativo / Inspección de campo"]
OPCIONES_LONGITUD_DICT = ["Corta", "Media", "Larga", "Extensa", "Muy extensa"]

PALETAS_COLORES = {
    "Esmeralda / Bosque": {
        "bg_fondo": "#07110e",
        "bg_tarjeta": "#0d1f19",
        "bg_campo": "#132c24",
        "borde_sutil": "#1f473a",
        "texto_claro": "#f0fdf4",
        "texto_suave": "#94b8a8",
        "acento_btn": "#059669",
        "acento_hover": "#047857",
        "acento_texto": "#ffffff",
        "seleccion_bg": "#059669",
        "seleccion_fg": "#ffffff",
        "baul_borde": "#10b981",
        "baul_hover": "#16382d",
        "contador_fg": "#34d399",
        "guardado_fg": "#4ade80",
        "tree_bg": "#081410",
        "tree_head_bg": "#132c24",
        "fila_par_bg": "#0f241d",
        "fila_impar_bg": "#07120e",
        "tab_bg": "#0d1f19",
        "tab_fg": "#bbf7d0",
        "tab_sel_bg": "#ffffff",
        "tab_sel_fg": "#07110e",
        "btn_sec_bg": "#132c24",
        "btn_sec_fg": "#f0fdf4",
        "btn_sec_hover": "#1c4034",
    },
    "Ámbar / Cobre": {
        "bg_fondo": "#120c07",
        "bg_tarjeta": "#21150c",
        "bg_campo": "#2e1e12",
        "borde_sutil": "#4d321d",
        "texto_claro": "#fffbeb",
        "texto_suave": "#c4a88e",
        "acento_btn": "#d97706",
        "acento_hover": "#b45309",
        "acento_texto": "#ffffff",
        "seleccion_bg": "#d97706",
        "seleccion_fg": "#ffffff",
        "baul_borde": "#f59e0b",
        "baul_hover": "#3b2617",
        "contador_fg": "#fbbf24",
        "guardado_fg": "#4ade80",
        "tree_bg": "#140d08",
        "tree_head_bg": "#2e1e12",
        "fila_par_bg": "#24170e",
        "fila_impar_bg": "#120b07",
        "tab_bg": "#21150c",
        "tab_fg": "#fde68a",
        "tab_sel_bg": "#ffffff",
        "tab_sel_fg": "#120c07",
        "btn_sec_bg": "#2e1e12",
        "btn_sec_fg": "#fffbeb",
        "btn_sec_hover": "#422b1a",
    },
    "Azul / Zafiro": {
        "bg_fondo": "#0b1724",
        "bg_tarjeta": "#172b3e",
        "bg_campo": "#263b50",
        "borde_sutil": "#34516a",
        "texto_claro": "#f1f6fa",
        "texto_suave": "#a7bac9",
        "acento_btn": "#168bb8",
        "acento_hover": "#11769e",
        "acento_texto": "#ffffff",
        "seleccion_bg": "#167fa8",
        "seleccion_fg": "#ffffff",
        "baul_borde": "#49afd2",
        "baul_hover": "#29465d",
        "contador_fg": "#83cce7",
        "guardado_fg": "#55d6a0",
        "tree_bg": "#101f2e",
        "tree_head_bg": "#243b50",
        "fila_par_bg": "#172b3e",
        "fila_impar_bg": "#112131",
        "tab_bg": "#132538",
        "tab_fg": "#b4c7d5",
        "tab_sel_bg": "#176b91",
        "tab_sel_fg": "#ffffff",
        "btn_sec_bg": "#263b50",
        "btn_sec_fg": "#f1f6fa",
        "btn_sec_hover": "#344f66",
    },
    "Blanco / Subtonos Dorados": {
        "bg_fondo": "#faf7f0",
        "bg_tarjeta": "#ffffff",
        "bg_campo": "#f4efe2",
        "borde_sutil": "#d6be83",
        "texto_claro": "#1f190c",
        "texto_suave": "#6e5a2b",
        "acento_btn": "#b45309",
        "acento_hover": "#92400e",
        "acento_texto": "#ffffff",
        "seleccion_bg": "#c59b27",
        "seleccion_fg": "#ffffff",
        "baul_borde": "#b48a1e",
        "baul_hover": "#ede2c2",
        "contador_fg": "#9a6b0a",
        "guardado_fg": "#15803d",
        "tree_bg": "#fffdf9",
        "tree_head_bg": "#f3ebd4",
        "fila_par_bg": "#faf5e8",
        "fila_impar_bg": "#ffffff",
        "tab_bg": "#f3ebd4",
        "tab_fg": "#3b2e12",
        "tab_sel_bg": "#b48a1e",
        "tab_sel_fg": "#ffffff",
        "btn_sec_bg": "#f4efe2",
        "btn_sec_fg": "#1f190c",
        "btn_sec_hover": "#e8dec3",
    },
}

PERFILES_VISTA_INTERNA = {
    "Estándar (Pantalla Completa)": {
        "base_font": 9,
        "small_font": 8,
        "tree_font": 8,
        "rowheight": 31,
        "pad_x": 10,
        "pad_y": 8,
        "just_h": 2,
        "tree_h": 8,
        "guardados_h": 5,
    },
    "Compacta / Alta Densidad": {
        "base_font": 9,
        "small_font": 8,
        "tree_font": 8,
        "rowheight": 28,
        "pad_x": 8,
        "pad_y": 6,
        "just_h": 2,
        "tree_h": 10,
        "guardados_h": 5,
    },
    "Amplia / Lectura Cómoda": {
        "base_font": 11,
        "small_font": 9,
        "tree_font": 10,
        "rowheight": 42,
        "pad_x": 16,
        "pad_y": 12,
        "just_h": 3,
        "tree_h": 8,
        "guardados_h": 5,
    },
    "Modo Detalle Tabla": {
        "base_font": 9,
        "small_font": 8,
        "tree_font": 9,
        "rowheight": 36,
        "pad_x": 10,
        "pad_y": 8,
        "just_h": 2,
        "tree_h": 13,
        "guardados_h": 4,
    },
}


def clave_aparato_legacy(art: dict) -> str:
    """Clave compatible con los registros guardados por versiones anteriores."""
    serie = (art.get("serie") or "").strip()
    codigo = (art.get("siafi_inv") or "").strip()
    equipo = (art.get("equipo") or "").strip()
    modelo = (art.get("modelo") or "").strip()
    if serie and serie.upper() != "S/N":
        return f"SERIE:{serie}"
    if codigo and codigo.lower() not in ("", "no tiene", "n/a", "s/c"):
        return f"COD:{codigo}"
    return f"EQ:{equipo}|MOD:{modelo}|SER:{serie}"


def clave_aparato(art: dict) -> str:
    """Clave por registro individual; mantiene compatibilidad con artículos antiguos."""
    registro_id = str(art.get("_id_registro", "")).strip()
    return f"ID:{registro_id}" if registro_id else clave_aparato_legacy(art)


def _sin_acentos_mayus(texto: str) -> str:
    base = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in base if unicodedata.category(c) != "Mn").upper().strip()


class GeneradorDictamenTecnico:
    """
    Generador amplio de dictamen técnico por aparato.

    Combina: TONO (5) x LONGITUD (4) x ESTADO (4) x FAMILIA DE EQUIPO (8) con bancos de frases
    independientes (apertura, pruebas, hallazgos, componente, causa, impacto, conclusión y recomendación),
    por lo que produce miles de combinaciones distintas. Evita repetir textos recientes.
    """

    # Orden importante: se usa la primera familia cuyo término aparezca en el nombre del equipo.
    FAMILIAS = [
        ("refrigeracion", ["REFRIGERADOR", "REFRIGERADORA", "CONGELADOR", "AIRE ACONDICIONADO", "DISPENSADOR",
                           "NEVERA", "ENFRIADOR", "FRIGOBAR", "HIELERA"]),
        ("energia", ["UPS", "REGULADOR", "CARGADOR", "BATERIA", "INVERSOR", "PLANTA ELECTRICA", "TRANSFORMADOR",
                     "ESTABILIZADOR"]),
        ("video", ["TELEVISOR", "TV", "MONITOR", "PROYECTOR", "CAMARA", "PANTALLA", "TELEVISION"]),
        ("computo", ["LAPTOP", "COMPUTADORA", "COMPUTADOR", "CPU", "IMPRESORA", "ESCANER", "TECLADO", "MOUSE",
                     "TABLET", "PC", "FOTOCOPIADORA", "SCANNER"]),
        ("comunicacion", ["ROUTER", "SWITCH", "RADIO", "TELEFONO", "ANTENA", "MODEM", "CENTRAL TELEFONICA",
                          "WALKIE", "CELULAR"]),
        ("cocina", ["CAFETERA", "MICROONDAS", "TOSTADORA", "HORNO", "COCINA", "PLANCHA", "HERVIDOR", "ARROCERA",
                    "SANDWICHERA", "OLLA"]),
        ("motor", ["VENTILADOR", "LICUADORA", "ASPIRADORA", "EXTRACTOR", "BOMBA", "TALADRO", "PULIDORA",
                   "COMPRESOR", "MOTOR", "SIERRA", "ESMERIL"]),
    ]

    PIEZAS = {
        "video": ["pantalla", "tarjeta principal", "fuente de poder", "retroiluminación", "lente o bloque óptico"],
        "computo": ["fuente de poder", "tarjeta madre", "disco de almacenamiento", "pantalla", "cabezal o rodillo de impresión"],
        "energia": ["batería interna", "transformador", "tarjeta de control", "relé de regulación"],
        "refrigeracion": ["compresor", "termostato", "burlete de la puerta", "ventilador interno", "tarjeta de control"],
        "cocina": ["resistencia calefactora", "termostato", "interruptor de encendido", "panel de control"],
        "motor": ["motor eléctrico", "capacitor de arranque", "rodamientos", "selector de velocidades", "aspas o cuchillas"],
        "comunicacion": ["batería", "antena", "tarjeta interna", "fuente de corriente", "puerto de conexión"],
        "generico": ["fuente de alimentación", "tarjeta de control", "motor o mecanismo principal", "interruptor de encendido"],
    }

    PRUEBAS = {
        "video": ["prueba de encendido y de imagen en pantalla", "verificación de entradas de video y audio",
                  "revisión de la fuente de poder y la retroiluminación"],
        "computo": ["prueba de arranque y diagnóstico de hardware", "verificación de puertos y periféricos",
                    "revisión de disco, memoria y alimentación"],
        "energia": ["medición de voltaje de entrada y salida", "prueba de carga y de respaldo de batería",
                    "revisión del transformador y de las tomas de salida"],
        "refrigeracion": ["prueba de arranque del compresor y de enfriamiento", "revisión de sellos, termostato y ventilador",
                          "verificación de la temperatura interna"],
        "cocina": ["prueba de encendido y de calentamiento", "revisión de resistencia, interruptores y cableado",
                   "verificación de continuidad eléctrica"],
        "motor": ["prueba de giro a distintas velocidades", "revisión de motor, rodamientos y cableado",
                  "medición de continuidad del bobinado"],
        "comunicacion": ["prueba de encendido y de señal", "verificación de puertos, antena y batería",
                         "revisión de conectividad y del cargador"],
        "generico": ["prueba de encendido y funcionamiento", "revisión visual y eléctrica general",
                     "verificación de partes móviles y de contacto"],
    }

    # Hallazgos como frases nominales, por familia y grupo de estado.
    HALLAZGOS = {
        "video": {
            "critico": ["pantalla con daño interno y líneas o manchas permanentes", "ausencia total de imagen o de retroiluminación",
                        "fuente de poder sin salida de voltaje", "tarjeta principal con fallas de arranque",
                        "carcasa y panel con golpes o fisuras"],
            "intermedio": ["imagen con parpadeos intermitentes", "entradas de video con contactos flojos",
                           "retroiluminación débil en algunas zonas", "encendido tardío por desgaste de la fuente"],
            "bien": ["imagen nítida y sin defectos", "entradas y controles respondiendo con normalidad",
                     "carcasa sin golpes relevantes"],
        },
        "computo": {
            "critico": ["falta de encendido y de arranque del sistema", "disco o memoria con fallas irrecuperables",
                        "tarjeta madre dañada por sobrecarga", "mecanismo de arrastre o impresión atascado y desgastado",
                        "pantalla o carcasa fracturada"],
            "intermedio": ["rendimiento lento por desgaste de componentes", "teclado o puertos con fallas parciales",
                           "batería o cargador con poca duración", "impresión con manchas por desgaste de rodillos"],
            "bien": ["arranque normal y sistema estable", "puertos y periféricos funcionando", "ausencia de ruidos y de sobrecalentamiento"],
        },
        "energia": {
            "critico": ["batería agotada que ya no retiene carga", "transformador con recalentamiento y olor a quemado",
                        "tarjeta de control dañada", "salidas de corriente sin voltaje"],
            "intermedio": ["autonomía reducida por desgaste de la batería", "tomas de salida con falso contacto",
                           "alarma intermitente sin causa clara"],
            "bien": ["voltaje de salida estable", "batería con respaldo aceptable", "indicadores de operación normales"],
        },
        "refrigeracion": {
            "critico": ["compresor sin arranque o bloqueado", "pérdida total de gas refrigerante o fugas",
                        "termostato y tarjeta de control dañados", "sellos de puerta deteriorados con oxidación general"],
            "intermedio": ["enfriamiento insuficiente", "ruido anormal del ventilador interno", "sello de puerta desgastado",
                           "termostato con lecturas imprecisas"],
            "bien": ["enfriamiento adecuado y estable", "sellos y ventilador en buen estado", "funcionamiento silencioso"],
        },
        "cocina": {
            "critico": ["resistencia quemada o sin calentamiento", "interruptores y cableado quemados",
                        "carcasa con corrosión y fugas eléctricas", "piezas en contacto con alimentos deterioradas"],
            "intermedio": ["calentamiento irregular", "perilla o interruptor flojos", "cable de alimentación con desgaste visible"],
            "bien": ["calentamiento uniforme y control correcto", "interruptores firmes", "limpieza y estado general aceptables"],
        },
        "motor": {
            "critico": ["motor quemado o trabado", "bobinado en cortocircuito", "aspas, cuchillas o rodamientos destruidos",
                        "carcasa agrietada con partes sueltas"],
            "intermedio": ["giro lento o con vibración", "selector de velocidades con falla parcial", "rodamientos con ruido por desgaste"],
            "bien": ["giro uniforme en todas las velocidades", "ausencia de vibraciones y ruidos anormales", "selector y base firmes"],
        },
        "comunicacion": {
            "critico": ["falta de encendido y de señal", "puertos o conectores dañados", "antena rota o sin recepción",
                        "tarjeta interna con fallas por humedad o sobrecarga"],
            "intermedio": ["señal inestable o con interferencia", "batería con poca duración", "botones o teclado con respuesta irregular"],
            "bien": ["señal y conectividad estables", "teclas, botones y puertos operando bien", "batería con autonomía aceptable"],
        },
        "generico": {
            "critico": ["daño total del sistema de funcionamiento", "falla eléctrica o mecánica que impide su uso",
                        "deterioro severo de carcasa y partes internas", "componentes principales faltantes o inservibles"],
            "intermedio": ["falla parcial en alguna de sus funciones", "desgaste visible en piezas móviles o de contacto",
                           "funcionamiento irregular e intermitente"],
            "bien": ["funcionamiento normal en todas sus funciones", "ausencia de daños visibles en carcasa y partes",
                     "desgaste dentro de lo esperado"],
        },
    }

    FRASES_PIEZA = {
        "critico": [
            "Componente afectado: {pieza}; su reposición no es viable por falta de existencias y costo elevado.",
            "El componente principal comprometido ({pieza}) ya no se consigue en el mercado local.",
            "Entre los elementos dañados figura: {pieza}, sin repuesto disponible.",
        ],
        "intermedio": [
            "Componente a sustituir: {pieza}, que sí puede conseguirse a un costo razonable.",
            "Para recuperar su funcionamiento debe reemplazarse el siguiente componente: {pieza}.",
        ],
        "bien": [
            "Componentes principales ({pieza}) en condición aceptable.",
            "Revisados {pieza} sin hallazgos que limiten su uso.",
        ],
    }

    REPUESTOS = {
        "Irreparable": [
            "Sin repuestos disponibles; tramitar descargo y baja de inventario.",
            "No procede reparación; enviar a descargo.",
            "Repuestos descontinuados ({pieza}); proceder con el descargo.",
            "Retirar del servicio y gestionar el descargo definitivo.",
            "Reposición de {pieza} inviable; solicitar descargo.",
        ],
        "Malo": [
            "Evaluar cotización de {pieza}; si excede el valor del bien, descargo.",
            "Solicitar presupuesto de reparación; de lo contrario, descargo.",
            "Cambio de {pieza} sujeto a viabilidad económica.",
            "Mantener fuera de servicio hasta decidir entre reparación y descargo.",
        ],
        "Intermedio": [
            "Reemplazar {pieza} y realizar mantenimiento correctivo.",
            "Reparación menor y prueba de funcionamiento posterior.",
            "Cambio de {pieza}, limpieza general y reevaluación.",
            "Programar mantenimiento y verificar el equipo en 15 días.",
        ],
        "Bien": [
            "Ninguno; mantenimiento preventivo periódico.",
            "Sin repuestos requeridos; continuar en servicio.",
            "Limpieza y revisión de rutina.",
            "Mantener el plan de mantenimiento preventivo.",
        ],
    }

    TONOS = {
        "Directo / Operativo": {
            "intro_hallazgo": ["Tiene", "Presenta", "Se le encontró"],
            "intro_prueba": ["Se hizo", "Se realizó"],
            "aperturas": [
                "Se revisó el equipo {ident} y se verificó su condición actual.",
                "Revisión del aparato {ident}: se comprobó cómo se encuentra hoy.",
                "Se probó {ident} para saber si todavía sirve.",
                "Se inspeccionó {ident} directamente en el área de resguardo.",
            ],
            "causas": {
                "critico": ["Por los años de uso ya no es viable repararlo.",
                            "Con tanto tiempo de servicio, los repuestos ya no se consiguen.",
                            "El desgaste acumulado hace que cualquier arreglo salga más caro que el equipo."],
                "intermedio": ["Tiene desgaste normal por el uso, pero todavía se puede arreglar.",
                               "La falla es puntual y se puede corregir con un arreglo sencillo."],
                "bien": ["El uso diario no le ha causado daños importantes.", "Se nota cuidado y buen mantenimiento."],
            },
            "impactos": {
                "critico": ["Mantenerlo en servicio es un riesgo y no aporta utilidad.",
                            "Seguir usándolo puede dañarlo más o causar fallas en pleno servicio."],
                "intermedio": ["Puede seguir en uso una vez corregida la falla.",
                               "Mientras no se repare conviene no usarlo en tareas importantes."],
                "bien": ["No afecta el trabajo diario.", "Puede seguir prestando servicio sin problema."],
            },
            "conclusiones": {
                "Irreparable": ["Ya no se puede reparar ni reutilizar; pasa a descargo.",
                                "No tiene arreglo, así que corresponde tramitar el descargo.",
                                "Queda fuera de uso y se envía a descargo."],
                "Malo": ["Está muy dañado; solo se repara si el costo lo justifica, de lo contrario va a descargo.",
                         "Su estado es malo y casi no conviene arreglarlo; se recomienda descargo.",
                         "Falla seria; repararlo sale casi tan caro como reponerlo."],
                "Intermedio": ["Está a medias: se puede arreglar y volver a usar.",
                               "Todavía tiene vida útil si se le hace la reparación indicada.",
                               "Funciona con fallas; conviene repararlo pronto."],
                "Bien": ["Está en buen estado y puede seguir en uso.", "Funciona correctamente; no necesita descargo.",
                         "Sin problemas; continúa en servicio."],
            },
            "recomendaciones": {
                "Irreparable": ["Retirarlo del área y tramitar el descargo.", "Separarlo del inventario activo y enviarlo a descargo."],
                "Malo": ["Pedir cotización de reparación y decidir; si no conviene, descargo.", "No usarlo hasta decidir entre reparación y descargo."],
                "Intermedio": ["Programar la reparación y volver a probarlo.", "Hacerle mantenimiento y revisarlo en unos días."],
                "Bien": ["Seguir con limpieza y revisión periódica.", "Mantenerlo en servicio con revisión normal."],
            },
        },
        "Técnico Formal": {
            "intro_hallazgo": ["Se constata", "La inspección evidencia", "Se verifica"],
            "intro_prueba": ["Se ejecutó", "Se efectuó"],
            "aperturas": [
                "Se practicó inspección técnica al equipo {ident}, conforme a los procedimientos de evaluación vigentes.",
                "Efectuada la revisión técnica del bien {ident}, se consigna el siguiente diagnóstico.",
                "En la evaluación funcional del aparato {ident} se determinó lo siguiente.",
                "Verificado el bien {ident} mediante revisión física y funcional, se dictamina lo que sigue.",
            ],
            "causas": {
                "critico": ["La falla es de carácter mayor y compromete sus componentes esenciales.",
                            "No existen repuestos certificados en el mercado local para su recuperación.",
                            "El deterioro acumulado por antigüedad supera los límites aceptables de operación."],
                "intermedio": ["El deterioro es parcial y atribuible al desgaste normal por horas de uso.",
                               "La falla detectada es localizada y no compromete la estructura general del bien."],
                "bien": ["El desgaste observado se encuentra dentro de los parámetros normales de operación.",
                         "Los componentes esenciales conservan sus características funcionales."],
            },
            "impactos": {
                "critico": ["Su permanencia en servicio compromete la confiabilidad y la seguridad operativa.",
                            "El costo estimado de reparación excede el valor residual del bien."],
                "intermedio": ["Una vez corregida la falla, recuperará sus parámetros de operación.",
                               "La reparación resulta técnica y económicamente viable."],
                "bien": ["No se identifican riesgos para la continuidad del servicio.", "El bien conserva plena capacidad operativa."],
            },
            "conclusiones": {
                "Irreparable": ["Se dictamina irreparable; procede su baja definitiva mediante descargo.",
                                "No resulta técnicamente viable su recuperación; corresponde descargo.",
                                "Queda inhabilitado para uso operativo y sujeto a trámite de descargo."],
                "Malo": ["Se dictamina en mal estado; su reparación solo procede si resulta económicamente justificable.",
                         "Condición desfavorable; se recomienda evaluar costo-beneficio previo a cualquier reparación o, en su defecto, el descargo.",
                         "El bien presenta fallas mayores con viabilidad de reparación reducida."],
                "Intermedio": ["Se dictamina en estado intermedio, con viabilidad técnica de reparación.",
                               "Condición regular; es recuperable mediante intervención correctiva.",
                               "El bien es reparable y puede reincorporarse al servicio tras la corrección indicada."],
                "Bien": ["Se dictamina en buen estado de funcionamiento; apto para continuar en servicio.",
                         "Condición satisfactoria; no procede descargo.",
                         "El bien opera dentro de parámetros normales y se mantiene en inventario activo."],
            },
            "recomendaciones": {
                "Irreparable": ["Tramitar el descargo y la baja del inventario conforme a la normativa institucional.",
                                "Excluir del servicio activo y remitir el expediente de descargo."],
                "Malo": ["Solicitar cotización de reparación y valorar su viabilidad económica antes de decidir su permanencia.",
                         "Suspender su uso hasta resolver entre reparación y descargo."],
                "Intermedio": ["Programar mantenimiento correctivo y verificación posterior de funcionamiento.",
                               "Realizar la reparación indicada y emitir una nueva evaluación."],
                "Bien": ["Continuar con el mantenimiento preventivo periódico.", "Mantener en servicio con inspecciones de rutina."],
            },
        },
        "Administrativo / Descargo": {
            "intro_hallazgo": ["Se registra:", "Consta en la revisión:", "Se hace constar:"],
            "intro_prueba": ["Se realizó", "Se practicó"],
            "aperturas": [
                "Conforme al control de inventario, el bien {ident} fue sometido a evaluación técnica.",
                "Para efectos del expediente administrativo, se evaluó el bien {ident}.",
                "En atención al proceso de depuración de inventario, se revisó {ident}.",
                "Revisado el bien {ident} registrado en el inventario institucional, se informa lo siguiente.",
            ],
            "causas": {
                "critico": ["El bien agotó su vida útil institucional y no cuenta con repuestos disponibles.",
                            "Por su antigüedad en el registro, no procede su reubicación ni reasignación.",
                            "La reparación no se justifica frente al valor del bien en libros."],
                "intermedio": ["El bien conserva valor en inventario y su reparación es justificable.",
                               "La falla no ha agotado la vida útil institucional del bien."],
                "bien": ["El bien se encuentra vigente dentro de su vida útil institucional.",
                         "Su estado permite mantenerlo en el inventario activo."],
            },
            "impactos": {
                "critico": ["No se justifica destinar recursos presupuestarios adicionales al bien.",
                            "Mantenerlo en inventario genera costos de resguardo sin utilidad operativa."],
                "intermedio": ["La inversión en reparación es menor al costo de reposición.",
                               "Se recomienda no darlo de baja mientras sea recuperable."],
                "bien": ["No requiere inversión adicional por el momento.", "No amerita trámite de baja."],
            },
            "conclusiones": {
                "Irreparable": ["Procede su inclusión en el listado de descargo para baja de inventario.",
                                "Dictamen favorable al descargo por irreparabilidad.",
                                "Queda listo para trámite administrativo de descargo."],
                "Malo": ["Se sugiere condicionar su permanencia en inventario al resultado de la cotización de reparación; de no ser viable, descargo.",
                         "Estado malo; se recomienda evaluar el descargo si la reparación no resulta económica.",
                         "Bien con deterioro importante, pendiente de decisión entre reparación y descargo."],
                "Intermedio": ["No procede descargo; se recomienda su reparación y permanencia en inventario.",
                               "Bien recuperable; se mantiene en el inventario activo.",
                               "Dictamen desfavorable al descargo por ser reparable."],
                "Bien": ["No procede descargo; el bien continúa en inventario activo.",
                         "Dictamen desfavorable al descargo por encontrarse en buen estado.",
                         "Bien vigente y operativo; sin observaciones para baja."],
            },
            "recomendaciones": {
                "Irreparable": ["Incluirlo en el acta de descargo y retirarlo del inventario activo.",
                                "Resguardarlo temporalmente mientras se completa el proceso de baja."],
                "Malo": ["Remitir solicitud de cotización a la unidad correspondiente.",
                         "Mantenerlo en resguardo hasta la decisión administrativa."],
                "Intermedio": ["Gestionar la reparación ante la unidad competente.",
                               "Mantenerlo en el inventario y reevaluar tras su reparación."],
                "Bien": ["Mantenerlo en el inventario activo sin cambios.", "Continuar con el control de inventario habitual."],
            },
        },
        "Detallado / Preventivo": {
            "intro_hallazgo": ["Se detecta", "Se identifica", "Se aprecia"],
            "intro_prueba": ["Se realizó", "Se efectuó"],
            "aperturas": [
                "La inspección preventiva realizada a {ident} permitió valorar su confiabilidad actual.",
                "Se examinó de forma detallada el aparato {ident}, considerando los riesgos de operación.",
                "Como parte de la revisión preventiva se evaluó {ident}.",
                "Tras revisar sus componentes y su historial de uso, se analizó {ident}.",
            ],
            "causas": {
                "critico": ["Se observa fatiga de materiales y pérdida de confiabilidad en sus componentes.",
                            "No existen repuestos seguros que garanticen una reparación duradera.",
                            "El desgaste generalizado elimina su margen seguro de operación."],
                "intermedio": ["Hay desgaste progresivo que, de no atenderse, derivará en una falla mayor.",
                               "El deterioro es corregible si se actúa de manera preventiva."],
                "bien": ["No se detectan señales de fatiga ni riesgo de falla próxima.",
                         "Los elementos de seguridad y control funcionan correctamente."],
            },
            "impactos": {
                "critico": ["Mantenerlo en servicio implica riesgo de falla inesperada o de incidente.",
                            "Su uso podría afectar la seguridad del personal y de otros equipos."],
                "intermedio": ["Atenderlo a tiempo evita que la falla avance y encarezca la reparación.",
                               "Debe vigilarse su comportamiento hasta que sea intervenido."],
                "bien": ["Conservarlo con revisiones periódicas evitará fallas futuras.", "El riesgo operativo es bajo."],
            },
            "conclusiones": {
                "Irreparable": ["Para evitar incidentes o fallas inesperadas, corresponde tramitar descargo.",
                                "No debe reincorporarse a turnos ni áreas operativas; procede descargo.",
                                "Queda fuera de circulación preventiva y sujeto a baja por descargo."],
                "Malo": ["Riesgo alto de falla; no se recomienda su uso hasta definir reparación o descargo.",
                         "Condición deficiente; se aconseja retirarlo de operación de forma preventiva.",
                         "Debe evaluarse con urgencia su reparación o su baja."],
                "Intermedio": ["Aún es recuperable; conviene intervenirlo de forma preventiva antes de que empeore.",
                               "Puede seguir en uso limitado mientras se programa su reparación.",
                               "Se recomienda una intervención correctiva a corto plazo y seguimiento."],
                "Bien": ["Sin riesgos detectados; se recomienda continuar con el plan de mantenimiento preventivo.",
                         "Apto para operar con revisiones periódicas.", "Condición segura; puede permanecer en servicio."],
            },
            "recomendaciones": {
                "Irreparable": ["Retirarlo de inmediato de las áreas operativas y desconectarlo del servicio.",
                                "Identificarlo como fuera de servicio hasta concluir el descargo."],
                "Malo": ["Rotularlo como fuera de servicio hasta su evaluación final.",
                         "No reasignarlo hasta definir su reparación o baja."],
                "Intermedio": ["Programar mantenimiento en un plazo corto y verificar su desempeño.",
                               "Registrar la falla y darle seguimiento semanal."],
                "Bien": ["Aplicar limpieza y verificación periódica.", "Registrar la fecha del próximo mantenimiento preventivo."],
            },
        },
        "Narrativo / Inspección de campo": {
            "intro_hallazgo": ["Se encontró", "Se halló", "Se observó"],
            "intro_prueba": ["Se hizo", "Se llevó a cabo"],
            "aperturas": [
                "Al recibir el aparato {ident} en el área de revisión, se procedió a inspeccionarlo paso a paso.",
                "Durante la visita de inspección se tuvo a la vista {ident} y se revisó con detenimiento.",
                "Se revisó en sitio {ident}, comenzando por el exterior y terminando por su funcionamiento.",
                "En la jornada de revisión se tomó {ident} para comprobar su condición real.",
            ],
            "causas": {
                "critico": ["Todo indica que el paso de los años y el uso constante terminaron por dañarlo de forma severa.",
                            "Al buscar repuestos se comprobó que ya no se encuentran en el mercado local.",
                            "El nivel de deterioro encontrado no deja margen para una reparación razonable."],
                "intermedio": ["El desgaste se aprecia, pero las partes principales siguen respondiendo.",
                               "La avería parece localizada y con arreglo posible."],
                "bien": ["A simple vista y al probarlo, se nota que ha tenido buen cuidado.",
                         "No se encontraron daños ni señales de desgaste importante."],
            },
            "impactos": {
                "critico": ["Devolverlo al servicio sería arriesgado y poco útil.",
                            "No tiene sentido seguir invirtiendo en un aparato en estas condiciones."],
                "intermedio": ["Con el arreglo adecuado podrá volver a trabajar con normalidad.",
                               "Por ahora es mejor usarlo con cuidado o dejarlo en espera."],
                "bien": ["Está en condiciones de seguir trabajando sin inconvenientes.",
                         "No se requiere ninguna intervención inmediata."],
            },
            "conclusiones": {
                "Irreparable": ["Tras la revisión completa se concluye que no tiene reparación posible y debe ir a descargo.",
                                "Al final de la inspección, el aparato queda descartado para cualquier uso y se enviará a descargo.",
                                "Se concluye que ya cumplió su ciclo y corresponde su descargo."],
                "Malo": ["Al terminar la revisión, su estado es malo y su recuperación es dudosa.",
                         "Se concluye que está muy afectado; solo valdría repararlo si el costo es bajo.",
                         "La condición encontrada es mala y probablemente termine en descargo."],
                "Intermedio": ["Terminada la revisión, el aparato es recuperable con una reparación.",
                               "Se concluye que funciona a medias y vale la pena arreglarlo.",
                               "Queda en condición regular, con posibilidad real de volver a servir."],
                "Bien": ["Al finalizar la revisión, el aparato funciona bien y puede seguir en uso.",
                         "Se concluye que está en buen estado y no requiere más acciones.",
                         "La inspección termina sin hallazgos importantes."],
            },
            "recomendaciones": {
                "Irreparable": ["Se recomienda apartarlo del resto y preparar su descargo.",
                                "Anotar su estado final y enviarlo al trámite de descargo."],
                "Malo": ["Se sugiere pedir un presupuesto de arreglo antes de decidir.", "Dejarlo aparte mientras se decide su destino."],
                "Intermedio": ["Se sugiere repararlo y probarlo de nuevo antes de devolverlo al servicio.",
                               "Programar el arreglo y volver a verificarlo."],
                "Bien": ["Se sugiere devolverlo a su lugar y mantener su cuidado habitual.", "Seguir con la limpieza y la revisión de rutina."],
            },
        },
    }

    # ------------------------------------------------------------------ utilidades
    @classmethod
    def familia(cls, equipo: str) -> str:
        eq = _sin_acentos_mayus(equipo)
        if not eq:
            return "generico"
        for familia, terminos in cls.FAMILIAS:
            for t in terminos:
                if re.search(r"(?<![A-Z0-9])" + re.escape(t) + r"(?![A-Z0-9])", eq):
                    return familia
        return "generico"

    @staticmethod
    def _grupo(estado: str) -> str:
        return {"Bien": "bien", "Intermedio": "intermedio"}.get((estado or "").strip().capitalize(), "critico")

    @staticmethod
    def _estado_norm(estado: str) -> str:
        e = (estado or "").strip().capitalize()
        return e if e in OPCIONES_ESTADO else "Irreparable"

    @staticmethod
    def _valido(valor: str) -> bool:
        v = (valor or "").strip()
        return bool(v) and v.upper() not in ("N/A", "S/N", "NO TIENE", "S/C", "-")

    @classmethod
    def _identificar(cls, equipo, marca, modelo, serie) -> str:
        base = (equipo or "").strip() or "el aparato"
        if cls._valido(marca):
            base += f" {marca.strip()}"
        detalles = []
        if cls._valido(modelo):
            detalles.append(f"modelo {modelo.strip()}")
        if cls._valido(serie):
            detalles.append(f"serie {serie.strip()}")
        return f"{base} ({', '.join(detalles)})" if detalles else base

    @staticmethod
    def _lista_natural(items: list[str]) -> str:
        if len(items) <= 1:
            return "".join(items)
        return "; ".join(items)

    # ------------------------------------------------------------------ generación
    VALORACION_ESTADO = {
        "Bien": [
            "La condición registrada es favorable y permite considerar la continuidad de uso del bien, sujeta al mantenimiento ordinario.",
            "De acuerdo con el estado consignado, el aparato conserva una condición general satisfactoria para las funciones que tiene asignadas.",
            "La clasificación actual corresponde a un bien funcional; no se justifica proponer sustituciones sin que exista un hallazgo documentado.",
            "El registro lo ubica en condición buena. Conviene conservar esta condición mediante limpieza, cuidado y controles programados.",
            "Con la información disponible, no se identifica una razón documental para recomendar su retiro del servicio.",
            "El estado informado permite mantener el bien en servicio, siempre que su desempeño real coincida con la evaluación técnica efectuada.",
        ],
        "Intermedio": [
            "La condición registrada es intermedia y aconseja una intervención correctiva puntual antes de que el desgaste avance.",
            "El bien conserva utilidad potencial, aunque requiere seguimiento y atención de los aspectos que motivaron su clasificación.",
            "La valoración indica funcionamiento parcial o condición no plenamente satisfactoria; debe precisarse el componente comprometido.",
            "Se considera recuperable de manera preliminar, sujeto a confirmar el alcance de la falla y la disponibilidad de repuestos.",
            "El estado actual permite plantear mantenimiento correctivo y una nueva comprobación antes de determinar su destino definitivo.",
            "La condición intermedia no equivale por sí sola a irreparabilidad; la decisión debe basarse en el diagnóstico y el costo real.",
        ],
        "Malo": [
            "La condición registrada es desfavorable y limita la confiabilidad del aparato para las tareas que tiene asignadas.",
            "El estado malo requiere valoración técnica y económica antes de autorizar una reparación o mantener el bien en servicio.",
            "La clasificación evidencia deterioro importante; debe identificarse con precisión el componente afectado y su posibilidad de recuperación.",
            "La continuidad de uso no debe darse por supuesta mientras persistan las condiciones que originaron esta clasificación.",
            "El bien presenta una condición deficiente según el registro, por lo que procede evaluar reparación, costo y vida útil remanente.",
            "La recuperación podría ser posible, pero debe sustentarse con diagnóstico, cotización y verificación de repuestos disponibles.",
        ],
        "Irreparable": [
            "La condición consignada es irreparable y, conforme a esa evaluación, no se considera procedente reincorporar el bien al servicio.",
            "El registro técnico clasifica el aparato como irreparable; la decisión de baja debe respaldarse con los hallazgos y antecedentes correspondientes.",
            "La clasificación informada indica que la recuperación no resulta viable. Corresponde documentar las razones técnicas y administrativas.",
            "De acuerdo con el estado registrado, el bien debe permanecer separado del inventario operativo mientras se tramita la determinación institucional.",
            "La condición declarada no permite recomendar su reutilización; el expediente debe incorporar el fundamento de irreparabilidad.",
            "El destino propuesto es el descargo, sujeto a la validación de los responsables y al cumplimiento del procedimiento institucional.",
        ],
    }

    VIABILIDAD_ESTADO = {
        "Bien": [
            "No se plantea una reparación correctiva con los datos disponibles; corresponde mantener el programa preventivo.",
            "La conveniencia técnica es conservarlo en servicio y vigilar que no aparezcan variaciones de funcionamiento.",
            "No se recomienda sustituir piezas sin diagnóstico que demuestre una necesidad concreta.",
        ],
        "Intermedio": [
            "La viabilidad debe establecerse identificando la falla, estimando el costo de reparación y comparándolo con el valor de reposición.",
            "Antes de una decisión definitiva, conviene solicitar diagnóstico del componente comprometido y confirmar si existe repuesto compatible.",
            "La reparación puede considerarse si el costo, el tiempo de intervención y la vida útil esperada justifican la inversión.",
            "Debe evitarse declarar el bien irreparable únicamente por su antigüedad, sin documentar el análisis técnico y económico.",
        ],
        "Malo": [
            "La recuperación queda condicionada a una evaluación especializada y a una cotización verificable de los componentes requeridos.",
            "Se recomienda comparar el costo total de reparación con el valor actual y la utilidad operativa que podría recuperarse.",
            "Si la intervención no es segura o económicamente razonable, deberá documentarse la alternativa administrativa correspondiente.",
            "La permanencia en servicio debe suspenderse cuando la falla comprometa la seguridad, la confiabilidad o la integridad del equipo.",
        ],
        "Irreparable": [
            "No corresponde comprometer recursos de reparación sin evidencia que contradiga la clasificación de irreparabilidad consignada.",
            "La decisión de descargo debe acompañarse de la justificación técnica, la identificación del bien y la validación administrativa.",
            "La valoración económica debe dejar constancia de la falta de viabilidad de recuperación o de la inexistencia de repuestos adecuados.",
            "Cualquier recuperación excepcional deberá sustentarse con un nuevo diagnóstico formal y autorización de la unidad competente.",
        ],
    }

    RECOMENDACIONES_COMPLEMENTARIAS = {
        "Bien": [
            "Programar limpieza, inspección visual y mantenimiento preventivo de acuerdo con las indicaciones del fabricante.",
            "Registrar la próxima revisión y mantener actualizada la identificación patrimonial del aparato.",
            "Conservar el equipo en condiciones apropiadas de almacenamiento y operación.",
        ],
        "Intermedio": [
            "Emitir orden de mantenimiento correctivo, registrar las piezas intervenidas y repetir la comprobación funcional al finalizar.",
            "Mantener seguimiento del bien hasta comprobar la corrección de la falla y actualizar su condición en el inventario.",
            "Solicitar diagnóstico y cotización; una vez reparado, documentar la prueba de funcionamiento y la fecha de retorno al servicio.",
        ],
        "Malo": [
            "Mantener el aparato identificado y bajo resguardo mientras se determina si procede reparación, reasignación o descargo.",
            "Solicitar un informe técnico y presupuesto desglosado; documentar la decisión adoptada y sus respaldos.",
            "No reincorporar el bien a tareas críticas hasta contar con evidencia de funcionamiento seguro.",
        ],
        "Irreparable": [
            "Integrar el bien al expediente de descargo con fotografías, identificación patrimonial y dictamen debidamente validado.",
            "Mantenerlo fuera de servicio, identificado y resguardado hasta completar la baja conforme al procedimiento institucional.",
            "Actualizar el inventario una vez aprobada la disposición final y conservar los documentos de respaldo.",
        ],
    }

    ALCANCE_Y_CONTROL = [
        "La presente redacción se construye con los datos consignados en el expediente; los resultados de pruebas instrumentales deben incorporarse únicamente cuando hayan sido efectuadas.",
        "Para emitir la versión definitiva, cotejar la identificación física, el estado real del aparato y los antecedentes de mantenimiento disponibles.",
        "Las conclusiones deben ser confirmadas por el técnico responsable y acompañarse de evidencia cuando el procedimiento institucional lo requiera.",
        "No se atribuyen mediciones, pruebas específicas ni sustituciones realizadas que no estén documentadas en los datos de entrada.",
        "La decisión final corresponde a la unidad técnica y administrativa competente, conforme a los respaldos que integren el expediente.",
    ]

    APERTURAS_CONTROLADAS = {
        "Directo / Operativo": [
            "Se prepara la valoración del bien {ident} con base en los datos que constan en el expediente.",
            "Para documentar la condición del bien {ident}, se consideran su identificación y el estado registrado.",
            "El presente dictamen resume la información disponible del bien {ident} y orienta las acciones siguientes.",
            "Con los datos incorporados para {ident}, se desarrolla la siguiente valoración técnica.",
        ],
        "Técnico Formal": [
            "La presente valoración técnica corresponde al bien {ident} y se formula a partir de los antecedentes consignados.",
            "En atención a la información documental del bien {ident}, se estructura el siguiente criterio técnico preliminar.",
            "Para efectos de trazabilidad, se analiza el estado informado del bien {ident} conforme a los datos del expediente.",
            "El análisis técnico-documental del bien {ident} se desarrolla con base en la identificación y condición registradas.",
        ],
        "Administrativo / Descargo": [
            "Para integrar el expediente patrimonial del bien {ident}, se deja organizada la siguiente valoración.",
            "En el marco del control de inventario, se documenta la condición registrada para {ident}.",
            "La presente redacción respalda el trámite administrativo relacionado con el bien {ident}, según los datos disponibles.",
            "A efectos de control y trazabilidad institucional, se resume la información registrada de {ident}.",
        ],
        "Detallado / Preventivo": [
            "Desde el enfoque de conservación y continuidad operativa, se analiza la condición registrada del bien {ident}.",
            "La valoración preventiva de {ident} organiza los antecedentes disponibles y las medidas de seguimiento recomendadas.",
            "Para orientar la conservación segura del bien {ident}, se consideran su estado informado y las acciones que correspondan.",
            "El presente análisis de {ident} busca facilitar una decisión sustentada sobre mantenimiento, uso o disposición.",
        ],
        "Narrativo / Inspección de campo": [
            "En relación con el aparato {ident}, se organiza la información incorporada al registro para documentar su condición.",
            "La información disponible sobre {ident} permite elaborar la siguiente síntesis técnica y administrativa.",
            "Con el propósito de dejar constancia del estado de {ident}, se desarrolla la valoración que sigue.",
            "A partir de los antecedentes del bien {ident}, se presenta una descripción ordenada de su condición y destino recomendado.",
        ],
    }

    @staticmethod
    def _contiene_indicio_de_falla(texto: str) -> bool:
        normal = _sin_acentos_mayus(texto)
        # Retira negaciones habituales para no interpretar "no presenta fallas" como avería.
        normal = re.sub(
            r"\bNO\s+(?:SE\s+)?(?:PRESENTA|OBSERVA|REGISTRA|REPORTA|IDENTIFICA)\s+(?:NINGUNA?\s+)?(?:FALLAS?|DANOS?|ANOMALIAS?|DEFECTOS?)\b",
            " ", normal,
        )
        normal = re.sub(r"\bSIN\s+(?:FALLAS?|DANOS?|ANOMALIAS?|DEFECTOS?)\b", " ", normal)
        indicadores = (
            "FALLA", "DANO", "RUIDO ANORMAL", "VIBRACION", "FUGA", "IRREGULAR",
            "NO ENCIENDE", "NO FUNCIONA", "NO ENFRIA", "NO CALIENTA", "NO CARGA",
            "SOBRECALENT", "FISURA", "FRACTURA", "QUEMAD", "DESGASTE SEVERO",
            "ATASC", "ERROR DE", "PANTALLA DANADA", "SIN SENAL", "BAJA AUTONOMIA",
        )
        return any(token in normal for token in indicadores)

    @staticmethod
    def _describe_funcionamiento_correcto(texto: str) -> bool:
        normal = _sin_acentos_mayus(texto)
        indicadores = (
            "FUNCIONA CORRECTAMENTE", "FUNCIONAMIENTO NORMAL", "EN BUEN ESTADO",
            "SIN FALLAS", "SIN DANOS", "OPERA CON NORMALIDAD", "TRABAJA CORRECTAMENTE",
            "ENCIENDE Y FUNCIONA", "PRUEBA SATISFACTORIA",
        )
        return any(token in normal for token in indicadores)

    @staticmethod
    def _limpiar_texto(texto: str) -> str:
        return " ".join(str(texto or "").replace("\r", " ").split()).strip()

    @classmethod
    def _componer(cls, ident, familia, estado, tono, longitud, observaciones_registradas="") -> dict:
        """Compone un dictamen estructurado; no inventa pruebas ni fallas no aportadas."""
        estado = cls._estado_norm(estado)
        grupo = cls._grupo(estado)
        banco = cls.TONOS[tono]
        observaciones = cls._limpiar_texto(observaciones_registradas)

        apertura = random.choice(cls.APERTURAS_CONTROLADAS[tono]).format(
            ident=ident, equipo=ident.split(" (")[0]
        )
        valoracion = random.choice(cls.VALORACION_ESTADO[estado])
        viabilidad = random.choice(cls.VIABILIDAD_ESTADO[estado])
        conclusion = random.choice(banco["conclusiones"][estado])
        recomendacion = random.choice(banco["recomendaciones"][estado])
        complemento = random.choice(cls.RECOMENDACIONES_COMPLEMENTARIAS[estado])
        control = random.choice(cls.ALCANCE_Y_CONTROL)

        # Si el estado elegido y las observaciones escritas se contradicen,
        # el generador no fuerza una conclusión: señala la discrepancia para validación.
        discrepancia = False
        if observaciones:
            tiene_indicio = cls._contiene_indicio_de_falla(observaciones)
            funcionamiento_correcto = cls._describe_funcionamiento_correcto(observaciones)
            if estado == "Bien" and tiene_indicio:
                discrepancia = True
            elif estado == "Irreparable" and funcionamiento_correcto:
                discrepancia = True
            elif estado == "Intermedio" and any(x in _sin_acentos_mayus(observaciones) for x in (
                "IRREPARABLE", "NO TIENE REPARACION", "SIN POSIBILIDAD DE REPARACION"
            )):
                discrepancia = True
            elif estado == "Malo" and funcionamiento_correcto:
                discrepancia = True

        if discrepancia:
            valoracion = (
                f"Existe una discrepancia entre el estado seleccionado ({estado}) y la descripción aportada. "
                "Debe verificarse la condición física y funcional del aparato y corregirse el registro antes de emitir una conclusión definitiva."
            )
            viabilidad = (
                "No corresponde definir reparación, continuidad de uso ni descargo hasta aclarar la diferencia entre la clasificación y los hallazgos registrados."
            )
            conclusion = (
                "Conclusión pendiente de validación: la clasificación del estado y las observaciones no son consistentes entre sí."
            )
            recomendacion = (
                "Repetir o complementar la evaluación, confirmar los datos con el responsable técnico y actualizar el expediente antes de aprobar el dictamen."
            )
            complemento = (
                "Conservar ambas referencias en el historial y documentar quién autorizó la corrección del estado o de la observación."
            )

        if observaciones:
            fallas = observaciones
            antecedente = f"Hallazgos consignados para esta evaluación: {observaciones}"
        else:
            fallas = (
                f"Estado registrado: {estado}. No se aportaron fallas puntuales en los datos de entrada; "
                "incorporar aquí únicamente los hallazgos comprobados durante la inspección."
            )
            antecedente = (
                "No se suministró una descripción específica de fallas. La valoración se limita al estado "
                f"registrado ({estado}) y deberá complementarse con los hallazgos verificados."
            )

        intro = random.choice([
            "Con base en la información incorporada al expediente,",
            "A partir de los datos de identificación y condición disponibles,",
            "Para efectos de la evaluación y trazabilidad del bien,",
            "Tomando como referencia el estado consignado en la ficha,",
            "En atención a la información registrada para este aparato,",
        ])
        enfoque = random.choice([
            "La valoración considera la condición funcional, la posibilidad de recuperación y la conveniencia de mantener el bien en servicio.",
            "El análisis debe distinguir entre el estado físico, la capacidad operativa y la viabilidad económica de una eventual intervención.",
            "La determinación del destino del aparato debe apoyarse en evidencia técnica, disponibilidad de repuestos y utilidad institucional.",
            "La decisión se orienta a proteger la continuidad del servicio, la seguridad del personal y el uso adecuado de los recursos.",
        ])
        familia_txt = {
            "video": "equipo de visualización o captura de imagen",
            "computo": "equipo informático o de impresión",
            "energia": "equipo de alimentación o respaldo eléctrico",
            "refrigeracion": "equipo de refrigeración o climatización",
            "cocina": "equipo de preparación o calentamiento",
            "motor": "equipo electromecánico",
            "comunicacion": "equipo de comunicación",
            "generico": "bien sujeto a evaluación técnica",
        }.get(familia, "bien sujeto a evaluación técnica")
        contexto_familia = random.choice([
            f"Por su naturaleza, corresponde valorar los elementos funcionales propios de un {familia_txt}, sin dar por comprobada una falla que no figure en el registro.",
            f"La revisión debe considerar los componentes funcionales característicos del {familia_txt} y documentar cualquier anomalía observada.",
            f"El análisis particular del {familia_txt} debe centrarse en su función principal, integridad física y condiciones seguras de operación.",
        ])

        bloques = []
        # La estructura aumenta progresivamente según la longitud seleccionada.
        if longitud == "Corta":
            bloques = [
                ("VALORACIÓN TÉCNICA", f"{intro} {valoracion}"),
                ("CONCLUSIÓN", conclusion),
                ("RECOMENDACIÓN", recomendacion),
            ]
        elif longitud == "Media":
            bloques = [
                ("IDENTIFICACIÓN", ident + "."),
                ("VALORACIÓN TÉCNICA", f"{apertura} {valoracion}"),
                ("CONCLUSIÓN", conclusion),
                ("RECOMENDACIÓN", f"{recomendacion} {complemento}"),
            ]
        elif longitud == "Larga":
            bloques = [
                ("IDENTIFICACIÓN", ident + "."),
                ("OBJETO DE LA EVALUACIÓN", f"{apertura} {intro} se analiza la condición registrada y la utilidad institucional del bien."),
                ("CONDICIÓN Y ANTECEDENTES", f"{valoracion} {antecedente}"),
                ("ANÁLISIS DE VIABILIDAD", f"{viabilidad} {enfoque}"),
                ("CONCLUSIÓN", conclusion),
                ("RECOMENDACIÓN", f"{recomendacion} {complemento}"),
            ]
        elif longitud == "Extensa":
            bloques = [
                ("IDENTIFICACIÓN DEL BIEN", ident + "."),
                ("OBJETO Y ALCANCE", f"{apertura} {intro} se emite una valoración documental de la condición informada, sin sustituir las verificaciones que correspondan en campo."),
                ("CONDICIÓN REGISTRADA", f"{valoracion} {antecedente}"),
                ("CONSIDERACIONES TÉCNICAS", f"{enfoque} {contexto_familia}"),
                ("ANÁLISIS DE VIABILIDAD", viabilidad),
                ("CONCLUSIÓN TÉCNICA", conclusion),
                ("RECOMENDACIONES Y SEGUIMIENTO", f"{recomendacion} {complemento}"),
                ("CONTROL DEL EXPEDIENTE", control),
            ]
        else:  # Muy extensa
            detalle_adicional = random.choice([
                "Conviene dejar constancia de la fecha de evaluación, responsable que efectuó la revisión, ubicación del bien y evidencia que respalda la clasificación asignada.",
                "El expediente debe permitir reconstruir la decisión: identificación patrimonial, condición encontrada, criterio técnico, alternativa considerada y autorización correspondiente.",
                "Cuando existan fotografías, cotizaciones, órdenes de trabajo o antecedentes de mantenimiento, deberán incorporarse como anexos y vincularse con el registro del aparato.",
                "Toda intervención posterior deberá reflejarse en el historial del bien, indicando actividad realizada, repuestos utilizados, responsable y resultado de la comprobación.",
            ])
            bloques = [
                ("IDENTIFICACIÓN DEL BIEN", ident + "."),
                ("OBJETO DE LA EVALUACIÓN", f"{apertura} {intro} se desarrolla una valoración ampliada para documentar la condición del aparato y orientar la decisión técnica y administrativa."),
                ("CONDICIÓN REGISTRADA", f"{valoracion} {antecedente}"),
                ("ANTECEDENTES Y ALCANCE", f"{enfoque} {contexto_familia}"),
                ("ANÁLISIS DE VIABILIDAD TÉCNICA Y ECONÓMICA", f"{viabilidad} La comparación deberá considerar costo de intervención, disponibilidad de componentes, tiempo fuera de servicio y utilidad esperada."),
                ("CONCLUSIÓN TÉCNICA", conclusion),
                ("RECOMENDACIONES", f"{recomendacion} {complemento}"),
                ("TRAZABILIDAD ADMINISTRATIVA", detalle_adicional),
                ("VALIDACIÓN", control),
            ]

        dictamen = "\n\n".join(f"{titulo}\n{contenido}" for titulo, contenido in bloques)
        dictamen = dictamen.strip()

        if discrepancia:
            repuestos = (
                "No determinar ni adquirir repuestos hasta confirmar el estado real del aparato y aclarar la discrepancia documental."
            )
        elif estado == "Bien":
            repuestos = random.choice([
                "No se propone sustitución de componentes con la información disponible; mantener mantenimiento preventivo.",
                "No se identifican repuestos requeridos en los datos suministrados. Verificar durante las revisiones periódicas.",
                "Sin requerimiento de repuestos registrado. Cualquier sustitución deberá responder a un hallazgo documentado.",
            ])
        elif estado == "Intermedio":
            repuestos = random.choice([
                "Identificar el componente afectado y confirmar compatibilidad, disponibilidad y costo antes de autorizar su sustitución.",
                "Repuestos por determinar después del diagnóstico específico; evitar solicitar piezas sin confirmar la referencia del componente.",
                "Cotizar únicamente los componentes cuya falla haya sido comprobada y documentada en la inspección.",
            ])
        elif estado == "Malo":
            repuestos = random.choice([
                "Repuestos sujetos a diagnóstico y cotización. Comparar el costo total de reparación con el valor y utilidad del bien.",
                "No se especifica una pieza sin evidencia del componente dañado; solicitar evaluación y presupuesto desglosado.",
                "Determinar disponibilidad de repuestos originales o compatibles y valorar la conveniencia económica de la intervención.",
            ])
        else:
            repuestos = random.choice([
                "No se recomienda adquirir repuestos hasta validar la clasificación de irreparabilidad; documentar la falta de viabilidad y tramitar descargo.",
                "Sin repuestos autorizados para compra. La baja deberá sustentarse en el diagnóstico y en la evaluación de disponibilidad y costo.",
                "No procede proponer sustituciones sin una nueva evaluación que modifique formalmente el criterio de irreparabilidad.",
            ])

        return {
            "dictamen_tecnico": dictamen,
            "fallas_observadas": fallas,
            "repuestos_sugeridos": repuestos,
        }

    @classmethod
    def generar(
        cls,
        equipo: str,
        marca: str = "",
        modelo: str = "",
        serie: str = "",
        estado: str = "Irreparable",
        tono: str = "Directo / Operativo",
        longitud: str = "Media",
        recientes: set | list | None = None,
        observaciones_registradas: str = "",
    ) -> dict:
        """Devuelve dictamen estructurado, hallazgos aportados y acción/repuestos sugeridos."""
        estado_n = cls._estado_norm(estado)
        tono_n = tono if tono in cls.TONOS else "Directo / Operativo"
        long_n = (longitud or "Media").strip().capitalize()
        if long_n not in OPCIONES_LONGITUD_DICT:
            long_n = "Media"

        familia = cls.familia(equipo)
        ident = cls._identificar(equipo, marca, modelo, serie)
        evitar = set(recientes or [])
        resultado = cls._componer(
            ident, familia, estado_n, tono_n, long_n,
            observaciones_registradas=observaciones_registradas,
        )
        for _ in range(50):
            if resultado["dictamen_tecnico"] not in evitar:
                break
            resultado = cls._componer(
                ident, familia, estado_n, tono_n, long_n,
                observaciones_registradas=observaciones_registradas,
            )
        return resultado



class BaulDesplegableArriba:
    """Abre un baúl/panel flotante posicionado ARRIBA del botón disparador."""

    def __init__(self, master: tk.Misc, widget_ancla: tk.Widget, on_seleccionar, paleta: dict | None = None):
        self.master = master
        self.widget_ancla = widget_ancla
        self.on_seleccionar = on_seleccionar
        self.paleta = paleta or PALETAS_COLORES["Esmeralda / Bosque"]
        self.top: tk.Toplevel | None = None

    def set_paleta(self, paleta: dict):
        self.paleta = paleta

    def alternar(self):
        if self.top is not None and self.top.winfo_exists():
            self.cerrar()
            return
        self.abrir()

    def cerrar(self):
        if self.top is not None and self.top.winfo_exists():
            self.top.destroy()
        self.top = None

    def abrir(self):
        self.cerrar()
        self.widget_ancla.update_idletasks()
        top = tk.Toplevel(self.master)
        top.overrideredirect(True)
        top.configure(bg=self.paleta["borde_sutil"])
        self.top = top

        marco = tk.Frame(
            top,
            bg=self.paleta["bg_tarjeta"],
            highlightbackground=self.paleta["baul_borde"],
            highlightthickness=1,
            padx=8,
            pady=8,
        )
        marco.pack(fill="both", expand=True)

        self._poblar_contenido(marco)
        top.update_idletasks()

        ancho_baul = max(top.winfo_reqwidth(), self.widget_ancla.winfo_width(), 220)
        alto_baul = top.winfo_reqheight()

        x_ancla = self.widget_ancla.winfo_rootx()
        y_ancla = self.widget_ancla.winfo_rooty()

        x_pos = max(10, x_ancla)
        y_pos = max(10, y_ancla - alto_baul - 6)

        top.geometry(f"{ancho_baul}x{alto_baul}+{x_pos}+{y_pos}")
        top.bind("<Escape>", lambda _e: self.cerrar())

    def _poblar_contenido(self, contenedor: tk.Frame):
        raise NotImplementedError


class BaulEstadoArriba(BaulDesplegableArriba):
    def _poblar_contenido(self, contenedor: tk.Frame):
        cab = tk.Frame(contenedor, bg=self.paleta["bg_tarjeta"])
        cab.pack(fill="x", pady=(0, 6))
        tk.Label(
            cab,
            text="ESTADO (ARRIBA)",
            bg=self.paleta["bg_tarjeta"],
            fg=self.paleta["texto_claro"],
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        tk.Button(
            cab,
            text="X",
            command=self.cerrar,
            relief="flat",
            bg=self.paleta["bg_campo"],
            fg=self.paleta["texto_claro"],
            font=("Segoe UI", 8, "bold"),
        ).pack(side="right")

        estilos_estado = {
            "Bien": ("#14532d", "#dcfce7"),
            "Intermedio": ("#713f12", "#fef9c3"),
            "Malo": ("#7f1d1d", "#fee2e2"),
            "Irreparable": ("#020617", "#f8fafc"),
        }

        for estado in OPCIONES_ESTADO:
            bg_c, fg_c = estilos_estado.get(estado, (self.paleta["bg_campo"], self.paleta["texto_claro"]))
            btn = tk.Button(
                contenedor,
                text=estado,
                bg=bg_c,
                fg=fg_c,
                activebackground=bg_c,
                activeforeground=fg_c,
                font=("Segoe UI", 9, "bold"),
                relief="solid",
                bd=1,
                anchor="w",
                padx=10,
                pady=5,
                command=lambda val=estado: self._elegir(val),
            )
            btn.pack(fill="x", pady=2)

    def _elegir(self, valor: str):
        self.on_seleccionar(valor)
        self.cerrar()


class BaulColoresArriba(BaulDesplegableArriba):
    def _poblar_contenido(self, contenedor: tk.Frame):
        cab = tk.Frame(contenedor, bg=self.paleta["bg_tarjeta"])
        cab.pack(fill="x", pady=(0, 6))
        tk.Label(
            cab,
            text="BAÚL DE COLORES",
            bg=self.paleta["bg_tarjeta"],
            fg=self.paleta["texto_claro"],
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        tk.Button(
            cab,
            text="X",
            command=self.cerrar,
            relief="flat",
            bg=self.paleta["bg_campo"],
            fg=self.paleta["texto_claro"],
            font=("Segoe UI", 8, "bold"),
        ).pack(side="right")

        grilla = tk.Frame(contenedor, bg=self.paleta["bg_tarjeta"])
        grilla.pack(fill="both", expand=True)

        columnas = 3
        for idx, (nombre, hex_bg, _hex_fg) in enumerate(OPCIONES_COLOR):
            fila = idx // columnas
            col = idx % columnas
            celda = tk.Frame(grilla, bg=self.paleta["bg_tarjeta"], padx=3, pady=3)
            celda.grid(row=fila, column=col, sticky="nsew")

            muestra = tk.Label(celda, text="  ", bg=hex_bg, width=3, relief="solid", bd=1)
            muestra.pack(side="left", padx=(0, 4))

            btn = tk.Button(
                celda,
                text=nombre,
                bg=self.paleta["bg_campo"],
                fg=self.paleta["texto_claro"],
                activebackground=self.paleta["baul_hover"],
                activeforeground="#ffffff",
                font=("Segoe UI", 8, "bold"),
                relief="solid",
                bd=1,
                padx=6,
                pady=3,
                command=lambda val=nombre: self._elegir(val),
            )
            btn.pack(side="left")

    def _elegir(self, valor: str):
        self.on_seleccionar(valor)
        self.cerrar()


def sanitizar_nombre(texto: str, respaldo: str = "SIN_DATO") -> str:
    limpio = re.sub(r"[^A-Za-z0-9_-]+", "_", (texto or "").strip()).strip("_")
    return limpio if limpio else respaldo


def generar_nombre_archivo(datos: dict, extension: str = ".txt") -> str:
    num_dict = sanitizar_nombre(datos.get("num_dictamen", ""), "DICTAMEN")
    total = len(datos.get("articulos", []))
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{num_dict}_{total}art_{sello}{extension}"


def generar_nombre_imagen_aparato(detalle_aparato: dict, extension: str = ".jpg") -> str:
    aparato = sanitizar_nombre(detalle_aparato.get("aparato", ""), "APARATO")
    serie = sanitizar_nombre(
        detalle_aparato.get("serie") or detalle_aparato.get("codigo") or "", "S_N"
    )
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"DICTAMEN_{aparato}_{serie}_{sello}{extension}"


def construir_ficha_texto(datos: dict, ruta_archivo: str, dictamenes_aparato: dict | None = None) -> str:
    dictamenes_aparato = dictamenes_aparato or {}
    lineas_articulos = []
    bloques_individuales = []

    for idx, art in enumerate(datos.get("articulos", []), start=1):
        lineas_articulos.append(
            f"{idx:03d} | Equipo: {art['equipo']} | Marca: {art['marca']} | "
            f"Modelo: {art['modelo']} | Serie: {art['serie']} | Color: {art['color']} | "
            f"Estado: {art['estado']} | Ficha SIAFI / Inventario: {art['siafi_inv']} | "
            f"Observaciones: {art['observaciones']} | ID Registro: {art.get('_id_registro', '')}"
        )

        k = clave_aparato(art)
        if k in dictamenes_aparato:
            det = dictamenes_aparato[k]
            bloques_individuales.append(
                f"[{idx:03d}] {art['equipo']} ({art['marca']} / {art['modelo']} / Serie: {art['serie']})\n"
                f"      Estado: {det.get('estado', art['estado'])} | Actualizado: {det.get('actualizado', '')}\n"
                f"      Dictamen: {det.get('dictamen_tecnico', '')}\n"
                f"      Fallas/Obs.: {det.get('fallas_observadas', '')}\n"
                f"      Repuestos/Acción: {det.get('repuestos_sugeridos', '')}"
            )

    cuerpo_articulos = (
        "\n".join(lineas_articulos) if lineas_articulos else "Sin artículos registrados."
    )
    cuerpo_individuales = (
        "\n\n".join(bloques_individuales)
        if bloques_individuales
        else "Sin dictámenes individuales registrados para los artículos de este lote."
    )

    return f"""================================================================================
{datos['institucion']}
UBICACIÓN: {datos['ubicacion']}
FICHA DE DICTAMEN TÉCNICO POR LOTE DE ARTÍCULOS
================================================================================
Fecha:               {datos['fecha']}
N.º de Dictamen:     {datos['num_dictamen']}
Total de Artículos:  {len(datos.get('articulos', []))}
Técnico:             {datos['tecnico']}
Encargado de bienes: {datos['encargado_bienes']}
Gerente adm.:        {datos['gerente_admin']}
Archivo Generado:    {ruta_archivo}
--------------------------------------------------------------------------------
JUSTIFICACIÓN
--------------------------------------------------------------------------------
{datos['justificacion']}
--------------------------------------------------------------------------------
ARTÍCULOS DEL EXPEDIENTE
--------------------------------------------------------------------------------
{cuerpo_articulos}
--------------------------------------------------------------------------------
DICTAMEN TÉCNICO EXCLUSIVO POR APARATO
--------------------------------------------------------------------------------
{cuerpo_individuales}
--------------------------------------------------------------------------------
FIRMAS DE VALIDACIÓN
--------------------------------------------------------------------------------
___________________________     ___________________________     ___________________________
{datos['tecnico']}           {datos['encargado_bienes']}          {datos['gerente_admin']}
Técnico Evaluador               Encargado de Bienes             Gerente Administrativo
================================================================================
"""


def parsear_ficha_txt(ruta_txt: str) -> dict:
    datos = {
        "num_dictamen": os.path.basename(ruta_txt),
        "fecha": FECHA_DEFAULT,
        "institucion": INSTITUCION_DEFAULT,
        "ubicacion": UBICACION_DEFAULT,
        "tecnico": TECNICO_DEFAULT,
        "encargado_bienes": ENCARGADO_BIENES_DEFAULT,
        "gerente_admin": GERENTE_ADMIN_DEFAULT,
        "justificacion": "",
        "articulos": [],
        "ruta_archivo": ruta_txt,
    }

    seccion = None
    lineas_just = []

    try:
        with open(ruta_txt, "r", encoding="utf-8") as f:
            for linea in f:
                s = linea.strip()
                if s.startswith("Fecha:"):
                    datos["fecha"] = s.split(":", 1)[1].strip()
                elif s.startswith("N.º de Dictamen:"):
                    datos["num_dictamen"] = s.split(":", 1)[1].strip()
                elif s.startswith("UBICACIÓN:"):
                    datos["ubicacion"] = s.split(":", 1)[1].strip()
                elif s.startswith("Técnico:"):
                    datos["tecnico"] = s.split(":", 1)[1].strip()
                elif s.startswith("Encargado de bienes:"):
                    datos["encargado_bienes"] = s.split(":", 1)[1].strip()
                elif s.startswith("Gerente adm.:"):
                    datos["gerente_admin"] = s.split(":", 1)[1].strip()
                elif s == "JUSTIFICACIÓN":
                    seccion = "justificacion"
                    continue
                elif s == "ARTÍCULOS DEL EXPEDIENTE":
                    seccion = "articulos"
                    continue
                elif (
                    s.startswith("DICTAMEN TÉCNICO EXCLUSIVO POR APARATO")
                    or s.startswith("FIRMAS DE VALIDACIÓN")
                    or s.startswith("===")
                ):
                    if seccion in ("justificacion", "articulos"):
                        seccion = None
                    continue

                if s.startswith("---"):
                    continue

                if seccion == "justificacion":
                    if s:
                        lineas_just.append(s)
                elif seccion == "articulos" and " | Equipo: " in s:
                    partes = s.split(" | ")
                    art = {
                        "equipo": "",
                        "marca": "",
                        "modelo": "",
                        "serie": "",
                        "color": "",
                        "estado": "Intermedio",
                        "siafi_inv": "",
                        "observaciones": "",
                        "_id_registro": "",
                    }
                    for p in partes[1:]:
                        if p.startswith("Equipo: "):
                            art["equipo"] = p[len("Equipo: "):].strip()
                        elif p.startswith("Marca: "):
                            art["marca"] = p[len("Marca: "):].strip()
                        elif p.startswith("Modelo: "):
                            art["modelo"] = p[len("Modelo: "):].strip()
                        elif p.startswith("Serie: "):
                            art["serie"] = p[len("Serie: "):].strip()
                        elif p.startswith("Color: "):
                            art["color"] = p[len("Color: "):].strip()
                        elif p.startswith("Estado: "):
                            art["estado"] = p[len("Estado: "):].strip()
                        elif p.startswith("Ficha SIAFI / Inventario: "):
                            art["siafi_inv"] = p[len("Ficha SIAFI / Inventario: "):].strip()
                        elif p.startswith("Observaciones: "):
                            art["observaciones"] = p[len("Observaciones: "):].strip()
                        elif p.startswith("ID Registro: "):
                            art["_id_registro"] = p[len("ID Registro: "):].strip()
                    if not art.get("_id_registro"):
                        firma = "|".join(str(art.get(k, "")) for k in (
                            "equipo", "marca", "modelo", "serie", "siafi_inv", "color", "estado"
                        ))
                        semilla = (
                            os.path.normcase(os.path.abspath(ruta_txt)) + "|" +
                            str(len(datos["articulos"])) + "|" + firma
                        )
                        art["_id_registro"] = uuid.uuid5(uuid.NAMESPACE_URL, semilla).hex
                    datos["articulos"].append(art)
    except OSError:
        pass

    datos["justificacion"] = " ".join(lineas_just).strip()
    return datos


def _cargar_fuente(tamano: int, negrita: bool = False):
    rutas = (
        [
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\calibrib.ttf",
            r"C:\Windows\Fonts\DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        ]
        if negrita
        else [
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\calibri.ttf",
            r"C:\Windows\Fonts\DejaVuSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        ]
    )
    for r in rutas:
        if os.path.exists(r):
            try:
                return ImageFont.truetype(r, tamano)
            except OSError:
                pass
    return ImageFont.load_default()


def _ancho_texto_imagen(draw, texto: str, fuente) -> float:
    """Mide texto en píxeles, con compatibilidad entre versiones de Pillow."""
    try:
        return float(draw.textlength(str(texto), font=fuente))
    except (AttributeError, TypeError, ValueError):
        caja = draw.textbbox((0, 0), str(texto), font=fuente)
        return float(caja[2] - caja[0])


def _alto_linea_imagen(draw, fuente, extra: int = 5) -> int:
    try:
        caja = draw.textbbox((0, 0), "Ágj|", font=fuente)
        alto = caja[3] - caja[1]
    except (AttributeError, TypeError, ValueError):
        alto = getattr(fuente, "size", 14)
    return max(12, int(alto) + extra)


def _envolver_texto_imagen(draw, texto, fuente, ancho_maximo: int) -> list[str]:
    """Ajusta texto por ancho real en píxeles y divide palabras demasiado largas."""
    texto = "" if texto is None else str(texto)
    ancho_maximo = max(24, int(ancho_maximo))
    resultado: list[str] = []

    def dividir_palabra(palabra: str) -> list[str]:
        partes: list[str] = []
        actual = ""
        for caracter in palabra:
            prueba = actual + caracter
            if actual and _ancho_texto_imagen(draw, prueba, fuente) > ancho_maximo:
                partes.append(actual)
                actual = caracter
            else:
                actual = prueba
        if actual:
            partes.append(actual)
        return partes or [""]

    for parrafo in texto.replace("\r", "").split("\n"):
        palabras = parrafo.split()
        if not palabras:
            resultado.append("")
            continue
        linea = ""
        for palabra in palabras:
            if _ancho_texto_imagen(draw, palabra, fuente) > ancho_maximo:
                if linea:
                    resultado.append(linea)
                    linea = ""
                segmentos = dividir_palabra(palabra)
                resultado.extend(segmentos[:-1])
                linea = segmentos[-1]
                continue
            candidata = palabra if not linea else f"{linea} {palabra}"
            if not linea or _ancho_texto_imagen(draw, candidata, fuente) <= ancho_maximo:
                linea = candidata
            else:
                resultado.append(linea)
                linea = palabra
        if linea:
            resultado.append(linea)
    return resultado or [""]


def _dibujar_lineas_imagen(draw, lineas: list[str], xy: tuple[int, int], fuente,
                            color: str = "#17212b", extra_linea: int = 5) -> int:
    """Dibuja líneas previamente ajustadas y devuelve la coordenada Y final."""
    x, y = xy
    paso = _alto_linea_imagen(draw, fuente, extra_linea)
    for linea in lineas:
        if linea:
            draw.text((x, y), linea, fill=color, font=fuente)
        y += paso
    return y


def _guardar_imagen_exportada(imagen, ruta_salida: str) -> None:
    """Guarda la imagen con calidad alta y subsampling reducido para texto nítido."""
    carpeta = os.path.dirname(os.path.abspath(ruta_salida))
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    extension = os.path.splitext(ruta_salida)[1].lower()
    if extension in (".jpg", ".jpeg"):
        imagen.save(ruta_salida, format="JPEG", quality=95, optimize=True, subsampling=0, dpi=(220, 220))
    else:
        imagen.save(ruta_salida, format="PNG", optimize=True, dpi=(220, 220))


# --- IMÁGENES PARA IMPRIMIR: SIEMPRE FONDO BLANCO Y TINTA NEGRA / GRIS ---
def generar_imagen_dictamen_aparato(
    detalle: dict,
    datos_generales: dict,
    ruta_salida: str,
    ruta_foto_aparato: str | None = None,
):
    """Genera una ficha de dictamen adaptable: ajusta textos y altura sin recortar contenido."""
    tiene_foto = bool(ruta_foto_aparato and os.path.isfile(ruta_foto_aparato))
    margen = 48
    separacion = 28
    ancho = 1680 if tiene_foto else 1400
    ancho_contenido = ancho - margen * 2
    if tiene_foto:
        ancho_panel_dict = 1050
        ancho_panel_foto = ancho_contenido - ancho_panel_dict - separacion
        x_foto = margen + ancho_panel_dict + separacion
    else:
        ancho_panel_dict = ancho_contenido
        ancho_panel_foto = 0
        x_foto = 0

    # La imagen auxiliar solo sirve para medir fuentes; el lienzo final se crea
    # después de calcular toda la composición y su altura real.
    medidor = Image.new("RGB", (8, 8), "white")
    dm = ImageDraw.Draw(medidor)
    f_titulo = _cargar_fuente(29, negrita=True)
    f_sub = _cargar_fuente(17, negrita=True)
    f_seccion = _cargar_fuente(17, negrita=True)
    f_campo = _cargar_fuente(14, negrita=True)
    f_texto = _cargar_fuente(16, negrita=False)
    f_firma = _cargar_fuente(14, negrita=False)
    f_pie = _cargar_fuente(13, negrita=True)

    lineas_institucion = _envolver_texto_imagen(
        dm, datos_generales.get("institucion", INSTITUCION_DEFAULT), f_titulo, ancho_contenido - 40
    )
    subtitulo = (
        "DICTAMEN TÉCNICO INDIVIDUAL  |  UBICACIÓN: "
        + str(datos_generales.get("ubicacion", UBICACION_DEFAULT) or UBICACION_DEFAULT)
    )
    lineas_subtitulo = _envolver_texto_imagen(dm, subtitulo, f_sub, ancho_contenido - 40)

    # Cabecera de alto variable.
    y_titulo = margen + 22
    paso_titulo = _alto_linea_imagen(dm, f_titulo, 8)
    paso_sub = _alto_linea_imagen(dm, f_sub, 7)
    y_subtitulo = y_titulo + len(lineas_institucion) * paso_titulo + 7
    y_contenido = y_subtitulo + len(lineas_subtitulo) * paso_sub + 24

    # Datos del aparato en dos columnas; cada valor puede ocupar tantas líneas como necesite.
    datos_campos = [
        ("APARATO", detalle.get("aparato", "")),
        ("MARCA", detalle.get("marca", "")),
        ("MODELO", detalle.get("modelo", "")),
        ("SERIE", detalle.get("serie", "")),
        ("COLOR", detalle.get("color", "")),
        ("ESTADO", detalle.get("estado", "")),
        ("FICHA SIAFI / INVENTARIO", detalle.get("codigo", "no tiene")),
        ("FECHA", datos_generales.get("fecha", FECHA_DEFAULT)),
    ]
    pad_panel = 18
    gap_columnas = 24
    ancho_celda = (ancho_panel_dict - pad_panel * 2 - gap_columnas) // 2
    paso_valor = _alto_linea_imagen(dm, f_texto, 6)
    paso_campo = _alto_linea_imagen(dm, f_campo, 5)
    filas_datos = []
    for indice in range(0, len(datos_campos), 2):
        fila = []
        alto_fila = 0
        for etiqueta, valor in datos_campos[indice:indice + 2]:
            lineas_valor = _envolver_texto_imagen(dm, valor or "—", f_texto, ancho_celda - 12)
            alto_celda = paso_campo + 4 + len(lineas_valor) * paso_valor + 8
            alto_fila = max(alto_fila, alto_celda)
            fila.append((etiqueta, lineas_valor))
        filas_datos.append((fila, alto_fila))

    alto_titulo_datos = paso_campo + 18
    alto_datos = 16 + alto_titulo_datos + sum(h for _, h in filas_datos) + 12
    y_datos = y_contenido
    y_actual = y_datos + 12 + alto_titulo_datos
    datos_posiciones = []
    for fila, alto_fila in filas_datos:
        datos_posiciones.append((y_actual, fila, alto_fila))
        y_actual += alto_fila
    y_actual = y_datos + alto_datos + 22

    # Los tres bloques se calculan con el ancho útil real del panel; no existe
    # límite arbitrario de caracteres ni de renglones.
    secciones = [
        ("DICTAMEN TÉCNICO DEL APARATO", detalle.get("dictamen_tecnico") or "Sin dictamen registrado."),
        ("FALLAS / OBSERVACIONES", detalle.get("fallas_observadas") or "Ninguna registrada."),
        ("REPUESTOS O ACCIÓN RECOMENDADA", detalle.get("repuestos_sugeridos") or "No especificado."),
    ]
    secciones_layout = []
    ancho_texto_seccion = ancho_panel_dict - 38
    paso_seccion = _alto_linea_imagen(dm, f_seccion, 6)
    alto_seccion_titulo = paso_seccion + 8
    for titulo, texto in secciones:
        lineas = _envolver_texto_imagen(dm, texto, f_texto, ancho_texto_seccion - 20)
        alto_bloque = 12 + alto_seccion_titulo + 8 + len(lineas) * paso_valor + 14
        secciones_layout.append((titulo, lineas, y_actual, alto_bloque))
        y_actual += alto_bloque + 16

    fin_contenido_izquierdo = y_actual
    alto_panel_foto = 590 if tiene_foto else 0
    fin_panel_foto = y_contenido + alto_panel_foto if tiene_foto else 0
    y_firmas = max(fin_contenido_izquierdo, fin_panel_foto) + 4

    tecnico = str(datos_generales.get("tecnico", TECNICO_DEFAULT) or TECNICO_DEFAULT)
    encargado = str(datos_generales.get("encargado_bienes", ENCARGADO_BIENES_DEFAULT) or ENCARGADO_BIENES_DEFAULT)
    ancho_firma = (ancho_contenido - 56) // 2
    lineas_tecnico = _envolver_texto_imagen(dm, f"Técnico evaluador: {tecnico}", f_firma, ancho_firma)
    lineas_encargado = _envolver_texto_imagen(dm, f"Encargado de bienes: {encargado}", f_firma, ancho_firma)
    alto_firma_texto = max(len(lineas_tecnico), len(lineas_encargado)) * _alto_linea_imagen(dm, f_firma, 5)
    alto_total = y_firmas + 22 + alto_firma_texto + 62 + margen

    img = Image.new("RGB", (ancho, alto_total), "#ffffff")
    draw = ImageDraw.Draw(img)
    draw.rectangle([12, 12, ancho - 12, alto_total - 12], outline="#243447", width=3)
    draw.rounded_rectangle(
        [margen, margen, ancho - margen, y_contenido - 12],
        radius=12, fill="#ffffff", outline="#9aa9b8", width=2,
    )
    _dibujar_lineas_imagen(draw, lineas_institucion, (margen + 20, y_titulo), f_titulo, "#142536", 8)
    _dibujar_lineas_imagen(draw, lineas_subtitulo, (margen + 20, y_subtitulo), f_sub, "#34495e", 7)

    # Panel de datos.
    draw.rounded_rectangle(
        [margen, y_datos, margen + ancho_panel_dict, y_datos + alto_datos],
        radius=10, fill="#ffffff", outline="#9aa9b8", width=2,
    )
    draw.text((margen + 16, y_datos + 12), "DATOS DEL APARATO", fill="#183247", font=f_seccion)
    for y_fila, fila, alto_fila in datos_posiciones:
        for col, (etiqueta, lineas_valor) in enumerate(fila):
            x_celda = margen + pad_panel + col * (ancho_celda + gap_columnas)
            draw.text((x_celda, y_fila), etiqueta, fill="#516579", font=f_campo)
            _dibujar_lineas_imagen(
                draw, lineas_valor, (x_celda, y_fila + paso_campo + 4), f_texto, "#17212b", 6
            )
        draw.line(
            [(margen + 14, y_fila + alto_fila - 2),
             (margen + ancho_panel_dict - 14, y_fila + alto_fila - 2)],
            fill="#e1e7ed", width=1,
        )

    # Paneles de texto de altura automática.
    for titulo, lineas, y_bloque, alto_bloque in secciones_layout:
        draw.rounded_rectangle(
            [margen, y_bloque, margen + ancho_panel_dict, y_bloque + alto_bloque],
            radius=9, fill="#ffffff", outline="#b1bdc8", width=2,
        )
        draw.text((margen + 16, y_bloque + 10), titulo, fill="#183247", font=f_seccion)
        _dibujar_lineas_imagen(
            draw, lineas, (margen + 16, y_bloque + 12 + alto_seccion_titulo + 5),
            f_texto, "#17212b", 6,
        )

    # La fotografía se contiene dentro del marco respetando su proporción original.
    if tiene_foto:
        foto_x0 = x_foto
        foto_y0 = y_contenido
        foto_x1 = x_foto + ancho_panel_foto
        foto_y1 = foto_y0 + alto_panel_foto
        draw.rounded_rectangle(
            [foto_x0, foto_y0, foto_x1, foto_y1],
            radius=10, fill="#ffffff", outline="#9aa9b8", width=2,
        )
        draw.text((foto_x0 + 16, foto_y0 + 14), "FOTOGRAFÍA DEL APARATO", fill="#183247", font=f_seccion)
        try:
            with Image.open(ruta_foto_aparato) as foto_original:
                foto_ap = ImageOps.exif_transpose(foto_original).convert("RGB")
            max_fw = ancho_panel_foto - 36
            max_fh = alto_panel_foto - 76
            foto_ap.thumbnail((max_fw, max_fh), Image.Resampling.LANCZOS)
            px = foto_x0 + (ancho_panel_foto - foto_ap.width) // 2
            py = foto_y0 + 54 + (max_fh - foto_ap.height) // 2
            img.paste(foto_ap, (px, py))
        except Exception:
            draw.text((foto_x0 + 16, foto_y0 + 64), "No se pudo cargar la fotografía.", fill="#8b1e1e", font=f_texto)

    # Firmas: nombres ajustados al ancho de cada columna.
    draw.line([(margen, y_firmas), (ancho - margen, y_firmas)], fill="#526273", width=2)
    y_firma_texto = y_firmas + 18
    x_firma_2 = margen + ancho_firma + 56
    _dibujar_lineas_imagen(draw, lineas_tecnico, (margen, y_firma_texto), f_firma, "#17212b", 5)
    _dibujar_lineas_imagen(draw, lineas_encargado, (x_firma_2, y_firma_texto), f_firma, "#17212b", 5)
    y_linea_firma = y_firma_texto + alto_firma_texto + 20
    draw.line([(margen, y_linea_firma), (margen + ancho_firma - 20, y_linea_firma)], fill="#263746", width=1)
    draw.line([(x_firma_2, y_linea_firma), (x_firma_2 + ancho_firma - 20, y_linea_firma)], fill="#263746", width=1)
    y_roles = y_linea_firma + 8
    draw.text((margen, y_roles), "FIRMA TÉCNICO EVALUADOR", fill="#34495e", font=f_pie)
    draw.text((x_firma_2, y_roles), "FIRMA ENCARGADO DE BIENES", fill="#34495e", font=f_pie)

    _guardar_imagen_exportada(img, ruta_salida)
    return ruta_salida


def generar_imagen_etiqueta_caja(datos: dict, ruta_jpg: str):
    """Genera una ficha/listado de caja con tabla adaptable y sin truncar celdas."""
    ancho = 1900
    margen_x = 44
    ancho_util = ancho - margen_x * 2
    articulos = list(datos.get("articulos", []) or [])

    medidor = Image.new("RGB", (8, 8), "white")
    dm = ImageDraw.Draw(medidor)
    f_titulo = _cargar_fuente(29, negrita=True)
    f_sub = _cargar_fuente(17, negrita=True)
    f_seccion = _cargar_fuente(17, negrita=True)
    f_texto = _cargar_fuente(15, negrita=False)
    f_bold = _cargar_fuente(15, negrita=True)
    f_celda = _cargar_fuente(14, negrita=False)
    f_celda_bold = _cargar_fuente(14, negrita=True)
    f_pie = _cargar_fuente(13, negrita=True)

    # Distribución proporcional de columnas: las observaciones reciben más espacio.
    proporciones = [0.045, 0.17, 0.10, 0.12, 0.10, 0.07, 0.09, 0.12, 0.185]
    titulos = ["N.º", "EQUIPO", "MARCA", "MODELO", "SERIE", "COLOR", "ESTADO", "SIAFI / INVENTARIO", "OBSERVACIONES"]
    anchos = [int(ancho_util * p) for p in proporciones]
    anchos[-1] += ancho_util - sum(anchos)
    posiciones_x = [margen_x]
    for w in anchos[:-1]:
        posiciones_x.append(posiciones_x[-1] + w)

    institucion = datos.get("institucion", INSTITUCION_DEFAULT)
    ubicacion = datos.get("ubicacion", UBICACION_DEFAULT)
    titulo_lineas = _envolver_texto_imagen(dm, institucion, f_titulo, ancho_util - 36)
    subtitulo_lineas = _envolver_texto_imagen(
        dm, f"ETIQUETA DE CAJA - LISTADO DE DICTAMEN  |  UBICACIÓN: {ubicacion}",
        f_sub, ancho_util - 36,
    )
    paso_titulo = _alto_linea_imagen(dm, f_titulo, 8)
    paso_sub = _alto_linea_imagen(dm, f_sub, 7)
    y_titulo = margen_x + 18
    y_sub = y_titulo + len(titulo_lineas) * paso_titulo + 5
    y = y_sub + len(subtitulo_lineas) * paso_sub + 26

    # Metadatos en tres columnas y datos del personal en dos; todo con salto automático.
    meta_campos = [
        ("N.º DE DICTAMEN", datos.get("num_dictamen", "")),
        ("FECHA", datos.get("fecha", "")),
        ("TOTAL DE ARTÍCULOS", str(len(articulos))),
    ]
    meta_gap = 24
    meta_w = (ancho_util - meta_gap * 2) // 3
    meta_step = _alto_linea_imagen(dm, f_bold, 5)
    text_step = _alto_linea_imagen(dm, f_texto, 5)
    meta_layout = []
    meta_h = 0
    for etiqueta, valor in meta_campos:
        lineas = _envolver_texto_imagen(dm, valor or "—", f_texto, meta_w - 20)
        h = meta_step + 4 + len(lineas) * text_step + 10
        meta_layout.append((etiqueta, lineas, h))
        meta_h = max(meta_h, h)
    y_meta = y
    y += 14 + meta_h + 12

    personal = [
        ("TÉCNICO", datos.get("tecnico", "")),
        ("ENCARGADO DE BIENES", datos.get("encargado_bienes", "")),
    ]
    personal_gap = 30
    personal_w = (ancho_util - personal_gap) // 2
    personal_layout = []
    personal_h = 0
    for etiqueta, valor in personal:
        lineas = _envolver_texto_imagen(dm, valor or "—", f_texto, personal_w - 20)
        h = meta_step + 4 + len(lineas) * text_step + 10
        personal_layout.append((etiqueta, lineas, h))
        personal_h = max(personal_h, h)
    y_personal = y
    y += personal_h + 18

    justificacion = datos.get("justificacion") or "Sin justificación registrada."
    lineas_just = _envolver_texto_imagen(dm, justificacion, f_texto, ancho_util - 38)
    paso_just = text_step
    alto_just = 14 + meta_step + 8 + len(lineas_just) * paso_just + 14
    y_just = y
    y += alto_just + 22

    # Cabecera tabular multi-línea.
    lineas_titulos = [
        _envolver_texto_imagen(dm, t, f_celda_bold, w - 12)
        for t, w in zip(titulos, anchos)
    ]
    paso_header = _alto_linea_imagen(dm, f_celda_bold, 4)
    alto_header = max(34, max(len(ls) for ls in lineas_titulos) * paso_header + 14)
    y_tabla = y
    y += alto_header

    # Preparar todas las filas antes de crear el lienzo para calcular su altura exacta.
    filas_layout = []
    paso_celda = _alto_linea_imagen(dm, f_celda, 5)
    for idx, art in enumerate(articulos, start=1):
        valores = [
            str(idx),
            str(art.get("equipo", "")),
            str(art.get("marca", "")),
            str(art.get("modelo", "")),
            str(art.get("serie", "")),
            str(art.get("color", "")),
            str(art.get("estado", "")),
            str(art.get("siafi_inv", "")),
            str(art.get("observaciones", "")),
        ]
        celdas = [
            _envolver_texto_imagen(dm, valor or "—", f_celda, w - 14)
            for valor, w in zip(valores, anchos)
        ]
        alto_fila = max(40, max(len(ls) for ls in celdas) * paso_celda + 14)
        filas_layout.append((celdas, alto_fila))
    y_filas_inicio = y
    for _, alto_fila in filas_layout:
        y += alto_fila

    y_pie = y + 24
    gerente = str(datos.get("gerente_admin", GERENTE_ADMIN_DEFAULT) or GERENTE_ADMIN_DEFAULT)
    firmas = [
        ("TÉCNICO EVALUADOR", datos.get("tecnico", "")),
        ("ENCARGADO DE BIENES", datos.get("encargado_bienes", "")),
        ("GERENTE ADMINISTRATIVO", gerente),
    ]
    firma_gap = 24
    firma_w = (ancho_util - firma_gap * 2) // 3
    firmas_layout = []
    alto_firmas = 0
    for etiqueta, nombre in firmas:
        lineas = _envolver_texto_imagen(dm, nombre or "—", f_texto, firma_w - 12)
        alto = len(lineas) * text_step + 8 + 22 + 8 + _alto_linea_imagen(dm, f_pie, 4)
        firmas_layout.append((etiqueta, lineas, alto))
        alto_firmas = max(alto_firmas, alto)
    alto_total = y_pie + alto_firmas + margen_x + 18

    img = Image.new("RGB", (ancho, alto_total), "#ffffff")
    draw = ImageDraw.Draw(img)
    draw.rectangle([12, 12, ancho - 12, alto_total - 12], outline="#243447", width=3)
    draw.rounded_rectangle(
        [margen_x, margen_x, ancho - margen_x, y_sub + len(subtitulo_lineas) * paso_sub + 12],
        radius=12, fill="#ffffff", outline="#9aa9b8", width=2,
    )
    _dibujar_lineas_imagen(draw, titulo_lineas, (margen_x + 18, y_titulo), f_titulo, "#142536", 8)
    _dibujar_lineas_imagen(draw, subtitulo_lineas, (margen_x + 18, y_sub), f_sub, "#34495e", 7)

    # Panel de metadatos.
    draw.rounded_rectangle(
        [margen_x, y_meta, ancho - margen_x, y_meta + meta_h + 14],
        radius=9, fill="#f8fafc", outline="#aab7c4", width=2,
    )
    for indice, (etiqueta, lineas, _) in enumerate(meta_layout):
        x = margen_x + indice * (meta_w + meta_gap) + 12
        draw.text((x, y_meta + 8), etiqueta, fill="#526579", font=f_bold)
        _dibujar_lineas_imagen(draw, lineas, (x, y_meta + 12 + meta_step), f_texto, "#17212b", 5)
        if indice:
            x_sep = margen_x + indice * (meta_w + meta_gap) - meta_gap // 2
            draw.line([(x_sep, y_meta + 8), (x_sep, y_meta + meta_h + 6)], fill="#d8e0e8", width=1)

    draw.rounded_rectangle(
        [margen_x, y_personal, ancho - margen_x, y_personal + personal_h + 12],
        radius=9, fill="#ffffff", outline="#aab7c4", width=2,
    )
    for indice, (etiqueta, lineas, _) in enumerate(personal_layout):
        x = margen_x + indice * (personal_w + personal_gap) + 12
        draw.text((x, y_personal + 6), etiqueta, fill="#526579", font=f_bold)
        _dibujar_lineas_imagen(draw, lineas, (x, y_personal + 10 + meta_step), f_texto, "#17212b", 5)
        if indice:
            x_sep = margen_x + personal_w + personal_gap // 2
            draw.line([(x_sep, y_personal + 8), (x_sep, y_personal + personal_h + 4)], fill="#d8e0e8", width=1)

    draw.rounded_rectangle(
        [margen_x, y_just, ancho - margen_x, y_just + alto_just],
        radius=9, fill="#ffffff", outline="#aab7c4", width=2,
    )
    draw.text((margen_x + 14, y_just + 10), "JUSTIFICACIÓN", fill="#183247", font=f_bold)
    _dibujar_lineas_imagen(draw, lineas_just, (margen_x + 14, y_just + 14 + meta_step), f_texto, "#17212b", 5)

    # Tabla con ajuste de texto por píxeles y altura individual para cada artículo.
    draw.rounded_rectangle(
        [margen_x, y_tabla, ancho - margen_x, y_tabla + alto_header],
        radius=5, fill="#eaf0f5", outline="#8293a3", width=2,
    )
    for x, w, lineas in zip(posiciones_x, anchos, lineas_titulos):
        h_texto = len(lineas) * paso_header
        y_header_texto = y_tabla + max(6, (alto_header - h_texto) // 2)
        _dibujar_lineas_imagen(draw, lineas, (x + 7, y_header_texto), f_celda_bold, "#203448", 4)
        draw.line([(x + w, y_tabla), (x + w, y_tabla + alto_header)], fill="#aab7c4", width=1)

    y_fila_actual = y_filas_inicio
    for indice, (celdas, alto_fila) in enumerate(filas_layout, start=1):
        fondo = "#f7f9fb" if indice % 2 == 0 else "#ffffff"
        draw.rectangle(
            [margen_x, y_fila_actual, ancho - margen_x, y_fila_actual + alto_fila],
            fill=fondo, outline="#c3cdd6", width=1,
        )
        for x, w, lineas in zip(posiciones_x, anchos, celdas):
            alto_texto = len(lineas) * paso_celda
            y_texto = y_fila_actual + max(6, (alto_fila - alto_texto) // 2)
            _dibujar_lineas_imagen(draw, lineas, (x + 7, y_texto), f_celda, "#17212b", 5)
            draw.line([(x + w, y_fila_actual), (x + w, y_fila_actual + alto_fila)], fill="#d3dbe3", width=1)
        y_fila_actual += alto_fila

    draw.line([(margen_x, y_pie), (ancho - margen_x, y_pie)], fill="#526273", width=2)
    for indice, (etiqueta, lineas, _) in enumerate(firmas_layout):
        x = margen_x + indice * (firma_w + firma_gap)
        _dibujar_lineas_imagen(draw, lineas, (x + 4, y_pie + 12), f_texto, "#17212b", 5)
        y_linea = y_pie + 12 + len(lineas) * text_step + 10
        draw.line([(x + 4, y_linea), (x + firma_w - 10, y_linea)], fill="#263746", width=1)
        draw.text((x + 4, y_linea + 7), etiqueta, fill="#34495e", font=f_pie)

    _guardar_imagen_exportada(img, ruta_jpg)
    return ruta_jpg

def _mezclar(c1: str, c2: str, t: float) -> str:
    """Mezcla dos colores #rrggbb (t=0 -> c1, t=1 -> c2)."""
    try:
        a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    except (ValueError, IndexError, TypeError):
        return c1
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _color_texto_contraste(color: str) -> str:
    """Devuelve texto oscuro o blanco según el brillo del color elegido."""
    try:
        r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
        brillo = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
        return "#17212b" if brillo > 0.62 else "#ffffff"
    except (ValueError, TypeError, IndexError):
        return "#ffffff"


def _paleta_con_acento(base: dict, color: str) -> dict:
    """Crea una copia independiente y recalcula todos los tonos ligados al acento.

    Es importante regenerar también los estados hover y los bordes: las paletas
    adicionales parten de una base existente y no deben conservar tonos de esa
    base (por ejemplo, un hover azul dentro de un tema violeta o claro).
    """
    paleta = copy.deepcopy(base)
    color = (color or paleta.get("acento_btn", "#2563eb")).strip().lower()
    if not re.fullmatch(r"#[0-9a-f]{6}", color):
        color = paleta.get("acento_btn", "#2563eb").lower()

    paleta["acento_btn"] = color
    paleta["acento_hover"] = _mezclar(color, "#000000", 0.18)
    paleta["acento_texto"] = _color_texto_contraste(color)
    paleta["seleccion_bg"] = color
    paleta["seleccion_fg"] = _color_texto_contraste(color)

    # Tonos secundarios derivados de la superficie ACTUAL, nunca de la paleta madre.
    paleta["baul_borde"] = _mezclar(color, paleta["bg_tarjeta"], 0.42)
    paleta["baul_hover"] = _mezclar(paleta["bg_campo"], color, 0.16)
    paleta["contador_fg"] = _mezclar(color, paleta["texto_claro"], 0.24)
    paleta["tab_sel_bg"] = _mezclar(paleta["bg_tarjeta"], color, 0.36)
    paleta["tab_sel_fg"] = _color_texto_contraste(paleta["tab_sel_bg"])
    return paleta


def _registrar_paleta(nombre: str, base_nombre: str, ajustes: dict):
    """Registra un tema completo sin heredar estados visuales de la paleta madre."""
    base = copy.deepcopy(PALETAS_COLORES[base_nombre])
    cambios = copy.deepcopy(ajustes)
    acento = cambios.pop("acento")
    base.update(cambios)
    PALETAS_COLORES[nombre] = _paleta_con_acento(base, acento)


# Temas adicionales: mantienen el mismo diseño, pero cambian el ambiente visual.
_registrar_paleta("Grafito / Turquesa", "Azul / Zafiro", {
    "bg_fondo": "#101820", "bg_tarjeta": "#192630", "bg_campo": "#223541",
    "borde_sutil": "#344a56", "texto_claro": "#edf5f6", "texto_suave": "#9db2b8",
    "tree_bg": "#121f28", "tree_head_bg": "#223743", "fila_par_bg": "#1a2b35",
    "fila_impar_bg": "#14232c", "tab_bg": "#1b2d37", "tab_fg": "#bed0d2",
    "btn_sec_bg": "#223541", "btn_sec_fg": "#edf5f6", "btn_sec_hover": "#304854",
    "acento": "#16a6a1",
})
_registrar_paleta("Violeta / Noche", "Azul / Zafiro", {
    "bg_fondo": "#12101d", "bg_tarjeta": "#1d1a2b", "bg_campo": "#29253a",
    "borde_sutil": "#3b3550", "texto_claro": "#f4f0ff", "texto_suave": "#b3a9ca",
    "tree_bg": "#151322", "tree_head_bg": "#2a263d", "fila_par_bg": "#211e32",
    "fila_impar_bg": "#181629", "tab_bg": "#211d33", "tab_fg": "#d0c6e8",
    "btn_sec_bg": "#29253a", "btn_sec_fg": "#f4f0ff", "btn_sec_hover": "#39334f",
    "acento": "#8b5cf6",
})
_registrar_paleta("Borgoña / Carbón", "Azul / Zafiro", {
    "bg_fondo": "#171115", "bg_tarjeta": "#241a20", "bg_campo": "#30232c",
    "borde_sutil": "#49333f", "texto_claro": "#fff3f7", "texto_suave": "#c7aeb8",
    "tree_bg": "#1b141a", "tree_head_bg": "#352630", "fila_par_bg": "#2a1d25",
    "fila_impar_bg": "#20171d", "tab_bg": "#2b2028", "tab_fg": "#e3cbd4",
    "btn_sec_bg": "#30232c", "btn_sec_fg": "#fff3f7", "btn_sec_hover": "#42303b",
    "acento": "#c44f72",
})
_registrar_paleta("Petróleo / Lima", "Azul / Zafiro", {
    "bg_fondo": "#0e1918", "bg_tarjeta": "#172725", "bg_campo": "#203632",
    "borde_sutil": "#344c45", "texto_claro": "#eff8f2", "texto_suave": "#a6bdb1",
    "tree_bg": "#101d1b", "tree_head_bg": "#203b34", "fila_par_bg": "#1b302a",
    "fila_impar_bg": "#142420", "tab_bg": "#1c302c", "tab_fg": "#c5dbcd",
    "btn_sec_bg": "#203632", "btn_sec_fg": "#eff8f2", "btn_sec_hover": "#304a42",
    "acento": "#84a83f",
})
_registrar_paleta("Claro / Océano", "Blanco / Subtonos Dorados", {
    "bg_fondo": "#f2f6f9", "bg_tarjeta": "#ffffff", "bg_campo": "#f1f6fa",
    "borde_sutil": "#d7e2e9", "texto_claro": "#1c2b36", "texto_suave": "#657987",
    "tree_bg": "#fbfdff", "tree_head_bg": "#e8f0f5", "fila_par_bg": "#f1f6fa",
    "fila_impar_bg": "#ffffff", "tab_bg": "#e8f0f5", "tab_fg": "#405765",
    "btn_sec_bg": "#edf3f7", "btn_sec_fg": "#1c2b36", "btn_sec_hover": "#dce8ef",
    "acento": "#2878a8",
})
_registrar_paleta("Arena / Oliva", "Blanco / Subtonos Dorados", {
    "bg_fondo": "#f5f3eb", "bg_tarjeta": "#fffdf7", "bg_campo": "#f3f0e5",
    "borde_sutil": "#e0dac8", "texto_claro": "#2d3023", "texto_suave": "#777a61",
    "tree_bg": "#fffefb", "tree_head_bg": "#efeddf", "fila_par_bg": "#f7f5ed",
    "fila_impar_bg": "#fffefb", "tab_bg": "#efeddf", "tab_fg": "#555943",
    "btn_sec_bg": "#f0eee3", "btn_sec_fg": "#2d3023", "btn_sec_hover": "#e6e2d2",
    "acento": "#71833e",
})


class TextoComoEntry(tk.Text):
    """tk.Text de varias líneas con la interfaz mínima de un tk.Entry (get/insert/delete con índice 0)."""

    @staticmethod
    def _idx(i):
        return "1.0" if i == 0 else i

    def get(self, inicio=None, fin=None):
        if inicio is None:
            return tk.Text.get(self, "1.0", "end-1c")
        return tk.Text.get(self, self._idx(inicio), fin)

    def delete(self, inicio, fin=None):
        tk.Text.delete(self, self._idx(inicio), fin)

    def insert(self, indice, texto, *tags):
        tk.Text.insert(self, self._idx(indice), texto, *tags)


class Pildora(tk.Canvas):
    """Píldora redondeada (insignia, chip o botón ligero) dibujada en un Canvas.

    Se recolorea sola cuando cambia la paleta y acepta configure(text=, state=, style=)
    para poder sustituir a los antiguos ttk.Label / ttk.Button sin tocar el resto del código.
    """

    def __init__(self, master, app, rol="chip", segmentos=None, icono=None, comando=None,
                 fondo="bg_tarjeta", tam=9, padx=12, pady=5, negrita=False):
        tk.Canvas.__init__(self, master, highlightthickness=0, bd=0, width=10, height=10)
        self.app = app
        self.rol = rol
        self.segmentos = list(segmentos or [])
        self.icono = icono
        self.comando = comando
        self.fondo = fondo
        self.tam = tam
        self.pad_x = padx
        self.pad_y = pady
        self.negrita = negrita
        self.estado = "normal"
        self._hover = False
        self._img = None
        if comando is not None:
            tk.Canvas.configure(self, cursor="hand2")
            self.bind("<Button-1>", self._clic)
            self.bind("<Enter>", self._entrar)
            self.bind("<Leave>", self._salir)
        app._pildoras.append(self)
        self.redibujar()

    # --- API compatible con ttk.Label / ttk.Button ---
    def configure(self, cnf=None, **kw):
        if cnf is None and not kw:
            return tk.Canvas.configure(self)
        if isinstance(cnf, str):
            return tk.Canvas.configure(self, cnf)
        redibujar = False
        if "text" in kw:
            self.segmentos = [(kw.pop("text"), self.negrita, None)]
            redibujar = True
        if "state" in kw:
            self.estado = kw.pop("state")
            redibujar = True
        if "style" in kw:
            estilo = str(kw.pop("style"))
            self.rol = "ok" if "GuardadoOk" in estilo else "pend"
            redibujar = True
        if cnf is not None or kw:
            tk.Canvas.configure(self, cnf, **kw)
        if redibujar:
            self.redibujar()

    config = configure

    def set_segmentos(self, segmentos):
        self.segmentos = list(segmentos)
        self.redibujar()

    # --- interacción ---
    def _clic(self, _e=None):
        if self.estado == "normal" and self.comando:
            self.comando()

    def _entrar(self, _e=None):
        self._hover = True
        self.redibujar()

    def _salir(self, _e=None):
        self._hover = False
        self.redibujar()

    # --- dibujo ---
    def _colores(self, p):
        tar, campo, borde = p["bg_tarjeta"], p["bg_campo"], p["borde_sutil"]
        if self.rol == "ok":
            return _mezclar(tar, p["guardado_fg"], 0.14), _mezclar(tar, p["guardado_fg"], 0.55), p["guardado_fg"]
        if self.rol == "pend":
            return campo, borde, p["texto_suave"]
        return campo, borde, p["texto_claro"]

    def _rr(self, x1, y1, x2, y2, r, **kw):
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
               x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return self.create_polygon(pts, smooth=True, **kw)

    def redibujar(self):
        p = self.app._obtener_paleta()
        fill, outline, fg = self._colores(p)
        if self._hover and self.estado == "normal" and self.comando:
            fill = _mezclar(fill, p["texto_claro"], 0.10)
        if self.estado == "disabled":
            fg = p["texto_suave"]
        mapa = {"claro": p["texto_claro"], "suave": p["texto_suave"],
                "acento": p["contador_fg"], "ok": p["guardado_fg"]}
        fam = "Segoe UI"
        m_n = tkfont.Font(family=fam, size=self.tam)
        m_b = tkfont.Font(family=fam, size=self.tam, weight="bold")
        piezas = []
        for texto, negrita, clave in self.segmentos:
            fuente = (fam, self.tam, "bold") if negrita else (fam, self.tam)
            ancho_t = (m_b if negrita else m_n).measure(texto)
            piezas.append((texto, fuente, mapa.get(clave, fg), ancho_t))
        img = self.app._icono(self.icono, fg, 16) if self.icono else None
        if self.icono and img is None and not piezas:
            simbolo = {"refresh": "\u21bb"}.get(self.icono, "")
            if simbolo:
                piezas.append((simbolo, (fam, self.tam + 2), fg, m_n.measure(simbolo) + 4))
        self._img = img
        ancho_icono = (16 + (6 if piezas else 0)) if img else 0
        ancho = self.pad_x * 2 + ancho_icono + sum(pz[3] for pz in piezas)
        alto = max(m_n.metrics("linespace"), 16 if img else 0) + self.pad_y * 2
        tk.Canvas.configure(self, width=ancho, height=alto, bg=p[self.fondo])
        self.delete("all")
        self._rr(1, 1, ancho - 1, alto - 1, (alto - 2) / 2, fill=fill, outline=outline, width=1)
        cy = alto / 2
        x = self.pad_x
        if img:
            self.create_image(x, cy, image=img, anchor="w")
            x += ancho_icono
        for texto, fuente, color, ancho_t in piezas:
            self.create_text(x, cy, text=texto, font=fuente, fill=color, anchor="w")
            x += ancho_t


class TarjetaRedondeada(tk.Canvas):
    """Contenedor visual con esquinas redondeadas y un Frame interior normal."""

    def __init__(self, master, app, padding=12, radio=15):
        super().__init__(master, highlightthickness=0, bd=0, relief="flat",
                         bg=app._obtener_paleta()["bg_fondo"])
        self.app = app
        self.radio = radio
        self.inset = 4
        self._ventana = None
        self._actualizacion_pendiente = False
        self.contenido = ttk.Frame(self, style="TarjetaInterior.TFrame", padding=padding)
        self._ventana = self.create_window(self.inset, self.inset,
                                           window=self.contenido, anchor="nw")
        self.bind("<Configure>", self._ajustar_contenido)
        self.contenido.bind("<Configure>", self._contenido_cambio, add="+")
        self.configure(height=90)
        self.actualizar_paleta(app._obtener_paleta())

    @staticmethod
    def _puntos(x1, y1, x2, y2, r):
        return [x1+r, y1, x2-r, y1, x2, y1, x2, y1+r,
                x2, y2-r, x2, y2, x2-r, y2, x1+r, y2,
                x1, y2, x1, y2-r, x1, y1+r, x1, y1]

    def _dibujar_fondo(self):
        if not self.winfo_exists():
            return
        self.delete("fondo_tarjeta")
        w, h = max(3, self.winfo_width()), max(3, self.winfo_height())
        p = self._paleta
        # Borde casi imperceptible: separa la tarjeta del fondo sin dibujar un recuadro duro.
        borde_suave = _mezclar(p["borde_sutil"], p["bg_tarjeta"], 0.72)
        self.create_polygon(self._puntos(1, 1, w-1, h-1, self.radio),
                            smooth=True, splinesteps=24,
                            fill=p["bg_tarjeta"], outline=borde_suave,
                            width=1, tags="fondo_tarjeta")
        self.tag_lower("fondo_tarjeta")

    def actualizar_paleta(self, paleta):
        self._paleta = paleta
        self.configure(bg=paleta["bg_fondo"])
        self._dibujar_fondo()

    def _ajustar_contenido(self, evento=None):
        if self._ventana is None:
            return
        ancho = max(1, (evento.width if evento else self.winfo_width()) - self.inset*2)
        alto = max(1, (evento.height if evento else self.winfo_height()) - self.inset*2)
        self.itemconfigure(self._ventana, width=ancho,
                           height=max(alto, self.contenido.winfo_reqheight()))
        self._dibujar_fondo()
        self._programar_altura()

    def _contenido_cambio(self, _evento=None):
        self._programar_altura()

    def _programar_altura(self):
        if self._actualizacion_pendiente or not self.winfo_exists():
            return
        self._actualizacion_pendiente = True
        self.after_idle(self._actualizar_altura)

    def _actualizar_altura(self):
        self._actualizacion_pendiente = False
        if not self.winfo_exists():
            return
        alto = max(70, self.contenido.winfo_reqheight() + self.inset*2)
        if abs(self.winfo_height() - alto) > 2:
            self.configure(height=alto)


class AppExpedienteDictamenes(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Expediente y Dictámenes Técnicos - Bomberos de Honduras")
        self.minsize(1000, 680)

        # Directorios de guardado individuales (caja / imágenes de aparato / dictámenes)
        self.dirs_vars: dict[str, tk.StringVar] = {}
        self._entradas_directorio: list[tk.Entry] = []
        self._cargar_config_directorios()
        self._asegurar_directorios()

        self.articulos: list[dict] = []
        self.dictamenes_guardados: list[dict] = []
        self.dictamenes_por_aparato: dict[str, dict] = self._cargar_dictamenes_aparato_disco()
        self.historial_observaciones: dict[str, list[dict]] = self._cargar_historial_observaciones()
        self._obs_generadas_captura: list[dict] = []
        self.campos_generales: dict[str, tk.Entry] = {}
        self.estado_actual = tk.StringVar(value="Irreparable")
        self.color_actual = tk.StringVar(value="NEGRO")
        self._paleta_personalizada: dict | None = None
        self._base_paleta_personalizada = "Azul / Zafiro"
        self._color_acento_personalizado: str | None = None
        self.paleta_actual_var = tk.StringVar(value="Azul / Zafiro")
        self._cargar_config_apariencia()
        self.tono_obs_var = tk.StringVar(value=OPCIONES_TONO_OBS[0])
        self.longitud_obs_var = tk.StringVar(value="Larga")
        self.tono_dict_var = tk.StringVar(value="Técnico Formal")
        self.longitud_dict_var = tk.StringVar(value="Extensa")

        self._widgets_campo_texto: list[tk.Widget] = []
        self._widgets_texto_multilinea: list[tk.Text] = []
        self._canvas_principales: list[tk.Canvas] = []
        self._frames_decorativos: list[tk.Frame] = []
        self._labels_decorativos: list[tk.Label] = []
        self.perfil_vista_var = tk.StringVar(value="Estándar (Pantalla Completa)")
        self.clave_aparato_activa: str | None = None
        self.ruta_dictamen_actual: str | None = None

        self.historial_deshacer: list[dict] = []
        self._fila_ancla_arrastre: str | None = None
        self._tarjetas_principales: list[ttk.Frame] = []
        self._tarjetas_redondeadas: list[TarjetaRedondeada] = []
        self._fotos_por_aparato: dict[str, str] = {}
        self._ultima_imagen_escaneo: str | None = None
        self._photo_preview_ref = None
        # Registros del rediseño visual
        self._pildoras: list = []
        self._colorables: list = []
        self._botones_icono: list = []
        self._canvas_dashed: list = []
        self._cache_iconos: dict = {}
        self._cache_pildoras_tree: dict = {}
        self._chips_ficha: dict = {}
        self._vals_info_img: dict = {}

        self.protocol("WM_DELETE_WINDOW", self._al_cerrar)
        self._configurar_estilos()
        self._construir_interfaz()
        self._aplicar_ajuste_vista_interno()
        self._mantener_pantalla_completa_sin_rescalar()
        self._vincular_atajos_globales()
        # La distribución se inicia sin artículos de demostración ni registros de ejemplo.
        self._refrescar_tabla_articulos()
        self.cargar_dictamenes_guardados()
        self.aplicar_paleta_colores()

    def _mantener_pantalla_completa_sin_rescalar(self):
        """Mantiene la ventana maximizada / pantalla completa sin minimizar ni reescalar la ventana."""
        try:
            self.state("zoomed")
        except tk.TclError:
            try:
                self.attributes("-zoomed", True)
            except tk.TclError:
                ancho = self.winfo_screenwidth()
                alto = self.winfo_screenheight()
                self.geometry(f"{ancho}x{alto}+0+0")
        self.lift()

    def _vincular_atajos_globales(self):
        self.bind_all("<Control-z>", self._al_presionar_ctrl_z)
        self.bind_all("<Control-Z>", self._al_presionar_ctrl_z)

        # Navegación por rueda del mouse: un único manejador central que actúa según el widget
        # que está BAJO EL PUNTERO (no el que tiene el foco) y encadena hacia el contenedor
        # desplazable cuando la tabla / cuadro de texto ya llegó a su extremo.
        secuencias = ("<MouseWheel>", "<Shift-MouseWheel>", "<Button-4>", "<Button-5>",
                      "<Shift-Button-4>", "<Shift-Button-5>")
        for secuencia in secuencias:
            self.bind_all(secuencia, self._al_girar_rueda_global, add="+")
            # Se sustituyen las acciones por defecto de Tk para evitar doble desplazamiento
            # (y para que la rueda no cambie el valor de un Combobox por accidente).
            for clase in ("Treeview", "Text", "Listbox", "Canvas", "TCombobox"):
                self.bind_class(clase, secuencia, self._al_girar_rueda_global)

    # Pasos por "muesca" de la rueda según el tipo de widget
    _PASOS_RUEDA = {"Treeview": 2, "Text": 3, "Listbox": 3, "Canvas": 2}

    @staticmethod
    def _puede_desplazar(widget, pasos: int, horizontal: bool) -> bool:
        """True si el widget todavía puede moverse en la dirección pedida."""
        try:
            ini_v, fin_v = widget.xview() if horizontal else widget.yview()
        except (tk.TclError, TypeError, ValueError):
            return False
        if ini_v <= 0.0001 and fin_v >= 0.9999:
            return False
        return ini_v > 0.0001 if pasos < 0 else fin_v < 0.9999

    def _desplazar_widget(self, widget, pasos: int, horizontal: bool) -> bool:
        if isinstance(widget, ttk.Treeview):
            factor = self._PASOS_RUEDA["Treeview"]
        elif isinstance(widget, tk.Text):
            factor = self._PASOS_RUEDA["Text"]
        elif isinstance(widget, tk.Listbox):
            factor = self._PASOS_RUEDA["Listbox"]
        elif isinstance(widget, tk.Canvas):
            if not widget.cget("scrollregion"):
                return False
            factor = self._PASOS_RUEDA["Canvas"]
        else:
            return False

        if not self._puede_desplazar(widget, pasos, horizontal):
            return False
        try:
            if horizontal:
                widget.xview_scroll(pasos * factor, "units")
            else:
                widget.yview_scroll(pasos * factor, "units")
        except tk.TclError:
            return False
        return True

    def _al_girar_rueda_global(self, event):
        """Desplazamiento con la rueda del mouse en todo el programa (Windows, macOS y Linux)."""
        num = getattr(event, "num", None)
        if num == 4:
            pasos = -1
        elif num == 5:
            pasos = 1
        elif getattr(event, "delta", 0):
            if sys.platform == "darwin":
                pasos = -int(event.delta)
            else:
                pasos = -int(event.delta / 120)
                if pasos == 0:
                    pasos = -1 if event.delta > 0 else 1
        else:
            return None
        if pasos == 0:
            return "break"

        horizontal = bool(getattr(event, "state", 0) & 0x0001)

        # Widget bajo el puntero (en Windows el evento llega al widget con foco, no al del puntero)
        try:
            w = self.winfo_containing(event.x_root, event.y_root)
        except (KeyError, tk.TclError):
            w = None
        if w is None:
            w = event.widget
        if isinstance(w, str):
            return "break"

        anc = w
        while anc is not None:
            if isinstance(anc, tk.Toplevel) and anc is not self:
                break  # no atravesar ventanas auxiliares / menús flotantes
            if self._desplazar_widget(anc, pasos, horizontal):
                return "break"
            anc = getattr(anc, "master", None)
        return "break"

    def _al_presionar_ctrl_z(self, event):
        widget = event.widget
        if isinstance(widget, (tk.Entry, tk.Text)):
            return
        self.deshacer_cambio()
        return "break"

    def _registrar_estado_deshacer(self, descripcion: str):
        snapshot = {
            "descripcion": descripcion,
            "articulos": copy.deepcopy(self.articulos),
            "dictamenes_por_aparato": copy.deepcopy(self.dictamenes_por_aparato),
            "historial_observaciones": copy.deepcopy(self.historial_observaciones),
        }
        self.historial_deshacer.append(snapshot)
        if len(self.historial_deshacer) > 40:
            self.historial_deshacer.pop(0)
        self._actualizar_estado_boton_deshacer()

    def _actualizar_estado_boton_deshacer(self):
        if not hasattr(self, "btn_deshacer"):
            return
        total_h = len(self.historial_deshacer)
        if total_h > 0:
            ultimo = self.historial_deshacer[-1]["descripcion"]
            self.btn_deshacer.configure(state="normal", text=f"Deshacer ({total_h})")
            if hasattr(self, "lbl_info_deshacer"):
                self.lbl_info_deshacer.configure(text=f"Último cambio: {ultimo}")
        else:
            self.btn_deshacer.configure(state="disabled", text="Deshacer (0)")
            if hasattr(self, "lbl_info_deshacer"):
                self.lbl_info_deshacer.configure(text="Sin cambios pendientes por deshacer")

    def deshacer_cambio(self):
        if not self.historial_deshacer:
            messagebox.showinfo("Deshacer", "No hay cambios recientes para deshacer.")
            return

        estado_previo = self.historial_deshacer.pop()
        self.articulos = estado_previo["articulos"]
        self.dictamenes_por_aparato = estado_previo["dictamenes_por_aparato"]
        self.historial_observaciones = estado_previo.get("historial_observaciones", self.historial_observaciones)
        self._guardar_dictamenes_aparato_disco()
        self._guardar_historial_observaciones()
        self._refrescar_tabla_articulos()
        self._actualizar_estado_boton_deshacer()

    def aplicar_perfil_vista_nombre(self, nombre_perfil: str):
        if nombre_perfil in PERFILES_VISTA_INTERNA:
            self.perfil_vista_var.set(nombre_perfil)
            self._aplicar_ajuste_vista_interno()

    def _aplicar_ajuste_vista_interno(self, _evento=None):
        """Reajusta el espaciado, tamaños de texto y altura de tablas dentro de la pantalla completa."""
        perfil = PERFILES_VISTA_INTERNA.get(self.perfil_vista_var.get())
        if not perfil:
            return

        style = ttk.Style(self)
        base_f = perfil["base_font"]
        small_f = perfil["small_font"]
        tree_f = perfil["tree_font"]

        style.configure("TituloSec.TLabel", font=("Segoe UI", base_f + 4, "bold"))
        style.configure("SubSec.TLabel", font=("Segoe UI", small_f))
        style.configure("Etiqueta.TLabel", font=("Segoe UI", small_f + 1, "bold"))
        style.configure("Contador.TLabel", font=("Segoe UI", base_f, "bold"))
        style.configure("GuardadoOk.TLabel", font=("Segoe UI", small_f + 1, "bold"))
        style.configure("Azul.TButton", font=("Segoe UI", small_f + 1, "bold"))
        style.configure("Ambar.TButton", font=("Segoe UI", small_f + 1, "bold"))
        style.configure("Rojo.TButton", font=("Segoe UI", small_f, "bold"))
        style.configure("TButton", font=("Segoe UI", small_f + 1))
        style.configure("Treeview", font=("Segoe UI", tree_f), rowheight=perfil["rowheight"])
        style.configure("Treeview.Heading", font=("Segoe UI", small_f, "bold"))

        for entry in self.campos_generales.values():
            entry.configure(font=("Segoe UI", base_f))

        for mini_ent in getattr(self, "_mini_entries", []):
            mini_ent.configure(font=("Segoe UI", small_f + 1))

        if hasattr(self, "txt_justificacion"):
            self.txt_justificacion.configure(font=("Segoe UI", base_f), height=perfil["just_h"])
        if hasattr(self, "ent_obs"):
            self.ent_obs.configure(font=("Segoe UI", small_f + 1))

        if hasattr(self, "tree_articulos"):
            self.tree_articulos.configure(height=perfil["tree_h"])

        if hasattr(self, "tree_guardados"):
            self.tree_guardados.configure(height=perfil["guardados_h"])

        for tarjeta in self._tarjetas_principales:
            tarjeta.configure(padding=perfil["pad_x"])

        if hasattr(self, "contenedor_scroll"):
            self.contenedor_scroll.configure(padding=perfil["pad_y"])

        self._mantener_pantalla_completa_sin_rescalar()
        self._refrescar_segmentos_vista()

    def _cargar_dictamenes_aparato_disco(self) -> dict[str, dict]:
        if not os.path.exists(ARCHIVO_DICTAMENES_APARATO):
            return {}
        try:
            with open(ARCHIVO_DICTAMENES_APARATO, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _guardar_dictamenes_aparato_disco(self):
        os.makedirs(CARPETA_DICTAMENES, exist_ok=True)
        with open(ARCHIVO_DICTAMENES_APARATO, "w", encoding="utf-8") as f:
            json.dump(self.dictamenes_por_aparato, f, ensure_ascii=False, indent=2)

    def _cargar_historial_observaciones(self) -> dict[str, list[dict]]:
        try:
            with open(ARCHIVO_HISTORIAL_OBSERVACIONES, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _guardar_historial_observaciones(self):
        os.makedirs(CARPETA_DICTAMENES, exist_ok=True)
        temporal = ARCHIVO_HISTORIAL_OBSERVACIONES + ".tmp"
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(self.historial_observaciones, f, ensure_ascii=False, indent=2)
        os.replace(temporal, ARCHIVO_HISTORIAL_OBSERVACIONES)

    @staticmethod
    def _clave_historial_obs(art: dict) -> str:
        registro_id = str(art.get("_id_registro", "")).strip()
        if registro_id:
            return f"ID:{registro_id}"
        return f"LEGADO:{clave_aparato(art)}"

    def _registrar_historial_observacion(
        self, art: dict, texto: str, origen: str = "Generación automática",
        tono: str = "", longitud: str = "", guardar: bool = True,
        conservar_anterior: bool = True,
    ):
        texto = " ".join((texto or "").split())
        if not texto:
            return
        clave = self._clave_historial_obs(art)
        historial = self.historial_observaciones.setdefault(clave, [])
        anterior = " ".join((art.get("observaciones") or "").split())
        if conservar_anterior and not historial and anterior and anterior != texto:
            historial.append({
                "id": uuid.uuid4().hex,
                "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "origen": "Observación anterior conservada",
                "tono": "",
                "longitud": "",
                "texto": anterior,
            })
        if historial and historial[-1].get("texto", "").strip() == texto:
            return
        historial.append({
            "id": uuid.uuid4().hex,
            "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "origen": origen,
            "tono": tono,
            "longitud": longitud,
            "texto": texto,
        })
        if guardar:
            self._guardar_historial_observaciones()

    @staticmethod
    def _version_dictamen_desde_registro(registro: dict, origen: str = "Registro anterior") -> dict:
        return {
            "id": uuid.uuid4().hex,
            "fecha": registro.get("actualizado") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "origen": origen,
            "tono": registro.get("tono", ""),
            "longitud": registro.get("longitud", ""),
            "estado": registro.get("estado", ""),
            "dictamen_tecnico": registro.get("dictamen_tecnico", ""),
            "fallas_observadas": registro.get("fallas_observadas", ""),
            "repuestos_sugeridos": registro.get("repuestos_sugeridos", ""),
        }

    def _registrar_version_dictamen(
        self, art: dict, dictamen_txt: str, fallas_txt: str, repuestos_txt: str,
        origen: str = "Generación automática", tono: str = "", longitud: str = "",
        guardar: bool = True,
    ) -> dict:
        clave = clave_aparato(art)
        anterior = self.dictamenes_por_aparato.get(clave, {})
        historial = copy.deepcopy(anterior.get("historial_generaciones", []))
        campos = ("dictamen_tecnico", "fallas_observadas", "repuestos_sugeridos")

        # Si se abre un registro antiguo sin historial, se conserva como primera versión.
        if any(str(anterior.get(campo, "")).strip() for campo in campos):
            version_previa = self._version_dictamen_desde_registro(anterior)
            if not historial or any(
                str(historial[-1].get(campo, "")).strip() != str(anterior.get(campo, "")).strip()
                for campo in campos
            ):
                historial.append(version_previa)

        nueva = {
            "id": uuid.uuid4().hex,
            "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "origen": origen,
            "tono": tono,
            "longitud": longitud,
            "estado": art.get("estado", "Irreparable"),
            "dictamen_tecnico": (dictamen_txt or "").strip(),
            "fallas_observadas": (fallas_txt or "").strip(),
            "repuestos_sugeridos": (repuestos_txt or "").strip(),
        }
        if not historial or any(
            str(historial[-1].get(campo, "")).strip() != str(nueva.get(campo, "")).strip()
            for campo in campos
        ):
            historial.append(nueva)

        actualizado = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        registro = copy.deepcopy(anterior)
        registro.update({
            "aparato": art.get("equipo", art.get("aparato", "")),
            "marca": art.get("marca", ""),
            "modelo": art.get("modelo", ""),
            "serie": art.get("serie", ""),
            "color": art.get("color", ""),
            "codigo": art.get("siafi_inv", art.get("codigo", "")),
            "estado": art.get("estado", "Irreparable"),
            "dictamen_tecnico": (dictamen_txt or "").strip(),
            "fallas_observadas": (fallas_txt or "").strip(),
            "repuestos_sugeridos": (repuestos_txt or "").strip(),
            "actualizado": actualizado,
            "historial_generaciones": historial,
        })
        self.dictamenes_por_aparato[clave] = registro
        if guardar:
            self._guardar_dictamenes_aparato_disco()
        return registro

    def _mostrar_historial_textos(self, titulo: str, registros: list[dict], texto_fn, usar_fn=None):
        if not registros:
            messagebox.showinfo(titulo, "Todavía no hay generaciones guardadas para este registro.", parent=self)
            return
        p = self._obtener_paleta()
        win = tk.Toplevel(self)
        win.title(titulo)
        win.geometry("820x540")
        win.minsize(660, 420)
        win.transient(self)
        win.configure(bg=p["bg_tarjeta"])
        marco = tk.Frame(win, bg=p["bg_tarjeta"], padx=14, pady=12)
        marco.pack(fill="both", expand=True)
        tk.Label(marco, text=titulo, bg=p["bg_tarjeta"], fg=p["texto_claro"],
                 font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 8))
        tabla = ttk.Treeview(marco, columns=("fecha", "origen", "detalle"), show="headings", height=7)
        tabla.heading("fecha", text="FECHA")
        tabla.heading("origen", text="ORIGEN")
        tabla.heading("detalle", text="CONFIGURACIÓN")
        tabla.column("fecha", width=150, stretch=False)
        tabla.column("origen", width=190, stretch=False)
        tabla.column("detalle", width=260, stretch=True)
        tabla.pack(fill="x", expand=False)
        for i, reg in enumerate(registros):
            detalle = " · ".join(v for v in (reg.get("tono", ""), reg.get("longitud", "")) if v)
            tabla.insert("", "end", iid=str(i), values=(reg.get("fecha", ""), reg.get("origen", ""), detalle))
        caja = tk.Text(marco, height=12, wrap="word", bg=p["bg_campo"], fg=p["texto_claro"],
                       insertbackground=p["texto_claro"], relief="solid", bd=1,
                       highlightthickness=1, highlightbackground=self._pal_ext(p)["borde_control"])
        caja.pack(fill="both", expand=True, pady=(10, 8))

        def mostrar(_evento=None):
            sel = tabla.selection()
            if not sel:
                return
            reg = registros[int(sel[0])]
            caja.configure(state="normal")
            caja.delete("1.0", "end")
            caja.insert("1.0", texto_fn(reg))
            caja.configure(state="disabled")

        tabla.bind("<<TreeviewSelect>>", mostrar)
        if registros:
            tabla.selection_set("0")
            mostrar()

        fila = tk.Frame(marco, bg=p["bg_tarjeta"])
        fila.pack(fill="x")
        def usar_seleccion():
            sel = tabla.selection()
            if not sel:
                return
            if usar_fn:
                usar_fn(registros[int(sel[0])])
            win.destroy()
        tk.Button(fila, text="Usar versión seleccionada", command=usar_seleccion,
                  bg=p["acento_btn"], fg=p["acento_texto"], relief="flat",
                  font=("Segoe UI", 9, "bold"), padx=12, pady=6).pack(side="right")
        tk.Button(fila, text="Cerrar", command=win.destroy, bg=p["btn_sec_bg"], fg=p["btn_sec_fg"],
                  relief="flat", padx=12, pady=6).pack(side="right", padx=(0, 8))

    def ver_historial_observaciones(self):
        seleccion = self.tree_articulos.selection() if hasattr(self, "tree_articulos") else ()
        if seleccion:
            if len(seleccion) > 1:
                messagebox.showwarning("Historial individual", "Selecciona solamente un artículo para consultar su historial.")
                return
            idx = self.tree_articulos.index(seleccion[0])
            if not (0 <= idx < len(self.articulos)):
                return
            art = self.articulos[idx]
            registros = self.historial_observaciones.get(self._clave_historial_obs(art), [])
            if not registros and art.get("observaciones", "").strip():
                registros = [{"fecha": "Actual", "origen": "Observación vigente", "texto": art["observaciones"]}]
            def usar(reg):
                self._registrar_estado_deshacer("Restaurar observación del historial")
                art["observaciones"] = reg.get("texto", "")
                self._refrescar_tabla_articulos()
            self._mostrar_historial_textos("Historial de observaciones · " + art.get("equipo", "Artículo"),
                                           registros, lambda r: r.get("texto", ""), usar)
            return

        registros = list(getattr(self, "_obs_generadas_captura", []))
        if not registros:
            texto = self.ent_obs.get("1.0", "end").strip() if hasattr(self, "ent_obs") else ""
            if texto:
                registros = [{"fecha": "Borrador", "origen": "Texto en captura", "texto": texto}]
        def usar_captura(reg):
            self.ent_obs.delete("1.0", "end")
            self.ent_obs.insert("1.0", reg.get("texto", ""))
        self._mostrar_historial_textos("Historial de observaciones · Captura", registros,
                                       lambda r: r.get("texto", ""), usar_captura)

    def ver_historial_dictamen_aparato_actual(self):
        clave = self.clave_aparato_activa
        if not clave:
            messagebox.showwarning("Sin aparato", "Selecciona un aparato primero.")
            return
        registro = self.dictamenes_por_aparato.get(clave, {})
        historial = copy.deepcopy(registro.get("historial_generaciones", []))
        if not historial and any(registro.get(c, "") for c in ("dictamen_tecnico", "fallas_observadas", "repuestos_sugeridos")):
            historial = [self._version_dictamen_desde_registro(registro)]
        art = self._buscar_aparato_en_catalogo(clave) or {
            "equipo": registro.get("aparato", ""), "marca": registro.get("marca", ""),
            "modelo": registro.get("modelo", ""), "serie": registro.get("serie", ""),
            "estado": registro.get("estado", ""), "siafi_inv": registro.get("codigo", ""),
        }
        def texto_version(reg):
            return (
                "DICTAMEN TÉCNICO\n" + reg.get("dictamen_tecnico", "") +
                "\n\nFALLAS / OBSERVACIONES\n" + reg.get("fallas_observadas", "") +
                "\n\nREPUESTOS / ACCIÓN\n" + reg.get("repuestos_sugeridos", "")
            )
        def usar_version(reg):
            self.txt_dictamen_ap.delete("1.0", "end")
            self.txt_dictamen_ap.insert("1.0", reg.get("dictamen_tecnico", ""))
            self.txt_fallas_ap.delete("1.0", "end")
            self.txt_fallas_ap.insert("1.0", reg.get("fallas_observadas", ""))
            self.ent_repuestos_ap.delete("1.0", "end")
            self.ent_repuestos_ap.insert("1.0", reg.get("repuestos_sugeridos", ""))
            self.lbl_indicador_aparato.configure(text="VERSIÓN HISTÓRICA CARGADA · Guardar para registrar cambios",
                                                 style="SubSec.TLabel")
        self._mostrar_historial_textos("Historial de dictámenes · " + art.get("equipo", "Aparato"),
                                       historial, texto_version, usar_version)

    def _al_cerrar(self):
        for baul in (getattr(self, "baul_estado", None), getattr(self, "baul_color", None)):
            if baul is not None:
                baul.cerrar()
        try:
            self.quit()
        finally:
            self.destroy()

    # ------------------------------------------------------------------
    # Directorios de guardado individuales
    # ------------------------------------------------------------------
    def _cargar_config_directorios(self):
        guardado: dict = {}
        if os.path.exists(ARCHIVO_CONFIG_DIRECTORIOS):
            try:
                with open(ARCHIVO_CONFIG_DIRECTORIOS, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        guardado = data
            except (OSError, json.JSONDecodeError):
                guardado = {}
        for clave, defecto in DIRECTORIOS_DEFAULT.items():
            valor = guardado.get(clave)
            if not isinstance(valor, str) or not valor.strip():
                valor = defecto
            else:
                valor = _remapear_ruta_antigua(valor)
            self.dirs_vars[clave] = tk.StringVar(value=valor)

    def _guardar_config_directorios(self):
        try:
            os.makedirs(CARPETA_BASE, exist_ok=True)
            with open(ARCHIVO_CONFIG_DIRECTORIOS, "w", encoding="utf-8") as f:
                json.dump({k: v.get() for k, v in self.dirs_vars.items()}, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def _dir(self, clave: str) -> str:
        """Devuelve la carpeta configurada para 'clave' (la crea si no existe; si falla usa la predeterminada)."""
        ruta = (self.dirs_vars[clave].get() or "").strip() or DIRECTORIOS_DEFAULT[clave]
        try:
            os.makedirs(ruta, exist_ok=True)
        except OSError:
            messagebox.showwarning(
                "Carpeta no disponible",
                f"No se pudo usar la carpeta:\n{ruta}\n\nSe volverá a la carpeta predeterminada.",
            )
            ruta = DIRECTORIOS_DEFAULT[clave]
            self.dirs_vars[clave].set(ruta)
            os.makedirs(ruta, exist_ok=True)
            self._guardar_config_directorios()
        return ruta

    def _asegurar_directorios(self):
        os.makedirs(CARPETA_DICTAMENES, exist_ok=True)  # aquí vive siempre el JSON de dictámenes por aparato
        for clave in DIRECTORIOS_DEFAULT:
            self._dir(clave)

    def cambiar_directorio(self, clave: str):
        actual = self._dir(clave)
        nueva = filedialog.askdirectory(
            parent=self,
            title=f"Elegir carpeta: {TITULOS_DIRECTORIOS[clave]}",
            initialdir=actual,
            mustexist=False,
        )
        if not nueva:
            return
        nueva = os.path.normpath(nueva)
        try:
            os.makedirs(nueva, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("Carpeta inválida", f"No se pudo crear o usar la carpeta:\n{nueva}\n\n{exc}")
            return
        self.dirs_vars[clave].set(nueva)
        self._guardar_config_directorios()
        if clave == "dictamenes" and hasattr(self, "tree_guardados"):
            self.cargar_dictamenes_guardados()

    def restablecer_directorio(self, clave: str):
        self.dirs_vars[clave].set(DIRECTORIOS_DEFAULT[clave])
        self._guardar_config_directorios()
        self._dir(clave)
        if clave == "dictamenes" and hasattr(self, "tree_guardados"):
            self.cargar_dictamenes_guardados()

    def abrir_directorio(self, clave: str):
        ruta = self._dir(clave)
        try:
            if hasattr(os, "startfile"):
                os.startfile(ruta)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", ruta])
            else:
                subprocess.Popen(["xdg-open", ruta])
        except Exception as exc:
            messagebox.showerror("No se pudo abrir", f"No se pudo abrir la carpeta:\n{ruta}\n\n{exc}")

    def _crear_barra_directorio(self, parent, clave: str) -> ttk.Frame:
        p = self._obtener_paleta()
        barra = ttk.Frame(parent, style="Fondo.TFrame", padding=(4, 0))
        barra.columnconfigure(1, weight=1)
        ttk.Label(barra, text=TITULOS_DIRECTORIOS[clave], style="BarraDir.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 18)
        )
        ent = tk.Entry(
            barra,
            textvariable=self.dirs_vars[clave],
            state="readonly",
            font=("Segoe UI", 10),
            bg=p["bg_campo"],
            fg=p["texto_claro"],
            readonlybackground=p["bg_campo"],
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=p["borde_sutil"],
            highlightcolor=p["baul_borde"],
        )
        ent.grid(row=0, column=1, sticky="ew", ipady=1)
        self._widgets_campo_texto.append(ent)
        self._entradas_directorio.append(ent)
        self._btn_icono(barra, "Cambiar…", "refresh", "TButton",
                        lambda c=clave: self.cambiar_directorio(c)).grid(row=0, column=2, padx=(10, 0))
        self._btn_icono(barra, "Abrir", "folder", "TButton",
                        lambda c=clave: self.abrir_directorio(c)).grid(row=0, column=3, padx=(8, 0))
        self._btn_icono(barra, "Predeterminada", "monitor", "TButton",
                        lambda c=clave: self.restablecer_directorio(c)).grid(row=0, column=4, padx=(8, 0))
        return barra

    def _configurar_estilos(self):
        style = ttk.Style(self)
        style.theme_use("clam")

        bg_fondo = "#07101f"
        bg_tarjeta = "#0d1b33"
        bg_campo = "#14294d"
        borde_sutil = "#234378"
        texto_claro = "#f0f9ff"
        texto_suave = "#93c5fd"
        azul_btn = "#2563eb"
        azul_hover = "#1d4ed8"
        rojo_btn = "#dc2626"
        rojo_hover = "#b91c1c"
        ambar_btn = "#d97706"
        ambar_hover = "#b45309"

        self.configure(bg=bg_fondo)
        style.configure("Fondo.TFrame", background=bg_fondo)
        style.configure("Tarjeta.TFrame", background=bg_tarjeta, relief="solid", borderwidth=1)
        style.configure("TarjetaInterior.TFrame", background=bg_tarjeta, relief="flat", borderwidth=0)
        style.configure("TituloSec.TLabel", background=bg_tarjeta, foreground=texto_claro, font=("Segoe UI", 11, "bold"))
        style.configure("SubSec.TLabel", background=bg_tarjeta, foreground=texto_suave, font=("Segoe UI", 8))
        style.configure("Etiqueta.TLabel", background=bg_tarjeta, foreground=texto_claro, font=("Segoe UI", 8, "bold"))
        style.configure("Contador.TLabel", background=bg_tarjeta, foreground="#60a5fa", font=("Segoe UI", 10, "bold"))
        style.configure("GuardadoOk.TLabel", background=bg_tarjeta, foreground="#4ade80", font=("Segoe UI", 9, "bold"))

        style.configure("Azul.TButton", background=azul_btn, foreground="#ffffff", bordercolor=azul_btn, font=("Segoe UI", 8, "bold"), padding=(8, 4))
        style.map("Azul.TButton", background=[("active", azul_hover)])

        style.configure("Ambar.TButton", background=ambar_btn, foreground="#ffffff", bordercolor=ambar_btn, font=("Segoe UI", 9, "bold"), padding=(9, 5))
        style.map("Ambar.TButton", background=[("active", ambar_hover)])

        style.configure("Rojo.TButton", background=rojo_btn, foreground="#ffffff", bordercolor=rojo_btn, font=("Segoe UI", 8, "bold"), padding=(8, 4))
        style.map("Rojo.TButton", background=[("active", rojo_hover)])

        style.configure(
            "TButton",
            background="#14294d",
            foreground=texto_claro,
            bordercolor=borde_sutil,
            font=("Segoe UI", 8),
            padding=(5, 1),
        )
        style.map("TButton", background=[("active", "#1e3b6e")])

        style.configure(
            "TCombobox",
            fieldbackground=bg_campo,
            background="#14294d",
            foreground=texto_claro,
            arrowcolor=texto_claro,
            bordercolor=borde_sutil,
        )
        style.map("TCombobox", fieldbackground=[("readonly", bg_campo)], foreground=[("readonly", texto_claro)])

        style.configure("TNotebook", background=bg_fondo, borderwidth=0)
        style.configure("TNotebook.Tab", background="#0d1b33", foreground="#bae6fd", padding=(12, 6), font=("Segoe UI", 9, "bold"))
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#ffffff")],
            foreground=[("selected", "#07101f")],
        )

        style.configure(
            "Treeview",
            font=("Segoe UI", 9),
            rowheight=31,
            background="#081326",
            fieldbackground="#081326",
            foreground=texto_claro,
            bordercolor=borde_sutil,
            relief="solid",
            borderwidth=1,
        )
        style.map("Treeview", background=[("selected", "#2563eb")], foreground=[("selected", "#ffffff")])
        style.configure(
            "Treeview.Heading",
            font=("Segoe UI", 8, "bold"),
            background="#14294d",
            foreground="#ffffff",
            bordercolor=borde_sutil,
        )
        self._estilos_rediseno(self._obtener_paleta())

    # ------------------------------------------------------------------
    # REDISEÑO: estilos, iconos y utilidades visuales
    # ------------------------------------------------------------------
    def _pal_ext(self, p: dict) -> dict:
        """Paleta derivada. En temas claros refuerza bordes y campos para que se distingan."""
        e = dict(p)
        e["borde_base"] = p["borde_sutil"]
        es_clara = _color_texto_contraste(p["bg_fondo"]) == "#17212b"
        if es_clara:
            # Contraste refinado para distinguir bandejas y controles sin endurecer el tema.
            e["borde_sutil"] = _mezclar(p["borde_sutil"], p["bg_tarjeta"], 0.16)
            e["borde_panel"] = _mezclar(p["borde_sutil"], "#718096", 0.12)
            e["borde_control"] = _mezclar(p["borde_sutil"], "#536579", 0.34)
            e["linea"] = _mezclar(p["borde_sutil"], "#64748b", 0.20)
            e["bg_caja"] = _mezclar(p["bg_tarjeta"], p["bg_campo"], 0.48)
            e["head"] = _mezclar(p["tree_head_bg"], p["borde_sutil"], 0.32)
        else:
            e["borde_sutil"] = _mezclar(p["borde_sutil"], p["bg_tarjeta"], 0.62)
            e["borde_panel"] = _mezclar(p["borde_sutil"], p["bg_tarjeta"], 0.74)
            e["borde_control"] = _mezclar(p["borde_sutil"], p["bg_campo"], 0.58)
            e["linea"] = _mezclar(p["borde_sutil"], p["bg_fondo"], 0.72)
            e["bg_caja"] = _mezclar(p["bg_tarjeta"], p["texto_claro"], 0.025)
            e["head"] = _mezclar(p["tree_bg"], p["texto_claro"], 0.055)
        e["sel_suave"] = _mezclar(p["bg_tarjeta"], p["acento_btn"], 0.24)
        e["segm_activo"] = _mezclar(p["bg_campo"], p["acento_btn"], 0.16)
        return e

    def _reg(self, widget, **mapa):
        """Aplica colores de la paleta a un widget tk y lo registra para recolorearlo al cambiar de paleta."""
        e = self._pal_ext(self._obtener_paleta())
        try:
            widget.configure(**{op: e[k] for op, k in mapa.items()})
        except tk.TclError:
            pass
        self._colorables.append((widget, mapa))
        return widget

    def _estilos_rediseno(self, p: dict):
        st = ttk.Style(self)
        e = self._pal_ext(p)
        bg, tar, campo, borde = p["bg_fondo"], p["bg_tarjeta"], p["bg_campo"], e["borde_sutil"]
        claro, suave = p["texto_claro"], p["texto_suave"]
        acento, acento_h = p["acento_btn"], p["acento_hover"]

        st.configure("Fondo.TFrame", background=bg)
        st.configure("Tarjeta.TFrame", background=tar, relief="flat", borderwidth=0,
                     bordercolor=tar, lightcolor=tar, darkcolor=tar)
        st.configure("TarjetaInterior.TFrame", background=tar, relief="flat", borderwidth=0)
        st.configure("Plano.TFrame", background=tar, relief="flat", borderwidth=0)
        st.configure("Campo.TLabel", background=tar, foreground=claro, font=("Segoe UI", 10, "bold"))
        st.configure("BarraDir.TLabel", background=bg, foreground=claro, font=("Segoe UI", 11, "bold"))
        st.configure("TSeparator", background=e["linea"])

        def boton(nombre, fondo, fg, hover, brd):
            st.configure(nombre, background=fondo, foreground=fg, bordercolor=brd, lightcolor=fondo,
                         darkcolor=fondo, focuscolor=fondo, focusthickness=0, relief="flat",
                         borderwidth=1, padding=(7, 4))
            st.map(nombre,
                   background=[("disabled", campo), ("pressed", hover), ("active", hover)],
                   foreground=[("disabled", suave)],
                   bordercolor=[("active", brd)],
                   lightcolor=[("pressed", hover), ("active", hover)],
                   darkcolor=[("pressed", hover), ("active", hover)])

        boton("TButton", campo, claro, p["btn_sec_hover"], borde)
        boton("Azul.TButton", acento, p["acento_texto"], acento_h, acento)
        boton("AzulSuave.TButton", e["sel_suave"], claro, _mezclar(e["sel_suave"], acento, 0.35), acento)
        boton("Ambar.TButton", "#d97706", "#ffffff", "#b45309", "#d97706")
        boton("AmbarSuave.TButton", _mezclar(tar, "#d97706", 0.28), "#fdba74",
              _mezclar(tar, "#d97706", 0.42), _mezclar(tar, "#d97706", 0.70))
        boton("Rojo.TButton", _mezclar(tar, "#dc2626", 0.30), "#fca5a5",
              _mezclar(tar, "#dc2626", 0.45), _mezclar(tar, "#dc2626", 0.75))

        st.configure("TCombobox", fieldbackground=campo, background=campo, foreground=claro,
                     arrowcolor=suave, bordercolor=e["borde_control"], lightcolor=campo, darkcolor=campo,
                     padding=4, relief="flat")
        st.map("TCombobox",
               fieldbackground=[("readonly", campo)], foreground=[("readonly", claro)],
               selectbackground=[("readonly", campo)], selectforeground=[("readonly", claro)],
               background=[("active", campo)], bordercolor=[("focus", p["baul_borde"])])
        self.option_add("*TCombobox*Listbox.background", campo)
        self.option_add("*TCombobox*Listbox.foreground", claro)
        self.option_add("*TCombobox*Listbox.selectBackground", acento)
        self.option_add("*TCombobox*Listbox.selectForeground", p["acento_texto"])

        st.configure("TNotebook", background=bg, borderwidth=0, bordercolor=bg, lightcolor=bg,
                     darkcolor=bg, tabmargins=(0, 4, 0, 0))
        st.configure("TNotebook.Tab", background=bg, foreground=suave, padding=(14, 7),
                     font=("Segoe UI", 10), borderwidth=1, bordercolor=bg, lightcolor=bg, darkcolor=bg)
        st.map("TNotebook.Tab",
               background=[("selected", e["sel_suave"]), ("active", campo)],
               foreground=[("selected", claro), ("active", claro)],
               bordercolor=[("selected", borde)],
               lightcolor=[("selected", e["sel_suave"])],
               darkcolor=[("selected", e["sel_suave"])],
               expand=[("selected", (0, 0, 0, 0))])

        st.configure("Treeview", background=p["tree_bg"], fieldbackground=p["tree_bg"], foreground=claro,
                     bordercolor=e["borde_panel"], lightcolor=e["borde_panel"], darkcolor=e["borde_panel"],
                     borderwidth=0, relief="flat")
        try:
            st.configure("Treeview", indent=0)
        except tk.TclError:
            pass
        st.map("Treeview", background=[("selected", e["sel_suave"])], foreground=[("selected", claro)])
        st.configure("Treeview.Heading", background=e["head"], foreground=suave, relief="flat",
                     borderwidth=0, padding=(8, 6), bordercolor=e["head"], lightcolor=e["head"],
                     darkcolor=e["head"])
        st.map("Treeview.Heading", background=[("active", campo)])

        for orient in ("Vertical", "Horizontal"):
            nombre = f"{orient}.TScrollbar"
            st.configure(nombre, background=e["borde_panel"], troughcolor=p["tree_bg"], bordercolor=p["tree_bg"],
                         lightcolor=e["borde_panel"], darkcolor=e["borde_panel"], arrowcolor=suave,
                         arrowsize=12, relief="flat")
            st.map(nombre, background=[("active", _mezclar(borde, claro, 0.2))])

    def _recolorear_rediseno(self, p: dict):
        """Recolorea los widgets del rediseño después de cambiar la paleta."""
        e = self._pal_ext(p)
        for w, mapa in list(self._colorables):
            try:
                if w.winfo_exists():
                    w.configure(**{op: e[k] for op, k in mapa.items()})
            except tk.TclError:
                pass
        for w in list(self._pildoras):
            try:
                if w.winfo_exists():
                    w.redibujar()
            except tk.TclError:
                pass
        for w, nombre, clave, pad in list(self._botones_icono):
            try:
                if w.winfo_exists():
                    img = self._icono(nombre, self._color_icono(clave), 16, pad)
                    if img:
                        w.configure(image=img)
            except tk.TclError:
                pass
        for cv in list(self._canvas_dashed):
            try:
                if cv.winfo_exists():
                    cv.configure(bg=p["tree_bg"])
                    cv._dibujar()
            except (tk.TclError, AttributeError):
                pass
        if hasattr(self, "_cv_logo"):
            try:
                self._dibujar_logo(self._cv_logo)
            except tk.TclError:
                pass
        if hasattr(self, "lbl_preview_foto_ap") and not self._photo_preview_ref:
            try:
                self._mostrar_placeholder_foto(self.lbl_preview_foto_ap.cget("text") or "Vista previa de la foto del aparato")
            except tk.TclError:
                pass
        self._actualizar_pildora_paleta()
        self._refrescar_segmentos_vista()

    # --- iconos dibujados con PIL (se omiten sin Pillow) ---
    def _color_icono(self, clave: str) -> str:
        if clave.startswith("#"):
            return clave
        return self._obtener_paleta().get(clave, "#ffffff")

    def _pil_a_tk(self, im):
        try:
            from PIL import ImageTk
            return ImageTk.PhotoImage(im, master=self)
        except Exception:
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
            im.save(tmp.name, format="PNG")
            tmp.close()
            return tk.PhotoImage(master=self, file=tmp.name)

    def _icono(self, nombre, color="#ffffff", tam=16, pad_der=0):
        if not PIL_DISPONIBLE or not nombre:
            return None
        clave = (nombre, color, tam, pad_der)
        if clave in self._cache_iconos:
            return self._cache_iconos[clave]
        try:
            S = tam * 6
            im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            w = max(3, int(S * 0.09))
            c = color

            def P(x, y):
                return (x * S, y * S)

            def linea(*pts):
                d.line([P(*q) for q in pts], fill=c, width=w, joint="curve")

            if nombre == "user":
                d.ellipse([*P(.34, .10), *P(.66, .42)], outline=c, width=w)
                d.arc([*P(.18, .56), *P(.82, 1.16)], 180, 360, fill=c, width=w)
            elif nombre == "clock":
                d.ellipse([*P(.10, .10), *P(.90, .90)], outline=c, width=w)
                linea((.5, .26), (.5, .52), (.68, .62))
            elif nombre == "undo":
                d.arc([*P(.30, .30), *P(.85, .85)], 270, 90, fill=c, width=w)
                linea((.575, .30), (.28, .30))
                linea((.575, .85), (.28, .85))
                d.polygon([P(.12, .30), P(.34, .12), P(.34, .48)], fill=c)
            elif nombre == "refresh":
                cx = cy = 0.5
                r = 0.34
                d.arc([*P(cx - r, cy - r), *P(cx + r, cy + r)], 40, 320, fill=c, width=w)
                a = math.radians(320)
                px, py = cx + r * math.cos(a), cy + r * math.sin(a)
                tx, ty = -math.sin(a), math.cos(a)
                nx, ny = math.cos(a), math.sin(a)
                d.polygon([P(px + tx * .17, py + ty * .17), P(px + nx * .14, py + ny * .14),
                           P(px - nx * .14, py - ny * .14)], fill=c)
            elif nombre == "camera":
                d.rounded_rectangle([*P(.08, .28), *P(.92, .84)], radius=S * .08, outline=c, width=w)
                d.rectangle([*P(.34, .16), *P(.62, .28)], outline=c, width=w)
                d.ellipse([*P(.34, .40), *P(.66, .72)], outline=c, width=w)
            elif nombre == "upload":
                linea((.5, .62), (.5, .14))
                linea((.28, .34), (.5, .12), (.72, .34))
                linea((.14, .62), (.14, .86), (.86, .86), (.86, .62))
            elif nombre == "download":
                linea((.5, .12), (.5, .60))
                linea((.28, .40), (.5, .62), (.72, .40))
                linea((.14, .62), (.14, .86), (.86, .86), (.86, .62))
            elif nombre == "save":
                d.rounded_rectangle([*P(.14, .14), *P(.86, .86)], radius=S * .10, outline=c, width=w)
                d.rectangle([*P(.32, .14), *P(.66, .40)], outline=c, width=w)
                d.rectangle([*P(.30, .58), *P(.70, .86)], outline=c, width=w)
            elif nombre == "folder":
                linea((.08, .24), (.38, .24), (.48, .36), (.92, .36), (.92, .80), (.08, .80), (.08, .24))
            elif nombre == "monitor":
                d.rounded_rectangle([*P(.10, .16), *P(.90, .66)], radius=S * .06, outline=c, width=w)
                linea((.5, .66), (.5, .82))
                linea((.30, .84), (.70, .84))
            elif nombre == "play":
                linea((.30, .16), (.80, .50), (.30, .84), (.30, .16))
            elif nombre == "trash":
                linea((.16, .26), (.84, .26))
                linea((.38, .26), (.38, .14), (.62, .14), (.62, .26))
                linea((.26, .26), (.31, .86), (.69, .86), (.74, .26))
            elif nombre == "image":
                d.rounded_rectangle([*P(.10, .18), *P(.90, .82)], radius=S * .08, outline=c, width=w)
                linea((.16, .70), (.40, .46), (.56, .62), (.68, .50), (.86, .70))
            elif nombre == "check":
                d.ellipse([*P(.06, .06), *P(.94, .94)], fill=c)
                d.line([P(.28, .52), P(.44, .68), P(.74, .34)], fill="#ffffff", width=int(w * 1.2), joint="curve")
            else:
                return None
            im = im.resize((tam, tam), Image.Resampling.LANCZOS)
            if pad_der:
                lienzo = Image.new("RGBA", (tam + pad_der, tam), (0, 0, 0, 0))
                lienzo.paste(im, (0, 0))
                im = lienzo
            tk_img = self._pil_a_tk(im)
            self._cache_iconos[clave] = tk_img
            return tk_img
        except Exception:
            return None

    def _btn_icono(self, parent, texto, icono, estilo, comando, color="texto_claro"):
        """ttk.Button con icono a la izquierda; el icono se recolorea con la paleta."""
        btn = ttk.Button(parent, text=texto, style=estilo, command=comando)
        img = self._icono(icono, self._color_icono(color), 16, 6)
        if img:
            btn.configure(image=img, compound="left")
        self._botones_icono.append((btn, icono, color, 6))
        return btn

    def _img_pildora_tree(self, texto: str, tipo: str):
        """Imagen de 'píldora' (GUARDADO / PENDIENTE) para la primera columna de los Treeview."""
        if not PIL_DISPONIBLE:
            return None
        p = self._obtener_paleta()
        clave = (texto, tipo, self.paleta_actual_var.get())
        if clave in self._cache_pildoras_tree:
            return self._cache_pildoras_tree[clave]
        try:
            col = {"ok": p["guardado_fg"], "azul": p["contador_fg"]}.get(tipo, "#fbbf24")
            r, g, b = (int(col[i:i + 2], 16) for i in (1, 3, 5))
            W, H, S = 104, 24, 4
            im = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((S, S, W * S - S, H * S - S), radius=(H * S) // 2,
                                fill=(r, g, b, 45), outline=(r, g, b, 175), width=S)
            fuente = None
            for ruta in (r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"):
                if os.path.exists(ruta):
                    try:
                        fuente = ImageFont.truetype(ruta, 10 * S)
                        break
                    except OSError:
                        pass
            if fuente is None:
                fuente = _cargar_fuente(10 * S, True)
            bb = d.textbbox((0, 0), texto, font=fuente)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            d.text(((W * S - tw) / 2 - bb[0], (H * S - th) / 2 - bb[1]), texto, font=fuente, fill=(r, g, b, 255))
            im = im.resize((W, H), Image.Resampling.LANCZOS)
            tk_img = self._pil_a_tk(im)
            self._cache_pildoras_tree[clave] = tk_img
            return tk_img
        except Exception:
            return None

    def _nuevo_texto(self, parent, alto, clase=None, fuente=("Segoe UI", 10)):
        """Campo de texto multilínea con borde fino, coherente con el rediseño."""
        p = self._obtener_paleta()
        t = (clase or tk.Text)(
            parent, height=alto, font=fuente, bg=p["bg_campo"], fg=p["texto_claro"],
            insertbackground=p["texto_claro"], relief="flat", bd=0, highlightthickness=1,
            highlightbackground=self._pal_ext(p)["borde_control"], highlightcolor=p["baul_borde"],
            padx=12, pady=9, wrap="word",
        )
        self._widgets_texto_multilinea.append(t)
        return t

    # --- cabecera ---
    def _dibujar_logo(self, cv):
        p = self._obtener_paleta()
        cv.delete("all")
        ac = p["contador_fg"]
        cv.create_oval(3, 3, 35, 35, outline=ac, width=2)
        cv.create_oval(9, 9, 29, 29, outline=_mezclar(p["bg_fondo"], ac, 0.55), width=2)
        cv.create_polygon(19, 9, 27, 20, 24, 28, 14, 28, 11, 20, smooth=True, fill=ac, outline="")

    def _crear_logo(self, parent):
        """Muestra el escudo oficial suministrado, sin depender del directorio de trabajo."""
        cv = tk.Canvas(parent, width=48, height=48, highlightthickness=0, bd=0)
        self._reg(cv, bg="bg_fondo")
        rutas = (
            _ruta_recurso("escudo_bomberos_honduras.png"),
            os.path.join(_directorio_aplicacion(), "escudo_bomberos_honduras.png"),
            os.path.join(CARPETA_BASE, "logo_bomberos.png"),
        )
        ruta = next((r for r in rutas if os.path.isfile(r)), None)
        if ruta:
            try:
                if PIL_DISPONIBLE:
                    im = Image.open(ruta).convert("RGBA")
                    im.thumbnail((46, 46), Image.Resampling.LANCZOS)
                    self._logo_img = self._pil_a_tk(im)
                else:
                    imagen = tk.PhotoImage(master=self, file=ruta)
                    factor = max(1, math.ceil(max(imagen.width(), imagen.height()) / 46))
                    self._logo_img = imagen.subsample(factor, factor) if factor > 1 else imagen
                cv.create_image(24, 24, image=self._logo_img)
                try:
                    self.iconphoto(True, self._logo_img)
                except tk.TclError:
                    pass
                return cv
            except Exception:
                pass
        self._dibujar_logo(cv)
        return cv

    @staticmethod
    def _nombre_tecnico_visible() -> str:
        return " ".join(w if w in ("II", "III", "IV") else w.capitalize() for w in TECNICO_DEFAULT.split())

    def _refrescar_segmentos_vista(self):
        if not hasattr(self, "_lbl_seg"):
            return
        e = self._pal_ext(self._obtener_paleta())
        for nombre, lb in self._lbl_seg.items():
            try:
                activo = self.perfil_vista_var.get() == nombre
                lb.configure(
                    bg=e["segm_activo"] if activo else e["bg_campo"],
                    fg=e["texto_claro"] if activo else e["texto_suave"],
                    font=("Segoe UI", 9, "bold") if activo else ("Segoe UI", 9),
                )
            except tk.TclError:
                pass

    def _actualizar_pildora_paleta(self):
        if hasattr(self, "pild_paleta"):
            try:
                self.pild_paleta.set_segmentos(
                    [("Paleta: ", False, "suave"), (self.paleta_actual_var.get(), False, "acento")]
                )
            except tk.TclError:
                pass

    def _cargar_config_apariencia(self):
        """Restaura el tema y el color personalizado de la última sesión, si existen."""
        try:
            with open(ARCHIVO_CONFIG_APARIENCIA, "r", encoding="utf-8") as archivo:
                config = json.load(archivo)
            nombre = str(config.get("paleta", "Azul / Zafiro"))
            if nombre == "Personalizada":
                base_nombre = str(config.get("base", "Azul / Zafiro"))
                color = str(config.get("color_acento", "")).strip()
                if base_nombre not in PALETAS_COLORES:
                    base_nombre = "Azul / Zafiro"
                if re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                    self._base_paleta_personalizada = base_nombre
                    self._color_acento_personalizado = color.lower()
                    self._paleta_personalizada = _paleta_con_acento(
                        PALETAS_COLORES[base_nombre], self._color_acento_personalizado
                    )
                    self.paleta_actual_var.set("Personalizada")
            elif nombre in PALETAS_COLORES:
                self.paleta_actual_var.set(nombre)
        except (OSError, ValueError, TypeError, AttributeError):
            # Un archivo de preferencias inexistente o dañado no debe impedir iniciar la app.
            return

    def _guardar_config_apariencia(self):
        """Guarda únicamente preferencias visuales; no modifica los datos del expediente."""
        config = {"paleta": self.paleta_actual_var.get()}
        if config["paleta"] == "Personalizada" and self._color_acento_personalizado:
            config.update({
                "base": self._base_paleta_personalizada,
                "color_acento": self._color_acento_personalizado,
            })
        try:
            with open(ARCHIVO_CONFIG_APARIENCIA, "w", encoding="utf-8") as archivo:
                json.dump(config, archivo, ensure_ascii=False, indent=2)
        except OSError:
            # La aplicación sigue funcionando aunque la carpeta del programa sea de solo lectura.
            pass

    def _abrir_menu_paletas(self):
        p = self._obtener_paleta()
        menu = tk.Menu(self, tearoff=0, bg=p["bg_campo"], fg=p["texto_claro"], activebackground=p["acento_btn"],
                       activeforeground=p["acento_texto"], bd=0, font=("Segoe UI", 9))
        for nombre in PALETAS_COLORES:
            menu.add_command(label=nombre, command=lambda n=nombre: self._elegir_paleta(n))
        menu.add_separator()
        menu.add_command(label="Personalizar color principal…", command=self._personalizar_color)
        menu.add_command(label="Restablecer tema azul", command=lambda: self._elegir_paleta("Azul / Zafiro"))
        x = self.pild_paleta.winfo_rootx()
        y = self.pild_paleta.winfo_rooty() + self.pild_paleta.winfo_height() + 2
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _personalizar_color(self):
        """Permite elegir un color de acento y aplica el cambio a toda la interfaz."""
        tema_actual = self.paleta_actual_var.get()
        if tema_actual == "Personalizada":
            base_nombre = self._base_paleta_personalizada
        else:
            base_nombre = tema_actual if tema_actual in PALETAS_COLORES else "Azul / Zafiro"
        base = PALETAS_COLORES.get(base_nombre, PALETAS_COLORES["Azul / Zafiro"])
        color_inicial = self._color_acento_personalizado or base["acento_btn"]
        _rgb, color = colorchooser.askcolor(
            color=color_inicial,
            title="Personalizar color principal",
            parent=self,
        )
        if not color:
            return
        self._base_paleta_personalizada = base_nombre
        self._color_acento_personalizado = color.lower()
        self._paleta_personalizada = _paleta_con_acento(base, self._color_acento_personalizado)
        self.paleta_actual_var.set("Personalizada")
        self._guardar_config_apariencia()
        self.aplicar_paleta_colores()

    def _elegir_paleta(self, nombre: str):
        if nombre not in PALETAS_COLORES:
            return
        self._paleta_personalizada = None
        self._color_acento_personalizado = None
        self.paleta_actual_var.set(nombre)
        self._guardar_config_apariencia()
        self.aplicar_paleta_colores()

    def _refrescar_todo(self):
        self._refrescar_tabla_articulos()
        self.refrescar_panel_aparatos()

    def _actualizar_chips_ficha(self, art: dict | None):
        for clave, rot in (("equipo", "Equipo"), ("marca", "Marca"), ("modelo", "Modelo"), ("serie", "Serie")):
            ch = self._chips_ficha.get(clave)
            if ch is not None:
                valor = str((art or {}).get(clave, "") or "-")
                ch.set_segmentos([(f"{rot}: ", False, "suave"), (valor, True, "claro")])

    def _mostrar_placeholder_foto(self, texto: str):
        p = self._obtener_paleta()
        cam = self._icono("camera", p["texto_suave"], 40)
        self.lbl_preview_foto_ap.configure(
            image=cam if cam else "", text=texto, compound="top", bg=p["tree_bg"], fg=p["texto_suave"]
        )

    def _obtener_paleta(self) -> dict:
        if self.paleta_actual_var.get() == "Personalizada" and self._paleta_personalizada:
            return self._paleta_personalizada
        return PALETAS_COLORES.get(self.paleta_actual_var.get(), PALETAS_COLORES["Azul / Zafiro"])

    def aplicar_paleta_colores(self, _evento=None):
        p = self._obtener_paleta()
        style = ttk.Style(self)

        self.configure(bg=p["bg_fondo"])
        style.configure("Fondo.TFrame", background=p["bg_fondo"])
        style.configure("Tarjeta.TFrame", background=p["bg_tarjeta"], relief="flat", borderwidth=0)
        style.configure("TarjetaInterior.TFrame", background=p["bg_tarjeta"], relief="flat", borderwidth=0)
        style.configure("TituloSec.TLabel", background=p["bg_tarjeta"], foreground=p["texto_claro"])
        style.configure("SubSec.TLabel", background=p["bg_tarjeta"], foreground=p["texto_suave"])
        style.configure("Etiqueta.TLabel", background=p["bg_tarjeta"], foreground=p["texto_claro"])
        style.configure("Contador.TLabel", background=p["bg_tarjeta"], foreground=p["contador_fg"])
        style.configure("GuardadoOk.TLabel", background=p["bg_tarjeta"], foreground=p["guardado_fg"])

        style.configure(
            "Azul.TButton",
            background=p["acento_btn"],
            foreground=p["acento_texto"],
            bordercolor=p["acento_btn"],
        )
        style.map("Azul.TButton", background=[("active", p["acento_hover"])])

        style.configure(
            "TButton",
            background=p["btn_sec_bg"],
            foreground=p["btn_sec_fg"],
            bordercolor=p["borde_sutil"],
        )
        style.map("TButton", background=[("active", p["btn_sec_hover"])])

        style.configure(
            "TCombobox",
            fieldbackground=p["bg_campo"],
            background=p["btn_sec_bg"],
            foreground=p["texto_claro"],
            arrowcolor=p["texto_claro"],
            bordercolor=p["borde_sutil"],
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", p["bg_campo"])],
            foreground=[("readonly", p["texto_claro"])],
        )

        style.configure("TNotebook", background=p["bg_fondo"], borderwidth=0)
        style.configure("TNotebook.Tab", background=p["tab_bg"], foreground=p["tab_fg"])
        style.map(
            "TNotebook.Tab",
            background=[("selected", p["tab_sel_bg"])],
            foreground=[("selected", p["tab_sel_fg"])],
        )

        style.configure(
            "Treeview",
            background=p["tree_bg"],
            fieldbackground=p["tree_bg"],
            foreground=p["texto_claro"],
            bordercolor=p["borde_sutil"],
        )
        style.map(
            "Treeview",
            background=[("selected", p["seleccion_bg"])],
            foreground=[("selected", p["seleccion_fg"])],
        )
        style.configure(
            "Treeview.Heading",
            background=p["tree_head_bg"],
            foreground=p["texto_claro"],
            bordercolor=p["borde_sutil"],
        )

        self._estilos_rediseno(p)

        for tarjeta_redondeada in self._tarjetas_redondeadas:
            try:
                if tarjeta_redondeada.winfo_exists():
                    tarjeta_redondeada.actualizar_paleta(p)
            except tk.TclError:
                pass

        for cnv in self._canvas_principales:
            if cnv.winfo_exists():
                cnv.configure(bg=p["bg_fondo"])

        for frm in self._frames_decorativos:
            if frm.winfo_exists():
                frm.configure(bg=p["bg_tarjeta"])
                try:
                    if int(frm.cget("highlightthickness")) > 0:
                        frm.configure(
                            highlightbackground=self._pal_ext(p)["borde_panel"],
                            highlightcolor=self._pal_ext(p)["borde_panel"],
                        )
                except (tk.TclError, ValueError):
                    pass

        for lbl in self._labels_decorativos:
            if lbl.winfo_exists():
                lbl.configure(bg=p["bg_tarjeta"], fg=p["texto_suave"])

        for w in self._widgets_campo_texto:
            if w.winfo_exists():
                w.configure(
                    bg=p["bg_campo"],
                    fg=p["texto_claro"],
                    insertbackground=p["texto_claro"],
                    highlightcolor=p["baul_borde"],
                    highlightbackground=self._pal_ext(p)["borde_control"],
                )

        for t in self._widgets_texto_multilinea:
            if t.winfo_exists():
                t.configure(
                    bg=p["bg_campo"],
                    fg=p["texto_claro"],
                    insertbackground=p["texto_claro"],
                    highlightcolor=p["baul_borde"],
                    highlightbackground=self._pal_ext(p)["borde_control"],
                )

        for visor_attr in ("txt_visor_guardados", "txt_resumen_img_ap"):
            if hasattr(self, visor_attr):
                vis = getattr(self, visor_attr)
                if vis.winfo_exists():
                    vis.configure(bg=p["tree_bg"], fg=p["texto_claro"])

        if hasattr(self, "lbl_preview_foto_ap") and self.lbl_preview_foto_ap.winfo_exists():
            if not self._photo_preview_ref:
                self.lbl_preview_foto_ap.configure(bg=p["tree_bg"], fg=p["texto_suave"])

        if hasattr(self, "btn_gen_obs") and self.btn_gen_obs.winfo_exists():
            self.btn_gen_obs.configure(
                bg=p["acento_btn"],
                fg=p["acento_texto"],
                activebackground=p["acento_hover"],
            )

        if hasattr(self, "btn_baul_color") and self.btn_baul_color.winfo_exists():
            self.btn_baul_color.configure(
                bg=p["bg_campo"],
                fg=p["texto_claro"],
                activebackground=p["baul_hover"],
            )

        if hasattr(self, "baul_color") and self.baul_color is not None:
            self.baul_color.set_paleta(p)
        if hasattr(self, "baul_estado") and self.baul_estado is not None:
            self.baul_estado.set_paleta(p)

        if hasattr(self, "btn_gen_dict") and self.btn_gen_dict.winfo_exists():
            self.btn_gen_dict.configure(
                bg=p["acento_btn"],
                fg=p["acento_texto"],
                activebackground=p["acento_hover"],
            )

        for ent_dir in getattr(self, "_entradas_directorio", []):
            if ent_dir.winfo_exists():
                ent_dir.configure(readonlybackground=p["bg_campo"])

        self._recolorear_rediseno(p)
        self._refrescar_tabla_articulos()
        self.refrescar_panel_aparatos()

    def _construir_interfaz(self):
        """Construye la barra institucional y las tres áreas funcionales del expediente."""
        p = self._obtener_paleta()

        # Barra superior institucional. Todos sus contenedores se registran para
        # que cambien junto con el tema y no conserven el fondo del tema anterior.
        cab = self._reg(tk.Frame(self, height=54), bg="bg_fondo")
        cab.pack(fill="x", padx=16, pady=(6, 2))
        cab.pack_propagate(False)

        marca = self._reg(tk.Frame(cab), bg="bg_fondo")
        marca.pack(side="left", fill="y")
        self._crear_logo(marca).pack(side="left", padx=(0, 9), pady=5)

        txt_marca = self._reg(tk.Frame(marca), bg="bg_fondo")
        txt_marca.pack(side="left", pady=8)
        self._reg(tk.Label(txt_marca, text="BOMBEROS", font=("Segoe UI", 10, "bold"),
                           anchor="w", bd=0), bg="bg_fondo", fg="texto_claro").pack(anchor="w")
        self._reg(tk.Label(txt_marca, text="DE HONDURAS", font=("Segoe UI", 8),
                           anchor="w", bd=0), bg="bg_fondo", fg="texto_suave").pack(anchor="w")

        self._reg(tk.Frame(cab, width=1, height=34), bg="borde_sutil").pack(side="left", padx=14, pady=12)
        self._reg(tk.Label(cab, text="Expediente y Dictámenes Técnicos",
                           font=("Segoe UI", 14, "bold"), bd=0, anchor="w"),
                  bg="bg_fondo", fg="texto_claro").pack(side="left", pady=8)

        # Controles alineados a la derecha, como en la referencia.
        barra_acciones = self._reg(tk.Frame(cab), bg="bg_fondo")
        barra_acciones.pack(side="right", fill="y")

        seg = self._reg(tk.Frame(barra_acciones, highlightthickness=1), bg="bg_campo",
                        highlightbackground="borde_sutil", highlightcolor="borde_sutil")
        seg.pack(side="left", padx=(0, 8), pady=12)
        self._lbl_seg = {}
        for nombre_perfil, texto in (("Estándar (Pantalla Completa)", "Vista Estándar"),
                                     ("Compacta / Alta Densidad", "Compacta")):
            lb = tk.Label(seg, text=texto, padx=9, pady=4, cursor="hand2", bd=0,
                          font=("Segoe UI", 8))
            lb.pack(side="left", padx=1, pady=1)
            lb.bind("<Button-1>", lambda _e, n=nombre_perfil: self.aplicar_perfil_vista_nombre(n))
            self._lbl_seg[nombre_perfil] = lb
        self._refrescar_segmentos_vista()

        self.pild_paleta = Pildora(
            barra_acciones, self, rol="boton", fondo="bg_fondo", padx=10, pady=5,
            comando=self._abrir_menu_paletas,
            segmentos=[("Paleta: ", False, "suave"), (self.paleta_actual_var.get(), False, "acento")],
        )
        self.pild_paleta.pack(side="left", padx=(0, 8), pady=12)

        self.btn_deshacer = Pildora(
            barra_acciones, self, rol="boton", icono="undo", fondo="bg_fondo", padx=10, pady=5,
            segmentos=[("Deshacer (0)", False, None)], comando=self.deshacer_cambio,
        )
        self.btn_deshacer.configure(state="disabled")
        self.btn_deshacer.pack(side="left", padx=(0, 8), pady=12)

        # Se conserva la referencia de estado para que los mensajes internos de deshacer sigan actualizándose.
        self.lbl_info_deshacer = Pildora(
            barra_acciones, self, rol="chip", fondo="bg_fondo", padx=8, pady=4,
            segmentos=[("Sin cambios pendientes", False, "suave")],
        )

        self.btn_generar_dictamen_principal = ttk.Button(
            barra_acciones, text="▶  Generar Dictamen", style="Azul.TButton",
            command=self.crear_dictamen,
        )
        self.btn_generar_dictamen_principal.pack(side="left", pady=10)

        # Línea de separación y navegación.
        separador = self._reg(tk.Frame(self, height=1), bg="borde_sutil")
        separador.pack(fill="x", padx=16, pady=(0, 2))

        self.notebook_principal = ttk.Notebook(self)
        self.notebook_principal.pack(fill="both", expand=True, padx=6, pady=(0, 10))

        pestana_expediente = ttk.Frame(self.notebook_principal, style="Fondo.TFrame")
        self.notebook_principal.add(pestana_expediente, text="1. Expediente y Lote")

        self.pestana_aparato = ttk.Frame(self.notebook_principal, style="Fondo.TFrame")
        self.notebook_principal.add(self.pestana_aparato, text="2. Dictamen por Aparato")

        self.pestana_imagen_aparato = ttk.Frame(self.notebook_principal, style="Fondo.TFrame")
        self.notebook_principal.add(self.pestana_imagen_aparato, text="3. Imagen Dictamen Aparato")

        self._construir_pestana_expediente(pestana_expediente)
        self._construir_pestana_dictamen_aparato(self._crear_pagina_desplazable(self.pestana_aparato))
        self._construir_pestana_imagen_aparato(self._crear_pagina_desplazable(self.pestana_imagen_aparato))

    def _crear_pagina_desplazable(self, parent) -> ttk.Frame:
        """Crea un lienzo con barras de desplazamiento y devuelve el marco interior donde construir la pestaña."""
        p = self._obtener_paleta()
        contenedor = ttk.Frame(parent, style="Fondo.TFrame")
        contenedor.pack(fill="both", expand=True)
        contenedor.rowconfigure(0, weight=1)
        contenedor.columnconfigure(0, weight=1)

        lienzo = tk.Canvas(contenedor, bg=p["bg_fondo"], highlightthickness=0, yscrollincrement=40, xscrollincrement=40)
        barra_v = ttk.Scrollbar(contenedor, orient="vertical", command=lienzo.yview)
        barra_h = ttk.Scrollbar(contenedor, orient="horizontal", command=lienzo.xview)
        lienzo.configure(yscrollcommand=barra_v.set, xscrollcommand=barra_h.set)
        lienzo.grid(row=0, column=0, sticky="nsew")
        barra_v.grid(row=0, column=1, sticky="ns")
        barra_h.grid(row=1, column=0, sticky="ew")

        interior = ttk.Frame(lienzo, style="Fondo.TFrame")
        ventana = lienzo.create_window((0, 0), window=interior, anchor="nw")

        def _reajustar(_e=None):
            ancho = max(lienzo.winfo_width(), interior.winfo_reqwidth())
            alto = max(lienzo.winfo_height(), interior.winfo_reqheight())
            lienzo.itemconfigure(ventana, width=ancho, height=alto)
            lienzo.configure(scrollregion=(0, 0, ancho, alto))

        interior.bind("<Configure>", _reajustar)
        lienzo.bind("<Configure>", _reajustar)
        self._canvas_principales.append(lienzo)
        return interior

    def _construir_pestana_expediente(self, parent):
        p_ini = self._obtener_paleta()
        canvas_principal = tk.Canvas(parent, bg=p_ini["bg_fondo"], highlightthickness=0, yscrollincrement=40)
        self._canvas_principales.append(canvas_principal)
        scroll_principal = ttk.Scrollbar(parent, orient="vertical", command=canvas_principal.yview)
        canvas_principal.configure(yscrollcommand=scroll_principal.set)

        canvas_principal.pack(fill="both", expand=True)
        scroll_principal.place(relx=1.0, rely=0.0, relheight=1.0, width=7, anchor="ne")
        scroll_principal.lift()

        self.contenedor_scroll = ttk.Frame(canvas_principal, style="Fondo.TFrame", padding=(2, 10, 2, 2))
        ventana_id = canvas_principal.create_window((0, 0), window=self.contenedor_scroll, anchor="nw")

        def _ajustar_scroll(_e=None):
            canvas_principal.configure(scrollregion=canvas_principal.bbox("all"))

        def _ajustar_ancho(e):
            canvas_principal.itemconfig(ventana_id, width=e.width)

        self.contenedor_scroll.bind("<Configure>", _ajustar_scroll)
        canvas_principal.bind("<Configure>", _ajustar_ancho)

        # La rueda del mouse la gestiona _al_girar_rueda_global (ver _vincular_atajos_globales).

        self._construir_tarjeta_datos_generales(self.contenedor_scroll)
        self._construir_tarjeta_directorios_expediente(self.contenedor_scroll)
        self._construir_tarjeta_articulos(self.contenedor_scroll)
        self._construir_tarjeta_guardados(self.contenedor_scroll)

    def _crear_tarjeta_redondeada(self, parent, padding=12):
        tarjeta = TarjetaRedondeada(parent, self, padding=padding, radio=12)
        self._tarjetas_redondeadas.append(tarjeta)
        return tarjeta

    def _construir_tarjeta_directorios_expediente(self, parent):
        tarjeta_exterior = self._crear_tarjeta_redondeada(parent, padding=0)
        tarjeta_exterior.pack(fill="x", pady=(0, 13))
        tarjeta = tarjeta_exterior.contenido
        self._tarjetas_principales.append(tarjeta)
        ttk.Label(tarjeta, text="Carpetas de guardado (Expediente por lote)", style="TituloSec.TLabel").pack(anchor="w")
        ttk.Label(
            tarjeta,
            text="Elige dónde se guardan las imágenes de caja y los dictámenes (.TXT). Se recuerdan al cerrar el programa.",
            style="SubSec.TLabel",
        ).pack(anchor="w", pady=(0, 3))
        self._crear_barra_directorio(tarjeta, "imagenes_caja").pack(fill="x", pady=(0, 1))
        self._crear_barra_directorio(tarjeta, "dictamenes").pack(fill="x")

    def _crear_campo_tarjeta(self, parent, clave: str, titulo: str, fila: int, col: int, valor: str):
        marco = ttk.Frame(parent, style="Tarjeta.TFrame")
        marco.grid(row=fila, column=col, sticky="ew", padx=6, pady=0)
        marco.columnconfigure(0, weight=1)

        ttk.Label(marco, text=titulo, style="Etiqueta.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 3))
        entry = tk.Entry(
            marco,
            font=("Segoe UI", 10),
            bg="#14294d",
            fg="#f0f9ff",
            insertbackground="#f0f9ff",
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightcolor="#38bdf8",
            highlightbackground="#234378",
        )
        entry.insert(0, valor)
        entry.grid(row=1, column=0, sticky="ew", ipady=0)
        self.campos_generales[clave] = entry
        self._widgets_campo_texto.append(entry)

    def _construir_tarjeta_datos_generales(self, parent):
        tarjeta_exterior = self._crear_tarjeta_redondeada(parent, padding=6)
        tarjeta_exterior.pack(fill="x", pady=(0, 13))
        tarjeta = tarjeta_exterior.contenido
        tarjeta.columnconfigure(0, weight=1)
        tarjeta.columnconfigure(1, weight=1)
        self._tarjetas_principales.append(tarjeta)

        ttk.Label(tarjeta, text="Datos generales", style="TituloSec.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(tarjeta, text="Información principal del expediente y justificación.", style="SubSec.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 4)
        )

        self._crear_campo_tarjeta(tarjeta, "fecha", "Fecha", 2, 0, FECHA_DEFAULT)
        self._crear_campo_tarjeta(tarjeta, "institucion", "Institución", 2, 1, INSTITUCION_DEFAULT)
        self._crear_campo_tarjeta(tarjeta, "ubicacion", "Ubicación", 3, 0, UBICACION_DEFAULT)
        self._crear_campo_tarjeta(tarjeta, "tecnico", "Técnico", 3, 1, TECNICO_DEFAULT)
        self._crear_campo_tarjeta(tarjeta, "encargado_bienes", "Encargado de bienes", 4, 0, ENCARGADO_BIENES_DEFAULT)
        self._crear_campo_tarjeta(tarjeta, "gerente_admin", "Gerente administrativo", 4, 1, GERENTE_ADMIN_DEFAULT)

        marco_num = ttk.Frame(tarjeta, style="Tarjeta.TFrame")
        marco_num.grid(row=5, column=0, sticky="ew", padx=6, pady=1)
        marco_num.columnconfigure(0, weight=1)
        ttk.Label(marco_num, text="N.º de dictamen", style="Etiqueta.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 3))
        ent_num = tk.Entry(
            marco_num,
            font=("Segoe UI", 10),
            bg="#14294d",
            fg="#f0f9ff",
            insertbackground="#f0f9ff",
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightcolor="#38bdf8",
            highlightbackground="#234378",
        )
        ent_num.insert(0, "DT-CBT-001-2026")
        ent_num.grid(row=1, column=0, sticky="ew", ipady=0)
        self.campos_generales["num_dictamen"] = ent_num
        self._widgets_campo_texto.append(ent_num)

        marco_just = ttk.Frame(tarjeta, style="Tarjeta.TFrame")
        marco_just.grid(row=5, column=1, sticky="ew", padx=6, pady=1)
        marco_just.columnconfigure(0, weight=1)
        ttk.Label(marco_just, text="Justificación", style="Etiqueta.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 3))
        self.txt_justificacion = tk.Text(
            marco_just,
            height=2,
            font=("Segoe UI", 9),
            bg="#14294d",
            fg="#f0f9ff",
            insertbackground="#f0f9ff",
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightcolor="#38bdf8",
            highlightbackground="#234378",
            wrap="word",
        )
        self.txt_justificacion.grid(row=1, column=0, sticky="ew")
        self._widgets_texto_multilinea.append(self.txt_justificacion)

    def _construir_tarjeta_articulos(self, parent):
        p_ini = self._obtener_paleta()
        tarjeta_exterior = self._crear_tarjeta_redondeada(parent, padding=6)
        tarjeta_exterior.pack(fill="both", expand=True, pady=(0, 11))
        tarjeta = tarjeta_exterior.contenido
        self._tarjetas_principales.append(tarjeta)
        self._mini_entries: list[tk.Entry] = []

        # 1. BARRA SUPERIOR COMPACTA
        cabecera = ttk.Frame(tarjeta, style="Tarjeta.TFrame")
        cabecera.pack(fill="x", pady=(0, 8))

        izq = ttk.Frame(cabecera, style="Tarjeta.TFrame")
        izq.pack(side="left")
        ttk.Label(izq, text="Artículos del expediente", style="TituloSec.TLabel").pack(side="left", padx=(0, 8))

        lbl_ayuda = tk.Label(
            izq,
            text="?",
            bg=p_ini["bg_campo"],
            fg=p_ini["texto_suave"],
            font=("Segoe UI", 9, "bold"),
            padx=6,
            pady=1,
            relief="flat",
            bd=0,
            cursor="question_arrow",
        )
        lbl_ayuda.pack(side="left", padx=(0, 8))
        self._labels_decorativos.append(lbl_ayuda)

        def _mostrar_ayuda_seleccion(_e=None):
            messagebox.showinfo(
                "Ayuda de selección y tabla",
                "Arrastra con clic izquierdo para seleccionar varias filas.\n"
                "Usa Ctrl+Clic o Shift+Clic para selecciones múltiples.\n"
                "Presiona Delete / Supr para borrar las filas seleccionadas.",
            )

        lbl_ayuda.bind("<Button-1>", _mostrar_ayuda_seleccion)

        self.lbl_total_art = ttk.Label(izq, text="Total: 0  |  Sel.: 0", style="Contador.TLabel")
        self.lbl_total_art.pack(side="left")

        der = ttk.Frame(cabecera, style="Tarjeta.TFrame")
        der.pack(side="right")
        ttk.Button(der, text="Escanear Etiqueta", command=self.abrir_modal_escanear_etiqueta).pack(side="left", padx=(0, 6))
        ttk.Button(der, text="Limpiar", command=self.limpiar_expediente).pack(side="left", padx=(0, 6))
        ttk.Button(der, text="+ Crear Dictamen", style="Azul.TButton", command=self.crear_dictamen).pack(side="left")

        # 2. PANEL DE CAPTURA UNIFICADO
        panel_captura = tk.Frame(
            tarjeta,
            bg=p_ini["bg_tarjeta"],
            highlightbackground=self._pal_ext(p_ini)["borde_panel"],
            highlightcolor=self._pal_ext(p_ini)["borde_panel"],
            highlightthickness=1,
            padx=10,
            pady=10,
        )
        panel_captura.pack(fill="x", pady=(0, 10))
        self._frames_decorativos.append(panel_captura)

        # Fila superior de campos en grilla uniforme
        fila_campos = tk.Frame(panel_captura, bg=p_ini["bg_tarjeta"])
        fila_campos.pack(fill="x", pady=(0, 8))
        self._frames_decorativos.append(fila_campos)

        pesos_cols = [15, 10, 10, 12, 10, 10, 10, 5]
        for c_idx, peso in enumerate(pesos_cols):
            fila_campos.columnconfigure(c_idx, weight=peso)

        def _celda_grilla(col_idx: int, etiqueta_txt: str, ancho_ent: int, valor_ini: str = "", centrar: bool = False):
            cel = tk.Frame(fila_campos, bg=p_ini["bg_tarjeta"])
            cel.grid(row=0, column=col_idx, sticky="ew", padx=(0 if col_idx == 0 else 6, 0))
            cel.columnconfigure(0, weight=1)
            self._frames_decorativos.append(cel)
            lbl = tk.Label(
                cel,
                text=etiqueta_txt,
                bg=p_ini["bg_tarjeta"],
                fg=p_ini["texto_suave"],
                font=("Segoe UI", 8, "bold"),
            )
            lbl.grid(row=0, column=0, sticky="w", pady=(0, 2))
            self._labels_decorativos.append(lbl)
            ent = tk.Entry(
                cel,
                width=ancho_ent,
                font=("Segoe UI", 9),
                bg=p_ini["bg_campo"],
                fg=p_ini["texto_claro"],
                insertbackground=p_ini["texto_claro"],
                relief="flat",
                bd=0,
                highlightthickness=1,
                highlightbackground=self._pal_ext(p_ini)["borde_control"],
                highlightcolor=p_ini["baul_borde"],
                justify="center" if centrar else "left",
            )
            if valor_ini:
                ent.insert(0, valor_ini)
            ent.grid(row=1, column=0, sticky="ew", ipady=2)
            self._mini_entries.append(ent)
            self._widgets_campo_texto.append(ent)
            return ent

        self.ent_equipo = _celda_grilla(0, "EQUIPO", 16)
        self.ent_marca = _celda_grilla(1, "MARCA", 11)
        self.ent_modelo = _celda_grilla(2, "MODELO", 11)
        self.ent_serie = _celda_grilla(3, "SERIE", 13)

        # Columna 4: COLOR (baúl arriba)
        cel_color = tk.Frame(fila_campos, bg=p_ini["bg_tarjeta"])
        cel_color.grid(row=0, column=4, sticky="ew", padx=(6, 0))
        cel_color.columnconfigure(0, weight=1)
        self._frames_decorativos.append(cel_color)
        lbl_col = tk.Label(
            cel_color, text="COLOR", bg=p_ini["bg_tarjeta"], fg=p_ini["texto_suave"], font=("Segoe UI", 8, "bold")
        )
        lbl_col.grid(row=0, column=0, sticky="w", pady=(0, 2))
        self._labels_decorativos.append(lbl_col)

        marco_color = tk.Frame(cel_color, bg=p_ini["bg_tarjeta"])
        marco_color.grid(row=1, column=0, sticky="ew")
        self._frames_decorativos.append(marco_color)
        self.lbl_muestra_color = tk.Label(marco_color, text="  ", bg="#0a0d14", width=2, relief="solid", bd=1)
        self.lbl_muestra_color.pack(side="left", padx=(0, 4))
        self.btn_baul_color = tk.Button(
            marco_color,
            textvariable=self.color_actual,
            font=("Segoe UI", 8, "bold"),
            bg=p_ini["bg_campo"],
            fg=p_ini["texto_claro"],
            activebackground=p_ini["baul_hover"],
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=6,
            pady=2,
        )
        self.btn_baul_color.pack(side="left", fill="x", expand=True)
        self.baul_color = BaulColoresArriba(self, self.btn_baul_color, self._aplicar_color, paleta=p_ini)
        self.btn_baul_color.configure(command=self.baul_color.alternar)

        # Columna 5: ESTADO (baúl arriba)
        cel_estado = tk.Frame(fila_campos, bg=p_ini["bg_tarjeta"])
        cel_estado.grid(row=0, column=5, sticky="ew", padx=(6, 0))
        cel_estado.columnconfigure(0, weight=1)
        self._frames_decorativos.append(cel_estado)
        lbl_est = tk.Label(
            cel_estado, text="ESTADO", bg=p_ini["bg_tarjeta"], fg=p_ini["texto_suave"], font=("Segoe UI", 8, "bold")
        )
        lbl_est.grid(row=0, column=0, sticky="w", pady=(0, 2))
        self._labels_decorativos.append(lbl_est)
        self.btn_baul_estado = tk.Button(
            cel_estado,
            textvariable=self.estado_actual,
            font=("Segoe UI", 8, "bold"),
            bg="#020617",
            fg="#f8fafc",
            relief="flat",
            bd=0,
            padx=6,
            pady=2,
        )
        self.btn_baul_estado.grid(row=1, column=0, sticky="ew")
        self.baul_estado = BaulEstadoArriba(self, self.btn_baul_estado, self._aplicar_estado, paleta=p_ini)
        self.btn_baul_estado.configure(command=self.baul_estado.alternar)

        self.ent_siafi = _celda_grilla(6, "SIAFI / INV.", 10)
        self.ent_cant = _celda_grilla(7, "CANT.", 3, valor_ini="1", centrar=True)

        # Fila inferior: Observaciones + Tono + Longitud + Generar Obs. + Dictamen + + Agregar
        fila_obs = tk.Frame(panel_captura, bg=p_ini["bg_tarjeta"])
        fila_obs.pack(fill="x")
        fila_obs.columnconfigure(0, weight=1)
        self._frames_decorativos.append(fila_obs)

        self.ent_obs = tk.Text(
            fila_obs,
            height=2,
            font=("Segoe UI", 9),
            bg=p_ini["bg_campo"],
            fg=p_ini["texto_claro"],
            insertbackground=p_ini["texto_claro"],
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=self._pal_ext(p_ini)["borde_control"],
            highlightcolor=p_ini["baul_borde"],
            wrap="word",
        )
        self.ent_obs.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self._widgets_texto_multilinea.append(self.ent_obs)

        panel_gen = tk.Frame(fila_obs, bg=p_ini["bg_tarjeta"])
        panel_gen.grid(row=0, column=1, sticky="ns")
        self._frames_decorativos.append(panel_gen)

        fila_selectores = tk.Frame(panel_gen, bg=p_ini["bg_tarjeta"])
        fila_selectores.pack(fill="x", pady=(0, 4))
        self._frames_decorativos.append(fila_selectores)

        self.combo_tono_obs = ttk.Combobox(
            fila_selectores,
            textvariable=self.tono_obs_var,
            values=OPCIONES_TONO_OBS,
            state="readonly",
            width=21,
            font=("Segoe UI", 8),
        )
        self.combo_tono_obs.pack(side="left", padx=(0, 4))

        self.combo_long_obs = ttk.Combobox(
            fila_selectores,
            textvariable=self.longitud_obs_var,
            values=OPCIONES_LONGITUD_OBS,
            state="readonly",
            width=8,
            font=("Segoe UI", 8),
        )
        self.combo_long_obs.pack(side="left")

        fila_botones_obs = tk.Frame(panel_gen, bg=p_ini["bg_tarjeta"])
        fila_botones_obs.pack(fill="x")
        self._frames_decorativos.append(fila_botones_obs)

        self.btn_gen_obs = tk.Button(
            fila_botones_obs,
            text="Generar Obs.",
            font=("Segoe UI", 8, "bold"),
            bg=p_ini["acento_btn"],
            fg=p_ini["acento_texto"],
            activebackground=p_ini["acento_hover"],
            activeforeground="#ffffff",
            relief="solid",
            bd=1,
            padx=8,
            pady=4,
            command=self.generar_observacion_en_captura,
        )
        self.btn_gen_obs.pack(side="left", padx=(0, 4))

        ttk.Button(fila_botones_obs, text="Historial Obs.", command=self.ver_historial_observaciones).pack(side="left", padx=(0, 4))
        ttk.Button(fila_botones_obs, text="Dictamen", command=self.abrir_en_pestana_aparato).pack(side="left", padx=(0, 4))
        ttk.Button(fila_botones_obs, text="+ Agregar", style="Azul.TButton", command=self.agregar_fila).pack(side="left")

        self.ent_equipo.bind("<Return>", lambda _e: self.agregar_fila())
        self.ent_obs.bind("<Return>", lambda _e: (self.agregar_fila(), "break")[1])

        cols = ("nro", "equipo", "marca", "modelo", "serie", "color", "estado", "siafi_inv", "observaciones")
        marco_tabla = ttk.Frame(tarjeta, style="Tarjeta.TFrame")
        marco_tabla.pack(fill="both", expand=True)

        self.tree_articulos = ttk.Treeview(marco_tabla, columns=cols, show="headings", height=9, selectmode="extended")
        anchos = {
            "nro": ("N.º", 55),
            "equipo": ("EQUIPO", 165),
            "marca": ("MARCA", 115),
            "modelo": ("MODELO", 130),
            "serie": ("SERIE", 125),
            "color": ("COLOR", 95),
            "estado": ("ESTADO", 105),
            "siafi_inv": ("FICHA SIAFI N.º / N.º DE INVENTARIO", 220),
            "observaciones": ("OBSERVACIONES", 460),
        }
        for c_id, (tit, anc) in anchos.items():
            self.tree_articulos.heading(c_id, text=tit)
            self.tree_articulos.column(c_id, width=anc, minwidth=55, anchor="w")

        sy = ttk.Scrollbar(marco_tabla, orient="vertical", command=self.tree_articulos.yview)
        sx = ttk.Scrollbar(marco_tabla, orient="horizontal", command=self.tree_articulos.xview)
        self.tree_articulos.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)

        self.tree_articulos.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        marco_tabla.rowconfigure(0, weight=1)
        marco_tabla.columnconfigure(0, weight=1)

        self.tree_articulos.bind("<ButtonPress-1>", self._al_presionar_click_tabla)
        self.tree_articulos.bind("<Button-3>", self._al_presionar_clic_derecho_tabla)
        self.tree_articulos.bind("<Button-2>", self._al_presionar_clic_derecho_tabla)
        self.tree_articulos.bind("<B1-Motion>", self._al_arrastrar_mouse_tabla)
        self.tree_articulos.bind("<ButtonRelease-1>", self._al_soltar_click_tabla)
        self.tree_articulos.bind("<<TreeviewSelect>>", lambda _e: self._actualizar_contador_articulos())

        self.tree_articulos.bind("<Delete>", self._al_presionar_delete_tabla)
        self.tree_articulos.bind("<KP_Delete>", self._al_presionar_delete_tabla)
        self.bind_all("<Delete>", self._al_presionar_delete_global)
        self.bind_all("<KP_Delete>", self._al_presionar_delete_global)

        barra_fila = ttk.Frame(tarjeta, style="Tarjeta.TFrame")
        barra_fila.pack(fill="x", pady=(8, 0))
        ttk.Button(barra_fila, text="Seleccionar Todo", command=self.seleccionar_todas_filas).pack(side="left")
        ttk.Button(
            barra_fila,
            text="Generar Obs. (Selección)",
            style="Azul.TButton",
            command=self.generar_observaciones_masivo,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(barra_fila, text="Historial Obs.", command=self.ver_historial_observaciones).pack(side="left", padx=(6, 0))
        ttk.Button(
            barra_fila,
            text="Dictamen Técnico (Selección)",
            style="Azul.TButton",
            command=self.generar_dictamenes_masivo_desde_tabla,
        ).pack(side="left", padx=(6, 0))
        ttk.Button(barra_fila, text="Copiar fila(s)", style="Azul.TButton", command=self.copiar_fila_seleccionada).pack(side="right", padx=(6, 0))
        ttk.Button(barra_fila, text="Eliminar (Supr)", style="Rojo.TButton", command=self.eliminar_fila_seleccionada).pack(side="right")

    def _al_presionar_click_tabla(self, event):
        self.tree_articulos.focus_set()
        region = self.tree_articulos.identify("region", event.x, event.y)
        if region not in ("cell", "tree", "nothing"):
            self._fila_ancla_arrastre = None
            return
        iid = self.tree_articulos.identify_row(event.y)
        if not iid:
            self._fila_ancla_arrastre = None
            return

        ctrl_presionado = bool(event.state & 0x0004)
        shift_presionado = bool(event.state & 0x0001)
        if ctrl_presionado or shift_presionado:
            self._fila_ancla_arrastre = iid
            return

        self._fila_ancla_arrastre = iid
        self.tree_articulos.selection_set(iid)
        self.tree_articulos.focus(iid)
        self._actualizar_contador_articulos()
        return "break"

    def _al_arrastrar_mouse_tabla(self, event):
        if not self._fila_ancla_arrastre:
            return
        iid_actual = self.tree_articulos.identify_row(event.y)
        if not iid_actual:
            hijos = list(self.tree_articulos.get_children())
            if not hijos:
                return
            if event.y < 0:
                self.tree_articulos.yview_scroll(-1, "units")
                iid_actual = hijos[0]
            else:
                self.tree_articulos.yview_scroll(1, "units")
                iid_actual = hijos[-1]

        hijos = list(self.tree_articulos.get_children())
        if self._fila_ancla_arrastre not in hijos or iid_actual not in hijos:
            return

        i1 = hijos.index(self._fila_ancla_arrastre)
        i2 = hijos.index(iid_actual)
        inicio, fin = min(i1, i2), max(i1, i2)
        rango = hijos[inicio : fin + 1]

        self.tree_articulos.selection_set(rango)
        self.tree_articulos.focus(iid_actual)
        self.tree_articulos.see(iid_actual)
        self._actualizar_contador_articulos()
        return "break"

    def _al_soltar_click_tabla(self, _event):
        self._fila_ancla_arrastre = None

    def _al_presionar_delete_tabla(self, _event):
        self.eliminar_fila_seleccionada()
        return "break"

    def _al_presionar_delete_global(self, event):
        widget = event.widget
        if isinstance(widget, (tk.Entry, tk.Text, ttk.Combobox)):
            return
        if hasattr(self, "tree_articulos") and self.tree_articulos.selection():
            self.eliminar_fila_seleccionada()
            return "break"

    def seleccionar_todas_filas(self):
        hijos = self.tree_articulos.get_children()
        if hijos:
            self.tree_articulos.focus_set()
            self.tree_articulos.selection_set(hijos)
            self._actualizar_contador_articulos()

    def _actualizar_contador_articulos(self):
        total = len(self.articulos)
        sel_count = len(self.tree_articulos.selection()) if hasattr(self, "tree_articulos") else 0
        self.lbl_total_art.configure(text=f"Total: {total}  |  Sel.: {sel_count}")

    def _construir_pestana_dictamen_aparato(self, parent):
        parent.columnconfigure(0, weight=2)
        parent.columnconfigure(1, weight=3)
        parent.rowconfigure(0, weight=1)
        p = self._obtener_paleta()

        # ================= Panel izquierdo: lista de aparatos =================
        panel_izq_exterior = self._crear_tarjeta_redondeada(parent, padding=18)
        panel_izq_exterior.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        panel_izq = panel_izq_exterior.contenido
        panel_izq.rowconfigure(2, weight=1)
        panel_izq.columnconfigure(0, weight=1)
        self._tarjetas_principales.append(panel_izq)

        ttk.Label(panel_izq, text="Aparatos y estado", style="TituloSec.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(
            panel_izq,
            text="Selecciona un aparato (Ctrl/Shift para varios; clic derecho = generar en masa).",
            style="SubSec.TLabel",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 12))

        cols_ap = ("guardado", "equipo", "serie", "estado")
        self.tree_aparatos_dict = ttk.Treeview(
            panel_izq, columns=cols_ap, displaycolumns=("equipo", "serie", "estado"),
            show="tree headings", selectmode="extended",
        )
        self.tree_aparatos_dict.heading("#0", text="ESTADO GUARDADO", anchor="center")
        self.tree_aparatos_dict.heading("equipo", text="APARATO / EQUIPO", anchor="w")
        self.tree_aparatos_dict.heading("serie", text="SERIE / CÓDIGO", anchor="w")
        self.tree_aparatos_dict.heading("estado", text="ESTADO", anchor="w")
        self.tree_aparatos_dict.column("#0", width=150, minwidth=130, stretch=False, anchor="center")
        self.tree_aparatos_dict.column("guardado", width=0, stretch=False)
        self.tree_aparatos_dict.column("equipo", width=170, anchor="w")
        self.tree_aparatos_dict.column("serie", width=120, anchor="w")
        self.tree_aparatos_dict.column("estado", width=100, anchor="w")

        sya = ttk.Scrollbar(panel_izq, orient="vertical", command=self.tree_aparatos_dict.yview)
        self.tree_aparatos_dict.configure(yscrollcommand=sya.set)
        self.tree_aparatos_dict.grid(row=2, column=0, sticky="nsew")
        sya.grid(row=2, column=1, sticky="ns")

        self.tree_aparatos_dict.bind("<<TreeviewSelect>>", lambda _e: self._on_seleccionar_aparato_en_pestana())
        self.tree_aparatos_dict.bind("<Button-3>", self._al_clic_derecho_aparatos)
        self.tree_aparatos_dict.bind("<Button-2>", self._al_clic_derecho_aparatos)
        self.tree_aparatos_dict.bind("<Control-a>", lambda _e: (self.seleccionar_todos_aparatos(), "break")[1])
        self.tree_aparatos_dict.bind("<Control-A>", lambda _e: (self.seleccionar_todos_aparatos(), "break")[1])

        ttk.Separator(panel_izq, orient="horizontal").grid(row=3, column=0, columnspan=2, sticky="ew", pady=(12, 0))

        barra_izq = ttk.Frame(panel_izq, style="Plano.TFrame")
        barra_izq.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.lbl_resumen_guardados_ap = ttk.Label(barra_izq, text="Guardados: 0", style="GuardadoOk.TLabel")
        img_ok = self._icono("check", p["guardado_fg"], 16, 6)
        if img_ok:
            self.lbl_resumen_guardados_ap.configure(image=img_ok, compound="left")
            self._botones_icono.append((self.lbl_resumen_guardados_ap, "check", "guardado_fg", 6))
        self.lbl_resumen_guardados_ap.pack(side="left")
        self._btn_icono(barra_izq, "Refrescar", "refresh", "TButton", self.refrescar_panel_aparatos).pack(side="right")

        barra_masa = ttk.Frame(panel_izq, style="Plano.TFrame")
        barra_masa.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Button(barra_masa, text="Seleccionar Todo", command=self.seleccionar_todos_aparatos).pack(side="left")
        ttk.Button(
            barra_masa,
            text="Generar Dictamen (Selección)",
            style="Azul.TButton",
            command=self.generar_dictamenes_masivo_desde_aparatos,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            barra_masa,
            text="Solo Pendientes",
            command=lambda: self.generar_dictamenes_masivo_desde_aparatos(True),
        ).pack(side="left", padx=(8, 0))

        # ================= Panel derecho: dictamen exclusivo =================
        panel_der_exterior = self._crear_tarjeta_redondeada(parent, padding=18)
        panel_der_exterior.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        panel_der = panel_der_exterior.contenido
        panel_der.columnconfigure(0, weight=1)
        panel_der.rowconfigure(10, weight=1)
        self._tarjetas_principales.append(panel_der)

        cab_der = ttk.Frame(panel_der, style="Plano.TFrame")
        cab_der.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ttk.Label(cab_der, text="Dictamen técnico exclusivo", style="TituloSec.TLabel").pack(side="left")
        self.lbl_indicador_aparato = Pildora(
            cab_der, self, rol="pend", segmentos=[("Sin guardar", True, None)], negrita=True,
            fondo="bg_tarjeta", tam=8, padx=12, pady=4,
        )
        self.lbl_indicador_aparato.pack(side="right")

        fila_chips = ttk.Frame(panel_der, style="Plano.TFrame")
        fila_chips.grid(row=1, column=0, sticky="w", pady=(0, 16))
        self._chips_ficha = {}
        for clave, rot in (("equipo", "Equipo"), ("marca", "Marca"), ("modelo", "Modelo"), ("serie", "Serie")):
            chip = Pildora(
                fila_chips, self, rol="chip", fondo="bg_tarjeta", tam=9, padx=12, pady=5,
                segmentos=[(f"{rot}: ", False, "suave"), ("-", True, "claro")],
            )
            chip.pack(side="left", padx=(0, 8))
            self._chips_ficha[clave] = chip

        fila_gen_dic = ttk.Frame(panel_der, style="Plano.TFrame")
        fila_gen_dic.grid(row=2, column=0, sticky="ew")
        fila_gen_dic.columnconfigure(0, weight=1)
        ttk.Label(fila_gen_dic, text="Dictamen técnico del aparato", style="Campo.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self.combo_tono_dict = ttk.Combobox(
            fila_gen_dic, textvariable=self.tono_dict_var, values=OPCIONES_TONO_DICT,
            state="readonly", width=20, font=("Segoe UI", 9),
        )
        self.combo_tono_dict.grid(row=0, column=1, padx=(8, 0))
        self.combo_long_dict = ttk.Combobox(
            fila_gen_dic, textvariable=self.longitud_dict_var, values=OPCIONES_LONGITUD_DICT,
            state="readonly", width=8, font=("Segoe UI", 9),
        )
        self.combo_long_dict.grid(row=0, column=2, padx=(6, 0))
        self.btn_gen_dict = tk.Button(
            fila_gen_dic,
            text="Generar Dictamen",
            font=("Segoe UI", 9, "bold"),
            bg=p["acento_btn"],
            fg=p["acento_texto"],
            activebackground=p["acento_hover"],
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=14,
            pady=6,
            cursor="hand2",
            command=self.generar_dictamen_en_captura_aparato,
        )
        img_play = self._icono("play", "#ffffff", 14, 6)
        if img_play:
            self.btn_gen_dict.configure(image=img_play, compound="left")
        self.btn_gen_dict.grid(row=0, column=3, padx=(6, 0))

        self.txt_dictamen_ap = self._nuevo_texto(panel_der, 4)
        self.txt_dictamen_ap.grid(row=3, column=0, sticky="ew", pady=(8, 14))

        ttk.Label(panel_der, text="Fallas / observaciones del aparato", style="Campo.TLabel").grid(
            row=4, column=0, sticky="w"
        )
        self.txt_fallas_ap = self._nuevo_texto(panel_der, 3)
        self.txt_fallas_ap.grid(row=5, column=0, sticky="ew", pady=(8, 14))

        ttk.Label(panel_der, text="Repuestos o acción recomendada", style="Campo.TLabel").grid(
            row=6, column=0, sticky="w"
        )
        self.ent_repuestos_ap = self._nuevo_texto(panel_der, 3, clase=TextoComoEntry)
        self.ent_repuestos_ap.grid(row=7, column=0, sticky="ew", pady=(8, 14))

        barra_acciones_ap = ttk.Frame(panel_der, style="Plano.TFrame")
        barra_acciones_ap.grid(row=8, column=0, sticky="ew")
        self._btn_icono(barra_acciones_ap, "Guardar Dictamen", "save", "AzulSuave.TButton",
                        self.guardar_dictamen_aparato_actual).pack(side="left", padx=(0, 8))
        ttk.Button(barra_acciones_ap, text="Historial de dictámenes",
                   command=self.ver_historial_dictamen_aparato_actual).pack(side="left", padx=(0, 8))
        self._btn_icono(barra_acciones_ap, "Usar misma imagen de escaneo", "image", "AmbarSuave.TButton",
                        self.usar_misma_imagen_de_escaneo_y_ir_a_imagen, color="#fdba74").pack(side="left", padx=(0, 8))
        self._btn_icono(barra_acciones_ap, "Guardar Imagen Aparato", "save", "AzulSuave.TButton",
                        self.guardar_imagen_aparato_seleccionado).pack(side="left", padx=(0, 8))
        self._btn_icono(barra_acciones_ap, "Borrar Dictamen", "trash", "Rojo.TButton",
                        self.borrar_dictamen_aparato_actual, color="#fca5a5").pack(side="left")

        ttk.Label(panel_der, text="Visualización de aparatos guardados", style="Campo.TLabel").grid(
            row=9, column=0, sticky="w", pady=(18, 8)
        )
        marco_visor = ttk.Frame(panel_der, style="Plano.TFrame")
        marco_visor.grid(row=10, column=0, sticky="nsew")
        marco_visor.rowconfigure(0, weight=1)
        marco_visor.columnconfigure(0, weight=1)
        self.txt_visor_guardados = tk.Text(
            marco_visor,
            height=8,
            font=("Consolas", 10),
            bg=p["tree_bg"],
            fg=p["texto_claro"],
            insertbackground=p["texto_claro"],
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=p["borde_sutil"],
            highlightcolor=p["baul_borde"],
            padx=12,
            pady=8,
            wrap="none",
        )
        self._reg(self.txt_visor_guardados, highlightbackground="borde_sutil", highlightcolor="baul_borde")
        sv_vis = ttk.Scrollbar(marco_visor, orient="vertical", command=self.txt_visor_guardados.yview)
        sh_vis = ttk.Scrollbar(marco_visor, orient="horizontal", command=self.txt_visor_guardados.xview)
        self.txt_visor_guardados.configure(yscrollcommand=sv_vis.set, xscrollcommand=sh_vis.set)
        self.txt_visor_guardados.grid(row=0, column=0, sticky="nsew")
        sv_vis.grid(row=0, column=1, sticky="ns")
        sh_vis.grid(row=1, column=0, sticky="ew")

        barra_dir_ap = self._crear_barra_directorio(parent, "imagenes_aparato")
        barra_dir_ap.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(14, 0))

    def _construir_pestana_imagen_aparato(self, parent):
        parent.columnconfigure(0, weight=2)
        parent.columnconfigure(1, weight=2)
        parent.columnconfigure(2, weight=2)
        parent.rowconfigure(0, weight=1)
        p = self._obtener_paleta()

        # ================= 1. Seleccionar aparato =================
        izq_exterior = self._crear_tarjeta_redondeada(parent, padding=18)
        izq_exterior.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        izq = izq_exterior.contenido
        izq.rowconfigure(2, weight=1)
        izq.columnconfigure(0, weight=1)
        self._tarjetas_principales.append(izq)

        ttk.Label(izq, text="1. Seleccionar aparato", style="TituloSec.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(
            izq,
            text="Elige el aparato y revisa o guarda su foto a un lado antes de generar el dictamen.",
            style="SubSec.TLabel",
            wraplength=360,
            justify="left",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 12))

        cols_img = ("estado_reg", "aparato", "serie", "estado_fis")
        self.tree_img_aparato = ttk.Treeview(
            izq, columns=cols_img, displaycolumns=("aparato", "serie", "estado_fis"),
            show="tree headings", selectmode="browse",
        )
        self.tree_img_aparato.heading("#0", text="DICTAMEN", anchor="center")
        self.tree_img_aparato.heading("aparato", text="APARATO", anchor="w")
        self.tree_img_aparato.heading("serie", text="SERIE", anchor="w")
        self.tree_img_aparato.heading("estado_fis", text="ESTADO", anchor="w")
        self.tree_img_aparato.column("#0", width=130, minwidth=120, stretch=False, anchor="center")
        self.tree_img_aparato.column("estado_reg", width=0, stretch=False)
        self.tree_img_aparato.column("aparato", width=110, anchor="w")
        self.tree_img_aparato.column("serie", width=100, anchor="w")
        self.tree_img_aparato.column("estado_fis", width=90, anchor="w")

        syi = ttk.Scrollbar(izq, orient="vertical", command=self.tree_img_aparato.yview)
        self.tree_img_aparato.configure(yscrollcommand=syi.set)
        self.tree_img_aparato.grid(row=2, column=0, sticky="nsew")
        syi.grid(row=2, column=1, sticky="ns")

        self.tree_img_aparato.bind("<<TreeviewSelect>>", lambda _e: self._actualizar_vista_previa_aparato())

        # ================= 2. Foto del aparato =================
        centro_exterior = self._crear_tarjeta_redondeada(parent, padding=18)
        centro_exterior.grid(row=0, column=1, sticky="nsew", padx=8)
        centro = centro_exterior.contenido
        centro.columnconfigure(0, weight=1)
        centro.rowconfigure(2, weight=1)
        self._tarjetas_principales.append(centro)

        ttk.Label(centro, text="2. Foto del aparato (a un lado)", style="TituloSec.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self.lbl_info_foto_ap = ttk.Label(
            centro, text="Vista previa de la foto del aparato guardada", style="SubSec.TLabel"
        )
        self.lbl_info_foto_ap.grid(row=1, column=0, sticky="w", pady=(2, 12))

        marco_foto = tk.Canvas(centro, width=200, height=200, highlightthickness=0, bd=0, bg=p["tree_bg"])
        marco_foto.grid(row=2, column=0, sticky="nsew", pady=(0, 12))
        self.lbl_preview_foto_ap = tk.Label(
            marco_foto,
            text="Vista previa de la foto del aparato",
            compound="top",
            bg=p["tree_bg"],
            fg=p["texto_suave"],
            font=("Segoe UI", 10),
            bd=0,
        )
        cam = self._icono("camera", p["texto_suave"], 40)
        if cam:
            self.lbl_preview_foto_ap.configure(image=cam)
        ventana_foto = marco_foto.create_window(100, 100, window=self.lbl_preview_foto_ap, anchor="center")

        def _dibujar_marco(_e=None, cv=marco_foto, win=ventana_foto):
            ancho, alto = cv.winfo_width(), cv.winfo_height()
            cv.delete("borde")
            cv.coords(win, ancho / 2, alto / 2)
            if ancho > 8 and alto > 8:
                cv.create_rectangle(2, 2, ancho - 3, alto - 3, outline=self._obtener_paleta()["borde_sutil"],
                                    dash=(5, 4), width=1, tags="borde")
                cv.tag_lower("borde")

        marco_foto._dibujar = _dibujar_marco
        marco_foto.bind("<Configure>", _dibujar_marco)
        self._canvas_dashed.append(marco_foto)

        barra_foto_ap = ttk.Frame(centro, style="Plano.TFrame")
        barra_foto_ap.grid(row=3, column=0, sticky="ew")
        self._btn_icono(barra_foto_ap, "Seleccionar Imagen", "upload", "TButton",
                        self.seleccionar_foto_aparato_actual).pack(side="left", padx=(0, 8))
        self._btn_icono(barra_foto_ap, "Usar misma imagen de escaneo", "image", "Ambar.TButton",
                        self.usar_misma_imagen_de_escaneo, color="#ffffff").pack(side="left", padx=(0, 8))
        self._btn_icono(barra_foto_ap, "Guardar Foto Aparato", "save", "Azul.TButton",
                        self.guardar_foto_aparato_antes_de_dictamen, color="#ffffff").pack(side="left")

        # ================= 3. Dictamen y generación de imagen =================
        der_exterior = self._crear_tarjeta_redondeada(parent, padding=18)
        der_exterior.grid(row=0, column=2, sticky="nsew", padx=(8, 0))
        der = der_exterior.contenido
        der.columnconfigure(0, weight=1)
        der.rowconfigure(2, weight=1)
        self._tarjetas_principales.append(der)

        ttk.Label(der, text="3. Dictamen y generación de imagen", style="TituloSec.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            der,
            text="Se exportará en fondo blanco listo para imprimir en JPG o PNG.",
            style="SubSec.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(2, 12))

        cuerpo = ttk.Frame(der, style="Plano.TFrame")
        cuerpo.grid(row=2, column=0, sticky="nsew")
        cuerpo.columnconfigure(0, weight=1)

        self._vals_info_img = {}
        caja_info = self._reg(tk.Frame(cuerpo, highlightthickness=1), bg="bg_caja",
                              highlightbackground="borde_sutil", highlightcolor="borde_sutil")
        caja_info.pack(fill="x")
        filas = (("APARATO", "aparato"), ("MARCA", "marca"), ("MODELO", "modelo"), ("SERIE", "serie"),
                 ("COLOR", "color"), ("ESTADO", "estado"), ("SIAFI / INV.", "codigo"), ("FOTO APARATO", "foto"))
        for i, (rot, clave) in enumerate(filas):
            fila = self._reg(tk.Frame(caja_info), bg="bg_caja")
            fila.pack(fill="x", padx=16)
            self._reg(tk.Label(fila, text=f"{rot}:", width=13, anchor="w", font=("Segoe UI", 8, "bold"), bd=0),
                      bg="bg_caja", fg="texto_suave").pack(side="left", pady=8)
            lv = self._reg(tk.Label(fila, text="-", anchor="w", justify="left", font=("Segoe UI", 10), bd=0),
                           bg="bg_caja", fg="texto_claro")
            lv.pack(side="left", fill="x", expand=True)
            self._vals_info_img[clave] = lv
            if i < len(filas) - 1:
                self._reg(tk.Frame(caja_info, height=1), bg="linea").pack(fill="x", padx=16)

        caja_dic = self._reg(tk.Frame(cuerpo, highlightthickness=1), bg="bg_caja",
                             highlightbackground="borde_sutil", highlightcolor="borde_sutil")
        caja_dic.pack(fill="both", expand=True, pady=(14, 0))
        secciones = (("DICTAMEN TÉCNICO", "dictamen_tecnico", False),
                     ("FALLAS / OBSERVACIONES", "fallas_observadas", True),
                     ("REPUESTOS / ACCIÓN", "repuestos_sugeridos", True))
        textos_largos = []
        for rot, clave, con_linea in secciones:
            self._reg(tk.Label(caja_dic, text=rot, anchor="w", font=("Segoe UI", 8, "bold"), bd=0),
                      bg="bg_caja", fg="texto_suave").pack(fill="x", padx=16, pady=(12, 6))
            if con_linea:
                self._reg(tk.Frame(caja_dic, height=1), bg="linea").pack(fill="x", padx=16, pady=(0, 8))
            lv = self._reg(
                tk.Label(caja_dic, text="", anchor="nw", justify="left", wraplength=320,
                         font=("Segoe UI", 10), bd=0),
                bg="bg_caja", fg="texto_claro",
            )
            lv.pack(fill="x", padx=16, pady=(0, 6))
            self._vals_info_img[clave] = lv
            textos_largos.append(lv)

        def _ajustar_wrap(ev, lbls=textos_largos):
            for lb in lbls:
                lb.configure(wraplength=max(140, ev.width - 36))

        caja_dic.bind("<Configure>", _ajustar_wrap)

        barra_img = ttk.Frame(der, style="Plano.TFrame")
        barra_img.grid(row=3, column=0, sticky="ew", pady=(14, 0))
        self._btn_icono(barra_img, "Guardar Imagen Dictamen", "download", "Azul.TButton",
                        self.guardar_imagen_aparato_seleccionado, color="#ffffff").pack(side="left", padx=(0, 8))
        self._btn_icono(barra_img, "Actualizar Lista", "refresh", "TButton",
                        self.refrescar_panel_aparatos).pack(side="left")

        barra_dir_img = self._crear_barra_directorio(parent, "imagenes_aparato")
        barra_dir_img.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(14, 0))

    def _construir_detalle_aparato_para_imagen(self, art: dict) -> dict:
        k = clave_aparato(art)
        det_guardado = self.dictamenes_por_aparato.get(k, {})
        dictamen_txt = det_guardado.get("dictamen_tecnico", "").strip()
        if not dictamen_txt and self.clave_aparato_activa == k:
            dictamen_txt = self.txt_dictamen_ap.get("1.0", "end").strip()

        fallas_txt = det_guardado.get("fallas_observadas", "").strip()
        if not fallas_txt:
            fallas_txt = art.get("observaciones", "").strip()

        repuestos_txt = det_guardado.get("repuestos_sugeridos", "").strip()

        return {
            "aparato": art.get("equipo", "APARATO"),
            "marca": art.get("marca", "N/A"),
            "modelo": art.get("modelo", "N/A"),
            "serie": art.get("serie", "S/N"),
            "color": art.get("color", "N/A"),
            "estado": det_guardado.get("estado") or art.get("estado", "Irreparable"),
            "codigo": art.get("siafi_inv", "no tiene"),
            "dictamen_tecnico": dictamen_txt or "Sin dictamen técnico individual registrado.",
            "fallas_observadas": fallas_txt or "Sin fallas adicionales reportadas.",
            "repuestos_sugeridos": repuestos_txt or "No especificados.",
        }

    def _obtener_foto_asignada_aparato(self, art: dict | None) -> str | None:
        if not art:
            return None
        k = clave_aparato(art)
        ruta = self._fotos_por_aparato.get(k)
        if ruta and os.path.isfile(ruta):
            return ruta
        return None

    def _refrescar_preview_foto_aparato(self, ruta_foto: str | None):
        if not hasattr(self, "lbl_preview_foto_ap"):
            return
        p = self._obtener_paleta()
        if not ruta_foto or not os.path.isfile(ruta_foto) or not PIL_DISPONIBLE:
            self._photo_preview_ref = None
            self._mostrar_placeholder_foto("Vista previa de la foto del aparato")
            if hasattr(self, "lbl_info_foto_ap"):
                self.lbl_info_foto_ap.configure(text="Vista previa de la foto del aparato guardada")
            return
        try:
            im = ImageOps.exif_transpose(Image.open(ruta_foto)).convert("RGB")
            im.thumbnail((340, 320), Image.Resampling.LANCZOS)
            try:
                from PIL import ImageTk
                tk_img = ImageTk.PhotoImage(im)
            except Exception:
                tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
                im.save(tmp.name, format="PNG")
                tmp.close()
                tk_img = tk.PhotoImage(file=tmp.name)
            self._photo_preview_ref = tk_img
            self.lbl_preview_foto_ap.configure(image=tk_img, text="", compound="center", bg=p["tree_bg"])
            if hasattr(self, "lbl_info_foto_ap"):
                self.lbl_info_foto_ap.configure(text=f"Foto lista: {os.path.basename(ruta_foto)}")
        except Exception:
            self._photo_preview_ref = None
            self._mostrar_placeholder_foto("No se pudo mostrar la imagen")

    def _guardar_copia_foto_aparato(self, ruta_origen: str, art: dict) -> str:
        carpeta_fotos = os.path.join(self._dir("imagenes_aparato"), "fotos_aparato")
        os.makedirs(carpeta_fotos, exist_ok=True)
        nombre_eq = sanitizar_nombre(art.get("equipo", "APARATO"), "APARATO")
        nombre_ser = sanitizar_nombre(art.get("serie", "S_N"), "S_N")
        sello = datetime.now().strftime("%Y%m%d_%H%M%S")
        ext = os.path.splitext(ruta_origen)[1].lower()
        if ext not in (".png", ".jpg", ".jpeg"):
            ext = ".jpg"
        destino = os.path.join(carpeta_fotos, f"FOTO_{nombre_eq}_{nombre_ser}_{sello}{ext}")
        im = ImageOps.exif_transpose(Image.open(ruta_origen)).convert("RGB")
        if ext in (".jpg", ".jpeg"):
            im.save(destino, format="JPEG", quality=92)
        else:
            im.save(destino, format="PNG")
        return destino

    def seleccionar_foto_aparato_actual(self):
        if not PIL_DISPONIBLE:
            messagebox.showerror("Falta Pillow", "Instala Pillow para manejar imágenes.")
            return
        art = self._obtener_aparato_seleccionado_actual()
        if not art:
            messagebox.showwarning("Sin aparato", "Selecciona un aparato primero.")
            return
        ruta = filedialog.askopenfilename(
            parent=self,
            title="Seleccionar fotografía del aparato",
            filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff"), ("Todos", "*.*")],
        )
        if not ruta:
            return
        ruta_guardada = self._guardar_copia_foto_aparato(ruta, art)
        self._fotos_por_aparato[clave_aparato(art)] = ruta_guardada
        self._refrescar_preview_foto_aparato(ruta_guardada)
        self._actualizar_vista_previa_aparato()

    def guardar_foto_aparato_antes_de_dictamen(self):
        if not PIL_DISPONIBLE:
            messagebox.showerror("Falta Pillow", "Instala Pillow para guardar la foto del aparato.")
            return
        art = self._obtener_aparato_seleccionado_actual()
        if not art:
            messagebox.showwarning("Sin aparato", "Selecciona un aparato primero.")
            return
        ruta_actual = self._obtener_foto_asignada_aparato(art)
        if not ruta_actual:
            messagebox.showwarning("Sin foto", "Primero selecciona o asigna la foto del aparato a un lado.")
            return
        ruta_guardada = self._guardar_copia_foto_aparato(ruta_actual, art)
        self._fotos_por_aparato[clave_aparato(art)] = ruta_guardada
        self._refrescar_preview_foto_aparato(ruta_guardada)
        self._actualizar_vista_previa_aparato()
        messagebox.showinfo(
            "Foto del Aparato Guardada",
            f"La imagen del aparato se guardó antes de generar el dictamen en:\n\n{ruta_guardada}",
        )

    def usar_misma_imagen_de_escaneo(self):
        art = self._obtener_aparato_seleccionado_actual()
        if not art:
            messagebox.showwarning("Sin aparato", "Selecciona un aparato primero.")
            return
        ruta_esc = self._ultima_imagen_escaneo
        if not ruta_esc or not os.path.isfile(ruta_esc):
            clip_img = self._obtener_imagen_desde_portapapeles()
            if clip_img:
                carpeta_tmp = os.path.join(CARPETA_DICTAMENES, "fotos_escaneo")
                os.makedirs(carpeta_tmp, exist_ok=True)
                destino = os.path.join(carpeta_tmp, f"escaneo_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
                Image.open(clip_img).save(destino, format="PNG")
                ruta_esc = destino
                self._ultima_imagen_escaneo = ruta_esc
                if os.path.isfile(clip_img) and clip_img != destino:
                    try:
                        os.remove(clip_img)
                    except OSError:
                        pass
        if not ruta_esc or not os.path.isfile(ruta_esc):
            messagebox.showinfo(
                "Sin imagen de escaneo",
                "Primero escanea una etiqueta o copia una imagen al portapapeles.",
            )
            return
        ruta_guardada = self._guardar_copia_foto_aparato(ruta_esc, art) if PIL_DISPONIBLE else ruta_esc
        self._fotos_por_aparato[clave_aparato(art)] = ruta_guardada
        self._refrescar_preview_foto_aparato(ruta_guardada)
        self._actualizar_vista_previa_aparato()

    def usar_misma_imagen_de_escaneo_y_ir_a_imagen(self):
        art = self._obtener_aparato_seleccionado_actual()
        if not art:
            messagebox.showwarning("Sin aparato", "Selecciona un aparato primero.")
            return
        self.notebook_principal.select(self.pestana_imagen_aparato)
        self.refrescar_panel_aparatos()
        target_key = clave_aparato(art)
        for pos, item in enumerate(getattr(self, "_catalogo_aparatos_cache", [])):
            if clave_aparato(item) == target_key:
                self.tree_img_aparato.selection_set(str(pos))
                self.tree_img_aparato.focus(str(pos))
                self.tree_img_aparato.see(str(pos))
                break
        self.usar_misma_imagen_de_escaneo()

    def _actualizar_vista_previa_aparato(self):
        if not hasattr(self, "tree_img_aparato"):
            return
        sel = self.tree_img_aparato.selection()
        if not sel:
            return
        idx = int(sel[0])
        catalogo = getattr(self, "_catalogo_aparatos_cache", [])
        if not (0 <= idx < len(catalogo)):
            return

        art = catalogo[idx]
        detalle = self._construir_detalle_aparato_para_imagen(art)
        ruta_foto = self._obtener_foto_asignada_aparato(art)
        self._refrescar_preview_foto_aparato(ruta_foto)
        estado_foto = os.path.basename(ruta_foto) if ruta_foto else "Sin foto asignada"

        valores = {
            "aparato": detalle["aparato"],
            "marca": detalle["marca"],
            "modelo": detalle["modelo"],
            "serie": detalle["serie"],
            "color": detalle["color"],
            "estado": detalle["estado"],
            "codigo": detalle["codigo"],
            "foto": estado_foto,
            "dictamen_tecnico": detalle["dictamen_tecnico"],
            "fallas_observadas": detalle["fallas_observadas"],
            "repuestos_sugeridos": detalle["repuestos_sugeridos"],
        }
        for clave, etiqueta in self._vals_info_img.items():
            etiqueta.configure(text=str(valores.get(clave, "")) or "-")

    def _obtener_aparato_seleccionado_actual(self) -> dict | None:
        catalogo = getattr(self, "_catalogo_aparatos_cache", [])
        if not catalogo:
            return None

        if hasattr(self, "notebook_principal") and self.notebook_principal.select() == str(self.pestana_imagen_aparato):
            sel = self.tree_img_aparato.selection()
            if sel:
                idx = int(sel[0])
                if 0 <= idx < len(catalogo):
                    return catalogo[idx]

        if hasattr(self, "tree_aparatos_dict"):
            sel = self.tree_aparatos_dict.selection()
            if sel:
                idx = int(sel[0])
                if 0 <= idx < len(catalogo):
                    return catalogo[idx]

        if self.clave_aparato_activa:
            for art in catalogo:
                if clave_aparato(art) == self.clave_aparato_activa:
                    return art

        return catalogo[0]

    def guardar_imagen_aparato_seleccionado(self):
        if not PIL_DISPONIBLE:
            messagebox.showerror(
                "Falta Pillow",
                "Instala Pillow ejecutando 'pip install pillow' en la terminal de VS Code para guardar imágenes.",
            )
            return

        art = self._obtener_aparato_seleccionado_actual()
        if not art:
            messagebox.showwarning("Sin aparato", "No hay ningún aparato disponible para guardar imagen.")
            return

        # Guarda automáticamente la foto del aparato si existe antes de generar la imagen del dictamen
        ruta_foto_ap = self._obtener_foto_asignada_aparato(art)
        if ruta_foto_ap:
            ruta_foto_ap = self._guardar_copia_foto_aparato(ruta_foto_ap, art)
            self._fotos_por_aparato[clave_aparato(art)] = ruta_foto_ap
            self._refrescar_preview_foto_aparato(ruta_foto_ap)

        detalle = self._construir_detalle_aparato_para_imagen(art)
        carpeta_img_aparato = self._dir("imagenes_aparato")
        nombre_sugerido = generar_nombre_imagen_aparato(detalle, ".jpg")

        ruta_elegida = filedialog.asksaveasfilename(
            parent=self,
            title="Guardar imagen del dictamen del aparato",
            initialdir=carpeta_img_aparato,
            initialfile=nombre_sugerido,
            defaultextension=".jpg",
            filetypes=[("Imagen JPEG", "*.jpg"), ("Imagen PNG", "*.png")],
        )
        if not ruta_elegida:
            return

        datos_gen = {
            "institucion": self.campos_generales["institucion"].get().strip() or INSTITUCION_DEFAULT,
            "ubicacion": self.campos_generales["ubicacion"].get().strip() or UBICACION_DEFAULT,
            "fecha": self.campos_generales["fecha"].get().strip() or FECHA_DEFAULT,
            "tecnico": self.campos_generales["tecnico"].get().strip() or TECNICO_DEFAULT,
            "encargado_bienes": self.campos_generales["encargado_bienes"].get().strip() or ENCARGADO_BIENES_DEFAULT,
        }

        generar_imagen_dictamen_aparato(detalle, datos_gen, ruta_elegida, ruta_foto_aparato=ruta_foto_ap)
        messagebox.showinfo(
            "Imagen del Aparato Guardada",
            f"Se guardó la imagen blanca lista para imprimir en:\n\n{ruta_elegida}",
        )

    def _migrar_historiales_legacy_de_articulos(self):
        """Asigna historiales antiguos a cada artículo con ID, evitando colisiones futuras."""
        grupos: dict[str, list[dict]] = {}
        for art in self.articulos:
            if str(art.get("_id_registro", "")).strip():
                grupos.setdefault(clave_aparato_legacy(art), []).append(art)

        cambios_dictamen = False
        cambios_obs = False
        for clave_legacy, articulos_grupo in grupos.items():
            registro_legacy = self.dictamenes_por_aparato.get(clave_legacy)
            obs_legacy_key = f"LEGADO:{clave_legacy}"
            historial_obs_legacy = self.historial_observaciones.get(obs_legacy_key)
            if not registro_legacy and not historial_obs_legacy:
                continue

            for art in articulos_grupo:
                clave_nueva = clave_aparato(art)
                if registro_legacy and clave_nueva not in self.dictamenes_por_aparato:
                    self.dictamenes_por_aparato[clave_nueva] = copy.deepcopy(registro_legacy)
                    cambios_dictamen = True
                clave_obs_nueva = self._clave_historial_obs(art)
                if historial_obs_legacy and clave_obs_nueva not in self.historial_observaciones:
                    self.historial_observaciones[clave_obs_nueva] = copy.deepcopy(historial_obs_legacy)
                    cambios_obs = True

            if registro_legacy and all(
                clave_aparato(a) in self.dictamenes_por_aparato for a in articulos_grupo
            ):
                self.dictamenes_por_aparato.pop(clave_legacy, None)
                cambios_dictamen = True
            if historial_obs_legacy and all(
                self._clave_historial_obs(a) in self.historial_observaciones for a in articulos_grupo
            ):
                self.historial_observaciones.pop(obs_legacy_key, None)
                cambios_obs = True

        if cambios_dictamen:
            self._guardar_dictamenes_aparato_disco()
        if cambios_obs:
            self._guardar_historial_observaciones()

    def _obtener_catalogo_aparatos(self) -> list[dict]:
        self._migrar_historiales_legacy_de_articulos()
        catalogo: dict[str, dict] = {}
        for art in self.articulos:
            k = clave_aparato(art)
            catalogo[k] = dict(art)

        for k, det in self.dictamenes_por_aparato.items():
            if k not in catalogo:
                catalogo[k] = {
                    "equipo": det.get("aparato", "APARATO"),
                    "marca": det.get("marca", "N/A"),
                    "modelo": det.get("modelo", "N/A"),
                    "serie": det.get("serie", "S/N"),
                    "color": det.get("color", "N/A"),
                    "estado": det.get("estado", "Irreparable"),
                    "siafi_inv": det.get("codigo", "no tiene"),
                    "observaciones": det.get("fallas_observadas", ""),
                }
        return list(catalogo.values())

    def refrescar_panel_aparatos(self):
        clave_activa_previa = self.clave_aparato_activa
        self.tree_aparatos_dict.delete(*self.tree_aparatos_dict.get_children())
        if hasattr(self, "tree_img_aparato"):
            self.tree_img_aparato.delete(*self.tree_img_aparato.get_children())

        catalogo = self._obtener_catalogo_aparatos()
        self._catalogo_aparatos_cache = catalogo

        p_ap = self._obtener_paleta()
        guardados_count = 0
        for idx, art in enumerate(catalogo):
            k = clave_aparato(art)
            tiene_guardado = k in self.dictamenes_por_aparato
            if tiene_guardado:
                guardados_count += 1
            marca_guardado = "GUARDADO" if tiene_guardado else "PENDIENTE"
            serie_cod = art.get("serie") if art.get("serie") != "S/N" else art.get("siafi_inv", "S/N")
            estado_val = (
                self.dictamenes_por_aparato[k].get("estado", art.get("estado", ""))
                if tiene_guardado
                else art.get("estado", "")
            )

            img_t2 = self._img_pildora_tree(marca_guardado, "ok" if tiene_guardado else "pend")
            img_t3 = self._img_pildora_tree(marca_guardado, "azul" if tiene_guardado else "pend")
            self.tree_aparatos_dict.tag_configure("ap_par", background=p_ap["fila_par_bg"], foreground=p_ap["texto_claro"])
            self.tree_aparatos_dict.tag_configure("ap_impar", background=p_ap["fila_impar_bg"], foreground=p_ap["texto_suave"])
            tag_ap = "ap_par" if idx % 2 == 1 else "ap_impar"

            self.tree_aparatos_dict.insert(
                "",
                "end",
                iid=str(idx),
                tags=(tag_ap,),
                values=(marca_guardado, art.get("equipo", ""), serie_cod, estado_val),
                image=img_t2 if img_t2 else "",
                text="" if img_t2 else marca_guardado,
            )
            if hasattr(self, "tree_img_aparato"):
                self.tree_img_aparato.tag_configure("ap_par", background=p_ap["fila_par_bg"], foreground=p_ap["texto_claro"])
                self.tree_img_aparato.tag_configure("ap_impar", background=p_ap["fila_impar_bg"], foreground=p_ap["texto_suave"])
                self.tree_img_aparato.insert(
                    "",
                    "end",
                    iid=str(idx),
                    tags=(tag_ap,),
                    values=(marca_guardado, art.get("equipo", ""), serie_cod, estado_val),
                    image=img_t3 if img_t3 else "",
                    text="" if img_t3 else marca_guardado,
                )

        self.lbl_resumen_guardados_ap.configure(
            text=f"Guardados: {guardados_count} de {len(catalogo)} aparato(s)"
        )
        self._actualizar_visor_guardados()

        # La actualización de estado no debe deseleccionar el aparato que se está editando.
        if clave_activa_previa:
            for pos, art in enumerate(catalogo):
                if clave_aparato(art) == clave_activa_previa:
                    self.tree_aparatos_dict.selection_set(str(pos))
                    self.tree_aparatos_dict.focus(str(pos))
                    self.tree_aparatos_dict.see(str(pos))
                    self.clave_aparato_activa = clave_activa_previa
                    self._on_seleccionar_aparato_en_pestana()
                    break

        if catalogo and hasattr(self, "tree_img_aparato") and not self.tree_img_aparato.selection():
            self.tree_img_aparato.selection_set("0")
            self._actualizar_vista_previa_aparato()

    def _actualizar_visor_guardados(self):
        self.txt_visor_guardados.configure(state="normal")
        self.txt_visor_guardados.delete("1.0", "end")

        if not self.dictamenes_por_aparato:
            self.txt_visor_guardados.insert("1.0", "Aún no hay dictámenes individuales guardados para ningún aparato.")
            self.txt_visor_guardados.configure(state="disabled")
            return

        lineas = []
        for idx, (_k, det) in enumerate(self.dictamenes_por_aparato.items(), start=1):
            lineas.append(
                f"{idx}. [{det.get('aparato', '')}] | Marca: {det.get('marca', '')} | "
                f"Modelo: {det.get('modelo', '')} | Serie: {det.get('serie', '')} | "
                f"Estado: {det.get('estado', '')} | Versiones: {len(det.get('historial_generaciones', [])) or 1}\n"
                f"   Dictamen: {det.get('dictamen_tecnico', '')}\n"
                f"   Fallas/Obs.: {det.get('fallas_observadas', '')} | Repuestos: {det.get('repuestos_sugeridos', '')}\n"
            )
        self.txt_visor_guardados.insert("1.0", "\n".join(lineas))
        self.txt_visor_guardados.configure(state="disabled")

    def _on_seleccionar_aparato_en_pestana(self):
        sel = self.tree_aparatos_dict.selection()
        if not sel:
            return
        idx = int(sel[0])
        if not hasattr(self, "_catalogo_aparatos_cache") or not (0 <= idx < len(self._catalogo_aparatos_cache)):
            return

        art = self._catalogo_aparatos_cache[idx]
        k = clave_aparato(art)
        self.clave_aparato_activa = k

        self._actualizar_chips_ficha(art)

        self.txt_dictamen_ap.delete("1.0", "end")
        self.txt_fallas_ap.delete("1.0", "end")
        self.ent_repuestos_ap.delete(0, "end")

        if k in self.dictamenes_por_aparato:
            det = self.dictamenes_por_aparato[k]
            self.txt_dictamen_ap.insert("1.0", det.get("dictamen_tecnico", ""))
            self.txt_fallas_ap.insert("1.0", det.get("fallas_observadas", ""))
            self.ent_repuestos_ap.insert(0, det.get("repuestos_sugeridos", ""))
            self.lbl_indicador_aparato.configure(
                text=f"GUARDADO ({det.get('actualizado', '')})",
                style="GuardadoOk.TLabel",
            )
        else:
            self.txt_fallas_ap.insert("1.0", art.get("observaciones", ""))
            self.lbl_indicador_aparato.configure(text="PENDIENTE DE GUARDAR", style="SubSec.TLabel")

    def guardar_dictamen_aparato_actual(self):
        if not self.clave_aparato_activa:
            messagebox.showwarning("Sin aparato", "Selecciona un aparato en la lista izquierda primero.")
            return

        art_ref = self._buscar_aparato_en_catalogo(self.clave_aparato_activa)
        if art_ref is None:
            return

        dictamen_txt = self.txt_dictamen_ap.get("1.0", "end").strip()
        fallas_txt = self.txt_fallas_ap.get("1.0", "end").strip()
        repuestos_txt = self.ent_repuestos_ap.get().strip()
        if not dictamen_txt and not fallas_txt:
            messagebox.showwarning("Campo vacío", "Escribe el dictamen técnico o las fallas/observaciones del aparato.")
            return

        self._registrar_estado_deshacer(f"Guardar dictamen ({art_ref.get('equipo', '')})")
        registro = self._registrar_version_dictamen(
            art_ref, dictamen_txt, fallas_txt, repuestos_txt,
            origen="Guardado manual / edición",
            tono=self.tono_dict_var.get(), longitud=self.longitud_dict_var.get(),
        )
        self.refrescar_panel_aparatos()
        n_versiones = len(registro.get("historial_generaciones", []))
        self.lbl_indicador_aparato.configure(
            text=f"GUARDADO · {n_versiones} versión(es) conservadas ({registro.get('actualizado', '')})",
            style="GuardadoOk.TLabel",
        )
        messagebox.showinfo(
            "Dictamen Guardado",
            f"La versión del dictamen de {art_ref.get('equipo', '')} quedó guardada.\n"
            f"Se conservan {n_versiones} versión(es) anteriores.\n"
            "Las observaciones del expediente permanecen independientes.",
        )

    def borrar_dictamen_aparato_actual(self):
        if not self.clave_aparato_activa or self.clave_aparato_activa not in self.dictamenes_por_aparato:
            messagebox.showinfo("Sin registro", "Este aparato no tiene un dictamen individual guardado.")
            return

        self._registrar_estado_deshacer("Borrar dictamen individual")
        del self.dictamenes_por_aparato[self.clave_aparato_activa]
        self._guardar_dictamenes_aparato_disco()
        self.txt_dictamen_ap.delete("1.0", "end")
        self.ent_repuestos_ap.delete(0, "end")
        self.refrescar_panel_aparatos()
        self.lbl_indicador_aparato.configure(text="PENDIENTE DE GUARDAR", style="SubSec.TLabel")

    def abrir_en_pestana_aparato(self):
        sel = self.tree_articulos.selection()
        if not sel:
            messagebox.showwarning("Sin selección", "Selecciona una fila en la tabla de artículos.")
            return
        idx = self.tree_articulos.index(sel[0])
        if not (0 <= idx < len(self.articulos)):
            return
        target_key = clave_aparato(self.articulos[idx])
        self.notebook_principal.select(self.pestana_aparato)
        self.refrescar_panel_aparatos()

        for pos, art in enumerate(getattr(self, "_catalogo_aparatos_cache", [])):
            if clave_aparato(art) == target_key:
                self.tree_aparatos_dict.selection_set(str(pos))
                self.tree_aparatos_dict.focus(str(pos))
                self.tree_aparatos_dict.see(str(pos))
                self._on_seleccionar_aparato_en_pestana()
                break

    def _aplicar_estado(self, estado: str):
        self.estado_actual.set(estado)
        estilos_estado = {
            "Bien": ("#14532d", "#dcfce7"),
            "Intermedio": ("#713f12", "#fef9c3"),
            "Malo": ("#7f1d1d", "#fee2e2"),
            "Irreparable": ("#020617", "#f8fafc"),
        }
        bg_c, fg_c = estilos_estado.get(estado, ("#14294d", "#f0f9ff"))
        self.btn_baul_estado.configure(bg=bg_c, fg=fg_c)

    def _aplicar_color(self, color: str):
        self.color_actual.set(color)
        mapa_hex = {nombre: hex_bg for nombre, hex_bg, _hex_fg in OPCIONES_COLOR}
        self.lbl_muestra_color.configure(bg=mapa_hex.get(color, "#0a0d14"))

    def _construir_tarjeta_guardados(self, parent):
        tarjeta_exterior = self._crear_tarjeta_redondeada(parent, padding=6)
        tarjeta_exterior.pack(fill="both", expand=True)
        tarjeta = tarjeta_exterior.contenido
        self._tarjetas_principales.append(tarjeta)

        barra = ttk.Frame(tarjeta, style="Tarjeta.TFrame")
        barra.pack(fill="x", pady=(0, 8))

        ttk.Label(barra, text="Dictámenes guardados y etiqueta JPG para caja", style="TituloSec.TLabel").pack(side="left")
        ttk.Button(
            barra,
            text="Descargar Lista JPG (Para Caja)",
            style="Azul.TButton",
            command=self.descargar_lista_jpg_seleccionada,
        ).pack(side="right", padx=(6, 0))
        ttk.Button(
            barra,
            text="Cargar para Editar",
            style="Ambar.TButton",
            command=self.cargar_dictamen_para_editar,
        ).pack(side="right", padx=(6, 0))
        ttk.Button(barra, text="Ver Ficha (.TXT)", command=self.ver_ficha_seleccionada).pack(side="right", padx=(6, 0))
        ttk.Button(barra, text="Actualizar", command=self.cargar_dictamenes_guardados).pack(side="right")

        cols_g = ("dictamen", "fecha", "cantidad", "justificacion", "tecnico")
        marco_g = ttk.Frame(tarjeta, style="Tarjeta.TFrame")
        marco_g.pack(fill="both", expand=True)

        self.tree_guardados = ttk.Treeview(marco_g, columns=cols_g, show="headings", height=5, selectmode="browse")
        anchos_g = {
            "dictamen": ("N.º DICTAMEN", 170),
            "fecha": ("FECHA", 110),
            "cantidad": ("ARTÍCULOS", 100),
            "justificacion": ("JUSTIFICACIÓN", 520),
            "tecnico": ("TÉCNICO", 240),
        }
        for c_id, (tit, anc) in anchos_g.items():
            self.tree_guardados.heading(c_id, text=tit)
            self.tree_guardados.column(c_id, width=anc, minwidth=80, anchor="w")

        syg = ttk.Scrollbar(marco_g, orient="vertical", command=self.tree_guardados.yview)
        self.tree_guardados.configure(yscrollcommand=syg.set)
        self.tree_guardados.grid(row=0, column=0, sticky="nsew")
        syg.grid(row=0, column=1, sticky="ns")
        marco_g.rowconfigure(0, weight=1)
        marco_g.columnconfigure(0, weight=1)

        self.tree_guardados.bind("<Double-1>", lambda _e: self.cargar_dictamen_para_editar())

    def _refrescar_tabla_articulos(self):
        self.tree_articulos.delete(*self.tree_articulos.get_children())
        p_tab = self._obtener_paleta()
        self.tree_articulos.tag_configure("fila_par", background=p_tab["fila_par_bg"], foreground=p_tab["texto_claro"])
        self.tree_articulos.tag_configure("fila_impar", background=p_tab["fila_impar_bg"], foreground=p_tab["texto_suave"])
        for idx, a in enumerate(self.articulos, start=1):
            etiqueta_fila = "fila_par" if idx % 2 == 0 else "fila_impar"
            self.tree_articulos.insert(
                "",
                "end",
                tags=(etiqueta_fila,),
                values=(
                    idx,
                    a["equipo"],
                    a["marca"],
                    a["modelo"],
                    a["serie"],
                    a["color"],
                    a["estado"],
                    a["siafi_inv"],
                    a["observaciones"],
                ),
            )
        self._actualizar_contador_articulos()
        if hasattr(self, "tree_aparatos_dict"):
            self.refrescar_panel_aparatos()

    @staticmethod
    def _resolver_ruta_tesseract() -> str | None:
        """Busca primero el Tesseract incluido junto al paquete PyInstaller."""
        candidatos = [
            _ruta_recurso("Tesseract-OCR", "tesseract.exe"),
            os.path.join(_directorio_aplicacion(), "Tesseract-OCR", "tesseract.exe"),
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
        ]
        for ruta in candidatos:
            if ruta and os.path.isfile(ruta):
                return ruta
        for carpeta_sys in os.environ.get("PATH", "").split(os.pathsep):
            exe = os.path.join(carpeta_sys.strip(), "tesseract.exe")
            if os.path.isfile(exe):
                return exe
        return None

    @staticmethod
    def _resolver_ruta_tessdata() -> str | None:
        """Localiza spa/eng junto al Tesseract empaquetado o instalado."""
        ruta_exe = AppExpedienteDictamenes._resolver_ruta_tesseract()
        candidatos = []
        if ruta_exe:
            candidatos.append(os.path.join(os.path.dirname(ruta_exe), "tessdata"))
        candidatos.extend([
            _ruta_recurso("Tesseract-OCR", "tessdata"),
            os.path.join(_directorio_aplicacion(), "Tesseract-OCR", "tessdata"),
        ])
        prefijo = os.environ.get("TESSDATA_PREFIX", "").strip().strip('"')
        if prefijo:
            candidatos.append(prefijo)
        for ruta in candidatos:
            if os.path.isdir(ruta):
                return ruta
        return None

    @staticmethod
    def _obtener_idioma_ocr() -> tuple[str | None, list[str]]:
        """Prefiere español + inglés; usa tessdata incluido en el paquete si existe."""
        try:
            tessdata = AppExpedienteDictamenes._resolver_ruta_tessdata()
            config = f'--tessdata-dir "{tessdata}"' if tessdata else ""
            idiomas = sorted(set(pytesseract.get_languages(config=config)))
        except Exception:
            return None, []

        if "spa" not in idiomas:
            return None, idiomas
        return ("spa+eng" if "eng" in idiomas else "spa"), idiomas

    @staticmethod
    def _calcular_umbral_otsu(gris: "Image.Image") -> int:
        hist = gris.histogram()
        total = sum(hist)
        if total <= 0:
            return 140
        suma_total = sum(i * hist[i] for i in range(256))
        suma_fondo = 0.0
        peso_fondo = 0
        max_var = -1.0
        umbral = 140
        for t in range(256):
            peso_fondo += hist[t]
            if peso_fondo == 0:
                continue
            peso_frente = total - peso_fondo
            if peso_frente == 0:
                break
            suma_fondo += t * hist[t]
            media_fondo = suma_fondo / peso_fondo
            media_frente = (suma_total - suma_fondo) / peso_frente
            var_entre = peso_fondo * peso_frente * ((media_fondo - media_frente) ** 2)
            if var_entre > max_var:
                max_var = var_entre
                umbral = t
        return umbral

    @classmethod
    def _preprocesar_imagen_ocr(cls, ruta: str) -> list:
        base = Image.open(ruta)
        base = ImageOps.exif_transpose(base)
        if base.mode not in ("RGB", "L"):
            base = base.convert("RGB")

        # Detecta y corrige fotografías giradas (etiquetas laterales o capturas verticales).
        # OSD es opcional: si el paquete de Tesseract no trae osd.traineddata, continúa normal.
        if OCR_DISPONIBLE:
            try:
                imagen_osd = base.copy()
                imagen_osd.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
                orientacion = pytesseract.image_to_osd(imagen_osd, config="--psm 0", timeout=6)
                m_rotacion = re.search(r"Rotate:\s*(90|180|270)", orientacion)
                m_confianza = re.search(r"Orientation confidence:\s*([0-9]+(?:\.[0-9]+)?)", orientacion)
                confianza = float(m_confianza.group(1)) if m_confianza else 0.0
                # Evita girar etiquetas horizontales cuando OSD tiene una confianza muy baja.
                if m_rotacion and confianza >= 0.8:
                    grados = int(m_rotacion.group(1))
                    base = base.rotate(-grados, expand=True, resample=Image.Resampling.BICUBIC)
            except Exception:
                pass

        gris = ImageOps.grayscale(base)

        # Conserva detalle en placas pequeñas sin producir imágenes enormes.
        max_lado = 2400
        w, h = gris.size
        lado_mayor = max(w, h)
        if lado_mayor > max_lado:
            factor = max_lado / float(lado_mayor)
            gris = gris.resize((max(1, int(w * factor)), max(1, int(h * factor))), Image.Resampling.LANCZOS)
        elif lado_mayor < 1600:
            factor = min(2.0, 1600 / float(max(1, lado_mayor)))
            gris = gris.resize((max(1, int(w * factor)), max(1, int(h * factor))), Image.Resampling.LANCZOS)

        alto_contraste = ImageOps.autocontrast(gris, cutoff=1).filter(ImageFilter.SHARPEN)
        umbral_otsu = cls._calcular_umbral_otsu(alto_contraste)
        binaria_otsu = alto_contraste.point(lambda px: 255 if px > umbral_otsu else 0, mode="1").convert("L")
        relieve = ImageOps.equalize(gris).filter(
            ImageFilter.UnsharpMask(radius=2, percent=180, threshold=2)
        )
        invertida = ImageOps.autocontrast(ImageOps.invert(gris), cutoff=1).filter(ImageFilter.SHARPEN)
        # Variante suavizada para fotografías comprimidas, con ruido o grano en la placa.
        limpia = ImageOps.autocontrast(gris, cutoff=1).filter(ImageFilter.MedianFilter(size=3)).filter(
            ImageFilter.UnsharpMask(radius=1.5, percent=150, threshold=3)
        )
        return [alto_contraste, binaria_otsu, relieve, invertida, limpia]

    @staticmethod
    def _extraer_campos_etiqueta_ocr(texto_crudo: str) -> dict[str, str]:
        """Extrae datos de etiquetas de distintos fabricantes sin inventar campos ausentes.

        Reconoce nombres habituales en español e inglés (y abreviaturas de fabricante),
        acepta valores en la misma línea o en la siguiente y separa correctamente varios
        campos impresos en una sola línea. Los campos no encontrados se dejan ausentes.
        """
        if not texto_crudo or not texto_crudo.strip():
            return {}

        def _normalizar(texto: str) -> str:
            texto = unicodedata.normalize("NFKD", texto or "")
            texto = "".join(ch for ch in texto if not unicodedata.combining(ch))
            texto = texto.upper()
            texto = texto.replace("№", " NO ").replace("º", "O").replace("°", "O")
            texto = texto.replace("：", ":").replace("＃", "#")
            texto = re.sub(r"[\t\u00a0]+", " ", texto)
            return re.sub(r"\s{2,}", " ", texto).strip()

        lineas = [_normalizar(ln) for ln in texto_crudo.splitlines() if ln.strip()]
        texto_unido = " | ".join(lineas)
        resultado: dict[str, str] = {}

        # Se ordenan las alternativas largas antes de las abreviadas para evitar
        # que, por ejemplo, "MODEL NUMBER" se detecte solamente como "MODEL".
        patrones_etiqueta = [
            ("serie", re.compile(
                r"(?<![A-Z0-9])(?:"
                r"NUM(?:ERO|\.)?\s+(?:DE\s+)?SERIE|N(?:O|RO)\.?\s+(?:DE\s+)?SERIE|N[º°O]\.?\s+(?:DE\s+)?SERIE|"
                r"UNIT\s+SERIAL|SER\.?\s*(?:NUMBER|NO\.?|NUMERO)|SERIAL\s+(?:NUMBER|NUM(?:BER)?|NO\.?|#|ID|CODE)|SERIAL#|SERIAL|"
                r"SERVICE\s*TAG|SVC\.?\s*TAG|SERVICE\s*ID|FACTORY\s*(?:NUMBER|NO\.?)|"
                r"SERIE\s*(?:NUMBER|NUMERO|NRO\.?|NO\.?|#)?|S\s*/\s*N|N\s*/\s*S|S[ .-]*N|SN|"
                r"IMEI|MEID|ESN|EIN|CHASSIS\s*(?:NUMBER|NO\.?)|DEVICE\s*ID|UNIT\s*(?:NUMBER|NO\.?)|"
                r"MACHINE\s*(?:SERIAL|NUMBER|NO\.?)|BODY\s*(?:NUMBER|NO\.?)|VIN"
                r")(?![A-Z0-9])", re.IGNORECASE)),
            ("modelo", re.compile(
                r"(?<![A-Z0-9])(?:"
                r"MODEL\s*(?:NUMBER|NUM(?:BER)?|NO\.?|#|NAME|CODE|ID)|MODELO\s*(?:NUMERO|NRO\.?|NO\.?|#|CODIGO)?|"
                r"PRODUCT\s*(?:NUMBER|NO\.?|CODE|ID|MODEL|NAME)|PROD\.?\s*(?:NUMBER|NO\.?|NUM\.?|CODE)|"
                r"PART\s*(?:NUMBER|NO\.?|#)|ITEM\s*(?:NUMBER|NO\.?|#)|"
                r"CATALOG\s*(?:NUMBER|NO\.?|#)|CAT\.?\s*(?:NUMBER|NO\.?|#)|"
                r"M\s*/\s*N|P\s*/\s*(?:N|NO|NUMBER)|P\.?\s*N\.?|MODEL|MODELO|MOD\.?|MDL\.?\s*(?:NUMBER|NO\.?|NR\.?)?|"
                r"TYPE\s*(?:NUMBER|NO\.?|#)|TIPO\s*(?:NUMERO|NO\.?|#)|TYPE|TIPO|"
                r"REF(?:ERENCE)?\.?\s*(?:NUMBER|NO\.?|#)?|SKU|ART(?:ICLE)?\.?\s*(?:NUMBER|NO\.?|#)|"
                r"CODIGO\s+DE\s+MODELO|COD\.?\s+MODELO|"
                r"MACHINE\s*TYPE|PRODUCT\s*NAME|MODEL\s*DESIGNATION|PRODUCT\s*CODE|REG\.?\s*MODEL"
                r")(?![A-Z0-9])", re.IGNORECASE)),
            ("marca", re.compile(
                r"(?<![A-Z0-9])(?:BRAND|MARCA|MANUFACTURER|FABRICANTE|MFR)\s*[:#=\-]?", re.IGNORECASE)),
            ("siafi_inv", re.compile(
                r"(?<![A-Z0-9])(?:SIAFI|INVENTORY|INVENTARIO|INV\.?|ASSET\s*(?:NO\.?|NUMBER|ID|TAG)|"
                r"ACTIVO\s*FIJO|CODIGO\s*DE\s*INVENTARIO|COD\.?\s*INVENTARIO)\s*[:#=\-]?", re.IGNORECASE)),
        ]

        palabras_ignorar = {
            "SERIAL", "NUMBER", "NUMERO", "NO", "NRO", "SERIE", "MODEL", "MODELO", "PRODUCT",
            "CODE", "CODIGO", "POWER", "FUENTE", "INPUT", "OUTPUT", "MADE", "CHINA", "KOREA",
            "TAIWAN", "JAPAN", "MEXICO", "USA", "LISTED", "SAFETY", "MARK", "APPROVED", "TYPE",
            "TIPO", "CLASS", "DEVICE", "COMPLIES", "PART", "RULES", "FLATRON", "MONITOR", "DISPLAY",
            "TELEVISOR", "IMPRESORA", "LAPTOP", "HOUSEHOLD", "COMMERCIAL", "CAUTION", "WARNING",
            "ATTENTION", "AVISO", "PRECAUCION", "DO", "NOT", "IMMERSE", "WATER", "LIQUID", "ONLY",
            "USE", "MANUFACTURED", "FEBRUARY", "JANUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY",
            "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER", "COFFEE", "MAKER", "COFFEEMAKER",
            "CAFETERA", "BLENDER", "LICUADORA", "MICROWAVE", "TOASTER", "IRON", "FAN", "VOLTS", "WATTS",
            "HERTZ", "AMPS", "VOLTAGE", "FREQUENCY", "CURRENT", "RATING", "RATED", "AC", "DC",
            "SER", "MOD", "M", "N", "P", "S", "ID", "TAG", "REF", "SKU", "ITEM", "CATALOG",
            "N/A", "NA", "N/D", "ND", "NONE", "NULL", "UNKNOWN", "NOT", "AVAILABLE", "APPLICA", "NOAPLICA", "I", "II", "III",
        }

        def _es_ruido_tecnico(tok: str) -> bool:
            if re.fullmatch(r"(?:100|110|115|120|127|208|220|230|240|250)V?", tok):
                return True
            if re.fullmatch(r"\d{1,4}(?:W|V|VA|HZ|KHZ|MHZ|MAH|AH|AMP|AMPS)", tok):
                return True
            if re.match(r"^(?:50/60|50HZ|60HZ)", tok) or tok.endswith(("VAC", "VDC", "MAH", "WATTS")):
                return True
            if re.fullmatch(r"(?:UL|CSA|ETL|NOM|CE|FCC|UKCA|EAC|IPX?\d?\w*)", tok):
                return True
            if re.fullmatch(r"(?:E|LR|UL|RU)\d{5,8}", tok):
                return True
            return False

        def _limpiar_valor(fragmento: str) -> str:
            valor = (fragmento or "").strip()
            valor = re.sub(r"^[\s:：#=;,.\-_/]+", "", valor)
            # En algunas placas el OCR separa la etiqueta en dos renglones:
            # "MODEL" / "NO: ABC123" o "SERIAL" / "NUMBER: XYZ".
            valor = re.sub(r"^(?:NO\.?|NUMBER|NUMERO|NRO\.?)\s*[:#=\-]?\s*", "", valor)
            return valor.strip(" \t:：#=;,. -_/|")

        def _candidato(fragmento: str, campo: str) -> str | None:
            valor = _limpiar_valor(fragmento)
            if not valor:
                return None
            # Si el valor conserva una segunda etiqueta después del código, se corta allí.
            valor = re.split(r"\s{2,}|\s[|;]\s", valor, maxsplit=1)[0].strip()
            tokens = re.findall(r"(?<![A-Z0-9])[A-Z0-9][A-Z0-9._/-]{1,30}(?![A-Z0-9])", valor)
            validos: list[str] = []
            for token in tokens:
                token = token.strip(" .:/_- ")
                if len(token) < 2 or token in palabras_ignorar or _es_ruido_tecnico(token):
                    continue
                if re.fullmatch(r"\d{1,3}", token) and (campo == "serie" or len(token) == 1):
                    continue
                if not re.search(r"[A-Z0-9]", token):
                    continue
                if campo == "serie":
                    # Los seriales suelen ser alfanuméricos o numéricos largos.
                    if token.isdigit() and len(token) < 4:
                        continue
                    if token.isalpha() and len(token) < 6:
                        continue
                else:
                    # En modelos se admiten códigos cortos como X1, A3 o XR-500.
                    if len(token) < 2:
                        continue
                validos.append(token)

            if not validos:
                # Para etiquetas "Model Name" puede venir una denominación textual
                # (por ejemplo, "ThinkPad T14"). Se conserva una frase breve y limpia.
                if campo == "modelo" and re.search(r"NAME|PRODUCT\s*NAME", fragmento):
                    palabras = [p for p in re.findall(r"[A-Z][A-Z0-9-]{2,20}", valor) if p not in palabras_ignorar]
                    if palabras:
                        return " ".join(palabras[:3])[:48]
                return None

            if campo == "serie":
                # Prioriza códigos con letras y números, luego identificadores numéricos largos.
                validos.sort(key=lambda t: (
                    bool(re.search(r"[A-Z]", t) and re.search(r"\d", t)),
                    len(t),
                    bool(re.search(r"[-_/]", t)),
                ), reverse=True)
                return validos[0]

            # En el modelo preferimos un código identificable a palabras de marketing.
            codigos = [t for t in validos if re.search(r"[A-Z]", t) and re.search(r"\d", t)]
            if codigos:
                elegido = max(codigos, key=lambda t: (len(t), bool(re.search(r"[-_/]", t))))
                # Conserva una parte numérica o una familia del modelo cuando forman
                # una denominación común (ej.: "280 G5" o "ThinkPad T14").
                pos = tokens.index(elegido) if elegido in tokens else -1
                if pos > 0:
                    previo = tokens[pos - 1].strip(" .:/_- ")
                    if previo.isdigit() and len(previo) <= 4:
                        return f"{previo} {elegido}"
                    if previo.isalpha() and len(previo) >= 4 and previo not in palabras_ignorar:
                        return f"{previo} {elegido}"
                return elegido
            # Algunos fabricantes imprimen el modelo como dos piezas separadas:
            # "APX 4000", "XPS 13" o "ThinkPad T14" en vez de un único código.
            tiene_letras = any(t.isalpha() for t in validos)
            tiene_numeros = any(any(ch.isdigit() for ch in t) for t in validos)
            if tiene_letras and tiene_numeros:
                return " ".join(validos[:3])
            return max(validos, key=len)

        # Detecta etiquetas de la misma línea y limita cada valor hasta la siguiente etiqueta.
        for idx, linea in enumerate(lineas):
            hallazgos: list[tuple[int, int, str]] = []
            for campo, patron in patrones_etiqueta:
                for match in patron.finditer(linea):
                    hallazgos.append((match.start(), match.end(), campo))
            hallazgos.sort(key=lambda item: (item[0], -(item[1] - item[0])))
            filtrados: list[tuple[int, int, str]] = []
            ultimo_fin = -1
            for item in hallazgos:
                if item[0] < ultimo_fin:
                    continue
                filtrados.append(item)
                ultimo_fin = item[1]

            for pos, (inicio, fin, campo) in enumerate(filtrados):
                if campo in resultado:
                    continue
                fin_valor = filtrados[pos + 1][0] if pos + 1 < len(filtrados) else len(linea)
                fragmento = linea[fin:fin_valor]
                valor = _candidato(fragmento, campo)
                if not valor and idx + 1 < len(lineas):
                    siguiente = lineas[idx + 1]
                    # No consumir como valor la siguiente etiqueta independiente.
                    siguiente_es_etiqueta = any(p.search(siguiente) for _, p in patrones_etiqueta)
                    if not siguiente_es_etiqueta:
                        valor = _candidato(siguiente, campo)
                if valor:
                    resultado[campo] = valor

        # Caso frecuente: una etiqueta aparece partida entre dos líneas ("SERIAL" / "NO: ...").
        if "serie" not in resultado or "modelo" not in resultado:
            for idx in range(len(lineas) - 1):
                par = f"{lineas[idx]} {lineas[idx + 1]}"
                for campo, patron in patrones_etiqueta[:2]:
                    if campo in resultado:
                        continue
                    match = patron.search(par)
                    if not match:
                        continue
                    fragmento = par[match.end():]
                    # Detener antes de que otra etiqueta absorba su valor.
                    siguientes = [p.search(fragmento) for c, p in patrones_etiqueta if c != campo]
                    siguientes = [m.start() for m in siguientes if m]
                    if siguientes:
                        fragmento = fragmento[:min(siguientes)]
                    valor = _candidato(fragmento, campo)
                    if valor:
                        resultado[campo] = valor

        # Reconocimiento de marca, incluyendo fabricante/MFR.
        if "marca" not in resultado:
            marcas = re.compile(
                r"(?<![A-Z0-9])(?:MARCA|BRAND|FABRICANTE|MANUFACTURER|MFR)\s*[:#=\-]*\s*"
                r"([A-Z0-9&+.' -]{2,32})", re.IGNORECASE
            )
            m_marca = marcas.search("\n".join(lineas))
            if m_marca:
                valor = m_marca.group(1).strip(" .:-")
                valor = re.split(r"\s+(?:MODEL|MODELO|SERIAL|SERIE|S/N|M/N|TYPE|TIPO)\b", valor)[0]
                if len(valor) >= 2:
                    resultado["marca"] = re.sub(r"\s+", " ", valor).upper()

        marcas_conocidas = [
            "HEWLETT PACKARD", "KONICA MINOLTA", "BLACK+DECKER", "BLACK & DECKER", "HAMILTON BEACH",
            "GENERAL ELECTRIC", "PROCTOR SILEX", "MR. COFFEE", "MR COFFEE", "DELL", "LENOVO", "SAMSUNG",
            "PANASONIC", "WHIRLPOOL", "FRIGIDAIRE", "WESTINGHOUSE", "HIKVISION", "MOTOROLA", "HYTERA",
            "KENWOOD", "MIKROTIK", "FORTINET", "LOGITECH", "BROTHER", "EPSON", "CANON", "CISCO", "SONY",
            "TOSHIBA", "ASUS", "ACER", "APPLE", "MICROSOFT", "XEROX", "RICOH", "ZEBRA", "KYOCERA",
            "LEXMARK", "SHARP", "HISENSE", "PHILIPS", "MABE", "DAEWOO", "MIDEA", "CARRIER", "YORK",
            "TRANE", "DAIKIN", "GREE", "NINJA", "KEURIG", "BREVILLE", "DELONGHI", "TEFAL", "IMUSA",
            "LASKO", "HONEYWELL", "BOSCH", "MAKITA", "DEWALT", "STANLEY", "TRUPER", "HONDA", "STIHL",
            "LG", "HP", "APC", "HYT", "ICOM", "MSI", "TCL", "RCA", "JVC", "OSTER", "KRUPS", "RCA",
        ]
        upper_all = f"{' '.join(lineas)} {texto_unido}"
        if "marca" not in resultado:
            for marca in marcas_conocidas:
                if re.search(rf"(?<![A-Z0-9]){re.escape(marca)}(?![A-Z0-9])", upper_all):
                    resultado["marca"] = marca.replace("BLACK AND DECKER", "BLACK+DECKER")
                    break

        # Códigos de inventario/SIAFI nunca se reutilizan como serie o modelo.
        if "siafi_inv" not in resultado:
            inv_patron = re.compile(
                r"(?<![A-Z0-9])(?:SIAFI|INVENTARIO|INVENTORY|INV\.?|ACTIVO\s*FIJO|"
                r"ASSET\s*(?:NO\.?|NUMBER|ID|TAG)|CODIGO\s*(?:DE\s*)?INVENTARIO)\s*[:#=\-]*\s*"
                r"([A-Z0-9][A-Z0-9._/-]{1,27})", re.IGNORECASE
            )
            m_inv = inv_patron.search("\n".join(lineas))
            if m_inv:
                codigo = m_inv.group(1).strip(" .:-/_")
                if codigo and codigo not in palabras_ignorar:
                    resultado["siafi_inv"] = codigo

        # Fallback explícito y conservador para familias con el modelo integrado en el nombre.
        if "modelo" not in resultado:
            flatron = re.search(r"\bFLATRON\s+([A-Z0-9][A-Z0-9_-]{3,24})\b", upper_all)
            if flatron:
                resultado["modelo"] = flatron.group(1)

        # Identificación del tipo de equipo a partir de palabras de la etiqueta.
        equipos_mapa = {
            "COFFEE MAKER": "CAFETERA", "COFFEEMAKER": "CAFETERA", "CAFETERA": "CAFETERA", "ESPRESSO": "CAFETERA",
            "BLENDER": "LICUADORA", "LICUADORA": "LICUADORA", "MICROWAVE": "MICROONDAS", "MICROONDAS": "MICROONDAS",
            "REFRIGERATOR": "REFRIGERADORA", "REFRIGERADORA": "REFRIGERADORA", "FREEZER": "CONGELADOR",
            "TOASTER": "TOSTADORA", "TOSTADORA": "TOSTADORA", "WATER DISPENSER": "DISPENSADOR DE AGUA",
            "DISPENSADOR": "DISPENSADOR DE AGUA", "AIR CONDITIONER": "AIRE ACONDICIONADO", "AIRE ACONDICIONADO": "AIRE ACONDICIONADO",
            "MINISPLIT": "AIRE ACONDICIONADO", "FAN": "VENTILADOR", "VENTILADOR": "VENTILADOR", "TELEVISION": "TELEVISOR",
            "TELEVISOR": "TELEVISOR", "PANTALLA": "TELEVISOR", "MONITOR": "MONITOR", "FLATRON": "MONITOR", "DISPLAY": "MONITOR",
            "PRINTER": "IMPRESORA", "IMPRESORA": "IMPRESORA", "LASERJET": "IMPRESORA", "DESKJET": "IMPRESORA", "ECOTANK": "IMPRESORA",
            "LAPTOP": "LAPTOP", "NOTEBOOK": "LAPTOP", "THINKPAD": "LAPTOP", "DESKTOP": "COMPUTADORA", "COMPUTADORA": "COMPUTADORA",
            "OPTIPLEX": "COMPUTADORA", "CPU": "CPU", "UPS": "UPS", "REGULADOR": "REGULADOR", "ROUTER": "ROUTER", "SWITCH": "SWITCH",
            "RADIO": "RADIO", "TRANSCEPTOR": "RADIO", "TRANSCEIVER": "RADIO", "PROJECTOR": "PROYECTOR", "PROYECTOR": "PROYECTOR",
            "SCANNER": "ESCANER", "ESCANER": "ESCANER", "ESCÁNER": "ESCANER", "IP PHONE": "TELEFONO", "TELEFONO": "TELEFONO",
            "CAMERA": "CAMARA", "CAMARA": "CAMARA", "CÁMARA": "CAMARA",
        }
        for clave_equipo, valor_equipo in equipos_mapa.items():
            if re.search(rf"(?<![A-Z0-9]){re.escape(clave_equipo)}(?![A-Z0-9])", upper_all):
                resultado["equipo"] = valor_equipo
                break

        # Evita duplicar el mismo código en modelo y serie cuando la etiqueta usa
        # un único identificador ambiguo: se conserva el campo con etiqueta explícita.
        if resultado.get("modelo") and resultado.get("serie"):
            if resultado["modelo"] == resultado["serie"]:
                resultado.pop("serie", None)

        return resultado

    def abrir_modal_escanear_etiqueta(self):
        """Modal de Escanear Etiqueta con opciones Portapapeles y Seleccionar desde carpeta (sin cámara)."""
        p = self._obtener_paleta()
        modal = tk.Toplevel(self)
        modal.title("Escanear Etiqueta")
        modal.geometry("430x210")
        modal.transient(self)
        modal.grab_set()
        modal.configure(bg=p["bg_tarjeta"])

        marco = tk.Frame(modal, bg=p["bg_tarjeta"], padx=18, pady=16)
        marco.pack(fill="both", expand=True)

        tk.Label(
            marco,
            text="ESCANEAR ETIQUETA DEL APARATO",
            bg=p["bg_tarjeta"],
            fg=p["texto_claro"],
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w", pady=(0, 6))

        tk.Label(
            marco,
            text="Escanea etiquetas de distintos fabricantes. Modelo y serie son opcionales:",
            bg=p["bg_tarjeta"],
            fg=p["texto_suave"],
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(0, 14))

        def _elegir_portapapeles():
            clip_img = self._obtener_imagen_desde_portapapeles()
            if not clip_img:
                messagebox.showwarning(
                    "Portapapeles vacío",
                    "No se encontró ninguna imagen en el portapapeles. Copia una imagen primero o elige desde carpeta.",
                    parent=modal,
                )
                return
            modal.destroy()
            self._ejecutar_ocr_en_ruta(clip_img, es_temporal_portapapeles=True)

        def _elegir_carpeta():
            ruta = filedialog.askopenfilename(
                parent=modal,
                title="Seleccionar imagen de etiqueta desde carpeta",
                filetypes=[
                    ("Imágenes", "*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff"),
                    ("Todos los archivos", "*.*"),
                ],
            )
            if not ruta:
                return
            modal.destroy()
            self._ejecutar_ocr_en_ruta(ruta, es_temporal_portapapeles=False)

        fila_opc = tk.Frame(marco, bg=p["bg_tarjeta"])
        fila_opc.pack(fill="x", pady=(4, 10))

        tk.Button(
            fila_opc,
            text="Portapapeles",
            command=_elegir_portapapeles,
            bg=p["acento_btn"],
            fg=p["acento_texto"],
            activebackground=p["acento_hover"],
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=14,
            pady=8,
        ).pack(side="left", padx=(0, 10))

        tk.Button(
            fila_opc,
            text="Seleccionar desde carpeta",
            command=_elegir_carpeta,
            bg=p["bg_campo"],
            fg=p["texto_claro"],
            activebackground=p["baul_hover"],
            font=("Segoe UI", 9, "bold"),
            relief="solid",
            bd=1,
            padx=14,
            pady=8,
        ).pack(side="left")

        tk.Button(
            marco,
            text="Cancelar",
            command=modal.destroy,
            bg=p["btn_sec_bg"],
            fg=p["btn_sec_fg"],
            font=("Segoe UI", 8),
            relief="flat",
            padx=10,
            pady=4,
        ).pack(anchor="e", pady=(8, 0))

    def _ejecutar_ocr_en_ruta(self, ruta: str, es_temporal_portapapeles: bool = False):
        if not PIL_DISPONIBLE or not OCR_DISPONIBLE:
            messagebox.showwarning(
                "OCR no disponible",
                "Instala 'pillow' y 'pytesseract' y ten instalado Tesseract OCR para escanear etiquetas.\n"
                "No se modificaron ESTADO, COLOR ni OBS.",
            )
            return

        ruta_tess = self._resolver_ruta_tesseract()
        if not ruta_tess:
            messagebox.showerror(
                "Tesseract no encontrado",
                "No se encontró tesseract.exe en el equipo.\n"
                "Instala Tesseract OCR o agrégalo al PATH del sistema.\n"
                "No se modificaron ESTADO, COLOR ni OBS.",
            )
            return

        if getattr(self, "_ocr_en_proceso", False):
            messagebox.showinfo("OCR en curso", "Ya se está escaneando una etiqueta. Espera un momento.")
            return

        pytesseract.pytesseract.tesseract_cmd = ruta_tess
        idioma_ocr, idiomas_disponibles = self._obtener_idioma_ocr()
        if not idioma_ocr:
            if idiomas_disponibles:
                detalle_idiomas = ", ".join(idiomas_disponibles)
            else:
                detalle_idiomas = "No fue posible consultar los modelos instalados."
            messagebox.showerror(
                "Falta el idioma español de Tesseract",
                "El motor Tesseract está localizado, pero no tiene disponible el modelo español (spa).\n\n"
                "Instala spa.traineddata en la carpeta tessdata de Tesseract y vuelve a intentar.\n"
                f"Idiomas detectados: {detalle_idiomas}\n\n"
                "El escaneo se canceló sin modificar los datos del artículo.",
            )
            return

        if "eng" not in idiomas_disponibles:
            messagebox.showwarning(
                "OCR en español",
                "El modelo inglés (eng) no está instalado. Se continuará usando español (spa).\n"
                "Puedes agregar eng.traineddata para mejorar la lectura de marcas y modelos.",
            )

        self._ocr_en_proceso = True
        self.configure(cursor="watch")

        cola_res: queue.Queue = queue.Queue()

        def _worker_ocr():
            try:
                variantes = self._preprocesar_imagen_ocr(ruta)
                lecturas: list[str] = []
                extraidos_parciales: dict[str, str] = {}
                # La etiqueta suele mezclar español (campos) e inglés (marcas/modelos).
                # Se usa spa+eng cuando ambos modelos están instalados; de lo contrario spa.
                tessdata = self._resolver_ruta_tessdata()
                config_tessdata = f'--tessdata-dir "{tessdata}" ' if tessdata else ""
                config_base = f"{config_tessdata}--oem 3 -l {idioma_ocr}"
                tareas = [
                    (variantes[0], f"{config_base} --psm 6"),   # Placa completa / bloques
                    (variantes[1], f"{config_base} --psm 6"),   # Texto binarizado
                    (variantes[2], f"{config_base} --psm 11"),  # Etiquetas dispersas
                    (variantes[3], f"{config_base} --psm 5"),   # Texto claro sobre fondo oscuro
                    (variantes[4], f"{config_base} --psm 3"),   # Diseño mixto / segmentación automática
                ]
                candidatos_por_campo: dict[str, dict[str, int]] = {}
                for img_var, cfg in tareas:
                    try:
                        out = pytesseract.image_to_string(img_var, config=cfg, timeout=12)
                        if out and out.strip():
                            txt = out.strip()
                            lecturas.append(txt)
                            parcial = self._extraer_campos_etiqueta_ocr(txt)
                            for k, v in parcial.items():
                                if not v:
                                    continue
                                normalizado = re.sub(r"\s+", " ", str(v)).strip().upper()
                                votos = candidatos_por_campo.setdefault(k, {})
                                votos[normalizado] = votos.get(normalizado, 0) + 1
                    except Exception:
                        continue
                # Se elige el valor que coincide entre más variantes de OCR; si hay
                # empate, se prefiere el candidato más informativo, no uno aleatorio.
                for campo, votos in candidatos_por_campo.items():
                    elegido = max(votos, key=lambda v: (votos[v], len(v), bool(re.search(r"[A-Z]", v) and re.search(r"\d", v))))
                    extraidos_parciales[campo] = elegido
                cola_res.put(("ok", (lecturas, extraidos_parciales)))
            except Exception as exc:
                cola_res.put(("error", str(exc)))
            finally:
                if es_temporal_portapapeles and os.path.isfile(ruta):
                    try:
                        carpeta_esc = os.path.join(CARPETA_DICTAMENES, "fotos_escaneo")
                        os.makedirs(carpeta_esc, exist_ok=True)
                        guardada_esc = os.path.join(
                            carpeta_esc, f"escaneo_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                        )
                        Image.open(ruta).save(guardada_esc, format="PNG")
                        self._ultima_imagen_escaneo = guardada_esc
                        os.remove(ruta)
                    except OSError:
                        pass
                elif ruta and os.path.isfile(ruta):
                    self._ultima_imagen_escaneo = ruta

        def _poll_ocr():
            try:
                estado, payload = cola_res.get_nowait()
            except queue.Empty:
                self.after(60, _poll_ocr)
                return

            self._ocr_en_proceso = False
            self.configure(cursor="")

            if estado == "error":
                messagebox.showerror(
                    "Error al escanear",
                    f"No se pudo leer la imagen:\n{payload}\n\nNo se modificaron ESTADO, COLOR ni OBS.",
                )
                return

            lecturas, extraidos = payload
            if not lecturas:
                messagebox.showinfo(
                    "Sin texto detectado",
                    "No se detectó texto legible en la imagen.\n"
                    "Consejo para grabados sin pegatina (cafeteras/plástico): ilumina de lado para dar sombra a las letras.\n"
                    "No se modificaron ESTADO, COLOR ni OBS.",
                )
                return

            for txt_leido in sorted(lecturas, key=len, reverse=True):
                parcial = self._extraer_campos_etiqueta_ocr(txt_leido)
                for k, v in parcial.items():
                    if k not in extraidos and v:
                        extraidos[k] = v

            if not extraidos:
                messagebox.showinfo(
                    "Sin campos identificados",
                    "Se leyó texto, pero no se pudo asociar con seguridad a equipo, marca, modelo, serie o inventario.\n"
                    "No se modificaron ESTADO, COLOR ni OBS.",
                )
                return

            def _set_entry(ent: tk.Entry, val: str | None):
                if val:
                    ent.delete(0, "end")
                    ent.insert(0, val.strip().upper())

            _set_entry(self.ent_equipo, extraidos.get("equipo"))
            _set_entry(self.ent_marca, extraidos.get("marca"))
            _set_entry(self.ent_modelo, extraidos.get("modelo"))
            _set_entry(self.ent_serie, extraidos.get("serie"))
            _set_entry(self.ent_siafi, extraidos.get("siafi_inv"))

            campos_detectados = ", ".join(k.upper() for k in extraidos.keys())
            messagebox.showinfo(
                "Etiqueta escaneada",
                f"Campos detectados y rellenados: {campos_detectados}.\n"
                "ESTADO, COLOR y OBS. se mantuvieron sin cambios.",
            )

        threading.Thread(target=_worker_ocr, daemon=True).start()
        self.after(60, _poll_ocr)

    def escanear_etiqueta_imagen(self):
        self.abrir_modal_escanear_etiqueta()

    _PIEZAS_POR_EQUIPO = {
        "CAFETERA": ["jarra de vidrio", "resistencia de calentamiento", "porta filtro", "interruptor de encendido"],
        "LICUADORA": ["vaso y cuchilla", "acoplamiento del motor", "interruptor de velocidades", "base del vaso"],
        "MICROONDAS": ["magnetrón", "plato giratorio con aro", "transformador de alto voltaje", "panel de control"],
        "REFRIGERADORA": ["compresor", "termostato", "burlete de la puerta", "ventilador interno"],
        "CONGELADOR": ["compresor", "termostato", "tapa con sello", "sensor de temperatura"],
        "TOSTADORA": ["resistencia calefactora", "palanca de carga", "termostato"],
        "DISPENSADOR DE AGUA": ["tanque de agua fría", "termostato", "llave dispensadora"],
        "AIRE ACONDICIONADO": ["compresor", "tarjeta electrónica", "ventilador de turbina", "control o sensor"],
        "VENTILADOR": ["motor del ventilador", "aspa o rejilla", "selector de velocidades", "capacitor de arranque"],
        "TELEVISOR": ["pantalla", "tarjeta principal", "fuente de poder", "retroiluminación"],
        "MONITOR": ["panel de pantalla", "fuente interna", "tarjeta de video"],
        "IMPRESORA": ["cabezal de impresión", "rodillo fusor", "bandeja o mecanismo de arrastre", "fuente de poder"],
        "LAPTOP": ["pantalla", "batería interna", "teclado", "cargador o conector de carga"],
        "COMPUTADORA": ["fuente de poder", "disco de almacenamiento", "memoria o tarjeta madre"],
        "CPU": ["fuente de poder", "tarjeta madre", "ventilador del procesador"],
        "UPS": ["batería interna", "tarjeta de respaldo", "transformador interno"],
        "REGULADOR": ["transformador de voltaje", "relé de regulación", "tomas de salida"],
        "ROUTER": ["fuente de corriente", "antenas", "puerto de red"],
        "SWITCH": ["fuente interna", "puertos de red", "ventilador interno"],
        "RADIO": ["batería", "antena", "perilla o botón de control"],
        "PROYECTOR": ["lámpara de proyección", "lente o bloque óptico", "fuente de poder"],
        "ESCANER": ["lámpara o sensor de lectura", "rodillo de alimentación", "fuente de poder"],
        "TELEFONO": ["auricular o bocina", "teclado", "cable o base de conexión"],
        "CAMARA": ["lente", "batería", "pantalla trasera"],
    }

    @classmethod
    def _pieza_faltante_para_equipo(cls, equipo: str) -> str | None:
        eq_up = (equipo or "").strip().upper()
        if eq_up in cls._PIEZAS_POR_EQUIPO:
            return random.choice(cls._PIEZAS_POR_EQUIPO[eq_up])
        for clave_eq, lista_piezas in cls._PIEZAS_POR_EQUIPO.items():
            if clave_eq in eq_up or eq_up in clave_eq:
                return random.choice(lista_piezas)
        return None

    @classmethod
    def generar_observacion_descargo(
        cls,
        equipo: str,
        marca: str,
        modelo: str,
        estado: str,
        recientes: list[str] | None = None,
        longitud: str = "Corta",
        modo_contraste: str = "Normal",
        tono: str = "Directo / Operativo",
    ) -> str:
        """Genera observaciones individuales, variadas y coherentes con el estado real seleccionado."""
        estado_n = (estado or "Irreparable").strip().capitalize()
        if estado_n not in OPCIONES_ESTADO:
            estado_n = "Irreparable"
        long_n = (longitud or "Corta").strip().capitalize()
        if long_n not in OPCIONES_LONGITUD_OBS:
            long_n = "Media"
        tono_n = (tono or "Directo / Operativo").strip()

        equipo_txt = " ".join(str(equipo or "").split()) or "bien institucional"
        marca_txt = " ".join(str(marca or "").split())
        modelo_txt = " ".join(str(modelo or "").split())
        ident = equipo_txt
        if marca_txt and marca_txt.upper() not in ("N/A", "S/M", "SIN MARCA"):
            ident += f" marca {marca_txt}"
        if modelo_txt and modelo_txt.upper() not in ("N/A", "S/M", "NO TIENE"):
            ident += f", modelo {modelo_txt}"

        aperturas_por_tono = {
            "Directo / Operativo": [
                f"Se revisa la condición registrada del {ident}.",
                f"En relación con el {ident}, se deja constancia de la condición consignada en el expediente.",
                f"Para el control del {ident}, se documenta la siguiente valoración.",
                f"La revisión del {ident} se resume de acuerdo con el estado reportado.",
                f"Respecto al {ident}, se registra su situación actual para orientar las acciones correspondientes.",
            ],
            "Técnico Formal": [
                f"En atención a la evaluación del {ident}, se emite la presente observación técnica.",
                f"Conforme a la condición registrada para el {ident}, se documenta la valoración que sigue.",
                f"Como resultado de la revisión consignada del {ident}, se establece la siguiente observación.",
                f"Para efectos del expediente técnico del {ident}, se deja constancia de su condición.",
                f"La presente anotación técnica corresponde al estado informado para el {ident}.",
            ],
            "Administrativo / Descargo": [
                f"Para fines de control patrimonial, se registra la condición del {ident}.",
                f"En el expediente administrativo del {ident}, se hace constar el estado reportado.",
                f"Con relación al inventario institucional, se documenta la situación del {ident}.",
                f"A efectos de determinar la acción administrativa, se deja constancia del estado del {ident}.",
                f"Se incorpora al registro del {ident} la siguiente observación para su trámite correspondiente.",
            ],
            "Detallado / Preventivo": [
                f"Desde el enfoque de conservación y continuidad operativa, se analiza la condición informada del {ident}.",
                f"La revisión preventiva del {ident} requiere dejar documentado el estado y las medidas de seguimiento.",
                f"Para reducir el riesgo de deterioro adicional, se registra la condición actual del {ident}.",
                f"La condición reportada del {ident} debe considerarse para planificar su mantenimiento y uso seguro.",
                f"Con el propósito de preservar la confiabilidad del inventario, se detalla la situación del {ident}.",
            ],
        }
        tono_key = tono_n if tono_n in aperturas_por_tono else "Directo / Operativo"

        condicion = {
            "Bien": [
                "El bien se encuentra registrado en buen estado general y se considera apto para continuar en servicio, sujeto a las verificaciones rutinarias.",
                "La clasificación consignada es favorable; no se reportan daños específicos que justifiquen una intervención correctiva inmediata.",
                "Se registra una condición satisfactoria para su uso institucional. Corresponde mantener las labores ordinarias de limpieza y conservación.",
                "El estado informado permite conservarlo en el inventario activo, manteniendo la supervisión y el mantenimiento preventivo programado.",
                "No se describen anomalías puntuales en la información disponible; la continuidad de uso queda sujeta a que la inspección física confirme esta condición.",
                "La condición reportada no evidencia, por sí sola, necesidad de baja o descargo. Se recomienda conservar el control periódico del bien.",
                "El aparato mantiene una clasificación favorable dentro del expediente; debe protegerse de humedad, golpes, conexiones inadecuadas y uso fuera de especificación.",
            ],
            "Intermedio": [
                "El bien presenta una condición intermedia que permite considerar su recuperación mediante mantenimiento o intervención correctiva puntual.",
                "Se registra desgaste o funcionamiento parcial, por lo que conviene identificar el elemento comprometido y establecer el alcance de la reparación.",
                "La condición actual requiere seguimiento; no debe declararse irreparable sin documentar previamente las causas y la viabilidad de recuperación.",
                "El aparato conserva utilidad potencial, aunque su desempeño debe verificarse después de corregir las deficiencias identificadas.",
                "Se recomienda priorizar la atención de las anomalías reportadas para evitar que evolucionen hacia daños de mayor alcance.",
                "La clasificación intermedia permite plantear una acción correctiva y una nueva evaluación antes de decidir su permanencia definitiva en servicio.",
                "La información disponible aconseja limitar el uso cuando la falla afecte una función importante, hasta completar la revisión técnica.",
            ],
            "Malo": [
                "El bien presenta una condición desfavorable que limita su confiabilidad y requiere diagnóstico para determinar si la reparación resulta conveniente.",
                "Se registra deterioro importante; la continuidad de uso debe evaluarse considerando seguridad, desempeño y costo de recuperación.",
                "La clasificación mala exige documentar los daños concretos y solicitar una valoración técnica y económica antes de decidir su destino.",
                "El aparato no debe asignarse a tareas críticas mientras no se compruebe que puede operar de forma segura y estable.",
                "La reparación queda condicionada a la disponibilidad de componentes, la magnitud de la falla y la vida útil que pueda recuperarse.",
                "Se recomienda mantenerlo bajo resguardo si la condición reportada compromete su funcionamiento o puede ocasionar daños adicionales.",
                "El estado informado amerita una decisión sustentada entre reparación, reasignación limitada o trámite de descargo, según los resultados comprobados.",
            ],
            "Irreparable": [
                "El bien se encuentra clasificado como irreparable; conforme a esa determinación, no se recomienda reincorporarlo al servicio.",
                "Se consigna una condición de irreparabilidad y corresponde respaldar el criterio con los hallazgos, antecedentes y evaluación de repuestos.",
                "La recuperación se considera no viable según el estado registrado; procede documentar el fundamento técnico para el trámite de descargo.",
                "El aparato debe permanecer fuera de servicio y debidamente identificado mientras se completa la gestión administrativa correspondiente.",
                "La clasificación informada orienta a su retiro del inventario operativo, previa validación de los responsables y de la documentación de respaldo.",
                "No se recomienda destinar recursos a una reparación sin una nueva evaluación formal que modifique la conclusión de irreparabilidad.",
                "El estado consignado requiere integrar evidencia de identificación, condición física y motivos técnicos que sustentan la propuesta de baja.",
            ],
        }[estado_n]

        analisis = {
            "Bien": [
                "La medida principal es conservar sus condiciones de operación mediante mantenimiento preventivo y registro de próximas revisiones.",
                "No corresponde proponer sustitución de piezas sin un hallazgo documentado que demuestre su necesidad.",
                "La permanencia en servicio debe acompañarse de uso adecuado, limpieza y reporte oportuno de cualquier cambio en su desempeño.",
            ],
            "Intermedio": [
                "La intervención debe identificar la causa de la anomalía, el componente afectado y los recursos requeridos para corregirla.",
                "La conveniencia de reparar debe establecerse comparando costo, disponibilidad de repuestos, tiempo fuera de servicio y utilidad esperada.",
                "Una vez atendido, el equipo debe someterse a una nueva comprobación y actualizar su estado en el inventario.",
                "La falla debe describirse con precisión en el expediente, evitando atribuir daños que no hayan sido comprobados.",
            ],
            "Malo": [
                "Es necesario obtener un diagnóstico y una cotización desglosada para comparar el costo de recuperación con el valor y utilidad del bien.",
                "La unidad técnica debe precisar si el deterioro afecta componentes esenciales o si existe una alternativa de reparación segura.",
                "La decisión administrativa debe sustentarse con evidencia y no únicamente con la antigüedad o apariencia externa del aparato.",
                "Mientras no exista una conclusión técnica, conviene mantener controlado el uso y la ubicación del equipo.",
            ],
            "Irreparable": [
                "La propuesta de descargo debe acompañarse de identificación patrimonial, fotografías, diagnóstico y justificación de la falta de viabilidad.",
                "Corresponde verificar que no exista una alternativa razonable de reparación o reutilización antes de completar la baja.",
                "El bien debe mantenerse identificado y resguardado hasta que la autoridad competente apruebe su disposición final.",
                "La actualización del inventario debe efectuarse después de completar las autorizaciones y conservar el soporte documental.",
            ],
        }[estado_n]

        recomendaciones = {
            "Bien": [
                "Se recomienda mantenerlo en servicio y aplicar inspecciones periódicas conforme al plan institucional.",
                "Se recomienda conservarlo en condiciones adecuadas de almacenamiento y registrar las revisiones preventivas.",
                "Se recomienda continuar con su uso ordinario, reportando cualquier anomalía que se presente.",
                "Se recomienda verificar periódicamente conexiones, accesorios, limpieza y condiciones generales de funcionamiento.",
            ],
            "Intermedio": [
                "Se recomienda programar mantenimiento correctivo y verificar el funcionamiento antes de devolverlo a tareas habituales.",
                "Se recomienda solicitar diagnóstico, cotizar los componentes necesarios y registrar el resultado de la intervención.",
                "Se recomienda dar seguimiento al bien y actualizar su clasificación una vez corregida la deficiencia.",
                "Se recomienda limitar el uso cuando la anomalía comprometa una función esencial y reevaluar después de la reparación.",
            ],
            "Malo": [
                "Se recomienda suspender su asignación a tareas críticas hasta contar con valoración técnica y económica.",
                "Se recomienda solicitar presupuesto y comparar la reparación con el costo de reposición antes de tomar una decisión.",
                "Se recomienda mantenerlo en resguardo y documentar si procede reparación, reasignación o descargo.",
                "Se recomienda emitir una determinación formal con respaldo fotográfico y diagnóstico del componente afectado.",
            ],
            "Irreparable": [
                "Se recomienda tramitar el descargo y la baja de inventario conforme al procedimiento institucional vigente.",
                "Se recomienda retirarlo del servicio activo, identificarlo como fuera de uso y resguardarlo hasta la resolución administrativa.",
                "Se recomienda integrar los anexos técnicos y patrimoniales necesarios para respaldar la disposición final.",
                "Se recomienda actualizar el expediente y el registro de bienes una vez aprobada la baja correspondiente.",
            ],
        }[estado_n]

        cierres_por_tono = {
            "Directo / Operativo": [
                "La acción indicada deberá quedar registrada en el expediente del bien.",
                "La decisión final debe anotarse en el control de inventario.",
                "Registrar el resultado de la gestión y conservar el respaldo correspondiente.",
            ],
            "Técnico Formal": [
                "La determinación definitiva deberá sustentarse mediante el informe técnico y sus anexos probatorios.",
                "La unidad responsable deberá validar los resultados y dejar constancia documental de la actuación.",
                "La presente observación deberá cotejarse con la inspección y el soporte técnico correspondiente.",
            ],
            "Administrativo / Descargo": [
                "La gestión deberá reflejarse en el expediente patrimonial y en los controles administrativos aplicables.",
                "Conservar la documentación de respaldo para las etapas de revisión y autorización.",
                "Actualizar los registros institucionales cuando exista resolución de la unidad competente.",
            ],
            "Detallado / Preventivo": [
                "Se deberá verificar el cumplimiento de la medida y dejar programada la siguiente revisión del bien.",
                "Registrar las acciones realizadas y comprobar que la condición del aparato no genere riesgos adicionales.",
                "Mantener seguimiento hasta confirmar la condición final y actualizar su historial técnico.",
            ],
        }
        cierre = random.choice(cierres_por_tono.get(tono_key, cierres_por_tono["Directo / Operativo"]))

        partes = [random.choice(aperturas_por_tono[tono_key]), random.choice(condicion)]
        if long_n in ("Media", "Larga", "Extensa"):
            partes.append(random.choice(analisis))
        if long_n in ("Larga", "Extensa"):
            partes.append(random.choice([
                "La identificación del bien y los antecedentes disponibles deben mantenerse vinculados a esta observación para facilitar su trazabilidad.",
                "Toda reparación, traslado o decisión posterior deberá registrarse sin sustituir los antecedentes de evaluación que ya constan en el historial.",
                "Cuando existan fotografías, cotizaciones u órdenes de trabajo, deberán agregarse al expediente como respaldo de la condición descrita.",
                "La descripción final debe corresponder a lo observado físicamente y evitar conclusiones que no estén apoyadas por evidencia.",
            ]))
        if long_n in ("Extensa", "Muy extensa"):
            partes.append(random.choice([
                "Para una decisión completa, considerar la disponibilidad de repuestos, el tiempo de intervención, la seguridad de operación y la utilidad institucional que se recuperaría.",
                "Es conveniente registrar fecha, responsable de la inspección, ubicación, accesorios revisados y cualquier limitación encontrada durante la evaluación.",
                "Si la condición cambia después de una reparación o nueva revisión, generar una actualización fechada y conservar esta versión en el historial individual.",
            ]))
        if long_n == "Muy extensa":
            partes.append(random.choice([
                "Como medida de trazabilidad, incorporar la fecha de la próxima revisión, el responsable designado y el resultado de cualquier intervención posterior.",
                "La decisión deberá mantener correspondencia con las fotografías, informes, cotizaciones y registros patrimoniales que formen parte del expediente.",
                "Si se determina una reparación, registrar el componente intervenido, el repuesto utilizado, su procedencia y la prueba funcional efectuada al finalizar.",
                "Si se determina el descargo, conservar la autorización, el acta correspondiente y la actualización del inventario como respaldo de la disposición final.",
            ]))
        partes.extend([random.choice(recomendaciones), cierre])
        texto = " ".join(" ".join(partes).split())

        # La variedad se obtiene cambiando los bancos de apertura, condición,
        # análisis, seguimiento y cierre, conservando siempre el orden lógico.
        evitar = set(recientes or [])
        if texto in evitar:
            cierres_alternativos = [c for c in cierres_por_tono.get(tono_key, []) if c not in texto]
            if cierres_alternativos:
                texto = texto.rsplit(" ", 1)[0] + " " + random.choice(cierres_alternativos)
        return texto

    def _contraste_actual_desde_interfaz(self) -> str:
        pal_nombre = self.paleta_actual_var.get() if hasattr(self, "paleta_actual_var") else ""
        if "Ámbar" in pal_nombre or "Ambar" in pal_nombre:
            return "Alto contraste"
        if "Dorado" in pal_nombre or "Blanco" in pal_nombre:
            return "Claro / dorado"
        return "Normal"

    def generar_observacion_en_captura(self):
        equipo = self.ent_equipo.get().strip()
        marca = self.ent_marca.get().strip()
        modelo = self.ent_modelo.get().strip()
        estado = self.estado_actual.get().strip() or "Irreparable"
        tono = self.tono_obs_var.get() if hasattr(self, "tono_obs_var") else "Directo / Operativo"
        longitud = self.longitud_obs_var.get() if hasattr(self, "longitud_obs_var") else "Corta"
        contraste = self._contraste_actual_desde_interfaz()

        if not hasattr(self, "_obs_recientes"):
            self._obs_recientes = []

        texto_actual = " ".join(self.ent_obs.get("1.0", "end").split())
        ultimo_borrador = self._obs_generadas_captura[-1].get("texto", "") if self._obs_generadas_captura else ""
        if texto_actual and texto_actual != ultimo_borrador:
            self._obs_generadas_captura.append({
                "id": uuid.uuid4().hex,
                "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "origen": "Texto previo o edición manual en captura",
                "tono": tono,
                "longitud": longitud,
                "texto": texto_actual,
            })

        texto_obs = self.generar_observacion_descargo(
            equipo,
            marca,
            modelo,
            estado,
            recientes=self._obs_recientes,
            longitud=longitud,
            modo_contraste=contraste,
            tono=tono,
        )
        self._obs_recientes.append(texto_obs)
        if len(self._obs_recientes) > 12:
            self._obs_recientes.pop(0)
        self._obs_generadas_captura.append({
            "id": uuid.uuid4().hex,
            "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "origen": "Generación en captura",
            "tono": tono,
            "longitud": longitud,
            "texto": texto_obs,
        })

        self.ent_obs.delete("1.0", "end")
        self.ent_obs.insert("1.0", texto_obs)

    # ------------------------------------------------------------------
    # Generador de dictamen técnico por aparato (individual)
    # ------------------------------------------------------------------
    def _buscar_aparato_en_catalogo(self, clave: str) -> dict | None:
        for art in getattr(self, "_catalogo_aparatos_cache", []):
            if clave_aparato(art) == clave:
                return art
        return None

    def generar_dictamen_en_captura_aparato(self):
        if not self.clave_aparato_activa:
            messagebox.showwarning("Sin aparato", "Selecciona un aparato en la lista izquierda primero.")
            return
        art = self._buscar_aparato_en_catalogo(self.clave_aparato_activa)
        if art is None:
            return

        if not hasattr(self, "_dict_recientes"):
            self._dict_recientes = []

        res = GeneradorDictamenTecnico.generar(
            art.get("equipo", ""),
            art.get("marca", ""),
            art.get("modelo", ""),
            art.get("serie", ""),
            art.get("estado", "Irreparable"),
            tono=self.tono_dict_var.get(),
            longitud=self.longitud_dict_var.get(),
            recientes=self._dict_recientes,
            observaciones_registradas=art.get("observaciones", ""),
        )
        self._dict_recientes.append(res["dictamen_tecnico"])
        if len(self._dict_recientes) > 12:
            self._dict_recientes.pop(0)

        # Cada generación queda archivada por aparato inmediatamente; también se puede deshacer.
        self._registrar_estado_deshacer(f"Generar dictamen ({art.get('equipo', '')})")
        art_actual = dict(art)
        self._registrar_version_dictamen(
            art_actual, res["dictamen_tecnico"], res["fallas_observadas"], res["repuestos_sugeridos"],
            origen="Generación automática", tono=self.tono_dict_var.get(), longitud=self.longitud_dict_var.get(),
        )
        self.txt_dictamen_ap.delete("1.0", "end")
        self.txt_dictamen_ap.insert("1.0", res["dictamen_tecnico"])
        # Una generación completa llena su propia ficha, sin mezclarla con OBS del expediente.
        self.txt_fallas_ap.delete("1.0", "end")
        self.txt_fallas_ap.insert("1.0", res["fallas_observadas"])
        self.ent_repuestos_ap.delete("1.0", "end")
        self.ent_repuestos_ap.insert("1.0", res["repuestos_sugeridos"])
        registro = self.dictamenes_por_aparato.get(self.clave_aparato_activa, {})
        n_versiones = len(registro.get("historial_generaciones", []))
        self.lbl_indicador_aparato.configure(text=f"GENERADO · {n_versiones} versión(es) conservadas",
                                             style="GuardadoOk.TLabel")
        self.refrescar_panel_aparatos()

    # ------------------------------------------------------------------
    # Generación EN MASA
    # ------------------------------------------------------------------
    def seleccionar_todos_aparatos(self):
        hijos = self.tree_aparatos_dict.get_children()
        if hijos:
            self.tree_aparatos_dict.focus_set()
            self.tree_aparatos_dict.selection_set(hijos)

    def _aparatos_seleccionados_tab2(self) -> list[dict]:
        catalogo = getattr(self, "_catalogo_aparatos_cache", [])
        resultado = []
        for iid in self.tree_aparatos_dict.selection():
            try:
                idx = int(iid)
            except ValueError:
                continue
            if 0 <= idx < len(catalogo):
                resultado.append(catalogo[idx])
        return resultado

    def _al_clic_derecho_aparatos(self, event):
        iid = self.tree_aparatos_dict.identify_row(event.y)
        if iid and iid not in self.tree_aparatos_dict.selection():
            self.tree_aparatos_dict.selection_set(iid)
            self.tree_aparatos_dict.focus(iid)
        n = len(self.tree_aparatos_dict.selection())
        if n == 0:
            return "break"
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(
            label=f"Generar dictamen técnico ({n} aparato(s) seleccionado(s))",
            command=self.generar_dictamenes_masivo_desde_aparatos,
        )
        menu.add_command(
            label="Generar solo en los pendientes (sin dictamen guardado)",
            command=lambda: self.generar_dictamenes_masivo_desde_aparatos(True),
        )
        menu.add_separator()
        menu.add_command(label="Seleccionar todos", command=self.seleccionar_todos_aparatos)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def generar_observaciones_masivo(self):
        """Genera una versión individual por artículo y conserva las anteriores en su historial."""
        sel = self.tree_articulos.selection()
        if not sel:
            messagebox.showwarning("Sin selección", "Selecciona una o más filas de la tabla (Ctrl/Shift o arrastrando).")
            return
        indices = sorted({self.tree_articulos.index(i) for i in sel})
        indices = [i for i in indices if 0 <= i < len(self.articulos)]
        if not indices:
            return

        if not messagebox.askyesno(
            "Generar observaciones individuales",
            f"Se generará una observación nueva para {len(indices)} artículo(s).\n\n"
            "Las observaciones anteriores NO se eliminarán: quedarán guardadas en el historial individual "
            "de cada artículo.\n\n¿Continuar?",
        ):
            return

        tono = self.tono_obs_var.get() if hasattr(self, "tono_obs_var") else "Directo / Operativo"
        longitud = self.longitud_obs_var.get() if hasattr(self, "longitud_obs_var") else "Corta"
        contraste = self._contraste_actual_desde_interfaz()
        self._registrar_estado_deshacer(f"Generar observaciones individuales ({len(indices)} filas)")
        recientes = list(getattr(self, "_obs_recientes", []))
        for i in indices:
            art = self.articulos[i]
            texto = self.generar_observacion_descargo(
                art.get("equipo", ""), art.get("marca", ""), art.get("modelo", ""),
                art.get("estado", "Irreparable"), recientes=recientes[-40:],
                longitud=longitud, modo_contraste=contraste, tono=tono,
            )
            self._registrar_historial_observacion(
                art, texto, origen="Generación en selección", tono=tono, longitud=longitud,
                guardar=False, conservar_anterior=True,
            )
            art["observaciones"] = texto
            recientes.append(texto)
        self._obs_recientes = recientes[-12:]
        self._guardar_historial_observaciones()
        self._refrescar_tabla_articulos()
        self._reseleccionar_filas_tabla(indices)
        messagebox.showinfo(
            "Observaciones generadas",
            f"Se generaron {len(indices)} observación(es) independientes.\n"
            "Las versiones anteriores siguen disponibles en Historial Obs.",
        )

    def _reseleccionar_filas_tabla(self, indices: list[int]):
        hijos = self.tree_articulos.get_children()
        destino = [hijos[i] for i in indices if 0 <= i < len(hijos)]
        if destino:
            self.tree_articulos.selection_set(destino)
            self._actualizar_contador_articulos()

    def generar_dictamenes_masivo_desde_tabla(self):
        sel = self.tree_articulos.selection()
        if not sel:
            messagebox.showwarning("Sin selección", "Selecciona una o más filas de la tabla (Ctrl/Shift o arrastrando).")
            return
        indices = sorted({self.tree_articulos.index(i) for i in sel})
        indices = [i for i in indices if 0 <= i < len(self.articulos)]
        self._generar_dictamenes_masivo([self.articulos[i] for i in indices], indices_tabla=indices)

    def generar_dictamenes_masivo_desde_aparatos(self, solo_pendientes: bool = False):
        arts = self._aparatos_seleccionados_tab2()
        if not arts:
            messagebox.showwarning("Sin selección", "Selecciona uno o varios aparatos en la lista (Ctrl/Shift).")
            return
        self._generar_dictamenes_masivo(arts, solo_pendientes=solo_pendientes)

    def _generar_dictamenes_masivo(
        self,
        arts: list[dict],
        solo_pendientes: bool = False,
        indices_tabla: list[int] | None = None,
    ):
        """Genera un dictamen por aparato y archiva cada ejecución como una versión independiente."""
        unicos: dict[str, dict] = {}
        for art in arts:
            unicos.setdefault(clave_aparato(art), art)
        if not unicos:
            return

        existentes = [k for k in unicos if k in self.dictamenes_por_aparato]
        if existentes and not solo_pendientes:
            if not messagebox.askyesno(
                "Añadir nuevas versiones de dictamen",
                f"{len(existentes)} de los {len(unicos)} aparato(s) ya tienen historial.\n\n"
                "Se añadirá una nueva versión individual para cada aparato seleccionado. "
                "Las versiones anteriores se conservarán y las observaciones del expediente no se modificarán.\n\n"
                "¿Continuar?",
            ):
                return

        objetivos = [(k, a) for k, a in unicos.items()
                     if not (solo_pendientes and k in self.dictamenes_por_aparato)]
        if not objetivos:
            messagebox.showinfo("Nada por generar", "Todos los aparatos seleccionados ya tienen dictamen guardado.")
            return
        if not existentes and not messagebox.askyesno(
            "Generar dictámenes individuales",
            f"Se generará y guardará una versión individual para {len(objetivos)} aparato(s).\n\n¿Continuar?",
        ):
            return

        tono = self.tono_dict_var.get()
        longitud = self.longitud_dict_var.get()
        self._registrar_estado_deshacer(f"Generar dictámenes individuales ({len(objetivos)} aparatos)")
        recientes = list(getattr(self, "_dict_recientes", []))
        claves_generadas = []
        for k, art in objetivos:
            res = GeneradorDictamenTecnico.generar(
                art.get("equipo", ""), art.get("marca", ""), art.get("modelo", ""),
                art.get("serie", ""), art.get("estado", "Irreparable"),
                tono=tono, longitud=longitud, recientes=recientes[-60:],
                observaciones_registradas=art.get("observaciones", ""),
            )
            recientes.append(res["dictamen_tecnico"])
            self._registrar_version_dictamen(
                art, res["dictamen_tecnico"], res["fallas_observadas"], res["repuestos_sugeridos"],
                origen="Generación en selección", tono=tono, longitud=longitud, guardar=False,
            )
            claves_generadas.append(k)
        self._dict_recientes = recientes[-12:]
        self._guardar_dictamenes_aparato_disco()

        # Importante: no copiar el dictamen a art['observaciones']; son campos independientes.
        self._refrescar_tabla_articulos()
        if indices_tabla:
            self._reseleccionar_filas_tabla(indices_tabla)
        if hasattr(self, "tree_aparatos_dict"):
            iids = [
                str(pos) for pos, a in enumerate(getattr(self, "_catalogo_aparatos_cache", []))
                if clave_aparato(a) in set(claves_generadas)
            ]
            if iids and indices_tabla is None:
                self.tree_aparatos_dict.selection_set(iids)
        messagebox.showinfo(
            "Dictámenes generados",
            f"Se guardaron {len(objetivos)} dictamen(es) individuales.\n"
            "Las versiones anteriores se conservaron en el historial de cada aparato.",
        )

    def _editar_fila_por_indice(self, idx: int):
        if not (0 <= idx < len(self.articulos)):
            return
        art = self.articulos[idx]
        p = self._obtener_paleta()

        win = tk.Toplevel(self)
        win.title(f"Editar fila #{idx + 1} - {art.get('equipo', 'ARTÍCULO')}")
        win.geometry("640x430")
        win.transient(self)
        win.grab_set()
        win.configure(bg=p["bg_tarjeta"])

        marco = tk.Frame(win, bg=p["bg_tarjeta"], padx=16, pady=14)
        marco.pack(fill="both", expand=True)
        marco.columnconfigure(1, weight=1)

        tk.Label(
            marco,
            text=f"EDITAR ARTÍCULO FILA #{idx + 1}",
            bg=p["bg_tarjeta"],
            fg=p["texto_claro"],
            font=("Segoe UI", 11, "bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        entradas: dict[str, tk.Entry] = {}
        campos_form = [
            ("equipo", "EQUIPO:", art.get("equipo", "")),
            ("marca", "MARCA:", art.get("marca", "")),
            ("modelo", "MODELO:", art.get("modelo", "")),
            ("serie", "SERIE:", art.get("serie", "")),
            ("siafi_inv", "SIAFI / INV.:", art.get("siafi_inv", "")),
        ]

        fila_grid = 1
        for clave_f, etiqueta_f, val_ini in campos_form:
            tk.Label(
                marco,
                text=etiqueta_f,
                bg=p["bg_tarjeta"],
                fg=p["texto_claro"],
                font=("Segoe UI", 9, "bold"),
            ).grid(row=fila_grid, column=0, sticky="w", padx=(0, 8), pady=4)
            ent = tk.Entry(
                marco,
                font=("Segoe UI", 9),
                bg=p["bg_campo"],
                fg=p["texto_claro"],
                insertbackground=p["texto_claro"],
                relief="solid",
                bd=1,
            )
            ent.insert(0, val_ini)
            ent.grid(row=fila_grid, column=1, sticky="ew", ipady=3, pady=4)
            entradas[clave_f] = ent
            fila_grid += 1

        tk.Label(
            marco,
            text="COLOR:",
            bg=p["bg_tarjeta"],
            fg=p["texto_claro"],
            font=("Segoe UI", 9, "bold"),
        ).grid(row=fila_grid, column=0, sticky="w", padx=(0, 8), pady=4)
        var_color_ed = tk.StringVar(value=art.get("color", "NEGRO"))
        cmb_color = ttk.Combobox(
            marco,
            textvariable=var_color_ed,
            values=[n for n, _bg, _fg in OPCIONES_COLOR],
            state="readonly",
            font=("Segoe UI", 9),
        )
        cmb_color.grid(row=fila_grid, column=1, sticky="ew", pady=4)
        fila_grid += 1

        tk.Label(
            marco,
            text="ESTADO:",
            bg=p["bg_tarjeta"],
            fg=p["texto_claro"],
            font=("Segoe UI", 9, "bold"),
        ).grid(row=fila_grid, column=0, sticky="w", padx=(0, 8), pady=4)
        var_estado_ed = tk.StringVar(value=art.get("estado", "Irreparable"))
        cmb_estado = ttk.Combobox(
            marco,
            textvariable=var_estado_ed,
            values=OPCIONES_ESTADO,
            state="readonly",
            font=("Segoe UI", 9),
        )
        cmb_estado.grid(row=fila_grid, column=1, sticky="ew", pady=4)
        fila_grid += 1

        tk.Label(
            marco,
            text="OBSERVACIONES:",
            bg=p["bg_tarjeta"],
            fg=p["texto_claro"],
            font=("Segoe UI", 9, "bold"),
        ).grid(row=fila_grid, column=0, sticky="nw", padx=(0, 8), pady=4)

        marco_obs_ed = tk.Frame(marco, bg=p["bg_tarjeta"])
        marco_obs_ed.grid(row=fila_grid, column=1, sticky="ew", pady=4)
        marco_obs_ed.columnconfigure(0, weight=1)

        txt_obs_ed = tk.Text(
            marco_obs_ed,
            height=3,
            font=("Segoe UI", 9),
            bg=p["bg_campo"],
            fg=p["texto_claro"],
            insertbackground=p["texto_claro"],
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=self._pal_ext(p_ini)["borde_control"],
            highlightcolor=p_ini["baul_borde"],
            wrap="word",
        )
        txt_obs_ed.insert("1.0", art.get("observaciones", ""))
        txt_obs_ed.grid(row=0, column=0, sticky="ew")

        var_tono_ed = tk.StringVar(
            value=self.tono_obs_var.get() if hasattr(self, "tono_obs_var") else OPCIONES_TONO_OBS[0]
        )
        ttk.Combobox(
            marco_obs_ed,
            textvariable=var_tono_ed,
            values=OPCIONES_TONO_OBS,
            state="readonly",
            width=16,
            font=("Segoe UI", 8),
        ).grid(row=0, column=1, padx=(4, 0), sticky="n")

        var_long_ed = tk.StringVar(
            value=self.longitud_obs_var.get() if hasattr(self, "longitud_obs_var") else "Corta"
        )
        ttk.Combobox(
            marco_obs_ed,
            textvariable=var_long_ed,
            values=OPCIONES_LONGITUD_OBS,
            state="readonly",
            width=7,
            font=("Segoe UI", 8),
        ).grid(row=0, column=2, padx=(4, 0), sticky="n")

        historial_obs_modal = []

        def _generar_obs_modal_long():
            if not hasattr(self, "_obs_recientes"):
                self._obs_recientes = []
            gen_txt = self.generar_observacion_descargo(
                entradas["equipo"].get().strip(),
                entradas["marca"].get().strip(),
                entradas["modelo"].get().strip(),
                var_estado_ed.get().strip(),
                recientes=self._obs_recientes,
                longitud=var_long_ed.get(),
                modo_contraste=self._contraste_actual_desde_interfaz(),
                tono=var_tono_ed.get(),
            )
            self._obs_recientes.append(gen_txt)
            if len(self._obs_recientes) > 12:
                self._obs_recientes.pop(0)
            historial_obs_modal.append({
                "texto": gen_txt,
                "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "origen": "Generación en edición de artículo",
                "tono": var_tono_ed.get(),
                "longitud": var_long_ed.get(),
            })
            txt_obs_ed.delete("1.0", "end")
            txt_obs_ed.insert("1.0", gen_txt)

        tk.Button(
            marco_obs_ed,
            text="Generar",
            command=_generar_obs_modal_long,
            bg=p["acento_btn"],
            fg=p["acento_texto"],
            font=("Segoe UI", 8, "bold"),
            relief="flat",
            padx=8,
            pady=4,
        ).grid(row=0, column=3, padx=(4, 0), sticky="n")
        fila_grid += 1

        barra_btn = tk.Frame(marco, bg=p["bg_tarjeta"])
        barra_btn.grid(row=fila_grid, column=0, columnspan=2, sticky="e", pady=(10, 0))

        def _guardar_edicion():
            self._registrar_estado_deshacer(f"Editar fila #{idx + 1}")
            art_editado = self.articulos[idx]
            art_editado["equipo"] = entradas["equipo"].get().strip() or "ARTICULO"
            art_editado["marca"] = entradas["marca"].get().strip() or "N/A"
            art_editado["modelo"] = entradas["modelo"].get().strip() or "N/A"
            art_editado["serie"] = entradas["serie"].get().strip() or "S/N"
            art_editado["siafi_inv"] = entradas["siafi_inv"].get().strip() or "no tiene"
            art_editado["color"] = var_color_ed.get().strip() or "NEGRO"
            art_editado["estado"] = var_estado_ed.get().strip() or "Irreparable"
            observacion_final = " ".join(txt_obs_ed.get("1.0", "end").split())
            for gen in historial_obs_modal:
                self._registrar_historial_observacion(
                    art_editado, gen["texto"], origen=gen["origen"], tono=gen["tono"],
                    longitud=gen["longitud"], guardar=False, conservar_anterior=True,
                )
            if observacion_final and (not historial_obs_modal or observacion_final != historial_obs_modal[-1]["texto"]):
                self._registrar_historial_observacion(
                    art_editado, observacion_final, origen="Edición manual de observación",
                    guardar=False, conservar_anterior=not historial_obs_modal,
                )
            art_editado["observaciones"] = observacion_final
            if historial_obs_modal or observacion_final:
                self._guardar_historial_observaciones()
            self._refrescar_tabla_articulos()
            win.destroy()

        tk.Button(
            barra_btn,
            text="Guardar Cambios",
            command=_guardar_edicion,
            bg=p["acento_btn"],
            fg=p["acento_texto"],
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=12,
            pady=5,
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            barra_btn,
            text="Cancelar",
            command=win.destroy,
            bg=p["btn_sec_bg"],
            fg=p["btn_sec_fg"],
            font=("Segoe UI", 9),
            relief="flat",
            padx=10,
            pady=5,
        ).pack(side="left")

    def _al_presionar_clic_derecho_tabla(self, event):
        iid = self.tree_articulos.identify_row(event.y)
        if not iid:
            return
        if iid not in self.tree_articulos.selection():
            self.tree_articulos.selection_set(iid)
            self.tree_articulos.focus(iid)
            self._actualizar_contador_articulos()

        idx = self.tree_articulos.index(iid)
        menu_ctx = tk.Menu(self, tearoff=0)
        menu_ctx.add_command(label="Editar fila", command=lambda i=idx: self._editar_fila_por_indice(i))
        menu_ctx.add_command(label="Copiar fila(s)", command=self.copiar_fila_seleccionada)
        menu_ctx.add_command(label="Dictamen de este aparato", command=self.abrir_en_pestana_aparato)
        n_sel_ctx = len(self.tree_articulos.selection())
        menu_ctx.add_separator()
        menu_ctx.add_command(
            label=f"Generar observaciones ({n_sel_ctx} fila(s) seleccionada(s))",
            command=self.generar_observaciones_masivo,
        )
        menu_ctx.add_command(
            label=f"Generar dictamen técnico ({n_sel_ctx} fila(s) seleccionada(s))",
            command=self.generar_dictamenes_masivo_desde_tabla,
        )
        menu_ctx.add_separator()
        menu_ctx.add_command(label="Eliminar fila(s)", command=self.eliminar_fila_seleccionada)
        try:
            menu_ctx.tk_popup(event.x_root, event.y_root)
        finally:
            menu_ctx.grab_release()
        return "break"

    def _obtener_imagen_desde_portapapeles(self) -> str | None:
        if not PIL_DISPONIBLE:
            return None
        try:
            clip = ImageGrab.grabclipboard()
        except Exception:
            return None

        if clip is None:
            return None

        if isinstance(clip, list):
            for item in clip:
                if isinstance(item, str) and os.path.isfile(item):
                    ext = os.path.splitext(item)[1].lower()
                    if ext in (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"):
                        return item
            return None

        if isinstance(clip, Image.Image):
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
            tmp_path = tmp.name
            tmp.close()
            clip.save(tmp_path, format="PNG")
            return tmp_path

        return None

    def agregar_fila(self):
        equipo = self.ent_equipo.get().strip() or "ARTICULO"
        marca = self.ent_marca.get().strip() or "N/A"
        modelo = self.ent_modelo.get().strip() or "N/A"
        serie = self.ent_serie.get().strip() or "S/N"
        color = self.color_actual.get().strip() or "NEGRO"
        estado = self.estado_actual.get().strip() or "Irreparable"
        siafi_inv = self.ent_siafi.get().strip() or "no tiene"
        obs = " ".join(self.ent_obs.get("1.0", "end").split())

        try:
            cant = int(self.ent_cant.get().strip() or "1")
            if cant < 1 or cant > 2000:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Cantidad inválida", "Ingresa un número entero entre 1 y 2000.")
            return

        self._registrar_estado_deshacer(f"Agregar {cant} fila(s) ({equipo})")

        inicio = len(self.articulos) + 1
        nuevas = []
        for offset in range(cant):
            num = inicio + offset
            serie_val = f"{serie}-{num:03d}" if cant > 1 and serie != "S/N" else serie
            nuevas.append(
                {
                    "equipo": equipo,
                    "marca": marca,
                    "modelo": modelo,
                    "serie": serie_val,
                    "color": color,
                    "estado": estado,
                    "siafi_inv": siafi_inv,
                    "observaciones": obs,
                    "_id_registro": uuid.uuid4().hex,
                }
            )

        self.articulos.extend(nuevas)
        for articulo_nuevo in nuevas:
            # Cada artículo recibe su propio historial, aunque se agregue como parte de una cantidad.
            for gen in self._obs_generadas_captura:
                self._registrar_historial_observacion(
                    articulo_nuevo, gen.get("texto", ""), origen=gen.get("origen", "Generación en captura"),
                    tono=gen.get("tono", ""), longitud=gen.get("longitud", ""),
                    guardar=False, conservar_anterior=False,
                )
            if obs and (not self._obs_generadas_captura or obs != self._obs_generadas_captura[-1].get("texto", "")):
                self._registrar_historial_observacion(
                    articulo_nuevo, obs, origen="Observación final de captura", guardar=False,
                    conservar_anterior=False,
                )
        if nuevas and (self._obs_generadas_captura or obs):
            self._guardar_historial_observaciones()
        self._obs_generadas_captura.clear()
        self._refrescar_tabla_articulos()

        self.ent_equipo.delete(0, "end")
        self.ent_marca.delete(0, "end")
        self.ent_modelo.delete(0, "end")
        self.ent_serie.delete(0, "end")
        self.ent_siafi.delete(0, "end")
        self.ent_obs.delete("1.0", "end")
        self.ent_cant.delete(0, "end")
        self.ent_cant.insert(0, "1")
        self.ent_equipo.focus_set()

    def agregar_lote_100(self):
        self._registrar_estado_deshacer("Agregar lote de 100 artículos")
        marca = self.ent_marca.get().strip() or "GENÉRICA"
        modelo = self.ent_modelo.get().strip() or "MOD-2026"
        color = self.color_actual.get().strip() or "NEGRO"
        estado = self.estado_actual.get().strip() or "Irreparable"
        siafi = self.ent_siafi.get().strip() or "no tiene"
        obs = " ".join(self.ent_obs.get("1.0", "end").split()) or "Revisado en lote"
        base = len(self.articulos)

        for i in range(1, 101):
            n = base + i
            self.articulos.append(
                {
                    "equipo": f"EQUIPO #{n:03d}",
                    "marca": marca,
                    "modelo": modelo,
                    "serie": f"SN-{n:04d}",
                    "color": color,
                    "estado": estado,
                    "siafi_inv": siafi,
                    "observaciones": obs,
                    "_id_registro": uuid.uuid4().hex,
                }
            )
        self._refrescar_tabla_articulos()

    def copiar_fila_seleccionada(self):
        sel = self.tree_articulos.selection()
        if not sel:
            messagebox.showwarning("Sin selección", "Selecciona una o más filas para copiar.")
            return
        indices = sorted(self.tree_articulos.index(iid) for iid in sel)
        self._registrar_estado_deshacer(f"Copiar {len(indices)} fila(s)")
        for idx in indices:
            if 0 <= idx < len(self.articulos):
                copia = copy.deepcopy(self.articulos[idx])
                copia["_id_registro"] = uuid.uuid4().hex
                self.articulos.append(copia)
        self._refrescar_tabla_articulos()

    def eliminar_fila_seleccionada(self):
        sel = self.tree_articulos.selection()
        if not sel:
            return
        indices = sorted({self.tree_articulos.index(iid) for iid in sel}, reverse=True)
        self._registrar_estado_deshacer(f"Eliminar {len(indices)} fila(s)")
        for idx in indices:
            if 0 <= idx < len(self.articulos):
                self.articulos.pop(idx)
        self._refrescar_tabla_articulos()

    def limpiar_expediente(self):
        if self.articulos:
            self._registrar_estado_deshacer(f"Limpiar expediente ({len(self.articulos)} filas)")
        self.txt_justificacion.delete("1.0", "end")
        self.articulos.clear()
        self._obs_generadas_captura.clear()
        self.ruta_dictamen_actual = None
        self._refrescar_tabla_articulos()

    def cargar_dictamen_para_editar(self):
        reg = self._obtener_guardado_seleccionado()
        if not reg:
            return
        ruta = reg.get("ruta_archivo", "")
        if not ruta or not os.path.exists(ruta):
            messagebox.showerror("No encontrado", "No se encontró el archivo .TXT seleccionado.")
            return

        self._registrar_estado_deshacer(f"Cargar dictamen para editar ({reg.get('num_dictamen', '')})")

        mapa_campos = {
            "fecha": reg.get("fecha", FECHA_DEFAULT),
            "institucion": reg.get("institucion", INSTITUCION_DEFAULT),
            "ubicacion": reg.get("ubicacion", UBICACION_DEFAULT),
            "tecnico": reg.get("tecnico", TECNICO_DEFAULT),
            "encargado_bienes": reg.get("encargado_bienes", ENCARGADO_BIENES_DEFAULT),
            "gerente_admin": reg.get("gerente_admin", GERENTE_ADMIN_DEFAULT),
            "num_dictamen": reg.get("num_dictamen", "DT-CBT-001-2026"),
        }
        for clave, valor in mapa_campos.items():
            if clave in self.campos_generales:
                self.campos_generales[clave].delete(0, "end")
                self.campos_generales[clave].insert(0, valor)

        self.txt_justificacion.delete("1.0", "end")
        self.txt_justificacion.insert("1.0", reg.get("justificacion", ""))

        self.articulos = copy.deepcopy(reg.get("articulos", []))
        self.ruta_dictamen_actual = ruta
        self._refrescar_tabla_articulos()
        self.notebook_principal.select(0)
        messagebox.showinfo(
            "Dictamen Cargado para Edición",
            f"Se cargaron {len(self.articulos)} artículo(s) de:\n{os.path.basename(ruta)}\n\n"
            "Edita los datos o filas y presiona 'Crear' para guardar.",
        )

    def crear_dictamen(self):
        if not self.articulos:
            messagebox.showwarning("Sin artículos", "Agrega al menos un artículo antes de presionar Crear.")
            return

        justificacion = self.txt_justificacion.get("1.0", "end").strip()
        if not justificacion:
            justificacion = "Dictamen técnico por lote de artículos del expediente."

        datos = {
            "fecha": self.campos_generales["fecha"].get().strip() or FECHA_DEFAULT,
            "institucion": self.campos_generales["institucion"].get().strip() or INSTITUCION_DEFAULT,
            "ubicacion": self.campos_generales["ubicacion"].get().strip() or UBICACION_DEFAULT,
            "tecnico": self.campos_generales["tecnico"].get().strip() or TECNICO_DEFAULT,
            "encargado_bienes": self.campos_generales["encargado_bienes"].get().strip() or ENCARGADO_BIENES_DEFAULT,
            "gerente_admin": self.campos_generales["gerente_admin"].get().strip() or GERENTE_ADMIN_DEFAULT,
            "num_dictamen": self.campos_generales["num_dictamen"].get().strip() or "DT-CBT-S-N-2026",
            "justificacion": justificacion,
            "articulos": list(self.articulos),
        }

        carpeta_dictamenes = self._dir("dictamenes")
        carpeta_caja = self._dir("imagenes_caja")

        ruta_txt = None
        if self.ruta_dictamen_actual and os.path.exists(self.ruta_dictamen_actual):
            sobrescribir = messagebox.askyesno(
                "Actualizar Dictamen Existente",
                f"Estás editando:\n{os.path.basename(self.ruta_dictamen_actual)}\n\n"
                "¿Deseas sobrescribir este mismo archivo .TXT?\n"
                "(Elige 'No' para crear un archivo .TXT nuevo con fecha y hora actuales)",
            )
            if sobrescribir:
                ruta_txt = self.ruta_dictamen_actual

        if not ruta_txt:
            nombre_txt = generar_nombre_archivo(datos, ".txt")
            ruta_txt = os.path.join(carpeta_dictamenes, nombre_txt)

        self.ruta_dictamen_actual = ruta_txt
        with open(ruta_txt, "w", encoding="utf-8") as f:
            f.write(construir_ficha_texto(datos, ruta_txt, self.dictamenes_por_aparato))

        extra_msg = ""
        if PIL_DISPONIBLE:
            nombre_jpg = generar_nombre_archivo(datos, ".jpg")
            ruta_jpg = os.path.join(carpeta_caja, nombre_jpg)
            generar_imagen_etiqueta_caja(datos, ruta_jpg)
            extra_msg = f"\nImagen JPG blanca para caja:\n{ruta_jpg}"
        else:
            extra_msg = "\n(Instala 'pillow' para generar la imagen JPG automáticamente)"

        self.cargar_dictamenes_guardados()
        messagebox.showinfo(
            "Dictamen Creado",
            f"Dictamen guardado con {len(datos['articulos'])} artículo(s):\n{ruta_txt}{extra_msg}",
        )

    def cargar_dictamenes_guardados(self):
        carpeta_dictamenes = self._dir("dictamenes")
        archivos = [
            os.path.join(carpeta_dictamenes, f)
            for f in sorted(os.listdir(carpeta_dictamenes), reverse=True)
            if f.lower().endswith(".txt") and os.path.isfile(os.path.join(carpeta_dictamenes, f))
        ]
        self.dictamenes_guardados = [parsear_ficha_txt(r) for r in archivos]

        self.tree_guardados.delete(*self.tree_guardados.get_children())
        for idx, d in enumerate(self.dictamenes_guardados):
            self.tree_guardados.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    d["num_dictamen"],
                    d["fecha"],
                    len(d["articulos"]),
                    d["justificacion"],
                    d["tecnico"],
                ),
            )

    def _obtener_guardado_seleccionado(self) -> dict | None:
        sel = self.tree_guardados.selection()
        if not sel:
            messagebox.showwarning("Sin selección", "Selecciona un dictamen de la tabla inferior.")
            return None
        idx = int(sel[0])
        if 0 <= idx < len(self.dictamenes_guardados):
            return self.dictamenes_guardados[idx]
        return None

    def descargar_lista_jpg_seleccionada(self):
        if not PIL_DISPONIBLE:
            messagebox.showerror("Falta Pillow", "Ejecuta 'pip install pillow' en la terminal para exportar a JPG.")
            return

        reg = self._obtener_guardado_seleccionado()
        if not reg:
            return

        carpeta_caja = self._dir("imagenes_caja")
        nombre_jpg = generar_nombre_archivo(reg, ".jpg")
        ruta_jpg = os.path.join(carpeta_caja, nombre_jpg)
        generar_imagen_etiqueta_caja(reg, ruta_jpg)
        messagebox.showinfo("Imagen JPG Generada", f"Etiqueta JPG blanca lista para imprimir:\n\n{ruta_jpg}")

    def ver_ficha_seleccionada(self):
        reg = self._obtener_guardado_seleccionado()
        if not reg:
            return
        ruta = reg.get("ruta_archivo", "")
        if not ruta or not os.path.exists(ruta):
            messagebox.showerror("No encontrado", "No se encontró el archivo.")
            return

        with open(ruta, "r", encoding="utf-8") as f:
            texto = f.read()

        win = tk.Toplevel(self)
        win.title(os.path.basename(ruta))
        win.geometry("880x620")
        win.configure(bg="#0d1b33")
        txt = tk.Text(win, font=("Consolas", 9), bg="#081326", fg="#f0f9ff", wrap="none")
        txt.insert("1.0", texto)
        txt.configure(state="disabled")
        txt.pack(fill="both", expand=True, padx=10, pady=10)


if __name__ == "__main__":
    # Inicio limpio: no migra registros anteriores ni carga datos de demostración.
    # Los datos antiguos permanecen intactos en su carpeta anterior.
    app = AppExpedienteDictamenes()
    app.mainloop()
