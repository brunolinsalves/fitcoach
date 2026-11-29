#!/usr/bin/env python3
"""
fetch_zepp.py

Comprehensive data collection script for Zepp Cloud API (Amazfit / Huami).
Reverse-engineered from official Zepp mobile app API endpoints.

Fetches ALL available metrics exposed by Zepp Cloud API:
  - Granular HRV RMSSD & SDNN time-series samples
  - Daily VFC (RMSSD) calculated per sleep session (reproducing Zepp app numbers: mean, min, max, exact count)
  - Heart Rate samples & resting HR
  - Training Load (SPORT_LOAD) & VO2 Max
  - Sleep sessions & band sync payloads
  - Readiness score & Daily Health summaries
  - Body Battery (Charge real_data) & Stress
  - SpO2 (Blood oxygen) & PAI Health Info
  - Respiratory Rate & Emotion & Lactate Threshold
  - Weight records & Workouts history (run, walking, ride, swimming)
  - User profile & Blood Pressure

Requires ZEPP_EMAIL and ZEPP_PASSWORD in .env (web-client login, does not log the phone out),
or ZEPP_APP_TOKEN and ZEPP_USER_ID set manually.
"""

import argparse
import base64
import json
import os
import sys
import uuid
import requests
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.parse import quote
from dotenv import load_dotenv

load_dotenv()

# Fuso horário local — Aracaju/SE, Brasil (GMT-3)
LOCAL_TZ = ZoneInfo("America/Maceio")

ZEPP_APP_TOKEN = os.getenv("ZEPP_APP_TOKEN")
ZEPP_USER_ID = os.getenv("ZEPP_USER_ID")
ZEPP_HOST = os.getenv("ZEPP_HOST", "api-mifit-us3.zepp.com")

HOME_ASSISTANT_TOKEN = os.getenv("HOME_ASSISTANT_TOKEN")
HOME_ASSISTANT_URL = os.getenv("HOME_ASSISTANT_URL")


def _parse_iso_timestamp(ts_str):
    """Parse an ISO-8601 timestamp string into a timezone-aware UTC datetime."""
    if not ts_str:
        return None
    ts_str = str(ts_str).replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(ts_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None


def extract_item_datetime(item: dict) -> datetime | None:
    """Extract UTC datetime from an API response item handling epoch ms, epoch s, or ISO str."""
    if not isinstance(item, dict):
        return None
    for k in ("time", "timestamp", "startTime", "start_time", "date", "createTime", "last_changed", "date_time"):
        raw = item.get(k)
        if raw is not None:
            if isinstance(raw, (int, float)):
                if raw > 1e11:  # ms
                    return datetime.fromtimestamp(raw / 1000.0, tz=timezone.utc)
                elif raw > 1e8:  # s
                    return datetime.fromtimestamp(raw, tz=timezone.utc)
            elif isinstance(raw, str):
                if raw.isdigit():
                    val = float(raw)
                    if val > 1e11:
                        return datetime.fromtimestamp(val / 1000.0, tz=timezone.utc)
                    elif val > 1e8:
                        return datetime.fromtimestamp(val, tz=timezone.utc)
                dt = _parse_iso_timestamp(raw)
                if dt:
                    return dt
    return None


def extract_numeric_value(val_raw, preferred_keys=("rmssd", "val", "value", "score", "hrv", "sdnn", "rate", "spo2", "stress", "data", "wtlSum", "currnetDayTrainLoad", "skinTempCalibrated")) -> float | None:
    """Extract float numeric value from scalar, string, dictionary, or nested dict."""
    if val_raw is None:
        return None
    if isinstance(val_raw, (int, float)):
        return float(val_raw)
    if isinstance(val_raw, str):
        try:
            return float(val_raw)
        except ValueError:
            pass
    if isinstance(val_raw, dict):
        for k in preferred_keys:
            if k in val_raw and val_raw[k] is not None:
                sub_v = extract_numeric_value(val_raw[k], preferred_keys)
                if sub_v is not None:
                    return sub_v
        for v in val_raw.values():
            if isinstance(v, (int, float)):
                return float(v)
            if isinstance(v, str):
                try:
                    return float(v)
                except ValueError:
                    pass
    return None


class ZeppAPIClient:
    """Comprehensive client for Zepp (Huami) Cloud API endpoints."""

    def __init__(self, apptoken: str, user_id: str, host: str = "api-mifit-us3.zepp.com"):
        self.apptoken = apptoken.strip() if apptoken else ""
        self.user_id = str(user_id).strip() if user_id else ""
        self.host = host.strip() if host else "api-mifit-us3.zepp.com"
        self.base_url = f"https://{self.host}"
        self.session = requests.Session()
        self.session.headers.update({
            "apptoken": self.apptoken,
            "appname": "com.huami.midong",
            "appplatform": "ios_phone",
            "v": "2.0",
            "user-agent": "Zepp/10.2.5 (iPhone; iOS 26.3.1; Scale/3.00)",
            "accept": "*/*",
            "accept-encoding": "gzip, deflate, br",
            "timezone": "UTC",
            "lang": "en",
        })
        self._retried_401 = False

    def _get_json(self, path: str, params: dict) -> list | dict | None:
        q = {"r": str(uuid.uuid4()).upper(), **params}
        url = f"{self.base_url}{path}"
        try:
            resp = self.session.get(url, params=q, timeout=20)
            if resp.status_code == 401:
                if not self._retried_401:
                    self._retried_401 = True
                    old_uid = self.user_id
                    print(f"Aviso Zepp API: Token expirou (HTTP 401) em {path}. Renovando autenticação...", file=sys.stderr)
                    new_token, new_uid, _ = obtain_zepp_credentials()
                    if new_token and new_uid:
                        self.apptoken = new_token
                        self.user_id = new_uid
                        self.session.headers["apptoken"] = new_token
                        
                        # Atualiza URL caso o user_id tenha mudado
                        if old_uid and old_uid != new_uid:
                            url = url.replace(old_uid, new_uid)

                        # Executa o RETRY imediatamente da requisição que havia falhado
                        q["r"] = str(uuid.uuid4()).upper()
                        retry_resp = self.session.get(url, params=q, timeout=20)
                        if retry_resp.ok:
                            return retry_resp.json()
                print(f"Aviso Zepp API: Token não aceito (HTTP 401) em {path}.", file=sys.stderr)
                return None
            elif resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            print(f"Erro ao consultar Zepp API ({path}): {e}", file=sys.stderr)
            return None

    # 1. Watch events stream (/v2/users/me/events)
    def get_watch_events(self, event_type: str, sub_type: str, start_dt: datetime, end_dt: datetime, limit: int = 2000) -> list[dict]:
        res = self._get_json("/v2/users/me/events", {
            "eventType": event_type,
            "subType": sub_type,
            "from": int(start_dt.timestamp() * 1000),
            "to": int(end_dt.timestamp() * 1000),
            "limit": limit,
            "reverse": 0,
        })
        if not res:
            return []
        items = res.get("items") or res.get("data") if isinstance(res, dict) else res
        return items if isinstance(items, list) else []

    # 2. User events timeline (/users/{id}/events)
    def get_user_events(self, event_type: str, start_dt: datetime, end_dt: datetime, sub_type: str | None = None, limit: int = 2000) -> list[dict]:
        params = {
            "eventType": event_type,
            "from": int(start_dt.timestamp() * 1000),
            "to": int(end_dt.timestamp() * 1000),
            "limit": limit,
            "reverse": 0,
            "userId": self.user_id,
        }
        if sub_type:
            params["subType"] = sub_type
        res = self._get_json(f"/users/{self.user_id}/events", params)
        if not res:
            return []
        items = res.get("items") or res.get("data") if isinstance(res, dict) else res
        return items if isinstance(items, list) else []

    # 3. User events ISO date range (/users/{id}/events/dateString)
    def get_user_events_day(self, event_type: str, sub_type: str, start_dt: datetime, end_dt: datetime, limit: int = 999) -> list[dict]:
        res = self._get_json(f"/users/{self.user_id}/events/dateString", {
            "eventType": event_type,
            "subType": sub_type,
            "from": start_dt.strftime("%Y-%m-%dT00:00:00"),
            "to": end_dt.strftime("%Y-%m-%dT23:59:59"),
            "timeZone": "UTC",
            "limit": limit,
            "reverse": 0,
            "userId": self.user_id,
        })
        if not res:
            return []
        items = res.get("items") or res.get("data") if isinstance(res, dict) else res
        return items if isinstance(items, list) else []

    # 4. Heart rate (/users/{id}/heartRate)
    def get_heart_rate(self, start_dt: datetime, end_dt: datetime, limit: int = 1000) -> list[dict]:
        res = self._get_json(f"/users/{self.user_id}/heartRate", {
            "startTime": int(start_dt.timestamp()),
            "endTime": int(end_dt.timestamp()),
            "limit": limit,
            "type": 2,
        })
        if not res:
            return []
        items = res.get("items") if isinstance(res, dict) else res
        return items if isinstance(items, list) else []

    # 5. Training load (SPORT_LOAD)
    def get_sport_load(self, start_date: date, end_date: date) -> list[dict]:
        res = self._get_json(f"/v2/watch/users/{self.user_id}/WatchSportStatistics/SPORT_LOAD", {
            "startDay": start_date.isoformat(),
            "endDay": end_date.isoformat(),
            "limit": 900,
            "isReverse": "true",
        })
        if not res:
            return []
        items = res.get("items") if isinstance(res, dict) else res
        return items if isinstance(items, list) else []

    # 6. VO2 Max
    def get_vo2_max(self, start_date: date, end_date: date) -> list[dict]:
        res = self._get_json(f"/v2/watch/users/{self.user_id}/WatchSportStatistics/VO2_MAX", {
            "startDay": start_date.isoformat(),
            "endDay": end_date.isoformat(),
            "limit": 900,
            "isReverse": "true",
        })
        if not res:
            return []
        items = res.get("items") if isinstance(res, dict) else res
        return items if isinstance(items, list) else []

    # 7. Weight records
    def get_weight_records(self, start_dt: datetime, end_dt: datetime, limit: int = 300) -> list[dict]:
        res = self._get_json(f"/users/{self.user_id}/members/-1/weightRecords", {
            "fromTime": int(start_dt.timestamp()),
            "toTime": int(end_dt.timestamp()),
            "limit": limit,
            "isForward": 0,
        })
        if not res:
            return []
        items = res.get("items") or res.get("weightRecords") if isinstance(res, dict) else res
        return items if isinstance(items, list) else []

    # 8. Workouts history. Apesar do caminho "run", é o feed de TODOS os treinos da conta
    # (o tipo vem no campo numérico "type"). Os track ids são timestamps (s) e a resposta
    # pagina por data.next (próximo stopTrackId; -1/0 = fim).
    def get_sport_history(self, start_dt: datetime, end_dt: datetime, sport: str = "run") -> list[dict]:
        items: list[dict] = []
        start, stop = int(start_dt.timestamp()), int(end_dt.timestamp())
        for _ in range(50):
            res = self._get_json(f"/v1/sport/{sport}/history.json", {
                "userid": self.user_id,
                "startTrackId": start,
                "stopTrackId": stop,
                "need_sub_data": 1,
                "type": "",
            })
            data = res.get("data") if isinstance(res, dict) else None
            if not isinstance(data, dict):
                break
            page = data.get("summary") or []
            items.extend(x for x in page if isinstance(x, dict))
            nxt = data.get("next")
            if not page or not isinstance(nxt, int) or nxt <= start or nxt >= stop:
                break
            stop = nxt
        return items

    # 9. Band data (/v1/data/band_data.json)
    def get_band_data(self, start_date: date, end_date: date) -> list[dict]:
        res = self._get_json("/v1/data/band_data.json", {
            "userid": self.user_id,
            "from_date": start_date.isoformat(),
            "to_date": end_date.isoformat(),
            "query_type": "detail",
            "byteLength": 8,
            "device_type": 0,
        })
        if not res:
            return []
        items = res.get("data") or res.get("items") if isinstance(res, dict) else res
        return items if isinstance(items, list) else []

    # 10. Manual data (/v1/user/manualData.json)
    def get_manual_data(self, manual_type: str = "sleep") -> list[dict]:
        res = self._get_json("/v1/user/manualData.json", {
            "userid": self.user_id,
            "type": manual_type,
        })
        if not res:
            return []
        items = res.get("data") or res.get("items") if isinstance(res, dict) else res
        return items if isinstance(items, list) else []

    # 11. User info
    def get_user_info(self) -> dict:
        res = self._get_json("/huami.health.getUserInfo.json", {
            "userid": self.user_id,
        })
        return res if isinstance(res, dict) else {}

    # 12. Blood pressure
    def get_blood_pressure(self, days: int = 7) -> list[dict]:
        td = datetime.now(timezone.utc).date().isoformat()
        res = self._get_json("/users/me/bloodPressure", {
            "days": days,
            "sourceArrayStr": "com.huami.midong.associated,com.huami.midong",
            "toDate": td,
        })
        if not res:
            return []
        items = res.get("items") or res.get("data") if isinstance(res, dict) else res
        return items if isinstance(items, list) else []


def parse_blood_pressure_events(events_bp: list[dict]) -> tuple[list[dict], dict | None]:
    """
    Parse blood pressure events (both manual additions and automatic measurements) into GMT-3 formatted records.
    Returns (records_list, latest_record).
    """
    if not events_bp or not isinstance(events_bp, list):
        return [], None

    records = []
    for ev in events_bp:
        val = ev.get("value", {}) if isinstance(ev, dict) else {}
        if isinstance(val, str):
            try:
                val = json.loads(val)
            except Exception:
                val = {}

        ms = val.get("measureTime") or ev.get("timestamp")
        sbp = val.get("sbp")
        dbp = val.get("dbp")

        if ms and sbp and dbp:
            try:
                dt_utc = datetime.fromtimestamp(float(ms) / 1000.0, tz=timezone.utc)
                dt_local = dt_utc.astimezone(LOCAL_TZ)
                records.append({
                    "date": dt_local.date().isoformat(),
                    "time": dt_local.strftime("%H:%M:%S"),
                    "timestampIso": dt_local.isoformat(),
                    "systolic": int(sbp),
                    "diastolic": int(dbp),
                    "formatted": f"{int(sbp)}/{int(dbp)} mmHg",
                    "subType": ev.get("subType", "manually_add_data")
                })
            except Exception:
                pass

    records.sort(key=lambda r: r["timestampIso"])
    latest = records[-1] if records else None
    return records, latest


def parse_band_data_sleep_scores(band_payload: list[dict]) -> dict[str, dict]:
    """
    Decode Base64 encoded summary blobs from /v1/data/band_data.json and extract sleep scores & breakdown per date.
    Returns a dictionary keyed by date string (YYYY-MM-DD).
    """
    scores_by_date = {}
    if not band_payload or not isinstance(band_payload, list):
        return scores_by_date

    for item in band_payload:
        if not isinstance(item, dict):
            continue
        summary_b64 = item.get("summary")
        if not summary_b64:
            continue
        try:
            summary_dict = json.loads(base64.b64decode(summary_b64).decode("utf-8"))
            slp = summary_dict.get("slp", {})
            if not isinstance(slp, dict):
                continue
            
            sleep_score = slp.get("ss")
            rhr = slp.get("rhr")
            st = slp.get("st")
            ed = slp.get("ed")
            
            dt_start_local = (
                datetime.fromtimestamp(st, tz=timezone.utc).astimezone(LOCAL_TZ)
                if st else None
            )
            dt_end_local = (
                datetime.fromtimestamp(ed, tz=timezone.utc).astimezone(LOCAL_TZ)
                if ed else None
            )
            date_key = dt_end_local.date().isoformat() if dt_end_local else item.get("date_time")

            dp_min = int(slp.get("dp", 0)) if slp.get("dp") else 0
            lt_min = int(slp.get("lt", 0)) if slp.get("lt") else 0
            rem_min = int(slp.get("dt", 0)) if slp.get("dt") else 0
            wk_min = int(slp.get("wk", 0)) if slp.get("wk") else 0

            # Calculate actual sleep duration (deep + light + REM)
            if dp_min or lt_min or rem_min:
                duration_min = float(dp_min + lt_min + rem_min)
            elif st and ed:
                duration_min = max(0.0, (ed - st) / 60.0 - wk_min)
            else:
                duration_min = 0.0

            h = int(duration_min // 60)
            m = int(duration_min % 60)
            dur_fmt = f"{h:02d}:{m:02d}"

            if date_key and (sleep_score is not None or duration_min > 0):
                scores_by_date[date_key] = {
                    "sleepScore": int(sleep_score) if isinstance(sleep_score, (int, float)) else None,
                    "deepSleepMinutes": dp_min,
                    "lightSleepMinutes": lt_min,
                    "remSleepMinutes": rem_min,
                    "awakeMinutes": wk_min,
                    "durationMinutes": round(duration_min, 1),
                    "durationFormatted": dur_fmt,
                    "sleepStart": dt_start_local.isoformat() if dt_start_local else None,
                    "sleepEnd": dt_end_local.isoformat() if dt_end_local else None,
                    "restingHeartRate": int(rhr) if rhr else None,
                }
        except Exception:
            pass

    return scores_by_date


def parse_vfc_diaria_zepp_events(raw_events_hrv: list[dict]) -> list[dict]:
    """
    Parse daily VFC (RMSSD) directly from Zepp HRVRMSSD event blocks and sample arrays.
    Reproduces exact numbers shown in Zepp app (mean, min, max, sample count, GMT-3 wake date).
    """
    resultados = []

    for ev in raw_events_hrv:
        val = ev.get("value")
        if isinstance(val, str):
            try:
                val = json.loads(val)
            except Exception:
                pass

        if not isinstance(val, dict):
            continue

        start_ms = val.get("startTime") or ev.get("timestamp")
        samples = val.get("samples") or []

        if not start_ms or not isinstance(samples, list) or len(samples) == 0:
            continue

        # Extract all RMSSD values from samples array
        hrv_vals = []
        max_offset_ms = 0
        for s in samples:
            if isinstance(s, dict):
                h_val = s.get("hrv") or s.get("val") or s.get("rmssd")
                offset_ms = s.get("s", 0)
                if offset_ms > max_offset_ms:
                    max_offset_ms = offset_ms
                if h_val is not None and isinstance(h_val, (int, float)) and h_val > 0:
                    hrv_vals.append(float(h_val))

        if not hrv_vals:
            continue

        sleep_start_utc = datetime.fromtimestamp(start_ms / 1000.0, tz=timezone.utc)
        sleep_end_utc = datetime.fromtimestamp((start_ms + max_offset_ms) / 1000.0, tz=timezone.utc)

        sleep_start_local = sleep_start_utc.astimezone(LOCAL_TZ)
        sleep_end_local = sleep_end_utc.astimezone(LOCAL_TZ)

        # Wake-up date in GMT-3
        data_atribuida = sleep_end_local.date().isoformat()

        media = sum(hrv_vals) / len(hrv_vals)
        valor_arredondado = round(media)

        resultados.append({
            "date": data_atribuida,
            "sleepStart": sleep_start_local.isoformat(),
            "sleepEnd": sleep_end_local.isoformat(),
            "readingCount": len(hrv_vals),
            "min": float(min(hrv_vals)),
            "max": float(max(hrv_vals)),
            "mean": round(media, 2),
            "roundedValue": valor_arredondado,
        })

    # Deduplicate results by date (keep most complete block per date)
    by_date = {}
    for r in resultados:
        d = r["date"]
        if d not in by_date or r["readingCount"] > by_date[d]["readingCount"]:
            by_date[d] = r

    final_results = list(by_date.values())
    final_results.sort(key=lambda r: r["date"])
    return final_results


# Login como cliente WEB (o mesmo fluxo de user.zepp.com/universalLogin usado pelo
# watchface.zepp.com). O login de app (huami_token: app_name=com.huami.midong,
# device_model=android_phone) ocupa a única sessão de app da conta e desloga o
# celular; a sessão web convive com ela.
ZEPP_WEB_APP_NAME = "com.huami.webapp"
ZEPP_API_USER_URL = "https://api-user.huami.com"
ZEPP_ACCOUNT_URL = "https://account.huami.com"


def _host_from_domains(domains: list | None) -> str | None:
    """Extrai o host regional da API de dados (ex.: api-mifit-us3.zepp.com) da resposta do login."""
    for d in domains or []:
        if isinstance(d, dict) and d.get("host") == "api-mifit.huami.com":
            cnames = d.get("cnames") or []
            if cnames:
                return str(cnames[0])
    return None


def zepp_web_login(email: str, password: str) -> tuple[str, str, str | None]:
    """Faz login web no Zepp e retorna (app_token, user_id, host_regional)."""
    resp = requests.post(
        f"{ZEPP_API_USER_URL}/registrations/{quote(email, safe='@')}/tokens",
        data={
            "country_code": "BR",
            "password": password,
            "name": email,
            "client_id": "HuaMi",
            "state": "REDIRECTION",
            "token": "access",
            "redirect_uri": "https://s3-us-west-2.amazonaws.com/hm-registration/successsignin.html",
            "json_response": "true",
        },
        headers={"app_name": ZEPP_WEB_APP_NAME},
        timeout=20,
        allow_redirects=False,
    )
    try:
        tokens = resp.json()
    except ValueError:
        tokens = {}
    access = tokens.get("access")
    if resp.status_code != 200 or not access:
        raise RuntimeError(f"e-mail/senha recusados (HTTP {resp.status_code}, erro={tokens.get('error')})")

    resp = requests.post(
        f"{ZEPP_ACCOUNT_URL}/v2/client/login",
        data={
            "country_code": tokens.get("country_code") or "BR",
            "app_name": ZEPP_WEB_APP_NAME,
            "third_name": "huami",
            "grant_type": "access_token",
            "code": access,
            "device_id": "02:00:00:00:00:00",
            "device_model": "web",
            "app_version": "4.3.0",
            "allow_registration": "false",
            "dn": "account.huami.com,api-user.huami.com,auth.huami.com,api-mifit.huami.com,api-open.huami.com",
        },
        timeout=20,
    )
    try:
        login = resp.json()
    except ValueError:
        login = {}
    token_info = login.get("token_info") or {}
    app_token, user_id = token_info.get("app_token"), token_info.get("user_id")
    if resp.status_code != 200 or login.get("result") != "ok" or not app_token or not user_id:
        raise RuntimeError(f"login recusado (HTTP {resp.status_code}, result={login.get('result')})")
    return str(app_token), str(user_id), _host_from_domains(login.get("domains"))


def obtain_zepp_credentials() -> tuple[str, str, str]:
    """
    Obtém (app_token, user_id, host) para a API do Zepp.
    Com ZEPP_EMAIL/ZEPP_PASSWORD, faz login web a cada execução (não desloga o celular).
    Sem eles, usa ZEPP_APP_TOKEN/ZEPP_USER_ID informados manualmente.
    """
    email = os.getenv("ZEPP_EMAIL")
    password = os.getenv("ZEPP_PASSWORD")

    if email and password:
        try:
            app_token, user_id, host = zepp_web_login(email, password)
            print(f"Login web no Zepp realizado. User ID: {user_id}")
            return app_token, user_id, host or ZEPP_HOST
        except Exception as e:
            print(f"Erro: falha no login web do Zepp: {e}", file=sys.stderr)
            sys.exit(1)

    if ZEPP_APP_TOKEN and ZEPP_USER_ID and ZEPP_APP_TOKEN != "your_zepp_app_token":
        return ZEPP_APP_TOKEN, ZEPP_USER_ID, ZEPP_HOST

    print("Erro: configure ZEPP_EMAIL e ZEPP_PASSWORD (ou ZEPP_APP_TOKEN/ZEPP_USER_ID) no .env.", file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------------------------------------
# Relatório no formato do briefing (mesmo esquema de garmin_data.json)
# ---------------------------------------------------------------------------

WORKOUT_HISTORY_DAYS = 70  # calc_training_load usa 70 dias (aquecimento do EWMA de 28 dias)

# Código numérico "type" do histórico de treinos da nuvem Zepp -> esporte.
# Fonte: ZeppBridge (MIT), src/assets/workouts/catalog.json (v11).
ZEPP_SPORT_TYPES = {
    1: "run", 2: "treadmill", 3: "walking", 4: "ride", 5: "free_training", 6: "walking",
    7: "trail_running", 8: "treadmill", 9: "ride", 10: "indoor_cycling", 12: "elliptical",
    13: "hiking", 14: "pool_swimming", 16: "free_training", 17: "tennis", 21: "jump_rope",
    22: "hiking", 23: "rowing", 24: "indoor_fitness", 40: "indoor_walking", 41: "curling",
    44: "ice_skating", 45: "indoor_ice_skating", 46: "cross_country_skiing",
    47: "mountain_biking", 48: "bmx", 49: "hiit", 50: "core_training", 51: "aerobic_combo",
    52: "strength", 53: "stretching", 54: "stair_climber", 55: "flexibility", 57: "stepper",
    59: "gymnastics", 60: "yoga", 61: "pilates", 64: "fishing", 65: "sailing",
    66: "water_rowing", 67: "skateboarding", 69: "roller_skating", 70: "rock_climbing",
    71: "ballet", 72: "belly_dance", 73: "square_dance", 74: "street_dance",
    75: "ballroom_dance", 76: "dance", 77: "zumba", 78: "cricket", 79: "baseball",
    80: "bowling", 81: "squash", 85: "basketball", 86: "softball", 87: "gateball",
    88: "volleyball", 89: "table_tennis", 91: "handball", 92: "badminton", 93: "archery",
    94: "horse_riding", 95: "kendo", 96: "karate", 97: "boxing", 98: "judo", 99: "wrestling",
    100: "tai_chi", 101: "muay_thai", 102: "taekwondo", 103: "martial_arts", 104: "kickboxing",
    108: "stair_climbing", 109: "aerobics", 111: "mass_gymnastics", 112: "latin_dance",
    113: "jazz_dance", 114: "cardio_combat", 115: "hula_hoop", 116: "frisbee", 117: "darts",
    118: "kite_flying", 119: "tug_of_war", 122: "beach_volleyball", 129: "parkour",
    130: "cross_training", 131: "race_walking", 132: "driving", 138: "dragon_boat",
    140: "kayaking", 141: "water_rowing", 143: "spinning", 144: "air_walker", 145: "wall_ball",
    146: "folk_dance", 147: "jujitsu", 148: "fencing", 149: "horizontal_bar",
    150: "parallel_bars", 151: "billiards", 152: "sepak_takraw", 153: "dodgeball",
    154: "water_polo", 155: "finswimming", 156: "artistic_swimming", 157: "snorkeling",
    158: "ice_hockey", 159: "swinging", 160: "shuffleboard", 161: "table_football",
    162: "shuttlecock", 163: "somatosensory_game", 164: "futsal", 165: "hip_hop",
    166: "pole_dance", 167: "battle_rope", 168: "breaking", 169: "hacky_sack", 170: "bocce",
    171: "jai_alai", 172: "flowriding", 173: "chess", 174: "checkers", 175: "weiqi",
    176: "bridge", 177: "board_game", 184: "bouldering", 185: "modern_dance", 188: "floorball",
    189: "esports", 191: "soccer", 192: "run", 193: "fishing", 206: "e_bike",
    211: "road_cycling", 215: "dog_walking", 216: "padel", 223: "activity", 224: "hiking",
    225: "rucking",
}

ZEPP_INVALID = 255  # valor que o Zepp usa para "sem leitura" em Charge e Readiness


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def _local_date(ms: int | float) -> str:
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).astimezone(LOCAL_TZ).date().isoformat()


def _event_value(ev: dict) -> dict:
    val = ev.get("value")
    if isinstance(val, str):
        try:
            val = json.loads(val)
        except ValueError:
            return {}
    return val if isinstance(val, dict) else {}


def _readiness_by_date(events: list[dict]) -> dict[str, dict]:
    out = {}
    for ev in sorted(events or [], key=lambda e: e.get("timestamp", 0)):
        v = _event_value(ev)
        ts = v.get("timestamp") or ev.get("timestamp")
        if not ts:
            continue
        def ok(key):
            x = v.get(key)
            return x if isinstance(x, (int, float)) and 0 < x < ZEPP_INVALID else None
        out[_local_date(ts)] = {
            "score": ok("rdnsScore"),
            "hrvScore": ok("hrvScore"),
            "rhrScore": ok("rhrScore"),
            "skinTempScore": ok("skinTempScore"),
            "sleepHRV": ok("sleepHRV"),
            "sleepRHR": ok("sleepRHR"),
            "hrvBaseline": ok("hrvBaseline"),
            "rhrBaseline": ok("rhrBaseline"),
        }
    return out


def _charge_by_date(events: list[dict]) -> dict[str, dict]:
    """Charge (bateria corporal do Zepp): mín/máx/último valor válido por dia local."""
    per_day: dict[str, list[tuple[int, int]]] = {}
    for ev in events or []:
        v = _event_value(ev)
        start = v.get("startTime") or ev.get("timestamp")
        if not start:
            continue
        for smp in v.get("samples") or []:
            total = smp.get("total") if isinstance(smp, dict) else None
            if not isinstance(total, (int, float)) or not 0 <= total <= 100:
                continue
            t = start + (smp.get("s") or 0)
            per_day.setdefault(_local_date(t), []).append((t, int(total)))
    out = {}
    for d, pts in per_day.items():
        pts.sort()
        vals = [p[1] for p in pts]
        out[d] = {"low": min(vals), "high": max(vals), "last": vals[-1]}
    return out


def _stress_by_date(events: list[dict]) -> dict[str, dict]:
    """Estresse do dia inteiro: média e máximo por dia local, a partir dos pontos."""
    per_day: dict[str, list[int]] = {}
    for ev in events or []:
        pts = ev.get("data")
        if isinstance(pts, str):
            try:
                pts = json.loads(pts)
            except ValueError:
                pts = []
        for p in pts or []:
            if isinstance(p, dict) and p.get("time") and isinstance(p.get("value"), (int, float)) and p["value"] > 0:
                per_day.setdefault(_local_date(p["time"]), []).append(int(p["value"]))
    return {d: {"average": round(sum(v) / len(v)), "max": max(v)} for d, v in per_day.items() if v}


def _daily_health_by_date(events: list[dict]) -> dict[str, dict]:
    out = {}
    for ev in events or []:
        for smp in _event_value(ev).get("samples") or []:
            if isinstance(smp, dict) and smp.get("dateString"):
                out[smp["dateString"]] = smp
    return out


def normalize_zepp_workouts(workouts: list[dict]) -> list[dict]:
    """Treinos do Zepp no mesmo formato simplificado usado para o Garmin em calc_training_load."""
    acts = []
    for w in workouts or []:
        try:
            start = int(w.get("trackid"))
        except (TypeError, ValueError):
            continue
        end = _num(w.get("end_time"))
        try:
            sport = ZEPP_SPORT_TYPES.get(int(w.get("type")), f"zepp_type_{w.get('type')}")
        except (TypeError, ValueError):
            sport = "unknown"
        te, ate = _num(w.get("te")), _num(w.get("anaerobic_te"))
        acts.append({
            "id": f"zepp_{start}",
            "name": w.get("sport_title") or sport.replace("_", " ").capitalize(),
            "sport_type": sport,
            "start_date": datetime.fromtimestamp(start, tz=timezone.utc).astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S"),
            "moving_time_seconds": _num(w.get("run_time")),
            "elapsed_time_seconds": (end - start) if end and end > start else _num(w.get("run_time")),
            "distance_meters": _num(w.get("dis")),
            "average_heartrate": _num(w.get("avg_heart_rate")),
            "max_heartrate": _num(w.get("max_heart_rate")),
            "average_watts": _num(w.get("average_power")),
            "weighted_average_watts": None,
            "garmin_vo2max": _num(w.get("VO2_max")),  # chave usada por calc_training_load (VO2máx do dispositivo)
            "aerobic_training_effect": round(te / 10, 1) if te else None,  # Zepp envia x10 (38 = 3,8)
            "anaerobic_training_effect": round(ate / 10, 1) if ate else None,
            "activity_training_load": _num(w.get("exercise_load")) or _num(w.get("training_load")),
            "source": "zepp",
        })
    acts.sort(key=lambda a: a["start_date"])
    return acts


def build_briefing_report(raw: dict, history_days: int = 28) -> dict:
    """Converte os dados brutos do Zepp para o esquema lido pelo briefing e pelo dashboard."""
    today = datetime.now(LOCAL_TZ).date()
    dates = [(today - timedelta(days=i)).isoformat() for i in range(history_days - 1, -1, -1)]

    # Noites sem duração (pontuação 0 e estágios zerados) contam como "sem dado"
    sleep_by_date = {d: v for d, v in parse_band_data_sleep_scores(
        (raw.get("sleepData") or {}).get("bandPayload") or []).items() if v.get("durationMinutes")}
    hrv_by_date = {r["date"]: r for r in raw.get("vfcDiaria") or []}
    readiness = _readiness_by_date(raw.get("readiness"))
    charge = _charge_by_date(raw.get("bodyBattery"))
    stress = _stress_by_date(raw.get("allDayStress"))
    health = _daily_health_by_date(raw.get("dailyHealth"))

    def hrv_weekly(d: str) -> float | None:
        end = date.fromisoformat(d)
        vals = [hrv_by_date[k]["mean"] for k in ((end - timedelta(days=i)).isoformat() for i in range(7)) if k in hrv_by_date]
        return round(sum(vals) / len(vals)) if vals else None

    def rhr(d: str) -> int | None:
        return (readiness.get(d) or {}).get("sleepRHR") or (sleep_by_date.get(d) or {}).get("restingHeartRate")

    def secs(minutes):
        return int(minutes * 60) if isinstance(minutes, (int, float)) else None

    daily = []
    for d in dates:
        sl, hv, rd, ch = sleep_by_date.get(d) or {}, hrv_by_date.get(d) or {}, readiness.get(d) or {}, charge.get(d) or {}
        daily.append({
            "date": d,
            "sleep": {
                "score": sl.get("sleepScore") if sl.get("durationMinutes") else None,
                "totalSeconds": secs(sl.get("durationMinutes")) if sl.get("durationMinutes") else None,
                "deepSeconds": secs(sl.get("deepSleepMinutes")),
                "lightSeconds": secs(sl.get("lightSleepMinutes")),
                "remSeconds": secs(sl.get("remSleepMinutes")),
                "awakeSeconds": secs(sl.get("awakeMinutes")),
            },
            "hrv": {
                "lastNightAvg": hv.get("roundedValue"),
                "weeklyAvg": hrv_weekly(d),
                "balancedLow": None,
                "balancedUpper": None,
                "status": None,
            },
            "restingHeartRate": rhr(d),
            "readiness": {"score": rd.get("score"), "level": None},
            "bodyBattery": {"low": ch.get("low"), "high": ch.get("high")},
            "stressAvg": (stress.get(d) or {}).get("average"),
        })

    # Retrato do dia (última noite / hoje)
    last_sleep_date = max(sleep_by_date) if sleep_by_date else None
    sl = sleep_by_date.get(last_sleep_date) or {}
    last_hrv_date = max(hrv_by_date) if hrv_by_date else None
    last_rd_date = max(readiness) if readiness else None
    rd = readiness.get(last_rd_date) or {}
    ch_today = charge.get(today.isoformat()) or {}
    hl_today = health.get(today.isoformat()) or {}
    st_today = stress.get(today.isoformat()) or {}

    loads = sorted(raw.get("trainingLoad") or [], key=lambda x: x.get("dayId") or "")
    last_load = loads[-1] if loads else {}
    vo2s = sorted(raw.get("vo2Max") or [], key=lambda x: x.get("dayId") or "")
    vo2 = next((_num(x.get("vo2Max") or x.get("vo2max") or x.get("value")) for x in reversed(vo2s)), None)

    profile = (raw.get("userProfile") or {}).get("data") or {}
    weight = _num(profile.get("weight_float")) or _num(profile.get("weight"))
    gender = {1: "MALE", 0: "FEMALE"}.get(profile.get("gender"))

    return {
        "metadata": {
            "date": today.isoformat(),
            "platform": "ZEPP",
            "fetchedAt": raw.get("fetchedAt"),
            "gender": gender,
            "birthDate": profile.get("birthday"),
            "userProfileWeightKg": weight,
        },
        "metrics": {
            "dailySummary": {
                "steps": hl_today.get("totalSteps"),
                "stepGoal": hl_today.get("stepGoal"),
                "activeCalories": hl_today.get("totalCalories"),
                "restingHeartRate": rhr(last_rd_date) if last_rd_date else None,
                "stress": {"average": st_today.get("average"), "max": st_today.get("max")},
            },
            "sleep": {
                "date": last_sleep_date,
                "sleepScore": sl.get("sleepScore"),
                "durationSeconds": secs(sl.get("durationMinutes")) if sl.get("durationMinutes") else None,
                "durationFormatted": sl.get("durationFormatted"),
                "deepSleepSeconds": secs(sl.get("deepSleepMinutes")),
                "lightSleepSeconds": secs(sl.get("lightSleepMinutes")),
                "remSleepSeconds": secs(sl.get("remSleepMinutes")),
                "awakeSeconds": secs(sl.get("awakeMinutes")),
                "sleepStartLocal": sl.get("sleepStart"),
                "sleepEndLocal": sl.get("sleepEnd"),
                "restingHeartRate": sl.get("restingHeartRate"),
                "avgOvernightHrv": (hrv_by_date.get(last_sleep_date) or {}).get("roundedValue"),
            } if sl else {"status": "Sem dados de sono disponíveis"},
            "hrv": {
                "date": last_hrv_date,
                "lastNightAvg": (hrv_by_date.get(last_hrv_date) or {}).get("roundedValue"),
                "weeklyAvg": hrv_weekly(last_hrv_date) if last_hrv_date else None,
                "zeppBaseline": rd.get("hrvBaseline"),
                "status": None,
            },
            "bodyBattery": {
                "name": "Charge",
                "current": ch_today.get("last"),
                "highest": ch_today.get("high"),
                "lowest": ch_today.get("low"),
            },
            "trainingReadiness": {"date": last_rd_date, **rd} if rd else {"status": "Readiness não disponível"},
            "trainingStatus": {
                "vo2Max": vo2,
                "zeppWeeklyTrainingLoad": {
                    "date": last_load.get("dayId"),
                    "value": last_load.get("wtlSum"),
                    "optimalMin": last_load.get("wtlSumOptimalMin"),
                    "optimalMax": last_load.get("wtlSumOptimalMax"),
                    "overreaching": last_load.get("wtlSumOverreaching"),
                } if last_load else None,
            },
            "bodyComposition": {"weightKg": weight, "source": "zepp_user_profile"} if weight else {},
        },
        "history": {"daily": daily},
        "deviceActivities": normalize_zepp_workouts((raw.get("workouts") or {}).get("run")),
    }



def main():
    parser = argparse.ArgumentParser(description="Coletar TODAS as métricas disponíveis da API Cloud do Zepp.")
    parser.add_argument("--output", type=str, default="zepp_data.json", help="Caminho do arquivo JSON de saída")
    parser.add_argument("--days", type=int, default=7, help="Número de dias de histórico a buscar (default: 7)")
    parser.add_argument("--report", type=str, default=None,
                        help="Gera também o arquivo no formato do briefing (ex.: zepp_report.json)")
    args = parser.parse_args()

    history_days = int(os.getenv("HISTORY_DAYS", "28"))
    if args.report:
        # +7 dias para a média de 7 noites da VFC já valer no primeiro dia do histórico
        args.days = max(args.days, history_days + 7)

    app_token, user_id, host = obtain_zepp_credentials()

    print(f"Coletando dados completos da API Cloud do Zepp ({host}) para os últimos {args.days} dias...")
    client = ZeppAPIClient(app_token, user_id, host)

    agora = datetime.now(timezone.utc)
    inicio = agora - timedelta(days=args.days)
    inicio_date = inicio.date()
    agora_date = agora.date()

    # ── Coleta de todos os endpoints da API Zepp ──
    print("  -> Coletando eventos (HRV RMSSD, SDNN, Readiness, Body Battery, Estresse, Resp, etc.)...")
    events_hrv_rmssd = client.get_watch_events("HRVRMSSD", "real_data", inicio, agora)
    events_hrv_sdnn = client.get_watch_events("hrv_sdnn", "real_data", inicio, agora)
    events_readiness = client.get_watch_events("readiness", "watch_score", inicio, agora)
    events_daily_health = client.get_watch_events("DailyHealth", "summary", inicio, agora)
    events_body_battery = client.get_watch_events("Charge", "real_data", inicio, agora)
    events_stress = client.get_watch_events("Charge", "stress_data", inicio, agora)
    events_respiratory = client.get_watch_events("RespiratoryRate", "real_data", inicio, agora)
    events_blood_pressure = client.get_watch_events("blood_pressure", None, inicio, agora)
    events_emotion = client.get_watch_events("Emotion", "real_data", inicio, agora)
    events_lactate = client.get_watch_events("LactateThreshold", "summary", inicio, agora)

    print("  -> Coletando linha do tempo do usuário (All-day Stress, PAI, SpO2)...")
    user_all_day_stress = client.get_user_events("all_day_stress", inicio, agora)
    user_pai = client.get_user_events("PaiHealthInfo", inicio, agora)
    user_spo2 = client.get_user_events("blood_oxygen", inicio, agora, sub_type="click")
    user_spo2_odi = client.get_user_events_day("blood_oxygen", "odi", inicio, agora)
    user_spo2_osa = client.get_user_events_day("blood_oxygen", "osa_event", inicio, agora)

    print("  -> Coletando frequência cardíaca, carga de treino, VO2 Max e peso...")
    heart_rate_data = client.get_heart_rate(inicio, agora)
    sport_load_data = client.get_sport_load(inicio_date, agora_date)
    vo2_max_data = client.get_vo2_max(inicio_date, agora_date)
    weight_data = client.get_weight_records(inicio, agora)

    print("  -> Coletando dados de treino, sono e perfil do usuário...")
    workouts_run = client.get_sport_history(agora - timedelta(days=max(args.days, WORKOUT_HISTORY_DAYS)), agora)
    band_payload = client.get_band_data(inicio_date, agora_date)
    manual_sleep = client.get_manual_data("sleep")
    user_info = client.get_user_info()
    blood_pressure_logs = client.get_blood_pressure(days=args.days)

    # ── Parse do VFC Diário, Pressão Arterial e Notas do Sono ──
    vfc_resultados = parse_vfc_diaria_zepp_events(events_hrv_rmssd)
    bp_records, latest_bp = parse_blood_pressure_events(events_blood_pressure)
    sleep_scores_map = parse_band_data_sleep_scores(band_payload)

    # Merge sleepScore into vfcDiaria entries
    for r in vfc_resultados:
        sc_info = sleep_scores_map.get(r["date"])
        if sc_info:
            r["sleepScore"] = sc_info.get("sleepScore")

    # Extração das métricas mais recentes para o objeto cardiovascular e sono
    latest_hrv = vfc_resultados[-1]["roundedValue"] if vfc_resultados else None
    latest_hrv_date = vfc_resultados[-1]["date"] if vfc_resultados else None

    latest_sleep_rhr = None
    if events_readiness and isinstance(events_readiness, list):
        for ev in sorted(events_readiness, key=lambda x: x.get("timestamp", 0)):
            val = ev.get("value", {})
            if isinstance(val, dict) and val.get("sleepRHR"):
                latest_sleep_rhr = int(val.get("sleepRHR"))

    latest_hr = None
    if heart_rate_data and isinstance(heart_rate_data, list):
        for hr_item in reversed(heart_rate_data):
            if isinstance(hr_item, dict) and hr_item.get("heartRate"):
                latest_hr = float(hr_item["heartRate"])
                break

    sleep_summary = {}
    target_date = vfc_resultados[-1]["date"] if vfc_resultados else agora_date.isoformat()
    latest_sc = sleep_scores_map.get(target_date) or (list(sleep_scores_map.values())[-1] if sleep_scores_map else {})

    ultimo_vfc = vfc_resultados[-1] if vfc_resultados else {}

    sleep_start = latest_sc.get("sleepStart") or ultimo_vfc.get("sleepStart")
    sleep_end = latest_sc.get("sleepEnd") or ultimo_vfc.get("sleepEnd")
    dur_min = latest_sc.get("durationMinutes")

    if dur_min is None and sleep_start and sleep_end:
        try:
            s_dt = _parse_iso_timestamp(sleep_start)
            e_dt = _parse_iso_timestamp(sleep_end)
            dur_min = (e_dt - s_dt).total_seconds() / 60.0 if s_dt and e_dt else 0.0
        except Exception:
            dur_min = 0.0

    if dur_min is not None and dur_min > 0:
        h = int(dur_min // 60)
        m = int(dur_min % 60)
        dur_fmt = f"{h:02d}:{m:02d}"
    else:
        dur_min = 0.0
        dur_fmt = "n/a"

    sleep_summary = {
        "date": target_date,
        "sleepScore": latest_sc.get("sleepScore"),
        "deepSleepMinutes": latest_sc.get("deepSleepMinutes"),
        "lightSleepMinutes": latest_sc.get("lightSleepMinutes"),
        "remSleepMinutes": latest_sc.get("remSleepMinutes"),
        "awakeMinutes": latest_sc.get("awakeMinutes"),
        "sleepStart": sleep_start,
        "sleepEnd": sleep_end,
        "durationMinutes": round(dur_min, 1) if dur_min else None,
        "durationFormatted": dur_fmt,
        "restingHeartRate": latest_sleep_rhr or latest_sc.get("restingHeartRate"),
        "readingCount": ultimo_vfc.get("readingCount"),
        "source": "Zepp Cloud API"
    }

    output_data = {
        "source": "Zepp Cloud API",
        "fetchedAt": agora.isoformat(),
        "userProfile": user_info,
        "cardiovascular": {
            "heartRate": latest_hr,
            "restingHeartRate": latest_sleep_rhr,
            "bloodPressure": latest_bp["formatted"] if latest_bp else None,
            "bloodPressureDetails": latest_bp,
            "heartRateVariability": latest_hrv,
            "heartRateVariabilitySource": "Zepp Cloud API RMSSD samples mean",
            "heartRateVariabilityDate": latest_hrv_date,
            "heartRateSamplesCount": len(heart_rate_data) if isinstance(heart_rate_data, list) else 0
        },
        "sleep": sleep_summary,
        "vfcDiaria": vfc_resultados,
        "trainingLoad": sport_load_data,
        "vo2Max": vo2_max_data,
        "weightRecords": weight_data,
        "workouts": {
            "run": workouts_run,
        },
        "readiness": events_readiness,
        "dailyHealth": events_daily_health,
        "bodyBattery": events_body_battery,
        "stress": events_stress,
        "allDayStress": user_all_day_stress,
        "respiratoryRate": events_respiratory,
        "spO2": {
            "clicks": user_spo2,
            "odi": user_spo2_odi,
            "osa": user_spo2_osa,
        },
        "pai": user_pai,
        "bloodPressure": {
            "latest": latest_bp,
            "records": bp_records,
            "logs": blood_pressure_logs,
            "rawEvents": events_blood_pressure,
        },
        "emotion": events_emotion,
        "lactateThreshold": events_lactate,
        "sleepData": {
            "manualSessions": manual_sleep,
            "bandPayload": band_payload,
        },
        "rawEvents": {
            "hrvRmssd": events_hrv_rmssd,
            "hrvSdnn": events_hrv_sdnn,
        }
    }

    if vfc_resultados:
        print(f"\nVFC diária por sessão de sono — últimos {args.days} dias (horários em GMT-3):")
        print(f"{'Data':<12} {'Início (BRT)':>20} {'Fim (BRT)':>20} {'Leituras':>9} {'Mín':>5} {'Máx':>5} {'Média':>7} {'VFC':>4}")
        print("-" * 95)
        for r in vfc_resultados:
            s_fmt = r["sleepStart"][:19].replace("T", " ")
            e_fmt = r["sleepEnd"][:19].replace("T", " ")
            print(f"{r['date']:<12} {s_fmt:>20} {e_fmt:>20} {r['readingCount']:>9} {r['min']:>5.0f} {r['max']:>5.0f} {r['mean']:>7.2f} {r['roundedValue']:>4}")

    try:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)
        print(f"\nSucesso! Todas as métricas da API Zepp salvos em: {args.output}")
    except Exception as e:
        print(f"Erro ao salvar JSON de saída: {e}", file=sys.stderr)
        sys.exit(1)

    if args.report:
        report = build_briefing_report(output_data, history_days)
        try:
            with open(args.report, "w", encoding="utf-8") as f:
                json.dump(report, f, indent=2, ensure_ascii=False)
            print(f"Relatório no formato do briefing salvo em: {args.report} "
                  f"({len(report['history']['daily'])} dias, {len(report['deviceActivities'])} treinos)")
        except Exception as e:
            print(f"Erro ao salvar relatório do briefing: {e}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
