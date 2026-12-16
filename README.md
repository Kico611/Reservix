 <div align="center">

# 📅 Reservix

### WhatsApp-Based Appointment Booking & Salon Management System

![Python](https://img.shields.io/badge/Python-3.x-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![Firebase](https://img.shields.io/badge/Firebase-Firestore%20%26%20Auth-FFCA28?logo=firebase&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-containerized-2496ED?logo=docker&logoColor=white)
![DigitalOcean](https://img.shields.io/badge/DigitalOcean-hosting-0080FF?logo=digitalocean&logoColor=white)

**📲 WhatsApp Appointment Booking &nbsp;|&nbsp; 🖥️ Salon Management Dashboard &nbsp;|&nbsp; ☁️ Cloud Deployment**

</div>

---

## 📑 Table of Contents

- [📖 About](#-about)
- [✨ Features](#-features)
- [🛠️ Tech Stack](#️-tech-stack)
- [📁 Project Structure](#-project-structure)
- [🚀 Getting Started](#-getting-started)
- [🔄 How the WhatsApp Bot Works](#-how-the-whatsapp-bot-works)
- [🔌 API Endpoints](#-api-endpoints)
- [⚙️ Firebase Data Structure](#️-firebase-data-structure)
- [🌐 Live Demo](#-live-demo)

---

## 📖 About

Reservix is a full-stack appointment management system designed for salons and similar service-based businesses.

Customers book appointments by sending messages to a WhatsApp number. The bot guides them through selecting a salon, service, and available time slot. All booking data is stored in Firebase in real time.

Salon owners access a React dashboard where they can view weekly schedules, free up or cancel appointments, and manage available services.

The system automates the entire booking process, reducing manual scheduling and simplifying appointment management for both customers and salon owners.

---

## ✨ Features

### 📲 WhatsApp Bot (Backend)

- 🔄 Step-by-step appointment booking flow: **Salon → Service → Time Slot → Confirmation**
- 🕒 Automatic generation of available time slots based on working hours, existing appointments, and breaks.
- ⏳ Automatically skips time slots that are less than 1 hour away from the current time.
- ❌ Appointment cancellation via WhatsApp (`otkazi` / `otkaži`).
- ✅ Automatic booking confirmations and cancellation notifications sent to customers.
- 🧹 Automatic cleanup of expired schedules every Monday at 6:00 AM using APScheduler.
- 🔐 Session management with automatic session expiration after 20 minutes of inactivity.

### 🖥️ React Dashboard (Frontend)

- 📅 **Weekly schedule overview** displaying all booked and available time slots.
- 🗓️ Week navigation (previous / next week).
- 🔍 Zoom controls for adjusting the schedule view.
- 🟢 **Freeing up time slots** directly from the dashboard.
- ❌ **Appointment cancellation** with automatic WhatsApp notifications sent to customers.
- ⚙️ **Service management** (adding, editing, and deleting services — name, price, and duration).
- 🔐 Firebase Authentication with protected routes.
- 📱 Responsive design for mobile and desktop devices.

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| **Backend** | Python 3, FastAPI |
| **WhatsApp API** | WHAPI (gate.whapi.cloud) |
| **Database** | Firebase Firestore |
| **Authentication** | Firebase Auth |
| **Frontend** | React 18, React Router v6 |
| **UI Components** | MUI (Material UI) |
| **Scheduler** | APScheduler |
| **Containerization** | Docker |
| **Hosting** | DigitalOcean |

---

## 📁 Project Structure

```text
Reservix/
│
├── backend/
│   ├── main.py                  # FastAPI app — webhook, booking logic, WhatsApp integration
│   ├── serviceAccountKey.json   # Firebase service account (not included in repository)
│   └── .env                     # Environment variables (not included in repository)
│
└── frontend/
    └── src/
        ├── pages/
        │   ├── Home.jsx         # Weekly schedule overview
        │   ├── Calendar.jsx     # Calendar view
        │   ├── Settings.jsx     # Salon service management
        │   ├── Profile.jsx      # User profile
        │   └── Login.jsx        # Firebase authentication
        │
        ├── components/
        │   ├── ScheduleTable.jsx    # Schedule table
        │   ├── WeekNavigator.jsx    # Week navigation
        │   ├── ZoomControls.jsx     # Zoom controls
        │   ├── TermModal.jsx        # Available time slots modal
        │   ├── CancelModal.jsx      # Appointment cancellation modal
        │   ├── FreeModal.jsx        # Freeing up time slots modal
        │   ├── ModalsContainer.jsx  # Modal container
        │   ├── BottomNav.jsx        # Navigation bar
        │   └── ProtectedRoute.jsx   # Route protection
        │
        ├── hooks/
        │   ├── useReservations.js   # Reservation management hook
        │   └── useWeekSchedule.js   # Weekly schedule hook
        │
        ├── context/
        │   └── SalonContext.js      # Global salon state
        │
        └── utils/
            ├── dateUtils.js         # Date utility functions
            └── timeUtils.js         # Time utility functions
```

---

## 🚀 Getting Started

### 📋 Prerequisites

- Python 3.10+
- Node.js 18+
- Firebase project with Firestore and Authentication enabled.
- WHAPI account and API token.

### 1️⃣ Clone the Repository

```bash
git clone https://github.com/Kico611/Reservix.git

cd Reservix
```

### 2️⃣ Backend Setup

Navigate to the backend directory:

```bash
cd backend
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Create a `.env` file:

```env
WHAPI_TOKEN=your_whapi_token
```

Set up `serviceAccountKey.json` by downloading your Firebase service account credentials from:

**Firebase Console → Project Settings → Service Accounts**

Start the backend server:

```bash
uvicorn main:app --reload
```

The API will be available at:

`http://localhost:8000`

### 3️⃣ Frontend Setup

Navigate to the frontend directory:

```bash
cd frontend
```

Install dependencies:

```bash
npm install
```

Start the React development server:

```bash
npm start
```

The frontend will be available at:

`http://localhost:3000`

Configure Firebase in `src/firebase.js` using your own project configuration.

---

## 🔄 How the WhatsApp Bot Works

The booking process is handled through a conversational WhatsApp flow.

```text
Customer sends a WhatsApp message
              |
              v
       Bot displays salons
              |
              v
    Customer selects a salon
       (sends a number)
              |
              v
      Bot displays services
              |
              v
   Customer selects a service
       (sends a number)
              |
              v
    Bot displays available slots
         (morning / afternoon)
              |
              v
    Customer selects a time slot
       (sends a number)
              |
              v
      Booking confirmation
              |
              v
   WhatsApp confirmation sent
```

### ❌ Appointment Cancellation

To cancel an appointment, the customer sends:

`otkazi` or `otkaži`

The bot displays all active reservations, allowing the customer to select which appointment they want to cancel.

---

## 🔌 API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/webhook/` | Receives incoming WhatsApp messages through the WHAPI webhook. |
| `POST` | `/cancel_reservation/` | Handles appointment cancellations initiated from the frontend. |

---

## ⚙️ Firebase Data Structure

The application uses Firebase Firestore to store salon information, services, schedules, and reservations.

```text
saloni/
  {salon_id}/
    naziv: string

    usluge/
      {usluga_id}/
        naziv, cijena, trajanje

    raspored/
      {YYYY-MM-DD}/
        pocetak_rada, kraj_rada
        pauze: [{od, do}]
        zauzeti_termini: [{od, do, rezervirao, usluga_id, status?}]

    rezervacije/
      {termin_broj}/
        datum, od, do, rezervirao, usluga_id, vrijeme_rezervacije
```

---

## 🌐 Live Demo

### 🖥️ Frontend Demo

[▶️ Watch the Frontend Demo on YouTube](https://www.youtube.com/watch?v=X0nRnJ2sYx4)

### 📲 WhatsApp Bot Demo

[▶️ Watch the WhatsApp Bot Demo on Instagram](https://www.instagram.com/reel/DRJ_tfRCKWH/?utm_source=ig_web_copy_link&igsh=MzRlODBiNWFlZA%3D%3D)

---

<div align="center">

⭐ If you find this project useful, consider giving it a star! ⭐

</div>
