import requests
from datetime import datetime, timezone


GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"


def get_weather_condition(code):
    """Convert a WMO weather code into a readable description."""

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


def generate_farming_advice(current, daily):
    """Generate simple farming guidance from the weather forecast."""

    advice = []

    if current["precipitation"] > 0:
        advice.append(
            "Rainfall is currently being recorded. "
            "Check field conditions before carrying out farm operations."
        )

    total_rainfall = sum(
        day["rainfall"] for day in daily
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


def get_weather(location):
    """
    Retrieve current weather and a three-day forecast
    using the Open-Meteo API.
    """

    if not location or not location.strip():
        return {
            "success": False,
            "error": "Please enter a location."
        }

    location = location.strip()

    try:
        # STEP 1: Find the geographical coordinates.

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
        geo_data = geo_response.json()

        locations = geo_data.get("results", [])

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

        # STEP 2: Retrieve weather information.

        weather_response = requests.get(
            WEATHER_URL,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "current": (
                    "temperature_2m,"
                    "relative_humidity_2m,"
                    "precipitation,"
                    "rain,"
                    "showers,"
                    "weather_code,"
                    "wind_speed_10m"
                ),
                "daily": (
                    "precipitation_sum,"
                    "temperature_2m_max,"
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

        # STEP 3: Organise current weather.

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

        # STEP 4: Organise the three-day forecast.

        daily = []

        for index, date in enumerate(daily_data["time"]):

            daily.append({
                "date": date,
                "rainfall": daily_data["precipitation_sum"][index],
                "max_temperature": daily_data["temperature_2m_max"][index],
                "min_temperature": daily_data["temperature_2m_min"][index],
                "rain_probability": (
                    daily_data["precipitation_probability_max"][index]
                )
            })

        # STEP 5: Generate farming advice.

        advice = generate_farming_advice(current, daily)

        # STEP 6: Return structured results.

        return {
            "success": True,
            "location": f"{location_name}, {country}".strip(", "),
            "latitude": latitude,
            "longitude": longitude,
            "timezone": weather_data.get("timezone"),
            "source": "Open-Meteo",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "forecast_updated_at": weather_data["current"].get("time"),
            "current": current,
            "daily": daily,
            "advice": advice
        }

    except requests.exceptions.Timeout:
        return {
            "success": False,
            "error": "The weather service took too long to respond."
        }

    except requests.exceptions.RequestException:
        return {
            "success": False,
            "error": "Unable to connect to the weather service. Please try again."
        }

    except (KeyError, TypeError, ValueError, IndexError):
        return {
            "success": False,
            "error": "The weather service returned unexpected data."
        }