# Hogwarts Farm Management System - Minimum Viable Product (MVP)

This document outlines the scope and core features for the initial Minimum Viable Product (MVP) of the **Hogwarts** farm management system, focusing on essential record-keeping (animal tracking and financials) while postponing IoT equipment and advanced machine learning modules.

## 1. Core Objectives
- **Animal Inventory & History:** Track individual animals and groups from birth/acquisition to sale or culling.
- **Financial Transparency:** Keep accurate records of cash inflows (sales, revenue) and outflows (feed, medical, labor, operational expenses).
- **Simplicity & Usability:** Clean, responsive web interface built with FastAPI, Jinja2 templates, and Bootstrap, backed by MariaDB.

---

## 2. MVP Scope & Features

### A. User Management & Access Control
- **Authentication:** Secure user login and session management.
- **Roles (RBAC):**
  - **Admin:** Full system configuration and user management.
  - **Farmer:** Day-to-day data entry (recording animals, expenses, and sales).

### B. Animal & Herd Management
- **Identification & Tagging:** Unique ear tag numbers, custom IDs, and nicknames.
- **Animal Profiles:** 
  - Breed, sex, birth date / acquisition date.
  - Source and current status (*active, sold, culled, deceased*).
- **Weight & Growth Tracking:** 
  - Periodic weight logs to monitor development.
- **Pen / Group Assignment:** 
  - Track which pen or barn an animal currently resides in.

### C. Financial Tracking (Money In & Out)
- **Expense Tracking:**
  - Categorized operational costs: Feed, veterinary/medication, labor, utilities, and general maintenance.
  - Expense entry form (date, category, amount, description, associated batch/animal if applicable).
- **Revenue & Sales Management:**
  - Record sales of live animals, breeding stock, or other farm outputs.
  - Revenue entry form (date, buyer, animal/batch reference, amount received).
- **Basic Financial Dashboard:**
  - Summary views of total expenses vs. total revenue.
  - Net profit/loss calculation per batch or overall venture.

---

## 3. Postponed Features (Post-MVP / Phase 2)
To keep the MVP lean and focused, the following components are deferred:
- **IoT & Hardware Integration:** RTSP/WebRTC video streaming, automated audio deterrents, environmental sensors (temperature, humidity, ammonia), and silo depth sensors.
- **Advanced Machine Learning:** Perimeter human/intruder detection, pig Re-Identification (Re-ID), OCR tag cross-validation, and automated headcount/line-crossing algorithms.
- **Automated Alerts:** Twilio SMS / push notification gateways (will rely on in-app task reminders or basic email first if needed).
