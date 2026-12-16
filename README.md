# Invoq - Automated Invoice Processing System

**Invoq** is a web-based invoice processing and management system developed to streamline invoice handling within an organization. The system automates key invoice processing activities, reduces manual administrative work, and provides a structured workflow for invoice verification, approval, rejection, and payment tracking.

The system provides separate interfaces for staff and managers, ensuring that invoice processing and approval responsibilities are properly organized.

## Project Overview

Traditional invoice processing often involves manual verification, record keeping, and approval procedures, which can be time-consuming and prone to human error.

Invoq addresses these challenges by providing a centralized platform where staff can upload and process invoices while managers review submissions, make approval decisions, and monitor payment activities.

The system uses rule-based processing and document extraction techniques. It does not rely on machine learning or artificial intelligence.

## Key Features

### 1. User Authentication and Role Management
- Secure user login and authentication.
- Role-based access for managers and staff.
- Separate dashboards with role-specific functionality.

### 2. Invoice Management
- Upload invoices in PDF format.
- Extract relevant invoice information from uploaded documents.
- Detect duplicate invoices using SHA-256 file hashing.
- Maintain centralized invoice records.

### 3. Invoice Processing
- Automated extraction and processing of invoice information.
- Structured invoice verification.
- Processing status tracking.

### 4. Invoice Approval and Rejection
- Managers can review processed invoices.
- Approve or reject submitted invoices.
- Provide rejection reasons and additional comments.
- Maintain approval status records.

### 5. Payment Management
- Track approved and unpaid invoices.
- Update payment statuses following approval.
- Generate downloadable PDF payment receipts.

### 6. Activity Monitoring
- Maintain activity logs of important system operations.
- Allow managers to monitor invoice-related activities.

## User Roles

| User Role | Responsibilities |
|---|---|
| Staff | Upload invoices, view assigned invoices, and process invoice submissions. |
| Manager | Review invoices, approve or reject submissions, monitor payments, download receipts, and view activity logs. |

## Technologies Used

| Technology | Purpose |
|---|---|
| Python | Backend programming |
| Flask | Web application framework |
| MySQL | Database management |
| HTML5 | Web page structure |
| CSS3 | User interface styling |
| JavaScript | Frontend functionality |
| PyMuPDF | PDF text extraction |
| ReportLab | PDF receipt generation |
| Git and GitHub | Version control and source code management |
| Render | Application deployment |

## System Architecture

Invoq follows a client-server architecture.

- **Frontend:** HTML, CSS, and JavaScript provide the user interface.
- **Backend:** Python and Flask handle authentication, invoice processing, business logic, and application routes.
- **Database:** MySQL stores user accounts, invoice records, payment information, and activity logs.
- **Document Processing:** PyMuPDF extracts information from uploaded PDF invoices.
- **Receipt Generation:** ReportLab generates downloadable payment receipts.

## Application Screenshots

Screenshots of the application's main interfaces can be added here.

Recommended screenshots:
- Login page
- Staff dashboard
- Invoice processing interface
- Manager dashboard
- Invoice approval interface
- Activity logs
- Payment receipt

## Live Application

**Live Demo:** https://invoq.onrender.com

## Installation and Setup

To run Invoq locally:

### Prerequisites
- Python 3.x
- MySQL Server
- Git

## Project Objectives

- Improve the efficiency of organizational invoice processing.
- Reduce manual invoice handling.
- Improve accuracy through automated document extraction and validation.
- Minimize duplicate invoice submissions.
- Establish a structured invoice approval workflow.
- Improve payment tracking and record management.

## Future Improvements

Potential future enhancements include:

- Email notifications for invoice status updates.
- Password recovery functionality.
- Expanded reporting and analytics.
- Additional document validation capabilities.
- Further improvements to system scalability and security.

## Project Status

**Completed and deployed.**

Invoq was developed as an academic software development project demonstrating practical application of web development, database management, document processing, authentication, and workflow automation.

---

**Developed by:** Quinter5awino-stack
