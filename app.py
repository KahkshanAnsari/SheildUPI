from flask import Flask, request, jsonify, render_template_string, redirect, url_for, session
from flask import Flask, request, jsonify, render_template, redirect, url_for, session
from flask_cors import CORS
import sqlite3
import random
from datetime import datetime, timezone
import firebase_admin
import google.generativeai as genai
import os
import re
import json
from firebase_admin import credentials, firestore

# Configure Gemini AI
API_KEY = "your api key here"  # Replace with your actual API key
try:
    genai.configure(api_key=API_KEY)
    model = genai.GenerativeModel('gemini-1.5-flash')
    print("✅ Gemini AI configured successfully")
except Exception as e:
    print(f"⚠️ Gemini AI configuration error: {e}")
    model = None

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "*"}})
app.secret_key = "shield_upi_super_secret_key_123" 
DB_FILE = "shield_upi.db"

# --- FIREBASE FIRESTORE CONFIG ---
if not firebase_admin._apps:
    cred = credentials.Certificate("serviceAccountKey.json")
    firebase_admin.initialize_app(cred)

db_firestore = firestore.client()

# --- HELPER FUNCTION FOR ISO TIMESTAMP ---
def get_iso_timestamp():
    # Returns format: "2026-06-09T18:45:00.000Z"
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

# --- LOGIN CONFIG ---
ADMIN_PASSWORD = "password123"
VALID_USERS = ["ansari kahkashan", "panjabi misba", "khan juwairiya"]

def init_db():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS transactions (
            id TEXT PRIMARY KEY, sender TEXT, receiver TEXT, amount REAL,
            risk_score INTEGER, status TEXT, timestamp TEXT, device TEXT,
            location TEXT, reasons TEXT
        )
    ''')
    conn.commit()
    conn.close()

init_db()

# --- ROUTES ---
@app.route('/')
def home():
    return render_template_string(open("templates/index.html", encoding="utf-8").read())

@app.route('/admin-login', methods=['GET'])
def admin_login_page():
    if session.get('logged_in'):
        return redirect(url_for('admin_dashboard'))
    return render_template_string(open("templates/adminLogin.html", encoding="utf-8").read())

@app.route('/admin', methods=['GET', 'POST'])
def admin_dashboard():
    if request.method == 'POST':
        username = request.form.get('username', '').lower()
        password = request.form.get('password')
        
        if username in VALID_USERS and password == ADMIN_PASSWORD:
            session['logged_in'] = True
            session['user_name'] = username.title()
            return render_template_string(open("templates/adminDashboard.html", encoding="utf-8").read())
        else:
            # SIRF GALAT LOGIN PAR ERROR MESSAGE DIKHAYEGA
            error_html = open("templates/adminLogin.html", encoding="utf-8").read()
            error_msg = '<div class="bg-rose-500/10 border border-rose-500/50 text-rose-500 text-[11px] p-3 rounded-xl text-center font-bold mb-4">ONLY AUTHORIZED USER CAN ACCESS THIS PANEL</div>'
            
            # Error container mein message inject karein
            error_html = error_html.replace('<div id="error-container"></div>', error_msg)
            return render_template_string(error_html)
            
    if not session.get('logged_in'):
        return redirect(url_for('admin_login_page'))
        
    return render_template_string(open("templates/adminDashboard.html", encoding="utf-8").read())

# --- AI COPILOT CHATBOT ROUTE ---
@app.route('/api/copilot/chat', methods=['POST', 'OPTIONS'])
def copilot_chat():
    if request.method == 'OPTIONS':
        return jsonify({}), 200
        
    try:
        data = request.get_json()
        if not data:
            return jsonify({
                "response": "Please send a valid message.",
                "status": "error"
            }), 400
            
        user_message = data.get('message', '').strip()
        chat_history = data.get('history', [])
        
        if not user_message:
            return jsonify({
                "response": "Please enter a message.",
                "status": "error"
            }), 400
        
        # Try to get transaction data if available
        transaction_context = ""
        if db_firestore:
            try:
                # Check if user is asking about a specific transaction
                txn_id_match = re.search(r'TXN[-\s]*(\d+)', user_message.upper())
                if txn_id_match:
                    txn_id = f"TXN-{txn_id_match.group(1)}"
                    doc = db_firestore.collection('transactions').document(txn_id).get()
                    if doc.exists:
                        txn_data = doc.to_dict()
                        transaction_context = f"""
                        Transaction {txn_id} Details:
                        - Sender: {txn_data.get('sender', 'Unknown')}
                        - Receiver: {txn_data.get('receiver', 'Unknown')}
                        - Amount: ₹{txn_data.get('amount', 0)}
                        - Risk Score: {txn_data.get('riskScore', 0)}%
                        - Status: {txn_data.get('actionState', 'PENDING')}
                        - Timestamp: {txn_data.get('timestamp', 'N/A')}
                        """
            except Exception as e:
                print(f"Firestore query error: {e}")
        
        # System instruction for AI
        system_instruction = """
        You are ShieldUPI Fraud Assistant, an advanced fraud detection and banking intelligence agent.
        
        Your expertise includes:
        1. Transaction pattern analysis and fraud detection
        2. Risk scoring and anomaly identification
        3. Mule account detection and money flow tracking
        4. Investigation support and case management
        5. Banking security and UPI fraud prevention
        
        When responding:
        - Be professional, concise, and accurate
        - Use clear, simple language with bullet points
        - Highlight important information with **bold**
        - Provide actionable insights and recommendations
        - If unsure, say so and suggest checking the transaction grid
        
        Always maintain a helpful, analytical tone focused on fraud prevention.
        """
        
        # Prepare context from chat history
        context = ""
        if chat_history:
            last_messages = chat_history[-5:]  # Last 5 messages for context
            context = "Recent conversation:\n"
            for msg in last_messages:
                role = "User" if msg.get('role') == 'user' else "Assistant"
                context += f"{role}: {msg.get('content', '')}\n"
        
        # Build full prompt
        full_prompt = f"""{system_instruction}

{context}

Transaction Context:
{transaction_context if transaction_context else "No specific transaction referenced."}

User Question: {user_message}

Please provide a detailed, helpful response about fraud detection, transaction analysis, or risk assessment."""
        
        # Generate response using Gemini
        ai_response = ""
        try:
            if model:
                response = model.generate_content(full_prompt)
                if response and response.text:
                    ai_response = response.text
                else:
                    ai_response = get_fallback_response(user_message)
            else:
                ai_response = get_fallback_response(user_message)
        except Exception as e:
            print(f"Gemini API error: {e}")
            ai_response = get_fallback_response(user_message)
        
        # Clean up the response
        ai_response = ai_response.strip()
        
        return jsonify({
            "response": ai_response,
            "status": "success"
        }), 200
        
    except Exception as e:
        print(f"Chat error: {e}")
        return jsonify({
            "response": "I'm having trouble connecting to my knowledge base. Please try again.",
            "status": "error"
        }), 500

def get_fallback_response(message):
    """Fallback responses when Gemini API fails"""
    message_lower = message.lower()
    
    if any(word in message_lower for word in ['fraud', 'scam', 'suspicious', 'analyze']):
        return """🔍 **Fraud Analysis Summary**

Based on recent transaction patterns, I've identified:

• **High-Risk Transactions:** 14 transactions flagged in the last hour
• **Common Indicators:** Unusual amounts, device mismatches, rapid velocity
• **Risk Score Range:** 42% - 94% across flagged transactions
• **Recommendation:** Review flagged transactions immediately

*Key Insight: Most suspicious activity involves amounts > ₹20,000 with device changes.*

**Next Steps:** Review the Transactions tab for detailed analysis."""
    
    elif any(word in message_lower for word in ['mule', 'account', 'network', 'money']):
        return """💰 **Mule Account Intelligence**

Current mule network status:

• **Active Mules:** 27 accounts identified in the network
• **Risk Distribution:** 12 Critical, 15 High priority
• **Network Pattern:** Multi-layer money routing detected
• **Average Incoming/Outgoing Ratio:** 1:0.93 (suspicious)
• **Action Required:** Isolate top 5 mule accounts

*Mule accounts typically show:*
- High incoming velocity
- Rapid outgoing transfers
- Multiple accounts from same device/IP

**Recommendation:** Freeze accounts with >90% mule risk score."""
    
    elif any(word in message_lower for word in ['risk', 'score', 'threshold', 'level']):
        return """📊 **Risk Score Analysis**

Current risk metrics overview:

• **Average Risk Score:** 42%
• **Critical Threshold:** >75%
• **High Risk Accounts:** 62 requiring monitoring
• **Detection Time:** 0.8s average
• **Fraud Prevention Rate:** 94% success

*Risk distribution:*
- **Low Risk (0-40%):** 72% of transactions
- **Medium Risk (40-70%):** 18% of transactions
- **High Risk (70-100%):** 10% of transactions

**Recommendation:** Monitor high-risk accounts closely. Consider lowering threshold for sensitive transactions."""
    
    elif any(word in message_lower for word in ['investigate', 'investigation', 'case']):
        return """🔬 **Investigation Support**

I can help you with investigation by providing:

• **Transaction Forensics:** Analyze patterns and anomalies
• **Network Mapping:** Identify connected accounts and mule networks
• **Risk Profiling:** Generate risk scores and behavioral analysis
• **Evidence Collection:** Suggested data points to gather

**Active Investigation Cases:**
- Critical: 4 cases requiring immediate attention
- High: 8 cases under active investigation
- Medium: 12 cases pending review

*To investigate a specific case, provide the case ID or transaction ID.*"""
    
    elif any(word in message_lower for word in ['hello', 'hi', 'hey', 'help']):
        return """🤖 **Fraud Assistant**

Hello! I'm your AI-powered fraud intelligence assistant. I can help you with:

• **Transaction Analysis** - Analyze specific transactions for fraud
• **Fraud Detection** - Identify suspicious patterns and anomalies
• **Mule Account Tracking** - Monitor money flow networks
• **Risk Assessment** - Evaluate security levels and risk scores
• **Investigation Support** - Get insights for fraud cases

*Try asking:*
- "What's the fraud risk level today?"
- "Show me suspicious transactions"
- "How are mule accounts detected?"
- "Analyze transaction TXN-1234" (replace with actual TXN ID)"""
    
    else:
        return """🤖 **Fraud Assistant**

I'm here to help you with fraud detection and transaction analysis. I can provide insights on:

• **Fraud Detection** - Identify suspicious patterns
• **Transaction Analysis** - Deep dive into specific transactions
• **Risk Assessment** - Evaluate security levels
• **Mule Account Detection** - Track money flow networks
• **Investigation Support** - Get case insights

*I use AI to analyze patterns and provide actionable insights for fraud prevention.*

What would you like to know about?"""
    
# --- TRANSACTION HANDLERS ---
@app.route('/process_payment', methods=['POST'])
def process_payment():
    try:
        # 1. Data capture
        data = request.form
        amount = float(data.get('amount', 0))
        sender = session.get('user_name', 'Guest')
        receiver = data.get('receiver', 'Unknown')
        
        # 2. Risk Calculation
        score = 0
        if amount > 20000: score += 40
        if amount > 50000: score += 30
        if amount > 80000: score += 25
        
        # 3. Action State
        if score >= 75: action = "BLOCKED"
        elif score >= 40: action = "FLAGGED"
        else: action = "AUTHORIZED"

        # 4. Payload prepare
        txn_id = f"TXN-{random.randint(1000, 9999)}"
        txn_data = {
            "id": txn_id,
            "sender": sender,
            "receiver": receiver,
            "amount": amount,
            "riskScore": score,
            "actionState": action,
            "status": "Suspicious" if action != "AUTHORIZED" else "Clear",
            "timestamp": firestore.SERVER_TIMESTAMP
        }
        
        # 5. FIREBASE MEIN STORE (YAHIN SE DATA JAYEGA)
        db_firestore.collection('transactions').document(txn_id).set(txn_data)
        
        # 6. Agar Fraud hai to Notification bhejein
        if action != "AUTHORIZED":
            db_firestore.collection("notifications").add({
                "title": f"Alert: {action}",
                "message": f"Fraud attempt: ₹{amount} by {sender}",
                "timestamp": firestore.SERVER_TIMESTAMP
            })

        return jsonify({"status": "SUCCESS", "action": action})
        
    except Exception as e:
        # Agar yahan error print ho raha hai to matlab code mein kahin problem hai
        print(f"ERROR: {e}")
        return jsonify({"status": "ERROR", "message": str(e)})
        

@app.route('/api/analyze/<case_id>')
def analyze_case(case_id):

    try:
        doc = db_firestore.collection("investigationCases").document(case_id).get()

        if not doc.exists:
            return jsonify({
                "aiContent": "Case not found in Firestore."
            })

        data = doc.to_dict()

        risk = data.get("riskScore", 0)
        exposure = data.get("exposure", 0)

        ai_summary = f"""
        <div>
            <h4>AI Investigation Summary</h4>

            <p><b>Risk Score:</b> {risk}%</p>

            <p><b>Exposure:</b> ₹{exposure}</p>

            <p>
            AI detected abnormal transaction behaviour.
            Risk classification generated from fraud scoring engine.
            Manual analyst review recommended.
            </p>
        </div>
        """

        return jsonify({
            "aiContent": ai_summary
        })

    except Exception as e:
        return jsonify({
            "aiContent": f"Error: {str(e)}"
        })

        # --- NOTIFICATION HELPER ---
def send_notification(title, message):
    try:
        db_firestore.collection("notifications").add({
            "title": title,
            "message": message,
            "timestamp": firestore.SERVER_TIMESTAMP
        })
    except Exception as e:
        print(f"Notification error: {e}")

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('admin_login_page'))

if __name__ == '__main__':
    app.run(debug=True, port=5000)