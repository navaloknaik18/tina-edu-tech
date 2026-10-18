
import os

from flask import Flask, jsonify, request, send_from_directory
from dotenv import load_dotenv
from groq import Groq, APIError

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)

# Load the API key from this project's .env file.
load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)

api_key = os.getenv("GROQ_API_KEY")
client = Groq(api_key=api_key) if api_key else None


@app.route("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/style.css")
def stylesheet():
    response = send_from_directory(BASE_DIR, "style.css")
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/chat", methods=["POST"])
def chat():
    if client is None:
        return jsonify({
            "reply": "The Groq API key is missing. Please check your .env file."
        }), 500

    data = request.get_json(silent=True) or {}
    message = data.get("message", "")

    if not isinstance(message, str) or not message.strip():
        return jsonify({"reply": "Please enter a question for TINA."}), 400

    message = message.strip()

    if len(message) > 4000:
        return jsonify({
            "reply": "Your message is too long. Please keep it under 4000 characters."
        }), 400

    try:
        completion = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are TINA, a friendly AI learning assistant "
                        "for students. Explain concepts clearly, use "
                        "Markdown headings and lists when useful, provide "
                        "examples, and break complex topics into "
                        "beginner-friendly steps. Be encouraging and honest."
                    ),
                },
                {"role": "user", "content": message},
            ],
            max_completion_tokens=1200,
        )

        answer = completion.choices[0].message.content or (
            "Sorry, I could not create a response. Please try again."
        )

        return jsonify({"reply": answer})

    except APIError:
        app.logger.exception("Groq API request failed")
        return jsonify({
            "reply": "TINA could not reach the AI service. Please try again shortly."
        }), 502

    except Exception:
        app.logger.exception("Unexpected error in chat endpoint")
        return jsonify({
            "reply": "Something went wrong. Please try again."
        }), 500


if __name__ == "__main__":
    app.run(debug=True)
