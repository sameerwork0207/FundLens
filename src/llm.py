import os

DEFAULT_MODEL = 'openai/gpt-oss-120b'

def generate(query, context):
    key = os.getenv('GROQ_API_KEY', '').strip()
    if not key:
        return None
    try:
        from groq import Groq
        model = os.getenv('GROQ_MODEL', DEFAULT_MODEL).strip() or DEFAULT_MODEL
        client = Groq(api_key=key)
        result = client.chat.completions.create(
            model=model,
            messages=[
                {'role': 'system', 'content': 'Answer accurately using only supplied context. Distinguish portfolio disclosure facts from Yahoo market data. Do not call tools or emit tool-call JSON; market lookups are executed by the application and supplied as context. If information is missing, say so.'},
                {'role': 'user', 'content': f'Question: {query}\n\nContext:\n{context}'},
            ],
            temperature=0.1,
        )
        return result.choices[0].message.content
    except Exception as exc:
        # Keep errors useful to the user without exposing request details or credentials.
        return f'Groq request failed ({type(exc).__name__}). Check the API key, model name, and Groq account limits.'
