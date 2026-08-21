import pyodbc
import requests
import json
from datetime import date, timedelta
from dotenv import load_dotenv
import os

# ── Load credentials ───────────────────────────────────────────────
load_dotenv(r"C:\scripts\.env")

TENANT_ID     = os.getenv("TENANT_ID")
CLIENT_ID     = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
ERP_PASSWORD  = os.getenv("ERP_PASSWORD")

EMAIL_FROM    = "****"
EMAIL_TO      = [
    "****",
    "****",
    "****",
    "****"
]
EMAIL_BCC     = "****"

# ── ERP connection ─────────────────────────────────────────────────
CONN_STR = (
    "DRIVER={ODBC Driver 18 for SQL Server};"
    "SERVER=****;"
    "DATABASE=***;"
    "UID=MET001;"
    f"PWD=****;"
    "TrustServerCertificate=yes;"
    "Encrypt=yes;"
)

# ── 1. Date range: last week Mon–Sun ──────────────────────────────
today        = date.today()
last_monday  = today - timedelta(days=today.weekday() + 7)
last_sunday  = last_monday + timedelta(days=6)
week_from    = last_monday.strftime("%d/%m/%Y")
week_to      = last_sunday.strftime("%d/%m/%Y")
week_from_sql = last_monday.strftime("%Y-%m-%d")
week_to_sql   = last_sunday.strftime("%Y-%m-%d")

# ── 2. Query ERP ───────────────────────────────────────────────────
conn   = pyodbc.connect(CONN_STR, timeout=15)
cursor = conn.cursor()

cursor.execute("""
    SELECT
        P.Name                                                      AS Customer,
        COUNT(DISTINCT I.InvoicePK)                                 AS Invoices,
        ROUND(SUM(
            CASE
                WHEN I.CurrencyCodeFK = 1 OR I.CurrencyCodeFK IS NULL
                THEN IL.Price * IL.Quantity
                ELSE IL.ForeignCurrencyPrice * IL.Quantity / 1.25
            END
        ), 2)                                                       AS AmendedPrice_Amount
    FROM Invoice I
    LEFT JOIN InvoiceLine IL ON IL.InvoiceFK = I.InvoicePK
    LEFT JOIN Party P        ON P.PartyPK    = I.CustomerFK
    WHERE I.ShipDate BETWEEN ? AND ?
      AND IL.Quantity > 0
    GROUP BY P.PartyPK, P.Name
    ORDER BY AmendedPrice_Amount DESC
""", week_from_sql, week_to_sql)

rows   = cursor.fetchall()
conn.close()

grand_invoices = sum(r[1] for r in rows)
grand_val      = sum(float(r[2]) for r in rows)

# ── 3. Build HTML ──────────────────────────────────────────────────
table_rows = ""
for r in rows:
    table_rows += f"""
        <tr>
            <td style="padding:8px 12px;border:1px solid #ddd;">{r[0]}</td>
            <td style="padding:8px 12px;border:1px solid #ddd;text-align:center;">{r[1]}</td>
            <td style="padding:8px 12px;border:1px solid #ddd;text-align:right;">£{float(r[2]):,.2f}</td>
        </tr>"""

html_body = f"""
<html>
<body style="font-family:Calibri,Arial,sans-serif;font-size:14px;color:#333;">

<p>Dear Team,</p>
<p>Please find the weekly invoice report below ({week_from} – {week_to})</p>

<table style="border-collapse:collapse;width:100%;max-width:650px;">
    <thead>
        <tr style="background-color:#1F497D;color:white;">
            <th style="padding:10px 12px;border:1px solid #ddd;text-align:left;">Customer</th>
            <th style="padding:10px 12px;border:1px solid #ddd;text-align:center;">Invoices</th>
            <th style="padding:10px 12px;border:1px solid #ddd;text-align:right;">Total (£)</th>
        </tr>
    </thead>
    <tbody>
        {table_rows}
    </tbody>
    <tfoot>
        <tr style="background-color:#f2f2f2;font-weight:bold;">
            <td style="padding:8px 12px;border:1px solid #ddd;">TOTAL</td>
            <td style="padding:8px 12px;border:1px solid #ddd;text-align:center;">{grand_invoices}</td>
            <td style="padding:8px 12px;border:1px solid #ddd;text-align:right;">£{grand_val:,.2f}</td>
        </tr>
    </tfoot>
</table>

<br>
<p style="font-size:12px;color:#888;">1 GBP = 1.25 EUR</p>

</body>
</html>
"""

# ── 4. Get Graph API token ─────────────────────────────────────────
token_url  = f"https://login.microsoftonline.com/****/oauth2/v2.0/token"
token_data = {
    "grant_type":    "client_credentials",
    "client_id":     CLIENT_ID,
    "client_secret": CLIENT_SECRET,
    "scope":         "https://graph.microsoft.com/.default"
}
token_resp = requests.post(token_url, data=token_data)
token_resp.raise_for_status()
access_token = token_resp.json()["access_token"]

# ── 5. Send email ──────────────────────────────────────────────────
email_payload = {
    "message": {
        "subject": f"Weekly Invoice Report: {week_from} – {week_to} | Total £{grand_val:,.2f}",
        "body": {"contentType": "HTML", "content": html_body},
        "toRecipients": [{"emailAddress": {"address": addr}} for addr in EMAIL_TO],
        "bccRecipients": [{"emailAddress": {"address": EMAIL_BCC}}],
        "from":          {"emailAddress": {"address": EMAIL_FROM}}
    },
    "saveToSentItems": "false"
}

graph_url = f"https://graph.microsoft.com/v1.0/users/{EMAIL_FROM}/sendMail"
headers   = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

send_resp = requests.post(graph_url, headers=headers, data=json.dumps(email_payload))
send_resp.raise_for_status()

print(f"Email sent OK | Week: {week_from} - {week_to} | Customers: {len(rows)} | Total: £{grand_val:,.2f}")
