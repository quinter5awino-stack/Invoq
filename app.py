from flask import Flask, render_template, send_from_directory, request, jsonify, session
from flask_mysqldb import MySQL
from werkzeug.security import check_password_hash

import os
import re
import fitz
import hashlib
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle
)
from reportlab.lib.units import mm
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__,template_folder="interfaces")
app.secret_key = os.environ.get("SECRET_KEY", "invoq-local-development-key")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# -------------------------
# Database configuration
# -------------------------

app.config["MYSQL_HOST"] = os.environ.get("MYSQL_HOST", "localhost")
app.config["MYSQL_USER"] = os.environ.get("MYSQL_USER", "root")
app.config["MYSQL_PASSWORD"] = os.environ.get("MYSQL_PASSWORD", "")
app.config["MYSQL_DB"] = os.environ.get("MYSQL_DB", "invoq")
app.config["MYSQL_PORT"] = int(os.environ.get("MYSQL_PORT", 3306))

# -------------------------
# SSL configuration
# -------------------------

ssl_ca_path = os.environ.get("MYSQL_SSL_CA")

if ssl_ca_path:
    if not os.path.isabs(ssl_ca_path):
        ssl_ca_path = os.path.join(BASE_DIR, ssl_ca_path)

    app.config["MYSQL_CUSTOM_OPTIONS"] = {
        "ssl": {
            "ca": ssl_ca_path
        }
    }

mysql = MySQL(app)
# -------------------------
# File storage configuration
# -------------------------


STORAGE_ROOT = os.environ.get("INVOQ_STORAGE_PATH", BASE_DIR)

UPLOAD_FOLDER = os.path.join(STORAGE_ROOT, "uploads")

RECEIPTS_FOLDER = os.path.join(STORAGE_ROOT, "receipts")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(RECEIPTS_FOLDER, exist_ok=True)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
#-------------------------
#  Activity logs
#-------------------------

def log_activity(user_id, action, invoice_id=None, description=""):
    cursor = mysql.connection.cursor()

    cursor.execute("""
        INSERT INTO activity_logs
        (user_id, action, invoice_id, description)
        VALUES (%s, %s, %s, %s)
    """, (user_id, action, invoice_id, description))

    mysql.connection.commit()
    cursor.close()
# -------------------------
# Generate payment receipt
# -------------------------

def generate_payment_receipt(invoice_id):

    cursor = mysql.connection.cursor()

    cursor.execute(
        """
        SELECT
            i.invoice_number,
            i.supplier,
            i.customer,
            p.amount,
            p.payment_date,
            p.payment_status,
            p.approved_by

        FROM invoices i

        JOIN payments p
            ON i.invoice_id = p.invoice_id

        WHERE i.invoice_id = %s
        """,
        (invoice_id,)
    )

    payment = cursor.fetchone()
    cursor.close()

    if not payment:
        raise ValueError("Payment record not found.")

    invoice_number = payment[0] or invoice_id
    supplier = payment[1] or "Not provided"
    customer = payment[2] or "Not provided"
    amount = float(payment[3] or 0)
    payment_date = payment[4]
    payment_status = payment[5]
    approved_by = payment[6] or "Not provided"

    receipt_number = f"REC-{invoice_id}"

    os.makedirs(RECEIPTS_FOLDER, exist_ok=True)

    receipt_path = os.path.join(
        RECEIPTS_FOLDER,
        f"{receipt_number}.pdf"
    )

    document = SimpleDocTemplate(
        receipt_path,
        pagesize=A4,
        rightMargin=25 * mm,
        leftMargin=25 * mm,
        topMargin=25 * mm,
        bottomMargin=25 * mm
    )

    styles = getSampleStyleSheet()
    content = []

    content.append(
        Paragraph("<b>INVOQ</b>", styles["Title"])
    )

    content.append(Spacer(1, 10))

    content.append(
        Paragraph(
            "<b>PAYMENT RECEIPT</b>",
            styles["Heading2"]
        )
    )

    content.append(Spacer(1, 20))

    receipt_data = [
        ["Receipt Number", receipt_number],
        ["Invoice Number", str(invoice_number)],
        ["Supplier", str(supplier)],
        ["Customer", str(customer)],
        ["Amount Paid", f"KES {amount:,.2f}"],
        ["Payment Date", str(payment_date)],
        ["Payment Status", str(payment_status)],
        ["Approved By", str(approved_by)]
    ]

    receipt_table = Table(
        receipt_data,
        colWidths=[55 * mm, 95 * mm]
    )

    receipt_table.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (0, -1),
             colors.HexColor("#F8F4EE")),
            ("TEXTCOLOR", (0, 0), (-1, -1),
             colors.HexColor("#040404")),
            ("FONTNAME", (0, 0), (0, -1),
             "Helvetica-Bold"),
            ("FONTNAME", (1, 0), (1, -1),
             "Helvetica"),
            ("FONTSIZE", (0, 0), (-1, -1), 10),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("PADDING", (0, 0), (-1, -1), 10),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE")
        ])
    )

    content.append(receipt_table)
    content.append(Spacer(1, 25))

    content.append(
        Paragraph(
            "This receipt confirms that payment has been "
            "recorded successfully in Invoq.",
            styles["Normal"]
        )
    )

    document.build(content)

    return receipt_path
# -------------------------
# Download payment receipt
# -------------------------

@app.route("/download-payment-receipt/<invoice_id>")
def download_payment_receipt(invoice_id):

    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401

    if session.get("role") != "manager":
        return jsonify({
            "success": False,
            "message": "Access denied."
        }), 403

    cursor = mysql.connection.cursor()

    cursor.execute(
        """
        SELECT payment_approval_status
        FROM invoices
        WHERE invoice_id = %s
        """,
        (invoice_id,)
    )

    invoice = cursor.fetchone()
    cursor.close()

    if not invoice or invoice[0] != "Approved":
        return jsonify({
            "success": False,
            "message": "No approved payment receipt exists for this invoice."
        }), 404

    receipt_filename = f"REC-{invoice_id}.pdf"

    receipt_path = os.path.join(
        RECEIPTS_FOLDER,
        receipt_filename
    )

    # Regenerate receipt if the PDF is missing
    if not os.path.exists(receipt_path):

        try:
            receipt_path = generate_payment_receipt(invoice_id)

        except Exception as error:
            print("Receipt regeneration error:", error)

            return jsonify({
                "success": False,
                "message": "Unable to regenerate receipt."
            }), 500

    return send_from_directory(
        RECEIPTS_FOLDER,
        receipt_filename,
        as_attachment=True
    )

# -------------------------
# Login page
# -------------------------

@app.route("/")
def login():

    return render_template("login.html")


# -------------------------
# Login authentication
# -------------------------
 
@app.route("/login", methods=["POST"])
def authenticate():

    username = request.form.get("username")
    password = request.form.get("password")

    cursor = mysql.connection.cursor()

    cursor.execute(
        "SELECT user_id, username, password, role FROM users WHERE username = %s",
        (username,)
    )

    user = cursor.fetchone()

    cursor.close()

    if user and check_password_hash(user[2], password):
        session["user_id"] = user[0]
        session["username"] = user[1]
        session["role"] = user[3]
        log_activity(
          user[0],
          "LOGIN",
            None,
          "User logged into Invoq"
        )

        return jsonify({
            "success": True,
            "message": "Login successful!",
            "user_id": user[0],
            "username": user[1],
            "role": user[3]
        })

    return jsonify({
        "success": False,
        "message": "Invalid username or password."
    })

# -------------------------
# Dashboards
# -------------------------

@app.route("/manager-dashboard")
def manager_dashboard():

    return send_from_directory(
        "interfaces",
        "manager_dashboard.html"
    )


@app.route("/staff-dashboard")
def staff_dashboard():

    return send_from_directory(
        "interfaces",
        "staff_dashboard.html"
    )


@app.route("/staff-invoice/<invoice_id>")
def staff_invoice_details(invoice_id):

    if "user_id" not in session:

        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401


    if session.get("role") != "staff":

        return jsonify({
            "success": False,
            "message": "Access denied."
        }), 403


    return send_from_directory(
        "interfaces",
        "staff_invoice_details.html"
    )

# -------------------------
# Staff dashboard data
# -------------------------
@app.route("/staff-dashboard-data")
def staff_dashboard_data():

    # Check if user is logged in
    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401

    # Only staff can access this data
    if session.get("role") != "staff":
        return jsonify({
            "success": False,
            "message": "Access denied."
        }), 403

    cursor = mysql.connection.cursor()

    cursor.execute(
        """
        SELECT
            invoice_id,
            invoice_number,
            supplier,
            invoice_date,
            total_amount,
            processing_status
        FROM invoices
        WHERE uploaded_by = %s
        ORDER BY uploaded_at DESC
        """,
        (session["user_id"],)
    )

    rows = cursor.fetchall()

    cursor.close()

    # Convert database rows into objects
    invoices = []

    for invoice in rows:

        invoices.append({
            "invoice_id": invoice[0],
            "invoice_number": invoice[1],
            "supplier": invoice[2],
            "invoice_date": invoice[3],
            "total_amount": invoice[4],
            "processing_status": invoice[5]
        })

    return jsonify({
        "success": True,
        "assigned": len(invoices),
        "pending": len([
            invoice for invoice in invoices
            if invoice["processing_status"] == "Pending"
        ]),
        "completed": len([
            invoice for invoice in invoices
            if invoice["processing_status"] == "Processed"
        ]),
        "invoices": invoices
    })
# -------------------------
# Manager dashboard data
# -------------------------
@app.route("/manager-dashboard-data")
def manager_dashboard_data():

    # Check if user is logged in
    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401

    # Only manager can access this data
    if session.get("role") != "manager":
        return jsonify({
            "success": False,
            "message": "Access denied."
        }), 403

    cursor = mysql.connection.cursor()

    cursor.execute(
        """
       SELECT
          invoice_id,
          invoice_number,
          supplier,
          invoice_date,
          total_amount,
          processing_status,
          payment_approval_status,
          payment_status
        FROM invoices
        ORDER BY uploaded_at DESC
        """
    )

    invoices = cursor.fetchall()

    cursor.close()

    return jsonify({
        "success": True,
        "invoices": invoices
    })
# -------------------------
# Manager invoice approval
# -------------------------

@app.route("/manager-invoice-action", methods=["POST"])
def manager_invoice_action():

    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401

    if session.get("role") != "manager":
        return jsonify({
            "success": False,
            "message": "Access denied."
        }), 403

    data = request.get_json()

    if not data:
        return jsonify({
            "success": False,
            "message": "Invalid request."
        }), 400

    invoice_id = data.get("invoice_id")
    action = data.get("action")

    rejection_reason = data.get("rejection_reason")
    rejection_comments = data.get("rejection_comments", "").strip()

    if not invoice_id or action not in ["approve", "reject"]:
        return jsonify({
            "success": False,
            "message": "Invalid invoice action."
        }), 400

    valid_reasons = [
        "Wrong agreed amount",
        "Overcharging",
        "Incorrect calculations",
        "Duplicate invoice",
        "Incorrect billing details",
        "Missing supporting documents",
        "Incorrect goods or services",
        "Other"
    ]

    if action == "reject":
        if not rejection_reason or rejection_reason not in valid_reasons:
            return jsonify({
                "success": False,
                "message": "Please select a valid rejection reason."
            }), 400

        if rejection_reason == "Other" and not rejection_comments:
            return jsonify({
                "success": False,
                "message": "Please explain the rejection reason."
            }), 400

    cursor = mysql.connection.cursor()

    try:

        cursor.execute(
            """
            SELECT
                processing_status,
                payment_approval_status,
                total_amount
            FROM invoices
            WHERE invoice_id = %s
            """,
            (invoice_id,)
        )

        invoice = cursor.fetchone()

        if not invoice:
            return jsonify({
                "success": False,
                "message": "Invoice not found."
            }), 404

        processing_status = invoice[0]
        approval_status = invoice[1]
        total_amount = invoice[2]

        if processing_status != "Processed":
            return jsonify({
                "success": False,
                "message": "Invoice must be processed before approval or rejection."
            }), 400

        if approval_status in ["Approved", "Rejected"]:
            return jsonify({
                "success": False,
                "message": "This invoice has already been approved or rejected."
            }), 400

        # -------------------------
        # Approve invoice
        # -------------------------

        if action == "approve":

            if total_amount is None or total_amount <= 0:
                return jsonify({
                    "success": False,
                    "message": "Invalid invoice amount."
                }), 400

            cursor.execute(
                """
                UPDATE invoices
                SET payment_approval_status = 'Approved',
                    payment_status = 'Paid',
                    amount_paid = total_amount,
                    rejection_reason = NULL,
                    rejection_comments = NULL
                WHERE invoice_id = %s
                """,
                (invoice_id,)
            )

            cursor.execute(
                """
                INSERT INTO payments
                (invoice_id, amount, payment_status, approved_by)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    invoice_id,
                    total_amount,
                    "Paid",
                    session["user_id"]
                )
            )

            mysql.connection.commit()

            # Generate PDF receipt
            try:

                receipt_path = generate_payment_receipt(invoice_id)

                message = (
                    "Invoice approved, payment recorded, "
                    "and PDF receipt generated."
                )

            except Exception as receipt_error:

                print("Receipt generation error:", receipt_error)

                message = (
                    "Invoice approved and payment recorded, "
                    "but the PDF receipt could not be generated."
                )

        # -------------------------
        # Reject invoice
        # -------------------------

        else:

            cursor.execute(
                """
                UPDATE invoices
                SET payment_approval_status = 'Rejected',
                    payment_status = 'Unpaid',
                    amount_paid = 0.00,
                    rejection_reason = %s,
                    rejection_comments = %s
                WHERE invoice_id = %s
                """,
                (
                    rejection_reason,
                    rejection_comments,
                    invoice_id
                )
            )

            mysql.connection.commit()

            message = "Invoice rejected. Rejection reason saved."

    except Exception as error:

        mysql.connection.rollback()

        print("Manager invoice action error:", error)

        return jsonify({
            "success": False,
            "message": "An error occurred while processing the invoice."
        }), 500

    finally:
        cursor.close()

    # Log manager action
    if action == "approve":

        log_activity(
            session["user_id"],
            "APPROVE",
            invoice_id,
            f"Approved invoice {invoice_id}"
        )

    else:

        log_activity(
            session["user_id"],
            "REJECT",
            invoice_id,
            f"Rejected invoice {invoice_id}: {rejection_reason}"
        )

    return jsonify({
        "success": True,
        "message": message
    })
#--------------------------
# Manager activity logs
#--------------------------

@app.route("/manager-activity-logs")
def manager_activity_logs():
    #checks if user is logged in
    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401
    #only manager can view activity logs
    if session.get("role") != "manager":
        return jsonify({
            "success": False,
            "message": "Access denied."
        }), 403

    cursor = mysql.connection.cursor()
    cursor.execute(
            """
            SELECT
               a.log_id,
               a.user_id,
               u.username,
               a.action,
               a.invoice_id,
               a.description,
               a.created_at
            FROM activity_logs a
            JOIN users u ON a.user_id = u.user_id
            ORDER BY a.created_at DESC
            """
        )
    logs = cursor.fetchall()

    cursor.close()

    return jsonify({
            "success": True,
            "logs": logs
    })



# -------------------------
# Staff invoice details
# -------------------------

@app.route("/api/invoice/<invoice_id>")
def invoice_details(invoice_id):

    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401

    if session.get("role") != "staff":
        return jsonify({
            "success": False,
            "message": "Access denied."
        }), 403

    cursor = mysql.connection.cursor()

    cursor.execute(
        """
        SELECT
            invoice_id,
            invoice_number,
            invoice_date,
            due_date,
            supplier,
            customer,
            total_amount,
            amount_paid,
            file_name,
            processing_status,
            payment_approval_status,
            payment_status,
            uploaded_by,
            uploaded_at,
            processed_at
        FROM invoices
        WHERE invoice_id = %s
          AND uploaded_by = %s
        """,
        (invoice_id, session["user_id"])
    )

    invoice = cursor.fetchone()
    cursor.close()

    if not invoice:
        return jsonify({
            "success": False,
            "message": "Invoice not found."
        }), 404

    return jsonify({

        "success": True,

        "invoice": {

            "invoice_id": invoice[0],
            "invoice_number": invoice[1],

            "invoice_date": str(invoice[2])
                if invoice[2] else "Not detected",

            "due_date": str(invoice[3])
                if invoice[3] else "Not detected",

            "supplier": invoice[4] or "Not detected",
            "customer": invoice[5] or "Not detected",

            "total_amount": str(invoice[6])
                if invoice[6] is not None else "0.00",

            "amount_paid": str(invoice[7])
                if invoice[7] is not None else "0.00",

            "file_name": invoice[8],

            "processing_status": invoice[9],

            "payment_approval_status": invoice[10],

            "payment_status": invoice[11],

            "uploaded_by": invoice[12],

            "uploaded_at": str(invoice[13])
                if invoice[13] else "Not available",

            "processed_at": str(invoice[14])
                if invoice[14] else "Not processed"

        }

    })


# -------------------------
# Upload page
# -------------------------

@app.route("/upload")
def upload():

    return send_from_directory(
        "interfaces",
        "upload.html"
    )


# -------------------------
# Extract PDF text
# -------------------------

def extract_pdf_text(file_path):

    document = fitz.open(file_path)

    text = ""

    for page in document:

        page_text = page.get_text("text")

        text += page_text + "\n"

    document.close()

    return text


# -------------------------
# Find value after a label
# -------------------------
def find_value(text, labels):

    lines = text.splitlines()

    for index, line in enumerate(lines):

        clean_line = line.strip()
        lower_line = clean_line.lower()

        for label in labels:

            if label.lower() in lower_line:

                # Check if value appears after colon
                if ":" in clean_line:

                    value = clean_line.split(
                        ":",
                        1
                    )[1].strip()

                    if value:
                        return value

                # Check following lines,
                # skipping blank lines
                for next_index in range(
                    index + 1,
                    len(lines)
                ):

                    next_line = lines[
                        next_index
                    ].strip()

                    if next_line:
                        return next_line
    return None

# -------------------------
# Extract invoice number
# -------------------------

def extract_invoice_number(text):

    patterns = [

        r"invoice\s*(?:number|no|#|num)\s*[:\-]?\s*([A-Za-z0-9\-\/]+)",

        r"inv\s*(?:number|no|#)\s*[:\-]?\s*([A-Za-z0-9\-\/]+)"

    ]


    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            re.IGNORECASE
        )

        if match:

            return match.group(1)


    return find_value(
        text,
        [
            "invoice number",
            "invoice no",
            "invoice #",
            "invoice num"
        ]
    )


# -------------------------
# Extract invoice date
# -------------------------

def extract_invoice_date(text):

    patterns = [

        r"(?:invoice\s*)?date\s*[:\-]?\s*(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})",

        r"(?:invoice\s*)?date\s*[:\-]?\s*(\d{1,2}\s+[A-Za-z]+\s+\d{4})"

    ]


    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            re.IGNORECASE
        )

        if match:

            return match.group(1)


    return find_value(
        text,
        [
            "invoice date",
            "date"
        ]
    )

# -------------------------
# Extract due date
# -------------------------
def extract_due_date(text):

    patterns = [
        r"due\s+date\s*[:\-]?\s*(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})",
        r"due\s+date\s*[:\-]?\s*(\d{1,2}\s+[A-Za-z]+\s+\d{4})"
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            re.IGNORECASE
        )

        if match:
            return match.group(1)

    return find_value(
        text,
        [
            "due date",
            "payment due date"
        ]
    )

# -------------------------
# Extract total amount
# -------------------------

def extract_total_amount(text):

    patterns = [

        r"(?:grand\s+total|total\s+amount|invoice\s+total|total)\s*[:\-]?\s*((?:KSh|KES|\$|€|£)?\s*[\d,]+(?:\.\d{2})?)"

    ]


    for pattern in patterns:

        matches = re.findall(
            pattern,
            text,
            re.IGNORECASE
        )


        if matches:

            return matches[-1].strip()


    return find_value(
        text,
        [
            "grand total",
            "total amount",
            "invoice total",
            "total"
        ]
    )


# -------------------------
# Upload invoice
# -------------------------

@app.route("/upload-invoice", methods=["POST"])
def upload_invoice():

    # Check if user is logged in
    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401

    # Only staff can upload invoices
    if session.get("role") != "staff":
        return jsonify({
            "success": False,
            "message": "You do not have permission to upload invoices."
        }), 403

    if "invoice" not in request.files:
        return jsonify({
            "success": False,
            "message": "No invoice file was selected."
        }), 400

    file = request.files["invoice"]

    if file.filename == "":
        return jsonify({
            "success": False,
            "message": "No invoice file was selected."
        }), 400

    if not file.filename.lower().endswith(".pdf"):
        return jsonify({
            "success": False,
            "message": "Only PDF files are allowed."
        }), 400

    cursor = None
    file_path = None

    try:

        # =========================
        # Read PDF and check duplicate
        # =========================

        file_content = file.read()

        file_hash = hashlib.sha256(
            file_content
        ).hexdigest()

        cursor = mysql.connection.cursor()

        cursor.execute(
            """
            SELECT invoice_id
            FROM invoices
            WHERE file_hash = %s
            LIMIT 1
            """,
            (file_hash,)
        )

        duplicate_invoice = cursor.fetchone()

        if duplicate_invoice:
            return jsonify({
                "success": False,
                "message": (
                    "This PDF has already been uploaded. "
                    f"Existing invoice: {duplicate_invoice[0]}"
                )
            }), 409

        # =========================
        # Temporarily save PDF
        # =========================

        os.makedirs(
            app.config["UPLOAD_FOLDER"],
            exist_ok=True
        )

        stored_filename = f"{file_hash}.pdf"

        file_path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            stored_filename
        )

        with open(file_path, "wb") as pdf_file:
            pdf_file.write(file_content)

        # =========================
        # Extract PDF text
        # =========================

        text = extract_pdf_text(file_path)

        # =========================
        # Extract invoice fields
        # =========================

        invoice_number = extract_invoice_number(text)
        invoice_date = extract_invoice_date(text)
        total_amount = extract_total_amount(text)
        due_date = extract_due_date(text)

        supplier = find_value(
            text,
            ["supplier", "vendor", "seller"]
        )

        customer = find_value(
            text,
            ["customer", "bill to", "billed to"]
        )

        # =========================
        # Validate required fields
        # =========================

        required_fields = [
            invoice_number,
            invoice_date,
            due_date,
            supplier,
            customer,
            total_amount
        ]

        if not all(required_fields):

            os.remove(file_path)
            file_path = None

            return jsonify({
                "success": False,
                "message": (
                    "Invoice upload rejected. "
                    "Some required invoice information "
                    "could not be extracted."
                )
            }), 400

        # =========================
        # Convert invoice date
        # =========================

        formatted_date = None

        date_match = re.search(
            r"(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{2,4})",
            invoice_date
        )

        if date_match:

            day = int(date_match.group(1))
            month = int(date_match.group(2))
            year = int(date_match.group(3))

            if year < 100:
                year += 2000

            formatted_date = (
                f"{year:04d}-{month:02d}-{day:02d}"
            )

        # =========================
        # Convert due date
        # =========================

        formatted_due_date = None

        date_match = re.search(
            r"(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{2,4})",
            due_date
        )

        if date_match:

            day = int(date_match.group(1))
            month = int(date_match.group(2))
            year = int(date_match.group(3))

            if year < 100:
                year += 2000

            formatted_due_date = (
                f"{year:04d}-{month:02d}-{day:02d}"
            )

        else:

            date_match = re.search(
                r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})",
                due_date
            )

            if date_match:

                day = int(date_match.group(1))
                month_name = date_match.group(2)
                year = int(date_match.group(3))

                months = {
                    "january": 1,
                    "february": 2,
                    "march": 3,
                    "april": 4,
                    "may": 5,
                    "june": 6,
                    "july": 7,
                    "august": 8,
                    "september": 9,
                    "october": 10,
                    "november": 11,
                    "december": 12
                }

                month = months.get(
                    month_name.lower()
                )

                if month:
                    formatted_due_date = (
                        f"{year:04d}-{month:02d}-{day:02d}"
                    )

        # =========================
        # Convert total amount
        # =========================

        amount_match = re.search(
            r"[\d,]+(?:\.\d{2})?",
            total_amount
        )

        formatted_amount = None

        if amount_match:
            formatted_amount = (
                amount_match.group(0).replace(",", "")
            )

        # =========================
        # Validate converted values
        # =========================

        if not formatted_date or not formatted_due_date or not formatted_amount:
            os.remove(file_path)
            file_path = None

            return jsonify({
                "success": False,
                "message": (
                    "Invoice upload rejected. "
                    "The invoice contains invalid dates or amount."
                )
            }), 400

        # =========================
        # Validate actual dates
        # =========================

        from datetime import datetime
        from decimal import Decimal, InvalidOperation

        try:

            datetime.strptime(
                formatted_date,
                "%Y-%m-%d"
            )

            datetime.strptime(
                formatted_due_date,
                "%Y-%m-%d"
            )

            amount_value = Decimal(formatted_amount)

            if not amount_value.is_finite() or amount_value <= 0:
                raise ValueError("Invalid invoice amount.")

        except (ValueError, InvalidOperation):

            os.remove(file_path)
            file_path = None

            return jsonify({
                "success": False,
                "message": (
                    "Invoice upload rejected. "
                    "Invalid invoice date or amount."
                )
            }), 400

        # =========================
        # Check duplicate invoice details
        # =========================

        cursor.execute(
            """
            SELECT invoice_id
            FROM invoices
            WHERE LOWER(TRIM(supplier)) = LOWER(TRIM(%s))
              AND LOWER(TRIM(invoice_number)) = LOWER(TRIM(%s))
            LIMIT 1
            """,
            (
                supplier,
                invoice_number
            )
        )

        duplicate_details = cursor.fetchone()

        if duplicate_details:

            os.remove(file_path)
            file_path = None

            return jsonify({
                "success": False,
                "message": (
                    "This invoice already exists. "
                    f"Existing invoice: {duplicate_details[0]}"
                )
            }), 409

        # =========================
        # Generate invoice ID
        # =========================

        cursor.execute(
            """
            SELECT invoice_id
            FROM invoices
            ORDER BY invoice_id DESC
            LIMIT 1
            """
        )

        last_invoice = cursor.fetchone()

        if last_invoice:

            last_number = int(
                last_invoice[0].split("-")[1]
            )

            next_number = last_number + 1

        else:
            next_number = 1

        invoice_id = f"INV-{next_number:04d}"

        # =========================
        # Save extracted information
        # =========================

        cursor.execute(
            """
            INSERT INTO invoices (
                invoice_id,
                invoice_number,
                invoice_date,
                due_date,
                supplier,
                customer,
                total_amount,
                file_name,
                file_hash,
                processing_status,
                payment_status,
                uploaded_by
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                invoice_id,
                invoice_number,
                formatted_date,
                formatted_due_date,
                supplier,
                customer,
                formatted_amount,
                stored_filename,
                file_hash,
                "Pending",
                "Unpaid",
                session["user_id"]
            )
        )

        mysql.connection.commit()

        cursor.close()
        cursor = None

        # =========================
        # Log upload activity
        # =========================

        log_activity(
            session["user_id"],
            "UPLOAD",
            invoice_id,
            f"Uploaded invoice {invoice_id}"
        )

        return jsonify({
            "success": True,
            "message": (
                "Invoice uploaded and information "
                "extracted successfully. Review pending."
            ),
            "invoice_id": invoice_id,
            "filename": stored_filename
        })

    except Exception as error:

        mysql.connection.rollback()

        if cursor:
            cursor.close()

        if file_path and os.path.exists(file_path):
            os.remove(file_path)

        return jsonify({
            "success": False,
            "message": "Unable to upload and extract invoice.",
            "error": str(error)
        }), 500
# -------------------------
# Process pending invoice
# -------------------------

@app.route(
    "/process-invoice/<invoice_id>",
    methods=["POST"]
)
def process_invoice(invoice_id):

    # Check if user is logged in
    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401

    # Only staff can process invoices
    if session.get("role") != "staff":
        return jsonify({
            "success": False,
            "message": "You do not have permission to process invoices."
        }), 403

    cursor = mysql.connection.cursor()

    try:

        # =========================
        # Retrieve invoice
        # =========================

        cursor.execute(
            """
            SELECT
                invoice_number,
                invoice_date,
                due_date,
                supplier,
                customer,
                total_amount,
                processing_status
            FROM invoices
            WHERE invoice_id = %s
              AND uploaded_by = %s
            """,
            (
                invoice_id,
                session["user_id"]
            )
        )

        invoice = cursor.fetchone()

        if not invoice:
            cursor.close()

            return jsonify({
                "success": False,
                "message": "Invoice not found."
            }), 404

        (
            invoice_number,
            invoice_date,
            due_date,
            supplier,
            customer,
            total_amount,
            processing_status
        ) = invoice

        # =========================
        # Check processing status
        # =========================

        if processing_status != "Pending":
            cursor.close()

            return jsonify({
                "success": False,
                "message": "This invoice has already been processed."
            }), 400

        # =========================
        # Validate extracted fields
        # =========================

        required_fields = [
            invoice_number,
            invoice_date,
            due_date,
            supplier,
            customer,
            total_amount
        ]

        if not all(required_fields):
            cursor.close()

            return jsonify({
                "success": False,
                "message": (
                    "Invoice cannot be processed. "
                    "Some required information is missing."
                )
            }), 400

        # =========================
        # Check duplicate details
        # =========================

        cursor.execute(
            """
            SELECT invoice_id
            FROM invoices
            WHERE LOWER(TRIM(supplier)) = LOWER(TRIM(%s))
              AND LOWER(TRIM(invoice_number)) = LOWER(TRIM(%s))
              AND invoice_id <> %s
            LIMIT 1
            """,
            (
                supplier,
                invoice_number,
                invoice_id
            )
        )

        duplicate_details = cursor.fetchone()

        if duplicate_details:
            cursor.close()

            return jsonify({
                "success": False,
                "message": (
                    "This invoice already exists in the system. "
                    f"Existing invoice: {duplicate_details[0]}"
                )
            }), 409

        # =========================
        # Update processing status
        # =========================

        cursor.execute(
            """
            UPDATE invoices
            SET
                processing_status = 'Processed',
                processed_at = CURRENT_TIMESTAMP
            WHERE invoice_id = %s
              AND uploaded_by = %s
            """,
            (
                invoice_id,
                session["user_id"]
            )
        )

        mysql.connection.commit()

        cursor.close()
        cursor = None

        # =========================
        # Log processing activity
        # =========================

        log_activity(
            session["user_id"],
            "PROCESS",
            invoice_id,
            f"Processed invoice {invoice_id}"
        )

        return jsonify({
            "success": True,
            "message": "Invoice processed successfully.",
            "processing_status": "Processed",
            "invoice_number": invoice_number,
            "invoice_date": str(invoice_date),
            "due_date": str(due_date),
            "supplier": supplier,
            "customer": customer,
            "total_amount": str(total_amount)
        })

    except Exception as error:

        mysql.connection.rollback()

        if cursor:
            cursor.close()

        return jsonify({
            "success": False,
            "message": "Unable to process invoice.",
            "error": str(error)
        }), 500

# -------------------------
# Extract PDF text
# -------------------------
    try:
        text = extract_pdf_text(file_path)

        print("\n========== EXTRACTED PDF TEXT ==========")
        print(text)
        print("========== END EXTRACTED PDF TEXT ==========\n")

    except Exception as error:
        cursor.close()

        return jsonify({
            "success": False,
            "message": "Unable to read the PDF.",
            "error": str(error)
        }), 500

# -------------------------
# Extract invoice fields
# -------------------------
    invoice_number = \
        extract_invoice_number(text)

    invoice_date = \
        extract_invoice_date(text)

    total_amount = \
        extract_total_amount(text)

    due_date = \
        extract_due_date(text)

    supplier = find_value(
        text,
        [
            "supplier",
            "vendor",
            "seller"
        ]
    )

    customer = find_value(
        text,
        [
            "customer",
            "bill to",
            "billed to"
        ]
    )

# -------------------------
# Validate extracted fields
# -------------------------
    required_fields = [
        invoice_number,
        invoice_date,
        due_date,
        supplier,
        customer,
        total_amount
    ]

    if all(required_fields):
        processing_status = "Processed"
    else:
        processing_status = "Pending"

# -------------------------
# Convert invoice date
# -------------------------
    formatted_date = None

    if invoice_date:

        date_match = re.search(
            r"(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{2,4})",
            invoice_date
        )

        if date_match:

            day = int(date_match.group(1))
            month = int(date_match.group(2))
            year = int(date_match.group(3))

            if year < 100:
                year += 2000

            formatted_date = (
                f"{year:04d}-"
                f"{month:02d}-"
                f"{day:02d}"
            )

# -------------------------
# Convert due date
# -------------------------
    formatted_due_date = None

    if due_date:

        date_match = re.search(
            r"(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{2,4})",
            due_date
        )

        if date_match:

            day = int(date_match.group(1))
            month = int(date_match.group(2))
            year = int(date_match.group(3))

            if year < 100:
                year += 2000

            formatted_due_date = (
                f"{year:04d}-"
                f"{month:02d}-"
                f"{day:02d}"
            )

        else:

            date_match = re.search(
                r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})",
                due_date
            )

            if date_match:

                day = int(date_match.group(1))
                month_name = date_match.group(2)
                year = int(date_match.group(3))

                months = {
                    "january": 1,
                    "february": 2,
                    "march": 3,
                    "april": 4,
                    "may": 5,
                    "june": 6,
                    "july": 7,
                    "august": 8,
                    "september": 9,
                    "october": 10,
                    "november": 11,
                    "december": 12
                }

                month = months.get(
                    month_name.lower()
                )

                if month:

                    formatted_due_date = (
                        f"{year:04d}-"
                        f"{month:02d}-"
                        f"{day:02d}"
                    )

# -------------------------
# Convert total amount
# -------------------------
    formatted_amount = None

    if total_amount:

        amount_match = re.search(
            r"[\d,]+(?:\.\d{2})?",
            total_amount
        )

        if amount_match:

            formatted_amount = (
                amount_match.group(0)
                .replace(",", "")
            )
    # =========================
    # Check for duplicate invoice details
    # =========================

    if processing_status == "Processed":

        cursor.execute(
            """
            SELECT invoice_id
            FROM invoices
            WHERE LOWER(TRIM(supplier)) = LOWER(TRIM(%s))
              AND LOWER(TRIM(invoice_number)) = LOWER(TRIM(%s))
              AND invoice_id <> %s
            LIMIT 1
            """,
            (
                supplier,
                invoice_number,
                invoice_id
            )
        )

        duplicate_details = cursor.fetchone()

        if duplicate_details:
            cursor.close()

            return jsonify({
                "success": False,
                "message": (
                    "This invoice already exists in the system. "
                    f"Existing invoice: {duplicate_details[0]}. "
                    "Duplicate processing was rejected."
                )
            }), 409
# -------------------------
# Update invoice
# -------------------------
    try:

        cursor.execute(
            """
            UPDATE invoices
            SET
                invoice_number = %s,
                invoice_date = %s,
                due_date = %s,
                supplier = %s,
                customer = %s,
                total_amount = %s,
                processing_status = %s,
                processed_at = CASE
                    WHEN %s = 'Processed'
                    THEN CURRENT_TIMESTAMP
                    ELSE NULL
                END
            WHERE invoice_id = %s
              AND uploaded_by = %s
            """,
            (
                invoice_number,
                formatted_date,
                formatted_due_date,
                supplier,
                customer,
                formatted_amount,
                processing_status,
                processing_status,
                invoice_id,
                session["user_id"]
            )
        )

        mysql.connection.commit()
        cursor.close()

        # Log processing attempt
        log_activity(
            session["user_id"],
            "PROCESS",
            invoice_id,
            f"Processed invoice {invoice_id}"
        )

    except Exception as error:

        mysql.connection.rollback()
        cursor.close()

        return jsonify({
            "success": False,
            "message": "Unable to process invoice.",
            "error": str(error)
        }), 500

# -------------------------
# Return result
# -------------------------
    if processing_status == "Processed":

        message = "Invoice processed successfully."

    else:

        message = (
            "Invoice processing completed, "
            "but some required fields were not detected."
        )

    return jsonify({
        "success": True,
        "message": message,
        "processing_status": processing_status,
        "invoice_number": invoice_number,
        "invoice_date": invoice_date,
        "due_date": due_date,
        "supplier": supplier,
        "customer": customer,
        "total_amount": total_amount
    })


# -------------------------
# Run application
# -------------------------

if __name__ == "__main__":

    app.run(debug=True)