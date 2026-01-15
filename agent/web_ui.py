"""
Gemini Shopping Agent - Simple Web UI

A clean web chat interface for the UCP shopping agent.
Uses Flask + vanilla JS for maximum compatibility.
"""

from __future__ import annotations

import os
from flask import Flask, render_template_string, request, jsonify
from gemini_agent import GeminiShoppingAgent

app = Flask(__name__)

# Global agent session
agent = None

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>🛒 Gemini Shopping Agent</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --primary: #6366f1;
            --primary-dark: #4f46e5;
            --bg: #0f172a;
            --surface: #1e293b;
            --surface-light: #334155;
            --text: #f1f5f9;
            --text-muted: #94a3b8;
            --success: #10b981;
            --warning: #f59e0b;
            --error: #ef4444;
        }

        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: 'Inter', -apple-system, sans-serif;
            background: var(--bg);
            color: var(--text);
            min-height: 100vh;
            display: flex;
            flex-direction: column;
        }

        .header {
            background: linear-gradient(135deg, var(--primary) 0%, #8b5cf6 100%);
            padding: 1.5rem;
            text-align: center;
        }

        .header h1 {
            font-size: 1.75rem;
            font-weight: 700;
            margin-bottom: 0.25rem;
        }

        .header p {
            opacity: 0.9;
            font-size: 0.875rem;
        }

        .container {
            display: flex;
            flex: 1;
            max-width: 1400px;
            margin: 0 auto;
            width: 100%;
            padding: 1rem;
            gap: 1rem;
        }

        .chat-section {
            flex: 2;
            display: flex;
            flex-direction: column;
            background: var(--surface);
            border-radius: 16px;
            overflow: hidden;
        }

        .sidebar {
            flex: 1;
            display: flex;
            flex-direction: column;
            gap: 1rem;
        }

        .card {
            background: var(--surface);
            border-radius: 12px;
            padding: 1rem;
        }

        .card-title {
            font-size: 0.875rem;
            font-weight: 600;
            color: var(--text-muted);
            text-transform: uppercase;
            letter-spacing: 0.05em;
            margin-bottom: 0.75rem;
        }

        .messages {
            flex: 1;
            overflow-y: auto;
            padding: 1rem;
            display: flex;
            flex-direction: column;
            gap: 1rem;
        }

        .message {
            display: flex;
            gap: 0.75rem;
            max-width: 85%;
        }

        .message.user {
            align-self: flex-end;
            flex-direction: row-reverse;
        }

        .message-avatar {
            width: 36px;
            height: 36px;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 1.25rem;
            flex-shrink: 0;
        }

        .message.user .message-avatar {
            background: var(--primary);
        }

        .message.assistant .message-avatar {
            background: linear-gradient(135deg, #10b981 0%, #06b6d4 100%);
        }

        .message-content {
            background: var(--surface-light);
            padding: 0.75rem 1rem;
            border-radius: 12px;
            line-height: 1.5;
            white-space: pre-wrap;
        }

        .message.user .message-content {
            background: var(--primary);
        }

        .input-section {
            padding: 1rem;
            background: var(--surface-light);
            display: flex;
            gap: 0.75rem;
        }

        .input-section input {
            flex: 1;
            padding: 0.75rem 1rem;
            border: none;
            border-radius: 8px;
            background: var(--surface);
            color: var(--text);
            font-size: 1rem;
            outline: none;
        }

        .input-section input:focus {
            box-shadow: 0 0 0 2px var(--primary);
        }

        .input-section button {
            padding: 0.75rem 1.5rem;
            background: var(--primary);
            color: white;
            border: none;
            border-radius: 8px;
            font-weight: 600;
            cursor: pointer;
            transition: background 0.2s;
        }

        .input-section button:hover {
            background: var(--primary-dark);
        }

        .input-section button:disabled {
            opacity: 0.5;
            cursor: not-allowed;
        }

        .quick-actions {
            display: flex;
            flex-wrap: wrap;
            gap: 0.5rem;
        }

        .quick-btn {
            padding: 0.5rem 0.75rem;
            background: var(--surface-light);
            border: 1px solid var(--surface-light);
            border-radius: 8px;
            color: var(--text);
            font-size: 0.8rem;
            cursor: pointer;
            transition: all 0.2s;
        }

        .quick-btn:hover {
            border-color: var(--primary);
            background: rgba(99, 102, 241, 0.1);
        }

        .product-card {
            background: var(--surface-light);
            border-radius: 8px;
            padding: 0.75rem;
            margin-bottom: 0.5rem;
            border-left: 3px solid var(--primary);
        }

        .product-name {
            font-weight: 600;
            margin-bottom: 0.25rem;
        }

        .product-id {
            font-size: 0.75rem;
            color: var(--text-muted);
        }

        .product-price {
            font-size: 1.1rem;
            color: var(--success);
            font-weight: 600;
            margin-top: 0.25rem;
        }

        .sample-data {
            font-size: 0.85rem;
            line-height: 1.6;
            color: var(--text-muted);
        }

        .sample-data strong {
            color: var(--text);
        }

        .sample-btn {
            width: 100%;
            margin-top: 0.75rem;
            padding: 0.6rem;
            background: linear-gradient(135deg, var(--primary) 0%, #8b5cf6 100%);
            border: none;
            border-radius: 8px;
            color: white;
            font-weight: 600;
            cursor: pointer;
            transition: opacity 0.2s;
        }

        .sample-btn:hover {
            opacity: 0.9;
        }

        .status-indicator {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            margin-right: 0.5rem;
        }

        .status-ready { background: var(--success); }
        .status-pending { background: var(--warning); }
        .status-error { background: var(--error); }

        .loading {
            display: none;
            align-items: center;
            gap: 0.5rem;
            color: var(--text-muted);
        }

        .loading.active {
            display: flex;
        }

        .spinner {
            width: 20px;
            height: 20px;
            border: 2px solid var(--surface-light);
            border-top-color: var(--primary);
            border-radius: 50%;
            animation: spin 1s linear infinite;
        }

        @keyframes spin {
            to { transform: rotate(360deg); }
        }

        @media (max-width: 900px) {
            .container {
                flex-direction: column;
            }
            .sidebar {
                order: -1;
            }
        }
    </style>
</head>
<body>
    <header class="header">
        <h1>🛒 Gemini Shopping Agent</h1>
        <p>AI-powered shopping assistant using UCP (Unified Commerce Protocol)</p>
    </header>

    <div class="container">
        <div class="chat-section">
            <div class="messages" id="messages">
                <div class="message assistant">
                    <div class="message-avatar">🤖</div>
                    <div class="message-content">Hello! I'm your shopping assistant. I can help you browse products, create orders, and complete checkout. What would you like to do today?</div>
                </div>
            </div>
            <div class="input-section">
                <input type="text" id="userInput" placeholder="Type your message... (e.g., 'Show me available products')" onkeypress="handleKeyPress(event)">
                <button onclick="sendMessage()" id="sendBtn">Send</button>
            </div>
        </div>

        <div class="sidebar">
            <div class="card">
                <div class="card-title">⚡ Quick Actions</div>
                <div class="quick-actions">
                    <button class="quick-btn" onclick="quickAction('Show me available products')">🛍️ View Products</button>
                    <button class="quick-btn" onclick="quickAction('I want to buy Blue Jeans')">👖 Buy Jeans</button>
                    <button class="quick-btn" onclick="quickAction('Add White Sneakers to my order')">👟 Add Sneakers</button>
                    <button class="quick-btn" onclick="quickAction('What shipping options are available?')">📦 Shipping</button>
                    <button class="quick-btn" onclick="quickAction('Select express shipping')">🚀 Express Ship</button>
                    <button class="quick-btn" onclick="quickAction('Add payment and complete my order')">💳 Pay & Complete</button>
                    <button class="quick-btn" onclick="quickAction('Show my checkout status')">📋 Status</button>
                    <button class="quick-btn" onclick="quickAction('Cancel my order')">❌ Cancel</button>
                </div>
            </div>

            <div class="card">
                <div class="card-title">🏪 Product Catalog</div>
                <div class="product-card">
                    <div class="product-name">👖 Blue Jeans</div>
                    <div class="product-id">ID: item_123</div>
                    <div class="product-price">$50.00</div>
                </div>
                <div class="product-card">
                    <div class="product-name">👟 White Sneakers</div>
                    <div class="product-id">ID: item_456</div>
                    <div class="product-price">$75.00</div>
                </div>
            </div>

            <div class="card">
                <div class="card-title">📝 Sample Order</div>
                <div class="sample-data">
                    <strong>Name:</strong> Jane Doe<br>
                    <strong>Email:</strong> jane.doe@example.com<br>
                    <strong>Address:</strong> 123 Main Street<br>
                    <strong>City:</strong> San Francisco, CA 94102
                </div>
                <button class="sample-btn" onclick="createSampleOrder()">🚀 Create Sample Order</button>
            </div>
        </div>
    </div>

    <script>
        const messagesDiv = document.getElementById('messages');
        const userInput = document.getElementById('userInput');
        const sendBtn = document.getElementById('sendBtn');

        function addMessage(content, isUser) {
            const msg = document.createElement('div');
            msg.className = `message ${isUser ? 'user' : 'assistant'}`;
            msg.innerHTML = `
                <div class="message-avatar">${isUser ? '👤' : '🤖'}</div>
                <div class="message-content">${escapeHtml(content)}</div>
            `;
            messagesDiv.appendChild(msg);
            messagesDiv.scrollTop = messagesDiv.scrollHeight;
        }

        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }

        async function sendMessage() {
            const message = userInput.value.trim();
            if (!message) return;

            addMessage(message, true);
            userInput.value = '';
            sendBtn.disabled = true;

            try {
                const response = await fetch('/chat', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ message })
                });
                const data = await response.json();
                addMessage(data.response, false);
            } catch (error) {
                addMessage('❌ Error: ' + error.message, false);
            }

            sendBtn.disabled = false;
            userInput.focus();
        }

        function handleKeyPress(event) {
            if (event.key === 'Enter') sendMessage();
        }

        function quickAction(text) {
            userInput.value = text;
            sendMessage();
        }

        function createSampleOrder() {
            const message = `I want to buy Blue Jeans and White Sneakers. 
My name is Jane Doe, email jane.doe@example.com.
Ship to 123 Main Street, San Francisco, CA 94102.`;
            userInput.value = message;
            sendMessage();
        }

        // Focus input on load
        userInput.focus();
    </script>
</body>
</html>
"""


@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route('/chat', methods=['POST'])
def chat():
    global agent
    
    try:
        if agent is None:
            agent = GeminiShoppingAgent()
        
        data = request.get_json()
        message = data.get('message', '')
        
        if not message:
            return jsonify({'response': 'Please enter a message.'}), 400
        
        response = agent.chat_message(message)
        return jsonify({'response': response})
    
    except Exception as e:
        return jsonify({'response': f'❌ Error: {str(e)}'}), 500


@app.route('/reset', methods=['POST'])
def reset():
    global agent
    agent = None
    return jsonify({'status': 'ok'})


def main():
    print("=" * 60)
    print("🛒 Gemini Shopping Agent - Web UI")
    print("=" * 60)
    
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT") or os.environ.get("PROJECT_ID", "wf-gcp-us-dorkie-infra-dev")
    print(f"📁 Project: {project_id}")
    print(f"📍 Location: {os.environ.get('GOOGLE_CLOUD_LOCATION', 'global')}")
    print("")
    print("🚀 Starting web UI at http://127.0.0.1:5000")
    print("   Press Ctrl+C to stop")
    print("")
    
    app.run(host='127.0.0.1', port=5000, debug=False)


if __name__ == '__main__':
    main()
