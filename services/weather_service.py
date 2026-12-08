"""Weather, air quality, and agriculture-environment service (Open-Meteo + NASA POWER)."""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from config.api_config import APIConfig
from services.http_client import ExternalAPIError, fetch_json, safe_str

WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    80: "Rain showers",
    95: "Thunderstorm",
}


def geocode_location(location: str) -> Dict[str, Any]:
    """Resolve a user-supplied city or place name into coordinates via Open-Meteo Geocoding."""
    loc = safe_str(location, 100)
    if not loc:
        raise ExternalAPIError("Provide a city or location name to check weather.", status_code=400, provider="Open-Meteo")

    data = fetch_json(
        APIConfig.OPEN_METEO_GEOCODE_URL,
        provider="Open-Meteo Geocoding",
        params={"name": loc, "count": 1, "language": "en", "format": "json"},
        timeout=APIConfig.SLOW_API_TIMEOUT,
        cache_ttl=APIConfig.TTL_WEATHER,
        expect_type=dict,
    )
    results = data.get("results") or []
    if not results:
        raise ExternalAPIError(f"Could not find location '{loc}'.", status_code=404, provider="Open-Meteo Geocoding")

    top = results[0]
    parts = [top.get("name"), top.get("admin1"), top.get("country")]
    return {
        "name": ", ".join(p for p in parts if p),
        "latitude": float(top["latitude"]),
        "longitude": float(top["longitude"]),
        "timezone": safe_str(top.get("timezone"), 60) or "auto",
    }


def get_weather_and_environment(
    location: str = "",
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    include_agri: bool = True,
) -> Dict[str, Any]:
    """Retrieve weather, air quality, and agricultural soil/solar data for a user-provided location."""
    if lat is not None and lon is not None:
        try:
            latitude = float(lat)
            longitude = float(lon)
        except (TypeError, ValueError) as exc:
            raise ExternalAPIError("Invalid coordinates.", status_code=400, provider="Weather") from exc
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ExternalAPIError("Coordinates out of valid range.", status_code=400, provider="Weather")
        resolved = {"name": safe_str(location, 100) or f"{latitude:.2f}, {longitude:.2f}", "latitude": latitude, "longitude": longitude, "timezone": "auto"}
    elif safe_str(location, 100):
        resolved = geocode_location(location)
    else:
        raise ExternalAPIError(
            "Please provide a city or location name (TINA only checks weather for a location you provide).",
            status_code=400,
            provider="Weather",
        )

    forecast_params: Dict[str, Any] = {
        "latitude": resolved["latitude"],
        "longitude": resolved["longitude"],
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
        "forecast_days": 3,
        "timezone": resolved["timezone"],
    }
    if include_agri:
        forecast_params["hourly"] = "soil_temperature_0cm,soil_moisture_0_to_1cm"

    weather_data = fetch_json(
        APIConfig.OPEN_METEO_FORECAST_URL,
        provider="Open-Meteo",
        params=forecast_params,
        timeout=APIConfig.SLOW_API_TIMEOUT,
        cache_ttl=APIConfig.TTL_WEATHER,
        expect_type=dict,
    )

    current = weather_data.get("current", {})
    code = current.get("weather_code")
    weather_summary = {
        "temperature_c": current.get("temperature_2m"),
        "feels_like_c": current.get("apparent_temperature"),
        "humidity_pct": current.get("relative_humidity_2m"),
        "precipitation_mm": current.get("precipitation"),
        "wind_speed_kmh": current.get("wind_speed_10m"),
        "condition": WEATHER_CODES.get(code, "Observed weather"),
        "observed_at": safe_str(current.get("time"), 40),
    }

    air_quality: Dict[str, Any] = {}
    warnings = []
    try:
        aqi_data = fetch_json(
            APIConfig.OPEN_METEO_AQI_URL,
            provider="Open-Meteo Air Quality",
            params={
                "latitude": resolved["latitude"],
                "longitude": resolved["longitude"],
                "current": "pm10,pm2_5,european_aqi",
            },
            timeout=APIConfig.SLOW_API_TIMEOUT,
            cache_ttl=APIConfig.TTL_WEATHER,
            expect_type=dict,
        )
        aqi_cur = aqi_data.get("current", {})
        air_quality = {
            "european_aqi": aqi_cur.get("european_aqi"),
            "pm2_5": aqi_cur.get("pm2_5"),
            "pm10": aqi_cur.get("pm10"),
        }
    except ExternalAPIError as exc:
        warnings.append(exc.message)

    agriculture: Dict[str, Any] = {}
    if include_agri:
        hourly = weather_data.get("hourly", {})
        soil_temps = [v for v in (hourly.get("soil_temperature_0cm") or []) if v is not None]
        soil_moist = [v for v in (hourly.get("soil_moisture_0_to_1cm") or []) if v is not None]
        if soil_temps:
            agriculture["surface_soil_temp_c"] = soil_temps[0]
        if soil_moist:
            agriculture["surface_soil_moisture_m3_m3"] = soil_moist[0]

        # Query NASA POWER for recent 3-day agricultural solar & precipitation metrics
        try:
            end_dt = datetime.now(timezone.utc).date() - timedelta(days=3)
            start_dt = end_dt - timedelta(days=2)
            nasa_data = fetch_json(
                APIConfig.NASA_POWER_DAILY_URL,
                provider="NASA POWER",
                params={
                    "parameters": "T2M,PRECTOTCORR,ALLSKY_SFC_SW_DWN",
                    "community": "AG",
                    "longitude": round(resolved["longitude"], 4),
                    "latitude": round(resolved["latitude"], 4),
                    "start": start_dt.strftime("%Y%m%d"),
                    "end": end_dt.strftime("%Y%m%d"),
                    "format": "JSON",
                },
                timeout=APIConfig.SLOW_API_TIMEOUT,
                cache_ttl=APIConfig.TTL_WEATHER,
                expect_type=dict,
            )
            params_block = nasa_data.get("properties", {}).get("parameter", {})
            solar_vals = [v for v in (params_block.get("ALLSKY_SFC_SW_DWN") or {}).values() if isinstance(v, (int, float)) and v >= 0]
            if solar_vals:
                agriculture["nasa_solar_irradiance_kwh_m2_day"] = round(sum(solar_vals) / len(solar_vals), 2)
        except ExternalAPIError as exc:
            warnings.append(exc.message)

    sources = [
        {"title": "Open-Meteo Weather & Air Quality", "url": "https://open-meteo.com/"},
    ]
    if agriculture.get("nasa_solar_irradiance_kwh_m2_day") is not None:
        sources.append({"title": "NASA POWER Agroclimatology", "url": "https://power.larc.nasa.gov/"})

    return {
        "success": True,
        "location": resolved,
        "weather": weather_summary,
        "air_quality": air_quality,
        "agriculture": agriculture,
        "sources": sources,
        "warnings": warnings,
    }
