"""Live end-to-end verification script for all external API integrations in TINA AI."""

import time
import app as tina_app
from services.api_manager import api_manager


def main():
    client = tina_app.app.test_client()
    endpoints = [
        "/api/health",
        "/api/integrations/status",
        "/api/integrations/academic?q=Newton%27s+laws&subject=physics",
        "/api/integrations/academic?q=aspirin&subject=chemistry",
        "/api/integrations/academic?q=Panthera+tigris&subject=biology",
        "/api/integrations/academic?q=photosynthesis",
        "/api/integrations/math?expr=x%5E2+%2B+3*x&op=derive",
        "/api/integrations/careers/jobs?q=python&location=India",
        "/api/integrations/programming?q=loops&language=Python",
        "/api/integrations/news?q=AI",
        "/api/integrations/books?q=machine+learning",
        "/api/integrations/weather?location=Hyderabad",
        "/api/integrations/media?q=solar+system",
    ]

    print("=== LIVE ENDPOINT VERIFICATION ===")
    for ep in endpoints:
        t0 = time.perf_counter()
        res = client.get(ep)
        dt = round((time.perf_counter() - t0) * 1000)
        data = res.get_json() or {}
        items = data.get("items") or data.get("jobs") or data.get("articles") or data.get("resources") or []
        providers = data.get("providers") or []
        warnings = data.get("warnings") or []
        extra = ""
        if "symbolic_result" in data:
            extra = f"symbolic={data.get('symbolic_result')}"
        elif "weather" in data:
            extra = f"temp={data['weather'].get('temperature_c')}C aqi={data.get('air_quality', {}).get('european_aqi')} agri={bool(data.get('agriculture'))}"
        elif "contests" in data:
            extra = f"contests={len(data.get('contests', []))}"
        print(f"HTTP {res.status_code} | {dt:5d}ms | items={len(items):2d} | providers={providers} | {extra} | warnings={warnings} | {ep}")

    print("\n=== LIVE APIMANAGER ROUTING VERIFICATION ===")
    prompts = [
        "Explain Newton's laws.",
        "Find AI/ML internships.",
        "Show recent AI developments.",
        "Explain Python loops.",
        "Find books about machine learning.",
        "What is the weather today?",
        "What is the weather in Hyderabad?",
    ]
    for prompt in prompts:
        t0 = time.perf_counter()
        routed = api_manager.fetch_context_for_chat(prompt)
        dt = round((time.perf_counter() - t0) * 1000)
        print(f"intent={routed['intent']:12s} | {dt:5d}ms | sources={len(routed['sources']):2d} | ctx_len={len(routed['context']):4d} | {prompt}")


if __name__ == "__main__":
    main()
