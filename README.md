# UCP Checkout MCP PoC

This PoC demonstrates UCP Checkout over MCP Streamable HTTP:
- Discovery: GET /.well-known/ucp
- MCP tools: create_checkout, update_checkout, get_checkout, complete_checkout, cancel_checkout

## New features
- Gemini-powered shopping agent with function calling (Vertex AI).
- Lightweight Flask web UI.
- Placeholder checkout continue_url UI for escalation flows.

## Run server
cd server
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000


## Run Gemini agent (CLI)
cd ../agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GOOGLE_CLOUD_PROJECT=your-gcp-project
export GOOGLE_CLOUD_LOCATION=global
python3 gemini_agent.py


## Run Flask web UI
cd ../agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GOOGLE_CLOUD_PROJECT=your-gcp-project
export GOOGLE_CLOUD_LOCATION=global
python3 web_ui.py
