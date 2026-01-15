"""
Google Gemini Shopping Agent for UCP

A conversational AI agent powered by Google Gemini that helps users
shop through the UCP (Unified Commerce Protocol) checkout flow.
"""

from __future__ import annotations

import json
import uuid
import os
from typing import Any, Optional

import requests
import vertexai
from vertexai.generative_models import (
    GenerativeModel,
    Part,
    FunctionDeclaration,
    Tool,
)

# ─────────────────────────────────────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────────────────────────────────────

UCP_BASE = "http://localhost:8000"
PLATFORM_PROFILE = "https://platform.example/profiles/v2026-01/shopping-agent.json"

# Google Cloud configuration - uses Application Default Credentials
PROJECT_ID = os.environ.get("GOOGLE_CLOUD_PROJECT", os.environ.get("PROJECT_ID", ""))
LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION", "global")

# ─────────────────────────────────────────────────────────────────────────────
# UCP Client Functions
# ─────────────────────────────────────────────────────────────────────────────

def discover_mcp_endpoint(base_url: str) -> str:
    """Discover the MCP endpoint from UCP well-known endpoint."""
    r = requests.get(f"{base_url}/.well-known/ucp", timeout=10)
    r.raise_for_status()
    prof = r.json()
    return prof["ucp"]["services"]["dev.ucp.shopping"]["mcp"]["endpoint"]


def rpc_call(endpoint: str, method: str, params: dict, rpc_id: int = 1) -> dict:
    """Make a JSON-RPC call to the UCP MCP endpoint."""
    payload = {"jsonrpc": "2.0", "id": rpc_id, "method": method, "params": params}
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    r = requests.post(endpoint, headers=headers, data=json.dumps(payload), timeout=15)
    r.raise_for_status()
    out = r.json()
    if "error" in out:
        raise RuntimeError(f"RPC error: {out['error']}")
    return out["result"]


def meta() -> dict:
    """Return UCP metadata required for every request."""
    return {"_meta": {"ucp": {"profile": PLATFORM_PROFILE}}}


# ─────────────────────────────────────────────────────────────────────────────
# UCP Tool Functions (for Gemini Function Calling)
# ─────────────────────────────────────────────────────────────────────────────

class UCPShoppingTools:
    """UCP shopping tools that Gemini can call."""
    
    def __init__(self):
        self.endpoint = discover_mcp_endpoint(UCP_BASE)
        self.current_checkout: Optional[dict] = None
        self.rpc_counter = 0
        
        # Available products catalog (from server)
        self.catalog = {
            "item_123": {"id": "item_123", "name": "Blue Jeans", "price": 50.00},
            "item_456": {"id": "item_456", "name": "White Sneakers", "price": 75.00},
        }
    
    def _next_rpc_id(self) -> int:
        self.rpc_counter += 1
        return self.rpc_counter
    
    def list_products(self) -> str:
        """List all available products."""
        products = []
        for item_id, item in self.catalog.items():
            products.append(f"- {item['name']} (ID: {item_id}) - ${item['price']:.2f}")
        return "Available products:\n" + "\n".join(products)
    
    def create_checkout(
        self, 
        item_ids: list[str], 
        quantities: list[int],
        buyer_email: str,
        buyer_first_name: str,
        buyer_last_name: str,
        street_address: str,
        city: str,
        state: str,
        postal_code: str,
        country: str = "US"
    ) -> str:
        """Create a new checkout with items and shipping address."""
        line_items = [
            {"item": {"id": item_id}, "quantity": qty}
            for item_id, qty in zip(item_ids, quantities)
        ]
        
        params = {
            **meta(),
            "idempotency_key": str(uuid.uuid4()),
            "buyer": {
                "email": buyer_email,
                "first_name": buyer_first_name,
                "last_name": buyer_last_name,
            },
            "line_items": line_items,
            "currency": "USD",
            "fulfillment": {
                "methods": [{
                    "type": "shipping",
                    "destinations": [{
                        "street_address": street_address,
                        "address_locality": city,
                        "address_region": state,
                        "postal_code": postal_code,
                        "address_country": country,
                    }]
                }]
            },
            "payment": {},
        }
        
        self.current_checkout = rpc_call(self.endpoint, "create_checkout", params, self._next_rpc_id())
        return self._format_checkout_status()
    
    def get_shipping_options(self) -> str:
        """Get available shipping options for current checkout."""
        if not self.current_checkout:
            return "No active checkout. Please create a checkout first."
        
        try:
            options = self.current_checkout["fulfillment"]["methods"][0]["groups"][0]["options"]
            result = "Available shipping options:\n"
            for opt in options:
                price = opt["totals"][0]["amount"] / 100  # cents to dollars
                result += f"- {opt['title']} (ID: {opt['id']}) - ${price:.2f}: {opt['description']}\n"
            return result
        except (KeyError, IndexError):
            return "Could not retrieve shipping options."
    
    def select_shipping(self, option_id: str) -> str:
        """Select a shipping option (e.g., 'standard' or 'express')."""
        if not self.current_checkout:
            return "No active checkout. Please create a checkout first."
        
        checkout = self.current_checkout
        checkout["fulfillment"]["methods"][0]["groups"][0]["selected_option_id"] = option_id
        
        params = {
            **meta(),
            "id": checkout["id"],
            "buyer": checkout.get("buyer"),
            "fulfillment": checkout.get("fulfillment"),
            "payment": checkout.get("payment"),
            "line_items": [
                {"item": {"id": li["item"]["id"]}, "quantity": li["quantity"]}
                for li in checkout.get("line_items", [])
            ],
            "currency": checkout.get("currency", "USD"),
        }
        
        self.current_checkout = rpc_call(self.endpoint, "update_checkout", params, self._next_rpc_id())
        return f"Shipping option '{option_id}' selected.\n" + self._format_checkout_status()
    
    def add_payment(self, card_token: str = "tok_demo_visa_4242") -> str:
        """Add a payment method to the checkout."""
        if not self.current_checkout:
            return "No active checkout. Please create a checkout first."
        
        checkout = self.current_checkout
        checkout["payment"]["instruments"] = [{
            "type": "card_token",
            "token": card_token,
        }]
        
        params = {
            **meta(),
            "id": checkout["id"],
            "buyer": checkout.get("buyer"),
            "fulfillment": checkout.get("fulfillment"),
            "payment": checkout.get("payment"),
            "line_items": [
                {"item": {"id": li["item"]["id"]}, "quantity": li["quantity"]}
                for li in checkout.get("line_items", [])
            ],
            "currency": checkout.get("currency", "USD"),
        }
        
        self.current_checkout = rpc_call(self.endpoint, "update_checkout", params, self._next_rpc_id())
        return "Payment method added.\n" + self._format_checkout_status()
    
    def complete_checkout(self) -> str:
        """Complete the checkout and place the order."""
        if not self.current_checkout:
            return "No active checkout. Please create a checkout first."
        
        if self.current_checkout.get("status") != "ready_for_complete":
            return f"Checkout not ready. Current status: {self.current_checkout.get('status')}. " + self._format_messages()
        
        params = {**meta(), "id": self.current_checkout["id"]}
        self.current_checkout = rpc_call(self.endpoint, "complete_checkout", params, self._next_rpc_id())
        
        if self.current_checkout.get("status") == "completed":
            confirmation = self.current_checkout.get("order_confirmation", {})
            return (
                f"🎉 Order placed successfully!\n"
                f"Order ID: {confirmation.get('order_id')}\n"
                f"Total: ${confirmation.get('total', 0) / 100:.2f} {confirmation.get('currency', 'USD')}\n"
                f"Placed at: {confirmation.get('placed_at')}"
            )
        return self._format_checkout_status()
    
    def cancel_checkout(self) -> str:
        """Cancel the current checkout."""
        if not self.current_checkout:
            return "No active checkout to cancel."
        
        params = {**meta(), "id": self.current_checkout["id"]}
        self.current_checkout = rpc_call(self.endpoint, "cancel_checkout", params, self._next_rpc_id())
        result = "Checkout canceled."
        self.current_checkout = None
        return result
    
    def get_checkout_status(self) -> str:
        """Get the current checkout status and details."""
        if not self.current_checkout:
            return "No active checkout."
        return self._format_checkout_status()
    
    def _format_checkout_status(self) -> str:
        """Format checkout status for display."""
        if not self.current_checkout:
            return "No active checkout."
        
        c = self.current_checkout
        lines = [
            f"Checkout ID: {c.get('id')}",
            f"Status: {c.get('status')}",
            "",
            "Items:",
        ]
        
        for li in c.get("line_items", []):
            item = li.get("item", {})
            total = next((t["amount"] for t in li.get("totals", []) if t["type"] == "total"), 0)
            lines.append(f"  - {item.get('title')} x{li.get('quantity')} = ${total / 100:.2f}")
        
        lines.append("")
        lines.append("Totals:")
        for t in c.get("totals", []):
            label = t.get("display_text") or t.get("type").title()
            lines.append(f"  {label}: ${t.get('amount', 0) / 100:.2f}")
        
        lines.append("")
        lines.append(self._format_messages())
        
        return "\n".join(lines)
    
    def _format_messages(self) -> str:
        """Format checkout messages."""
        if not self.current_checkout:
            return ""
        messages = self.current_checkout.get("messages", [])
        if not messages:
            return "No issues."
        result = "Issues to resolve:\n"
        for m in messages:
            result += f"  - [{m.get('severity')}] {m.get('content')}\n"
        return result


# ─────────────────────────────────────────────────────────────────────────────
# Gemini Agent (Vertex AI with Application Default Credentials)
# ─────────────────────────────────────────────────────────────────────────────

def get_function_declarations() -> list[FunctionDeclaration]:
    """Define tools for Gemini function calling using Vertex AI SDK."""
    return [
        FunctionDeclaration(
            name="list_products",
            description="List all available products in the catalog",
            parameters={
                "type": "object",
                "properties": {},
            },
        ),
        FunctionDeclaration(
            name="create_checkout",
            description="Create a new checkout with items, buyer info, and shipping address",
            parameters={
                "type": "object",
                "properties": {
                    "item_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of product IDs to purchase (e.g., ['item_123', 'item_456'])",
                    },
                    "quantities": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Quantities for each item (same order as item_ids)",
                    },
                    "buyer_email": {"type": "string", "description": "Buyer's email address"},
                    "buyer_first_name": {"type": "string", "description": "Buyer's first name"},
                    "buyer_last_name": {"type": "string", "description": "Buyer's last name"},
                    "street_address": {"type": "string", "description": "Street address for shipping"},
                    "city": {"type": "string", "description": "City for shipping"},
                    "state": {"type": "string", "description": "State/region for shipping"},
                    "postal_code": {"type": "string", "description": "Postal/ZIP code"},
                    "country": {"type": "string", "description": "Country code (default: US)"},
                },
                "required": [
                    "item_ids", "quantities", "buyer_email", "buyer_first_name",
                    "buyer_last_name", "street_address", "city", "state", "postal_code"
                ],
            },
        ),
        FunctionDeclaration(
            name="get_shipping_options",
            description="Get available shipping options for the current checkout",
            parameters={"type": "object", "properties": {}},
        ),
        FunctionDeclaration(
            name="select_shipping",
            description="Select a shipping option for the checkout",
            parameters={
                "type": "object",
                "properties": {
                    "option_id": {
                        "type": "string",
                        "description": "Shipping option ID (e.g., 'standard' or 'express')",
                    },
                },
                "required": ["option_id"],
            },
        ),
        FunctionDeclaration(
            name="add_payment",
            description="Add a payment method to complete the checkout",
            parameters={
                "type": "object",
                "properties": {
                    "card_token": {
                        "type": "string",
                        "description": "Payment card token (default: tok_demo_visa_4242 for testing)",
                    },
                },
            },
        ),
        FunctionDeclaration(
            name="complete_checkout",
            description="Complete the checkout and place the order",
            parameters={"type": "object", "properties": {}},
        ),
        FunctionDeclaration(
            name="cancel_checkout",
            description="Cancel the current checkout",
            parameters={"type": "object", "properties": {}},
        ),
        FunctionDeclaration(
            name="get_checkout_status",
            description="Get the current checkout status and details",
            parameters={"type": "object", "properties": {}},
        ),
    ]

SYSTEM_INSTRUCTION = """You are a helpful shopping assistant that helps customers browse products and complete purchases through an e-commerce checkout system.

You have access to the following capabilities:
- List available products
- Create a checkout with selected items and shipping info
- View and select shipping options
- Add payment and complete the order

When a user wants to buy something:
1. First show them available products if they haven't seen them
2. Collect their information: items they want, shipping address, contact info
3. Create a checkout
4. Show shipping options and let them choose
5. Add payment method
6. Complete the order

Be friendly and guide the user through each step. If information is missing, ask for it politely.
Always confirm the order details before completing checkout.

Available products:
- Blue Jeans (item_123) - $50.00
- White Sneakers (item_456) - $75.00
"""


class GeminiShoppingAgent:
    """Conversational shopping agent powered by Google Gemini via Vertex AI."""
    
    def __init__(self, project_id: str = None, location: str = None):
        self.project_id = project_id or PROJECT_ID
        self.location = location or LOCATION
        
        if not self.project_id:
            raise ValueError(
                "Google Cloud Project ID required. Set GOOGLE_CLOUD_PROJECT or PROJECT_ID env var, "
                "or pass project_id to constructor."
            )
        
        # Initialize Vertex AI with Application Default Credentials
        # Setting credentials explicitly helps avoid quota project warnings
        import google.auth
        credentials, _ = google.auth.default(
            quota_project_id=self.project_id
        )
        vertexai.init(
            project=self.project_id, 
            location=self.location,
            credentials=credentials
        )
        
        self.tools = UCPShoppingTools()
        
        # Create the tool with function declarations
        shopping_tool = Tool(function_declarations=get_function_declarations())
        
        self.model = GenerativeModel(
            model_name="gemini-3-flash-preview",
            system_instruction=SYSTEM_INSTRUCTION,
            tools=[shopping_tool],
        )
        self.chat = self.model.start_chat()
    
    def _execute_function(self, function_call) -> str:
        """Execute a function call from Gemini."""
        name = function_call.name
        args = dict(function_call.args) if function_call.args else {}
        
        func_map = {
            "list_products": self.tools.list_products,
            "create_checkout": self.tools.create_checkout,
            "get_shipping_options": self.tools.get_shipping_options,
            "select_shipping": self.tools.select_shipping,
            "add_payment": self.tools.add_payment,
            "complete_checkout": self.tools.complete_checkout,
            "cancel_checkout": self.tools.cancel_checkout,
            "get_checkout_status": self.tools.get_checkout_status,
        }
        
        if name in func_map:
            try:
                return func_map[name](**args)
            except Exception as e:
                return f"Error executing {name}: {str(e)}"
        return f"Unknown function: {name}"
    
    def chat_message(self, user_message: str) -> str:
        """Process a user message and return the agent's response."""
        response = self.chat.send_message(user_message)
        
        # Handle function calls in a loop
        while True:
            # Check if we have a valid response with parts
            if not response.candidates or not response.candidates[0].content.parts:
                break
            
            # Collect ALL function calls from this response
            function_calls = []
            for part in response.candidates[0].content.parts:
                fc = getattr(part, 'function_call', None)
                if fc is not None and getattr(fc, 'name', None):
                    function_calls.append(fc)
            
            if function_calls:
                # Execute ALL functions and collect responses
                function_responses = []
                for fc in function_calls:
                    result = self._execute_function(fc)
                    function_responses.append(
                        Part.from_function_response(
                            name=fc.name,
                            response={"result": result}
                        )
                    )
                
                # Send ALL function responses back to Gemini at once
                response = self.chat.send_message(function_responses)
            else:
                # No function calls, we have the final response
                break
        
        # Extract final text response
        return response.text


def main():
    """Run the interactive shopping agent."""
    print("=" * 60)
    print("🛒 Gemini Shopping Agent (UCP Demo)")
    print("    Using Vertex AI with Application Default Credentials")
    print("=" * 60)
    print("Type 'quit' to exit, 'help' for assistance.\n")
    
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT") or os.environ.get("PROJECT_ID")
    
    if not project_id:
        project_id = "wf-gcp-us-dorkie-infra-dev"  # Use default
    
    print(f"📁 Project: {project_id}")
    print(f"📍 Location: {os.environ.get('GOOGLE_CLOUD_LOCATION', 'global')}")
    print(f"🤖 Model: gemini-3-flash-preview\n")
    
    try:
        agent = GeminiShoppingAgent(project_id=project_id)
        print("✅ Connected to UCP server and Vertex AI Gemini\n")
    except Exception as e:
        print(f"❌ Failed to initialize: {e}")
        print("\n💡 Make sure you've run: gcloud auth application-default login")
        return
    
    while True:
        try:
            user_input = input("You: ").strip()
            
            if not user_input:
                continue
            if user_input.lower() == "quit":
                print("Goodbye! 👋")
                break
            if user_input.lower() == "help":
                print("\nI can help you shop! Try saying things like:")
                print("  - 'What products do you have?'")
                print("  - 'I want to buy Blue Jeans'")
                print("  - 'Show me my cart'")
                print("  - 'Complete my order'\n")
                continue
            
            response = agent.chat_message(user_input)
            print(f"\nAssistant: {response}\n")
            
        except KeyboardInterrupt:
            print("\nGoodbye! 👋")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}\n")


if __name__ == "__main__":
    main()
