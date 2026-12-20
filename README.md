# Sam — personal AI assistant

A personal assistant written in Python that you can talk to by voice, by typing, or through a small web API.

**Status: Version 1, in development. Not every planned feature exists yet.**

## What works

- Speech recognition (faster-whisper) and spoken replies (macOS `say`)
- Conversations with an AI model on Groq, through the OpenAI SDK. The model is chosen by `GROQ_MODEL` in `.env`: `openai/gpt-oss-20b` is the fast, small default and `openai/gpt-oss-120b` is a larger one that is better at hard problems but slower. In typed chat and on the phone page Sam gives longer, formatted answers (working for maths, code in code blocks); voice answers stay short.
- Long-term memory in SQLite: "Remember that…", "What do you remember?", "Forget that…" (asks for confirmation)
- Web search (Tavily) for current information. By default Sam writes a short answer in which every part cites numbered quotes, and shows those exact quotes, titles, dates and links underneath. Python checks that each citation is a real quote and that every number and name in the answer appears in the cited quotes, and drops any part that fails. Set `SAM_WEB_ANSWER_STYLE=quotes` in `.env` to show only the quotes, with no written answer.
- Sketches: say or type "draw a lighthouse", "sketch ..." or "/draw ...". The model writes an SVG drawing, Python rebuilds it from a short list of harmless shapes (scripts, images, links and styles are removed), and it is shown on the phone page, or saved to `~/Pictures/Sam sketches` and opened on your Mac from typed chat and voice. Drawings are simple line art, not photographs, and quality depends on the model.
- Optional "Hey Sam" mode (`--wake`). Sam transcribes each phrase on your Mac with a larger Whisper model (`small.en`, about 460 MB, downloaded on first use) that is told to expect "Hey Sam", and acts only if the text starts with it; other speech is dropped without being printed or kept. In a test on one speaker, the plain `base` model heard "Hey Sam" 0 times in 5 and this setup heard it 5 times in 5, so wake mode needs the larger model. `python -m voice.wake_lab` repeats that comparison This is a text check, not a dedicated wake-word engine, so it uses more CPU, can miss or mishear the phrase, and does not hear speech while Sam is busy
- The same assistant behind the voice app, a typed chat, and a FastAPI backend

## What the answers do and do not guarantee

**Web answers.** The written answer is AI-generated. The checks catch invented quotes, links, numbers and names, but they cannot prove that a quote really supports the wording, and they cannot tell whether the pages themselves are correct. Negations ("not", "denied") are not checked. Always read the quotes and open the links for anything important. Sites known for user-submitted answers are only used when nothing else is found; that list is a rule of thumb, not a credibility score.

**Answers without a web search** come from the model's own knowledge. They carry no sources and can be wrong, especially for recent events, exact figures and hard maths or code. Sam searches the web for questions that look like they need current information, but that decision is not perfect.

## Using Sam from your phone (Android or iPhone, through a web page)

Sam serves a chat page at `/app`. Your phone reaches it through Tailscale, which gives your own devices a private, encrypted link to your Mac. The Mac must be on, awake and running Sam. This is a web page, not a native app, so it cannot listen for "Hey Sam" in the background.

1. Install Tailscale on the Mac (the Standalone download from tailscale.com is the one Tailscale recommends) and on the phone, and sign in to the same account on both.
2. In the Tailscale admin console (DNS page), turn on MagicDNS and HTTPS Certificates. The phone's microphone and clipboard features need the HTTPS address.
3. On the Mac, run once: `TAILSCALE_BE_CLI=1 /Applications/Tailscale.app/Contents/MacOS/Tailscale serve --bg 8000`. It prints your Sam address, `https://<your-mac>.<your-tailnet>.ts.net`.
4. Start Sam: `bash app/phone.sh`. The first run creates an access token in `.env` and shows it once; `bash app/phone.sh --show-token` shows it again.
5. On the phone, open `<your address>/app` and enter the token.

Safety: the server listens on 127.0.0.1 only, the chat refuses requests without the token, and the page treats Sam's answers as plain text. Do not use `tailscale funnel`, which would put Sam on the public internet.

## Not built yet

A dedicated wake-word engine, Mac app and file automation, browser automation, Android and iOS apps. The `actions/`, `core/` and `interface/` folders are placeholders.

## Setup (macOS, Python 3.14)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Create a file named `.env` in this folder (see `.env.example`) with `GROQ_API_KEY`, `GROQ_MODEL` and `TAVILY_API_KEY`. Never commit this file or share its contents.

## Run

```bash
.venv/bin/python chat.py                              # type to Sam
.venv/bin/python -m voice.assistant_voice_test        # talk to Sam (always listening)
.venv/bin/python -m voice.assistant_voice_test --wake # talk to Sam, starting with "Hey Sam"
.venv/bin/python -m uvicorn app.main:app --port 8000  # web API (needs SAM_API_TOKEN)
bash app/phone.sh                                     # web API for your phone
.venv/bin/python -m voice.test_voice                  # microphone + speech test only
```

The web API's `/chat` needs the `SAM_API_TOKEN` from `.env` (see the phone section). Never put the token or `.env` on GitHub.

## Test

```bash
.venv/bin/python -m unittest discover -s tests
```

These tests use fake services, so they do not use your API keys.
