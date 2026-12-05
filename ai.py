"""Write a draft post with Claude or Gemini from chosen library items. Drafts only: nothing is sent."""
import base64
import io
import os

PROVIDERS = ["Claude", "Gemini"]
CLAUDE_MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
GEMINI_MODELS = ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
LANGUAGES = ["English", "Marathi", "Hindi", "English and Marathi", "English and Hindi"]
MAX_IMAGES = 4

SYSTEM = """You write posts for "Maveric Pulse", the WhatsApp channel of Maveric Infotech. Followers \
read on their phones. The channel shares offers, referral offers, practical tech knowledge and \
important updates.

Write one post:
- Short: usually under 120 words, with the main point in the first line.
- WhatsApp formatting only: *bold* and _italic_. No Markdown headings or tables. A few emojis at most.
- Take every price, discount, date, code, link and claim from the library items or the attached \
flyers. Copy codes and links exactly. Followers will act on these, so a made-up detail harms them.
- If the post needs a fact you were not given, write a short placeholder in square brackets, such as \
[last date], for the owner to fill in. Do the same for news: never report an event from memory.
- Do not add a referral or affiliate disclosure; the app appends it.

Reply with the post text only."""


class AIError(Exception):
    """A message that can be shown to the user as it is."""


def build_request(items, category, language, brief):
    lines = [f"Type of post: {category}", f"Language: {language}"]
    if brief.strip():
        lines.append(f"What the owner wants: {brief.strip()}")
    lines.append("\nLibrary items:" if items else "\nNo library items were chosen.")
    for item in items:
        lines.append(f"\n- {item['kind']}: {item['title']}")
        for key, label in (("details", "Details"), ("code", "Code"), ("link", "Link"),
                           ("expires", "Valid till")):
            if item[key].strip():
                lines.append(f"  {label}: {item[key].strip()}")
    return "\n".join(lines)


def encode_image(path):
    """Shrink an image to a modest JPEG so it is cheap to send."""
    from PIL import Image
    with Image.open(path) as picture:
        picture.thumbnail((1568, 1568))
        rgba = picture.convert("RGBA")
    flat = Image.new("RGB", rgba.size, "white")
    flat.paste(rgba, mask=rgba.getchannel("A"))
    out = io.BytesIO()
    flat.save(out, "JPEG", quality=85)
    return base64.standard_b64encode(out.getvalue()).decode("ascii")


def generate(provider, model, key, prompt, image_paths=(), base_url=None):
    """Return the post text. `key` may be empty to use the library's own environment sign-in."""
    try:
        images = [encode_image(p) for p in list(image_paths)[:MAX_IMAGES] if os.path.exists(p)]
    except OSError as exc:
        raise AIError(f"Could not read one of the images: {exc}") from exc
    ask = _claude if provider == "Claude" else _gemini
    text = ask(model, key, prompt, images, base_url).strip()
    if not text:
        raise AIError("The AI returned an empty reply. Try again.")
    return text


def _claude(model, key, prompt, images, base_url):
    import anthropic

    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}
               for data in images]
    content.append({"type": "text", "text": prompt})
    request = {"model": model, "max_tokens": 16000, "system": SYSTEM,
               "output_config": {"effort": "medium"},
               "messages": [{"role": "user", "content": content}]}
    if model != "claude-haiku-5-5":      # if the model declines, the API retries on another one
        request.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    try:
        client = anthropic.Anthropic(api_key=key or None, base_url=base_url, timeout=120.0)
        reply = client.beta.messages.create(**request)
    except anthropic.AuthenticationError as exc:
        raise AIError("Claude did not accept the API key. Check it in Settings.") from exc
    except anthropic.RateLimitError as exc:
        raise AIError("Claude says there are too many requests or no credit left. Try later.") from exc
    except anthropic.APIStatusError as exc:
        raise AIError(f"Claude returned an error ({exc.status_code}): {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise AIError("Could not reach Claude. Check the internet connection.") from exc
    except (anthropic.AnthropicError, TypeError) as exc:      # no key configured at all
        raise AIError(f"Claude is not set up. Add an API key in Settings.\n\n{exc}") from exc
    if reply.stop_reason == "refusal":
        raise AIError("Claude declined to write this post.")
    if reply.stop_reason == "max_tokens":
        raise AIError("The reply was cut off. Try again with fewer items.")
    return "".join(block.text for block in reply.content if block.type == "text")


def _gemini(model, key, prompt, images, base_url):
    from google import genai

    parts = [{"type": "image", "data": data, "mime_type": "image/jpeg"} for data in images]
    parts.append({"type": "text", "text": prompt})
    options = {"timeout": 120_000}
    if base_url:
        options["base_url"] = base_url
    try:
        client = genai.Client(api_key=key or None, http_options=options)
        # store=False: do not keep the request on Google's side for later retrieval
        reply = client.interactions.create(model=model, system_instruction=SYSTEM, input=parts, store=False)
    except Exception as exc:      # the library raises several unrelated error types
        raise AIError(f"Gemini request failed. Check the key, the model name and the internet.\n\n"
                      f"{str(exc)[:400]}") from exc
    if reply.status != "completed":
        raise AIError(f"Gemini did not finish the post (status: {reply.status}).")
    return reply.output_text or ""
