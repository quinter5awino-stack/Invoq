from flask import Flask, send_from_directory, request, jsonify, session
from flask_mysqldb import MySQL
from werkzeug.security import check_password_hash

import os
import re
import fitz

app = Flask(__name__)
app.secret_key = "invoq-secret-key"

#-------------------------
# MYSQL configuration
#-------------------------

app.config["MYSQL_Host"] = "localhost"
app.config["MYSQL_USER"] = "root"
app.config["MYSQL_PASSWORD"] = ""
app.config["MYSQL_DB"] = "invoq"
app.config["MYSQL_PORT"] = 3306

mysql =MySQL(app)

UPLOAD_FOLDER = "uploads"

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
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

#-------------------------
# Database test route
#-------------------------

@app.route("/test-db")
def test_db():
    try:
        cursor = mysql.connection.cursor()
        cursor.execute("SELECT DATABASE();")
        result = cursor.fetchone()
        cursor.close()

        return jsonify({
            "success": True,
            "database": result[0]
        })

    except Exception as error:
        return jsonify({
            "success": False,
            "error": str(error)
        })
# -------------------------
# Login page
# -------------------------

@app.route("/")
def login():

    return send_from_directory(
        "interfaces",
        "login.html"
    )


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

    # Check if user is logged in
    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401

    # Only manager can approve or reject invoices
    if session.get("role") != "manager":
        return jsonify({
            "success": False,
            "message": "Access denied."
        }), 403

    data = request.get_json()

    invoice_id = data.get("invoice_id")
    action = data.get("action")

    # Validate request
    if not invoice_id or action not in ["approve", "reject"]:
        return jsonify({
            "success": False,
            "message": "Invalid invoice action."
        }), 400

    cursor = mysql.connection.cursor()

    # Get invoice processing status
    cursor.execute(
        """
        SELECT processing_status
        FROM invoices
        WHERE invoice_id = %s
        """,
        (invoice_id,)
    )

    invoice = cursor.fetchone()

    if not invoice:
        cursor.close()

        return jsonify({
            "success": False,
            "message": "Invoice not found."
        }), 404

    # Invoice must be processed before manager can act
    if invoice[0] != "Processed":
        cursor.close()

        return jsonify({
            "success": False,
            "message": "Invoice must be processed before it can be approved or rejected."
        }), 400

    # Approve invoice
    if action == "approve":

        cursor.execute(
            """
            UPDATE invoices
            SET payment_approval_status = 'Approved',
                payment_status = 'Paid',
                amount_paid = total_amount
            WHERE invoice_id = %s
            """,
            (invoice_id,)
        )

        message = "Invoice approved and payment completed."

    # Reject invoice
    else:

        cursor.execute(
            """
            UPDATE invoices
            SET payment_approval_status = 'Rejected',
                payment_status = 'Unpaid',
                amount_paid = 0.00
            WHERE invoice_id = %s
            """,
            (invoice_id,)
        )

        message = "Invoice rejected."

    mysql.connection.commit()

    cursor.close()

    # Log manager invoice action
    if action == "approve":
        log_activity(session["user_id"], "APPROVE", invoice_id, f"Approved invoice {invoice_id}")
    else:
        log_activity(session["user_id"], "REJECT", invoice_id, f"Rejected invoice {invoice_id}")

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

    # Check if user is logged in
    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please log in first."
        }), 401

    # Only staff can use this route for now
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
            payment_status,
            uploaded_by,
            uploaded_at,
            processed_at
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

    cursor.close()

    # Invoice not found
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

            "supplier": invoice[4]
                or "Not detected",

            "customer": invoice[5]
                or "Not detected",

            "total_amount": str(invoice[6])
                if invoice[6] is not None
                else "0.00",

            "amount_paid": str(invoice[7])
                if invoice[7] is not None
                else "0.00",

            "file_name": invoice[8],

            "processing_status": invoice[9],

            "payment_status": invoice[10],

            "uploaded_by": invoice[11],

            "uploaded_at": str(invoice[12])
                if invoice[12] else "Not available",

            "processed_at": str(invoice[13])
                if invoice[13] else "Not processed"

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


                # Otherwise check the next line

                if index + 1 < len(lines):

                    next_line = lines[
                        index + 1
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
# Process invoice
# -------------------------

@app.route(
    "/upload-invoice",
    methods=["POST"]
)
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
        })


    file = request.files["invoice"]


    if file.filename == "":

        return jsonify({
            "success": False,
            "message": "No invoice file was selected."
        })


    if not file.filename.lower().endswith(".pdf"):

        return jsonify({
            "success": False,
            "message": "Only PDF files are allowed."
        })


    file_path = os.path.join(
        app.config["UPLOAD_FOLDER"],
        file.filename
    )


    file.save(file_path)


    # -------------------------
    # Extract PDF text
    # -------------------------

    try:

        text = extract_pdf_text(file_path)

    except Exception as error:

        return jsonify({
            "success": False,
            "message": "Unable to read the PDF.",
            "error": str(error)
        })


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
    # Generate invoice ID
    # -------------------------

    cursor = mysql.connection.cursor()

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


    # -------------------------
    # Save invoice
    # -------------------------

    try:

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
                processing_status,
                payment_status,
                uploaded_by
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s
            )
            """,
            (
                invoice_id,
                invoice_number,
                formatted_date,
                formatted_due_date,
                supplier,
                customer,
                formatted_amount,
                file.filename,
                processing_status,
                "Unpaid",
                session["user_id"]
            )
        )


        mysql.connection.commit()

        cursor.close()

        log_activity(
            session["user_id"],
            "UPLOAD",
            invoice_id,
            f"Uploaded invoice {invoice_id}"
        )


    except Exception as error:

        mysql.connection.rollback()

        cursor.close()

        return jsonify({
            "success": False,
            "message": "Unable to save invoice.",
            "error": str(error)
        })


    # -------------------------
    # Return result
    # -------------------------

    return jsonify({

        "success": True,

        "message":
            "Invoice processed and saved successfully.Processing pending...",

        "invoice_id":
            invoice_id,

        "filename":
            file.filename,

        "invoice_number":
            invoice_number,

        "invoice_date":
            invoice_date,

        "due_date":
         due_date,

        "supplier":
            supplier,

        "customer":
            customer,

        "total_amount":
            total_amount

    })


# -------------------------
# Run application
# -------------------------

if __name__ == "__main__":

    app.run(debug=True)