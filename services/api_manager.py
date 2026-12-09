"""Central intelligent API manager routing student queries to the right external service."""

import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from services import (
    books_service,
    career_service,
    education_service,
    media_service,
    news_service,
    programming_service,
    weather_service,
)
from services.http_client import ExternalAPIError, safe_str

logger = logging.getLogger("tina.api_manager")

VALID_INTENTS = {
    "academic",
    "math",
    "chemistry",
    "biology",
    "career",
    "programming",
    "news",
    "books",
    "weather",
    "media",
    "image_generate",
    "general",
}

_IMAGE_GEN_VERBS = r"(?:generate|create|draw|illustrate|render|sketch|design|make|produce|visualize)"
_IMAGE_GEN_NOUNS = r"(?:image|illustration|diagram|picture|artwork|3d\s*model(?:-style)?|visual|infographic|poster|chart|photo|sketch)"
_IMAGE_GEN_PATTERN = re.compile(
    rf"\b{_IMAGE_GEN_VERBS}\b(?:\s+[\w-]+){{0,5}}\s+\b{_IMAGE_GEN_NOUNS}\b"
    rf"|\b(?:draw|sketch|illustrate)\s+(?:a|an|the)\s+[\w-]+",
    re.I,
)


class APIManager:
    """Intent-aware router that selects only relevant services and provides graceful fallback."""

    def _rule_based_intent(self, question: str) -> Tuple[str, Dict[str, Any]]:
        q = question.lower().strip()

        # Pure greetings or meta-questions need no external API calls
        if len(q.split()) <= 4 and re.search(r"\b(hi|hello|hey|thanks|thank you|who are you)\b", q):
            return "general", {}

        if _IMAGE_GEN_PATTERN.search(q):
            return "image_generate", {"prompt": safe_str(question, 1000)}

        if any(w in q for w in ("weather", "forecast", "temperature", "rain", "humidity", "air quality", "aqi", "soil moisture", "climate in")):
            loc_match = re.search(r"\b(?:in|for|at)\s+([a-zA-Z\s,]{2,40})[?.!]*$", question.strip(), re.I)
            loc = safe_str(loc_match.group(1), 60).strip(" ?.,!") if loc_match else ""
            if loc.lower() in ("today", "tomorrow", "now", "this week"):
                loc = ""
            return "weather", {"location": loc}

        if any(w in q for w in ("job", "jobs", "internship", "internships", "hiring", "career opening", "vacancy", "vacancies")):
            return "career", {"location": "India" if "india" in q or "intern" in q else "India"}

        if any(w in q for w in ("latest news", "recent ai", "tech news", "ai development", "news", "headlines", "developments in ai", "space news")):
            return "news", {}

        if any(w in q for w in ("book", "books", "research paper", "papers", "arxiv", "journal", "textbook", "reading list")):
            return "books", {}

        if any(w in q for w in ("derive ", "integrate ", "differentiate", "factor ", "simplify ", "calculate ", "evaluate ")):
            return "math", {}

        if any(w in q for w in ("python", "javascript", "c++", "html", "css", "sql", "code", "loop", "function", "algorithm", "programming", "codeforces", "contest", "mdn", "git")):
            return "programming", {}

        if any(w in q for w in ("molecule", "chemical", "compound", "molar", "iupac", "chemistry", "acid", "reaction", "periodic")):
            return "chemistry", {}

        if any(w in q for w in ("species", "taxonomy", "cell", "biology", "organism", "photosynthesis", "mitosis", "genetics")):
            return "biology", {}

        if any(w in q for w in ("image of", "images of", "illustration", "diagram of", "nasa photo", "nasa video")):
            return "media", {}

        if any(w in q for w in ("explain", "what is", "how does", "newton", "law", "physics", "theorem", "gravity", "thermodynamics", "isro", "define", "meaning of")):
            return "academic", {}

        return "general", {}

    def classify_intent(self, question: str, ai_client: Any = None, model: Optional[str] = None) -> Tuple[str, Dict[str, Any]]:
        """Determine user intent using deterministic rules first, with optional AI refinement."""
        intent, params = self._rule_based_intent(question)
        if intent != "general" or ai_client is None or not model:
            return intent, params

        # Only ask Groq to classify ambiguous non-trivial questions
        if len(question.split()) < 4:
            return "general", {}

        try:
            completion = ai_client.chat.completions.create(
                model=model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Classify the student query into ONE intent from: "
                            "academic, math, chemistry, biology, career, programming, news, books, weather, media, general. "
                            "Respond ONLY with JSON: {\"intent\": \"...\", \"query\": \"...\", \"location\": \"...\"}. "
                            "Choose 'general' for personal study plans, creative advice, or conversational prompts that do not need external lookup."
                        ),
                    },
                    {"role": "user", "content": question[:500]},
                ],
                max_completion_tokens=120,
                temperature=0.0,
            )
            raw = (completion.choices[0].message.content or "").strip()
            match = re.search(r"\{[\s\S]*\}", raw)
            if match:
                parsed = json.loads(match.group(0))
                ai_intent = str(parsed.get("intent", "general")).lower().strip()
                if ai_intent in VALID_INTENTS:
                    return ai_intent, {
                        "query": safe_str(parsed.get("query"), 120),
                        "location": safe_str(parsed.get("location"), 60),
                    }
        except Exception as exc:
            logger.debug("Intent classification fallback to rules: %s", type(exc).__name__)

        return intent, params

    def _clean_search_query(self, question: str, prefixes: Tuple[str, ...]) -> str:
        text = question.strip().rstrip("?!.")
        lower = text.lower()
        for prefix in prefixes:
            if lower.startswith(prefix):
                text = text[len(prefix):].strip()
                break
        return safe_str(text, 120) or safe_str(question, 120)

    def fetch_context_for_chat(
        self,
        question: str,
        ai_client: Any = None,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Route a user question to the single most relevant service and return verified context + sources."""
        intent, params = self.classify_intent(question, ai_client=ai_client, model=model)
        if intent == "general":
            return {"intent": "general", "context": "", "sources": []}

        sources: List[Dict[str, str]] = []
        lines: List[str] = []
        query = params.get("query") or self._clean_search_query(
            question,
            (
                "explain ", "what is ", "what are ", "tell me about ", "find ",
                "show recent ", "show ", "search ", "recommend ",
            ),
        )

        try:
            if intent == "weather":
                location = params.get("location") or ""
                if not location:
                    return {
                        "intent": "weather",
                        "context": "The student asked about weather/environment without specifying a city or coordinates. Ask the student which city or location they want checked; do not guess their location.",
                        "sources": [],
                    }
                data = weather_service.get_weather_and_environment(location=location, include_agri=True)
                w = data["weather"]
                aq = data.get("air_quality") or {}
                ag = data.get("agriculture") or {}
                lines.append(
                    f"Weather for {data['location']['name']} (observed {w.get('observed_at')}): "
                    f"{w.get('condition')}, Temp {w.get('temperature_c')}°C (feels {w.get('feels_like_c')}°C), "
                    f"Humidity {w.get('humidity_pct')}%, Wind {w.get('wind_speed_kmh')} km/h."
                )
                if aq:
                    lines.append(f"Air quality: European AQI {aq.get('european_aqi')}, PM2.5 {aq.get('pm2_5')}, PM10 {aq.get('pm10')}.")
                if ag:
                    lines.append(f"Agriculture metrics: {json.dumps(ag)}")
                sources.extend(data.get("sources", []))

            elif intent == "career":
                data = career_service.search_jobs(query=query, location=params.get("location") or "India", limit=5)
                for job in data.get("jobs", []):
                    lines.append(f"- {job['title']} at {job['company']} ({job['location']}) [{job['source']}]: {job['url']}")
                    sources.append({"title": f"{job['title']} — {job['company']}", "url": job["url"], "provider": job["source"]})

            elif intent == "news":
                data = news_service.get_news_updates(query=query, limit=5)
                for art in data.get("articles", []):
                    lines.append(f"- {art['title']} ({art.get('published_at', '')[:10]}) [{art['source']}]: {art['url']}")
                    sources.append({"title": art["title"], "url": art["url"], "provider": art["source"]})

            elif intent == "books":
                data = books_service.search_books_and_papers(query=query, limit=5)
                for item in data.get("items", []):
                    lines.append(f"- [{item['kind']}] {item['title']} by {item['authors']} ({item.get('year', '')}) [{item['source']}]: {item['url']}")
                    sources.append({"title": item["title"], "url": item["url"], "provider": item["source"]})

            elif intent == "programming":
                data = programming_service.search_programming_resources(query=query, include_contests=False)
                for res in data.get("resources", [])[:5]:
                    lines.append(f"- {res['title']} [{res['source']}]: {res['summary']} ({res['url']})")
                    sources.append({"title": res["title"], "url": res["url"], "provider": res["source"]})

            elif intent == "math":
                # Try direct expression extraction if present; fall back to Wikipedia concept lookup
                expr_match = re.search(r"([0-9xXyYzZ\^\+\-\*\/\(\)\.\s]{3,60})$", question.strip())
                if expr_match and any(ch in expr_match.group(1) for ch in "+-*/^"):
                    op = "derive" if "deriv" in question.lower() else ("integrate" if "integr" in question.lower() else ("factor" if "factor" in question.lower() else "simplify"))
                    res = education_service.evaluate_math(expr_match.group(1).strip(), operation=op)
                    lines.append(f"Math API ({op} of `{res['expression']}`): symbolic={res.get('symbolic_result', 'N/A')}, numeric={res.get('numeric_result', 'N/A')}")
                    sources.extend(res.get("sources", []))
                else:
                    wiki = education_service.search_wikipedia(query, limit=3)
                    for item in wiki:
                        lines.append(f"- {item['title']}: {item['summary']} ({item['url']})")
                        sources.append({"title": item["title"], "url": item["url"], "provider": item["source"]})

            elif intent == "chemistry":
                data = education_service.search_academic_resources(query=query, subject="chemistry", limit=4)
                for item in data.get("items", []):
                    lines.append(f"- {item['title']} [{item['source']}]: {item['description']} ({item['url']})")
                    sources.append({"title": item["title"], "url": item["url"], "provider": item["source"]})

            elif intent == "biology":
                data = education_service.search_academic_resources(query=query, subject="biology", limit=4)
                for item in data.get("items", []):
                    lines.append(f"- {item['title']} [{item['source']}]: {item['description']} ({item['url']})")
                    sources.append({"title": item["title"], "url": item["url"], "provider": item["source"]})

            elif intent == "media":
                data = media_service.search_educational_media(query=query, limit=4)
                for item in data.get("items", []):
                    lines.append(f"- [{item['kind']}] {item['title']} ({item['license']}) [{item['source']}]: {item['url']}")
                    sources.append({"title": item["title"], "url": item["url"], "provider": item["source"]})

            elif intent == "academic":
                data = education_service.search_academic_resources(query=query, subject="all", limit=4)
                for item in data.get("items", []):
                    lines.append(f"- {item['title']} [{item['source']}]: {item['description']} ({item['url']})")
                    sources.append({"title": item["title"], "url": item["url"], "provider": item["source"]})

        except ExternalAPIError as exc:
            logger.info("Service fallback for intent=%s: %s", intent, exc.message)
            return {"intent": intent, "context": "", "sources": []}

        # Deduplicate sources by URL
        seen_urls = set()
        unique_sources = []
        for src in sources:
            u = src.get("url")
            if u and u not in seen_urls:
                seen_urls.add(u)
                unique_sources.append(src)

        context_text = "\n".join(lines)
        return {
            "intent": intent,
            "context": context_text,
            "sources": unique_sources[:6],
        }


api_manager = APIManager()
