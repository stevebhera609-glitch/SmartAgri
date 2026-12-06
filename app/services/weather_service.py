
import time
import logging
import copy
import requests

from datetime import datetime, timezone


logger = logging.getLogger(__name__)


GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
SEASONAL_URL = "https://seasonal-api.open-meteo.com/v1/seasonal"


# ============================================================
# WEATHER CACHE CONFIGURATION
# ============================================================

WEATHER_CACHE = {}
WEATHER_LAST_GOOD_CACHE = {}
WEATHER_ERROR_CACHE = {}

WEATHER_CACHE_TTL = 900
WEATHER_ERROR_CACHE_TTL = 900
WEATHER_429_CACHE_TTL = 1800


# ============================================================
# WEATHER CONDITION INTERPRETATION
# ============================================================

def get_weather_condition(code):

    conditions = {
        0: "Clear sky",
        1: "Mainly clear",
        2: "Partly cloudy",
        3: "Overcast",
        45: "Fog",
        48: "Depositing rime fog",
        51: "Light drizzle",
        53: "Moderate drizzle",
        55: "Heavy drizzle",
        56: "Freezing drizzle",
        57: "Heavy freezing drizzle",
        61: "Light rain",
        63: "Moderate rain",
        65: "Heavy rain",
        66: "Freezing rain",
        67: "Heavy freezing rain",
        71: "Light snowfall",
        73: "Moderate snowfall",
        75: "Heavy snowfall",
        77: "Snow grains",
        80: "Light rain showers",
        81: "Moderate rain showers",
        82: "Heavy rain showers",
        85: "Light snow showers",
        86: "Heavy snow showers",
        95: "Thunderstorm",
        96: "Thunderstorm with hail",
        99: "Severe thunderstorm with hail"
    }

    return conditions.get(code, "Unknown weather condition")


# ============================================================
# DATA PROCESSING
# ============================================================

def _number(values, index):

    if not values or index >= len(values) or values[index] is None:
        return None

    try:
        return round(float(values[index]), 1)

    except (TypeError, ValueError):
        return None


def _anomaly_label(value, variable):

    if value is None:
        return "Not available"

    if variable == "rain":

        if value >= 10:
            return "Wetter than the model's normal"

        if value <= -10:
            return "Drier than the model's normal"

    else:

        if value >= 1:
            return "Warmer than the model's normal"

        if value <= -1:
            return "Cooler than the model's normal"

    return "Near the model's normal"


# ============================================================
# SEASONAL AGRICULTURAL ADVICE
# ============================================================

def _seasonal_farming_advice(
    rain_anomaly,
    soil_moisture_anomaly,
    temp_anomaly
):

    advice = []

    if rain_anomaly is not None:

        if rain_anomaly <= -10:

            advice.append(
                "The rainfall outlook is drier than the model baseline. "
                "Prepare water-conservation measures, protect soil moisture "
                "and avoid relying on rainfall alone for planting decisions."
            )

        elif rain_anomaly >= 10:

            advice.append(
                "The rainfall outlook is wetter than the model baseline. "
                "Check field drainage, erosion controls and access routes."
            )

    if soil_moisture_anomaly is not None:

        if soil_moisture_anomaly <= -0.03:

            advice.append(
                "The model indicates below-normal near-surface soil moisture. "
                "Monitor actual field moisture and plan irrigation or mulching."
            )

        elif soil_moisture_anomaly >= 0.03:

            advice.append(
                "The model indicates above-normal near-surface soil moisture. "
                "Monitor waterlogging and crop disease conditions."
            )

    if temp_anomaly is not None:

        if temp_anomaly >= 1:

            advice.append(
                "The temperature outlook is warmer than the model baseline. "
                "Plan for heat stress and timely irrigation."
            )

        elif temp_anomaly <= -1:

            advice.append(
                "The temperature outlook is cooler than the model baseline. "
                "Consider crop development rates and frost sensitivity."
            )

    if not advice:

        advice.append(
            "No strong rainfall or temperature departure is indicated. "
            "Continue using local observations and short-range forecasts."
        )

    return advice


# ============================================================
# SIX-MONTH SEASONAL OUTLOOK
# ============================================================

def _get_six_month_outlook(latitude, longitude):

    response = requests.get(
        SEASONAL_URL,
        params={
            "latitude": latitude,
            "longitude": longitude,
            "monthly": (
                "precipitation_mean,precipitation_anomaly,"
                "temperature_2m_mean,temperature_2m_anomaly,"
                "soil_moisture_0_to_7cm_mean,"
                "soil_moisture_0_to_7cm_anomaly"
            ),
            "forecast_days": 183,
            "models": "ecmwf_seasonal_ensemble_mean_seamless",
            "temperature_unit": "celsius",
            "precipitation_unit": "mm",
            "timezone": "auto"
        },
        timeout=(8, 25)
    )

    response.raise_for_status()

    data = response.json()

    monthly = data.get("monthly") or {}
    times = monthly.get("time") or []

    if not times:

        raise ValueError(
            "Seasonal service returned no monthly outlook."
        )

    outlook = []

    for i, month in enumerate(times[:6]):

        rain = _number(
            monthly.get("precipitation_mean"), i
        )

        rain_anomaly = _number(
            monthly.get("precipitation_anomaly"), i
        )

        temp = _number(
            monthly.get("temperature_2m_mean"), i
        )

        temp_anomaly = _number(
            monthly.get("temperature_2m_anomaly"), i
        )

        soil = _number(
            monthly.get("soil_moisture_0_to_7cm_mean"), i
        )

        soil_anomaly = _number(
            monthly.get("soil_moisture_0_to_7cm_anomaly"), i
        )

        outlook.append({

            "month": month,

            "rainfall": rain,
            "rainfall_anomaly": rain_anomaly,

            "rainfall_trend": _anomaly_label(
                rain_anomaly, "rain"
            ),

            "temperature": temp,
            "temperature_anomaly": temp_anomaly,

            "temperature_trend": _anomaly_label(
                temp_anomaly, "temperature"
            ),

            "soil_moisture": soil,
            "soil_moisture_anomaly": soil_anomaly,

            "advice": _seasonal_farming_advice(
                rain_anomaly,
                soil_anomaly,
                temp_anomaly
            )
        })

    if not outlook:

        raise ValueError(
            "No monthly outlook values were available."
        )

    return outlook


# ============================================================
# SHORT-RANGE FARMING ADVICE
# ============================================================

def generate_farming_advice(current, daily):

    advice = []

    if current["precipitation"] > 0:

        advice.append(
            "Rainfall is currently being recorded. "
            "Check field conditions before carrying out farm operations."
        )

    total_rainfall = sum(
        day["rainfall"] or 0 for day in daily
    )

    if total_rainfall >= 30:

        advice.append(
            "Significant rainfall is forecast over the next three days. "
            "Check drainage systems and monitor fields for waterlogging."
        )

    elif total_rainfall <= 2:

        advice.append(
            "Very little rainfall is forecast over the next three days. "
            "Monitor soil moisture and plan irrigation where available."
        )

    if current["wind_speed"] >= 20:

        advice.append(
            "Wind speeds are relatively high. "
            "Avoid spraying chemicals during unsuitable windy conditions."
        )

    if current["temperature"] >= 35:

        advice.append(
            "High temperatures are being recorded. "
            "Monitor crops for heat stress and check soil moisture."
        )

    if not advice:

        advice.append(
            "Weather conditions appear relatively moderate. "
            "Continue monitoring rainfall and soil moisture."
        )

    return advice


# ============================================================
# FETCH WEATHER FROM OPEN-METEO
# ============================================================

def _fetch_weather(location):

    if not location or not location.strip():

        return {
            "success": False,
            "error": "Please enter a location."
        }

    location = location.strip()

    try:

        # STEP 1: FIND LOCATION

        geo_response = requests.get(
            GEOCODING_URL,
            params={
                "name": location,
                "count": 1,
                "language": "en",
                "format": "json"
            },
            timeout=(5, 15)
        )

        geo_response.raise_for_status()

        locations = geo_response.json().get("results", [])

        if not locations:

            return {
                "success": False,
                "error": f"Could not find the location: {location}"
            }

        place = locations[0]

        latitude = place["latitude"]
        longitude = place["longitude"]

        location_name = place["name"]
        country = place.get("country", "")

        # STEP 2: RETRIEVE CURRENT WEATHER AND FORECAST

        weather_response = requests.get(
            WEATHER_URL,
            params={
                "latitude": latitude,
                "longitude": longitude,

                "current": (
                    "temperature_2m,relative_humidity_2m,"
                    "precipitation,rain,showers,"
                    "weather_code,wind_speed_10m"
                ),

                "daily": (
                    "precipitation_sum,temperature_2m_max,"
                    "temperature_2m_min,"
                    "precipitation_probability_max"
                ),

                "timezone": "auto",
                "forecast_days": 3
            },
            timeout=(5, 15)
        )

        weather_response.raise_for_status()

        weather_data = weather_response.json()

        current_data = weather_data["current"]
        daily_data = weather_data["daily"]

        # STEP 3: PROCESS CURRENT CONDITIONS

        weather_code = current_data["weather_code"]

        current = {

            "temperature": current_data["temperature_2m"],

            "humidity": current_data["relative_humidity_2m"],

            "precipitation": current_data["precipitation"],

            "rain": current_data["rain"],

            "showers": current_data["showers"],

            "wind_speed": current_data["wind_speed_10m"],

            "weather_code": weather_code,

            "condition": get_weather_condition(weather_code)
        }

        # STEP 4: PROCESS THREE-DAY FORECAST

        daily = []

        for index, date in enumerate(daily_data["time"]):

            daily.append({

                "date": date,

                "rainfall": daily_data["precipitation_sum"][index],

                "max_temperature": (
                    daily_data["temperature_2m_max"][index]
                ),

                "min_temperature": (
                    daily_data["temperature_2m_min"][index]
                ),

                "rain_probability": (
                    daily_data["precipitation_probability_max"][index]
                )
            })

        # STEP 5: RETRIEVE SEASONAL OUTLOOK

        seasonal_outlook = None
        seasonal_error = None

        try:

            seasonal_outlook = _get_six_month_outlook(
                latitude,
                longitude
            )

        except (
            requests.exceptions.RequestException,
            ValueError,
            TypeError,
            KeyError
        ):

            logger.exception(
                "Seasonal weather outlook unavailable."
            )

            seasonal_error = (
                "The six-month seasonal outlook is temporarily unavailable. "
                "Current conditions and the three-day forecast are still available."
            )

        # STEP 6: RETURN COMPLETE WEATHER DATA

        return {

            "success": True,

            "location": f"{location_name}, {country}".strip(", "),

            "latitude": latitude,
            "longitude": longitude,

            "timezone": weather_data.get("timezone"),

            "source": "Open-Meteo",

            "seasonal_source": (
                "Open-Meteo / ECMWF seasonal ensemble-mean model"
            ),

            "retrieved_at": datetime.now(timezone.utc).isoformat(),

            "forecast_updated_at": current_data.get("time"),

            "current": current,

            "daily": daily,

            "advice": generate_farming_advice(
                current,
                daily
            ),

            "seasonal_outlook": seasonal_outlook,

            "seasonal_error": seasonal_error,

            "stale": False
        }

    except requests.exceptions.Timeout:

        return {
            "success": False,
            "error": "The weather service took too long to respond."
        }

    except requests.exceptions.RequestException as error:

        logger.exception(
            "WEATHER API CONNECTION FAILURE: %s",
            error
        )

        response = getattr(error, "response", None)

        status_code = (
            response.status_code
            if response is not None
            else None
        )

        retry_after = (
            response.headers.get("Retry-After")
            if response is not None
            else None
        )

        if status_code == 429:

            message = (
                "The weather provider is temporarily limiting requests. "
                "SmartAgri will retry after a cooldown period."
            )

        else:

            message = (
                "Unable to connect to the weather service. Please try again."
            )

        return {

            "success": False,

            "error": message,

            "status_code": status_code,

            "retry_after": retry_after
        }

    except (KeyError, TypeError, ValueError, IndexError):

        logger.exception(
            "Unexpected weather response format."
        )

        return {
            "success": False,
            "error": "The weather service returned unexpected data."
        }


# ============================================================
# WEATHER CACHE AND LAST-KNOWN-GOOD FALLBACK
# ============================================================

def get_weather(location):

    if not location or not location.strip():

        return {
            "success": False,
            "error": "Please enter a location."
        }

    cache_key = location.strip().casefold()

    current_time = time.monotonic()

    # STEP 1: CHECK SUCCESSFUL CACHE

    cached = WEATHER_CACHE.get(cache_key)

    if cached:

        result, saved_time = cached

        if current_time - saved_time < WEATHER_CACHE_TTL:

            logger.info(
                "WEATHER CACHE HIT: %s",
                location
            )

            return copy.deepcopy(result)

    # STEP 2: CHECK FAILURE COOLDOWN

    error_cached = WEATHER_ERROR_CACHE.get(cache_key)

    if error_cached:

        failed_result, failed_time, cooldown = error_cached

        if current_time - failed_time < cooldown:

            logger.warning(
                "WEATHER FAILURE COOLDOWN ACTIVE: %s",
                location
            )

            last_good = WEATHER_LAST_GOOD_CACHE.get(cache_key)

            if last_good:

                stale_result = copy.deepcopy(last_good)

                stale_result["stale"] = True

                stale_result["stale_warning"] = (
                    "STALE WEATHER DATA: The weather provider is temporarily "
                    "unavailable. This is the last successfully retrieved "
                    "forecast, not live weather information."
                )

                return stale_result

            return copy.deepcopy(failed_result)

    # STEP 3: REQUEST FRESH WEATHER

    logger.info(
        "WEATHER API REQUEST: %s",
        location
    )

    result = _fetch_weather(location)

    request_time = time.monotonic()

    # STEP 4: SAVE SUCCESSFUL WEATHER

    if result.get("success"):

        result["stale"] = False

        WEATHER_CACHE[cache_key] = (
            copy.deepcopy(result),
            request_time
        )

        WEATHER_LAST_GOOD_CACHE[cache_key] = copy.deepcopy(result)

        WEATHER_ERROR_CACHE.pop(cache_key, None)

        return result

    # STEP 5: APPLY FAILURE COOLDOWN

    if result.get("status_code") == 429:

        cooldown = WEATHER_429_CACHE_TTL

        retry_after = result.get("retry_after")

        try:

            if retry_after:

                cooldown = max(
                    cooldown,
                    int(retry_after)
                )

        except (ValueError, TypeError):

            pass

    else:

        cooldown = WEATHER_ERROR_CACHE_TTL

    WEATHER_ERROR_CACHE[cache_key] = (
        copy.deepcopy(result),
        request_time,
        cooldown
    )

    # STEP 6: USE LAST SUCCESSFUL FORECAST IF AVAILABLE

    last_good = WEATHER_LAST_GOOD_CACHE.get(cache_key)

    if last_good:

        stale_result = copy.deepcopy(last_good)

        stale_result["stale"] = True

        stale_result["stale_warning"] = (
            "STALE WEATHER DATA: The weather provider is temporarily "
            "unavailable. This is the last successfully retrieved "
            "forecast, not live weather information."
        )

        return stale_result

    # STEP 7: NO PREVIOUS SUCCESSFUL FORECAST EXISTS

    return result
