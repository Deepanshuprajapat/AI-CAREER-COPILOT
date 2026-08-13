from openai import OpenAI
import json
import os

from db import load_local_env

load_local_env()


def _build_prompt(resume_text, user_goal):
    return f"""
You are a senior software engineer and hiring manager.

Evaluate the resume based on the user's goal.

User goal: "{user_goal}"

STRICT RULES:
- Extract only skills relevant to the goal.
- Remove irrelevant tools.
- Identify real gaps.
- Generate a roadmap only for missing skills.
- Make the output specific to the goal.

Return only JSON:
{{
"skills":[],
"missing_skills":[],
"roadmap":[],
"interview_questions":[]

}}
Resume:
{resume_text}

    """


def _parse_json_response(content):
    start = content.find("{")
    end = content.rfind("}")

    if start == -1 or end == -1:
        raise ValueError("The AI response did not contain JSON.")
    return json.loads(content[start:end + 1])


def _error_result(message):
    return {
        "skills": [],
        "missing_skills": [],
        "roadmap": [],
        "interview_questions": [],
        "error": message,
    }


def _is_quota_error(error):
    message = str(error).lower()
    return (
        "insufficient_quota" in message
        or "credit_balance_exhausted" in message
        or "no credits remaining" in message
        or "error code: 429" in message
    )


def _analyze_with_openai(prompt):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError(
            "OPENAI_API_KEY is not set. Add it to your environment before analyzing a resume."
        )

    client_kwargs = {"api_key": api_key}
    base_url = os.getenv("OPENAI_BASE_URL")
    if base_url:
        client_kwargs["base_url"] = base_url

    client = OpenAI(**client_kwargs)
    response = client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "openai/gpt-4o-mini"),
        temperature=0.3,
        messages=[
            {"role": "system", "content": "You're a strict hiring manager."},
            {"role": "user", "content": prompt},
        ],
    )
    return _parse_json_response(response.choices[0].message.content.strip())


def _analyze_with_gemini(prompt):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is not set. Get a free key at https://aistudio.google.com/apikey"
        )

    from google import genai

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
        contents=prompt,
        config={"temperature": 0.3},
    )
    return _parse_json_response(response.text.strip())


def analyze_resume(resume_text, user_goal):
    prompt = _build_prompt(resume_text, user_goal)
    provider = os.getenv("AI_PROVIDER", "openai").strip().lower()

    try:
        if provider == "gemini":
            return _analyze_with_gemini(prompt)
        return _analyze_with_openai(prompt)
    except Exception as error:
        if provider != "gemini" and _is_quota_error(error):
            gemini_key = os.getenv("GEMINI_API_KEY")
            if gemini_key:
                try:
                    return _analyze_with_gemini(prompt)
                except Exception as gemini_error:
                    return _error_result(str(gemini_error))

            return _error_result(
                "OpenAI credits are exhausted. Either add credits at "
                "https://platform.openai.com/settings/organization/billing "
                "or add a free GEMINI_API_KEY from https://aistudio.google.com/apikey "
                "and set AI_PROVIDER=gemini in your .env file."
            )

        return _error_result(str(error))
