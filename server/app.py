from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.responses import JSONResponse, HTMLResponse, StreamingResponse

from store import InMemoryStore
from ucp_logic import UCP_VERSION, create_checkout_resource, apply_update, complete_checkout, cancel_checkout

app = FastAPI(title="UCP MCP PoC Merchant Server")

store = InMemoryStore()

# --- Config for PoC ---
HOST = "localhost"
PORT = 8000
BASE_HTTPS = f"https://{HOST}:{PORT}"  # UCP continue_url MUST be absolute HTTPS in spec.
MCP_ENDPOINT = f"http://{HOST}:{PORT}/ucp/mcp"  # Transport endpoint (local demo)


def _validate_origin(request: Request) -> None:
    """
    MCP Streamable HTTP security guidance: validate Origin to prevent DNS rebinding,
    and bind to localhost for local runs. For PoC, allow missing Origin, and allow localhost origins.
    """
    origin = request.headers.get("origin")
    if origin is None:
        return
    if "localhost" in origin or "127.0.0.1" in origin:
        return
    raise HTTPException(status_code=403, detail="Forbidden origin")


def _jsonrpc_error(id_value: Any, code: int, message: str, data: Optional[Any] = None) -> Dict[str, Any]:
    err: Dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": id_value, "error": err}


def _require_meta_profile(params: Dict[str, Any]) -> None:
    # UCP MCP binding requires _meta.ucp.profile in every tool invocation.
    meta = params.get("_meta") or {}
    ucp = meta.get("ucp") or {}
    profile = ucp.get("profile")
    if not profile or not isinstance(profile, str):
        raise HTTPException(status_code=400, detail="Missing required params._meta.ucp.profile")


@app.get("/.well-known/ucp")
def well_known_ucp() -> Dict[str, Any]:
    # Discovery format is specified in the Checkout MCP binding (services.dev.ucp.shopping.mcp.schema/endpoint).
    return {
        "ucp": {
            "version": UCP_VERSION,
            "services": {
                "dev.ucp.shopping": {
                    "version": UCP_VERSION,
                    "spec": "https://ucp.dev/specification/overview",
                    "mcp": {
                        "schema": "https://ucp.dev/services/shopping/mcp.openrpc.json",
                        "endpoint": MCP_ENDPOINT,
                    },
                }
            },
            "capabilities": [
                {
                    "name": "dev.ucp.shopping.checkout",
                    "version": UCP_VERSION,
                    "spec": "https://ucp.dev/specification/checkout",
                    "schema": "https://ucp.dev/schemas/shopping/checkout.json",
                },
                {
                    "name": "dev.ucp.shopping.fulfillment",
                    "version": UCP_VERSION,
                    "spec": "https://ucp.dev/specification/fulfillment",
                    "schema": "https://ucp.dev/schemas/shopping/fulfillment.json",
                    "extends": "dev.ucp.shopping.checkout",
                },
            ],
        }
    }


@app.get("/ucp/mcp")
def mcp_get() -> Response:
    """
    MCP Streamable HTTP says the endpoint supports both POST and GET.
    For PoC, expose a tiny SSE "ping" stream so GET is "supported".
    """
    def gen():
        yield "event: ping\ndata: ok\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/ucp/mcp")
async def mcp_post(request: Request) -> Response:
    _validate_origin(request)

    body = await request.json()
    # Support single JSON-RPC request or a batch (array).
    if isinstance(body, list):
        results: List[Any] = []
        for msg in body:
            results.append(_handle_jsonrpc(msg))
        return JSONResponse(results)
    return JSONResponse(_handle_jsonrpc(body))


def _handle_jsonrpc(msg: Dict[str, Any]) -> Dict[str, Any]:
    # Basic JSON-RPC envelope checks
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return _jsonrpc_error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid Request")

    method = msg.get("method")
    params = msg.get("params") or {}
    id_value = msg.get("id")

    if not isinstance(method, str):
        return _jsonrpc_error(id_value, -32600, "Invalid Request: missing method")
    if not isinstance(params, dict):
        return _jsonrpc_error(id_value, -32602, "Invalid params: params must be an object")

    try:
        _require_meta_profile(params)

        if method == "create_checkout":
            return _rpc_create_checkout(id_value, params)
        if method == "get_checkout":
            return _rpc_get_checkout(id_value, params)
        if method == "update_checkout":
            return _rpc_update_checkout(id_value, params)
        if method == "complete_checkout":
            return _rpc_complete_checkout(id_value, params)
        if method == "cancel_checkout":
            return _rpc_cancel_checkout(id_value, params)

        return _jsonrpc_error(id_value, -32601, f"Method not found: {method}")

    except HTTPException as e:
        return _jsonrpc_error(id_value, -32602, "Invalid params", data={"detail": e.detail})
    except Exception as e:
        return _jsonrpc_error(id_value, -32603, "Internal error", data={"detail": str(e)})


def _rpc_create_checkout(id_value: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    idem = params.get("idempotency_key")
    if not idem:
        raise HTTPException(status_code=400, detail="Missing idempotency_key")

    existing = store.get_by_idempotency(idem)
    if existing:
        return {"jsonrpc": "2.0", "id": id_value, "result": existing}

    checkout_id = store.new_checkout_id()
    checkout = create_checkout_resource(checkout_id=checkout_id, params=params, base_https=BASE_HTTPS)
    store.save(checkout, idempotency_key=idem)
    return {"jsonrpc": "2.0", "id": id_value, "result": checkout}


def _rpc_get_checkout(id_value: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    checkout_id = params.get("id")
    if not checkout_id:
        raise HTTPException(status_code=400, detail="Missing id")
    checkout = store.get(checkout_id)
    if not checkout:
        return _jsonrpc_error(id_value, -32004, "Checkout not found")
    return {"jsonrpc": "2.0", "id": id_value, "result": checkout}


def _rpc_update_checkout(id_value: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    checkout_id = params.get("id")
    if not checkout_id:
        raise HTTPException(status_code=400, detail="Missing id")
    checkout = store.get(checkout_id)
    if not checkout:
        return _jsonrpc_error(id_value, -32004, "Checkout not found")

    # Identifier pattern: top-level id; payload MUST NOT contain checkout.id.
    # We'll accept anything but ignore embedded id if someone sends it.
    checkout = apply_update(checkout, params)
    store.save(checkout)
    return {"jsonrpc": "2.0", "id": id_value, "result": checkout}


def _rpc_complete_checkout(id_value: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    checkout_id = params.get("id")
    if not checkout_id:
        raise HTTPException(status_code=400, detail="Missing id")
    checkout = store.get(checkout_id)
    if not checkout:
        return _jsonrpc_error(id_value, -32004, "Checkout not found")

    checkout = complete_checkout(checkout)
    store.save(checkout)
    return {"jsonrpc": "2.0", "id": id_value, "result": checkout}


def _rpc_cancel_checkout(id_value: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    checkout_id = params.get("id")
    if not checkout_id:
        raise HTTPException(status_code=400, detail="Missing id")
    checkout = store.get(checkout_id)
    if not checkout:
        return _jsonrpc_error(id_value, -32004, "Checkout not found")

    checkout = cancel_checkout(checkout)
    store.save(checkout)
    return {"jsonrpc": "2.0", "id": id_value, "result": checkout}


# --- tiny demo UI to make continue_url "real" ---
@app.get("/checkout-ui/{checkout_id}", response_class=HTMLResponse)
def checkout_ui(checkout_id: str) -> HTMLResponse:
    chk = store.get(checkout_id)
    if not chk:
        return HTMLResponse("<h1>Checkout not found</h1>", status_code=404)

    status = chk.get("status")
    msg_html = ""
    for m in chk.get("messages") or []:
        msg_html += f"<li><b>{m.get('severity')}</b> {m.get('code')}: {m.get('content')}</li>"

    return HTMLResponse(
        f"""
        <h1>UCP Checkout UI (PoC)</h1>
        <p><b>Checkout:</b> {checkout_id}</p>
        <p><b>Status:</b> {status}</p>
        <ul>{msg_html}</ul>
        <p>This is a placeholder UI for continue_url handoff.</p>
        """,
        status_code=200,
    )
