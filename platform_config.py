"""
platform_config.py

Wearable platform selection (DATA_PLATFORM in .env: GARMIN or ZEPP) and the
platform-specific names used by the briefing prompt and the dashboard.
"""

import os

PLATFORMS = ("GARMIN", "ZEPP")
DEFAULT_PLATFORM = "GARMIN"

LABELS = {
    "GARMIN": {
        "name": "Garmin",
        "source": "Garmin Connect",
        "device": "relógio Garmin",
        "readiness": "Training Readiness",
        "hrvTitle": "VFC noturna (ms) e faixa de base pessoal",
        "battery": "Body Battery",
        "readinessCaption": "Valor da manhã (após acordar). Faixas Garmin: 1–24 Ruim · 25–49 Baixa · 50–74 Moderada · 75–94 Alta · 95–100 Ótima.",
        "batteryCaption": "Cada barra vai do menor ao maior valor do dia (escala Garmin 5–100).",
        "hrvCaption": "Faixa cinza: sua faixa \"equilibrada\" calculada pela Garmin. O status compara a média de 7 dias com essa faixa.",
        "promptCarga": "também a carga aguda e o status de treino da Garmin",
        "promptVfc": "VFC noturna, média de 7 dias, faixa de base e status da Garmin",
        "promptProntidao": "Training Readiness e Body Battery",
    },
    "ZEPP": {
        "name": "Zepp",
        "source": "app Zepp",
        "device": "dispositivo Amazfit",
        "readiness": "Readiness",
        "hrvTitle": "VFC noturna (ms) e média de 7 dias",
        "battery": "Charge",
        "readinessCaption": "Pontuação de Readiness do Zepp na manhã, calculada a partir da VFC, FC de repouso e sono da noite.",
        "batteryCaption": "Cada barra vai do menor ao maior valor do dia do Charge (bateria corporal do Zepp, 0–100).",
        "hrvCaption": "VFC da noite: média do RMSSD medido durante o sono. A média de 7 dias é calculada pelo FitCoach.",
        "promptCarga": "também a carga de treino semanal do Zepp e sua faixa ideal, quando disponíveis",
        "promptVfc": "VFC noturna (média do RMSSD durante o sono), média de 7 dias e linha de base do Zepp",
        "promptProntidao": "Readiness do Zepp e Charge (bateria corporal do Zepp)",
    },
}


def get_platform() -> str:
    """Platform chosen in .env (DATA_PLATFORM); defaults to GARMIN."""
    value = (os.getenv("DATA_PLATFORM") or DEFAULT_PLATFORM).strip().upper()
    if value not in PLATFORMS:
        raise SystemExit(f"DATA_PLATFORM inválido: {value!r}. Use um de: {', '.join(PLATFORMS)}.")
    return value


def platform_of(data: dict) -> str:
    """Platform recorded in a briefing data file (older files are Garmin)."""
    value = str((data.get("metadata") or {}).get("platform") or DEFAULT_PLATFORM).upper()
    return value if value in PLATFORMS else DEFAULT_PLATFORM


def labels_for(platform: str) -> dict:
    return LABELS.get(platform, LABELS[DEFAULT_PLATFORM])
