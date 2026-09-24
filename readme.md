# Hogwarts

- [Introduction](#introduction)
- [Features](#features)
- [Tech Stack](#tech-stack)
- [Setup](#setup)

## Introduction

Ever wondered how you'd conduct surveillance farming? Look no further. This system enables an individual to become the "Big brother" by always monitoring your farms pigs, regardless of distance. You get timely reminders of their feeding schedules, quickly detect ailing ones before they spread any ailments to the rest and are able to view any intruders in the farm, among other features...

## Features

### Webapp Module

- [ ] Implement RBAC (Role-Based Access Control) within the application:
  - Admin: Privileged access to the entire application, system configurations, and multi-user settings.
  - Farmer: Normal day-to-day access for managing farm operations.
- [ ] Social Authentication - Allow users to log in with third-party services, primarily Google OAuth, with support for additional providers in the future.
- [ ] Two-Factor Authentication (2FA): Add security verification via email, Google Authenticator (TOTP), or SMS.
- [ ] Password Reset Flow: Secure password recovery flow with time-sensitive token reset links via email.
- [ ] Session Management: Configure active session lifetimes, token refresh logic, and automatic timeout after inactivity.
- [ ] Logging & Auditing: Centralized activity logging for key operations, system errors, and user actions.
- [ ] Testing: Comprehensive test coverage including unit tests, integration testing, and end-to-end (E2E) test suites.
- [ ] Containerization: Containerize application services (frontend, backend, database) using Docker and Docker Compose for easy deployment.

### Business Logic Module

**Individual & Herd Management**

- [ ] Tagging & Identification (ear tags, custom IDs, nicknames).
- [ ] Animal Profiles (breed, sex, birth date, acquisition source, current status: active, sold, culled, deceased).
- [ ] Weight & Growth Logs (weight tracking, body condition scoring, Average Daily Gain (ADG) calculations).
- [ ] Group & Pen Assignment (location mapping, barn/pen transfers, stocking density tracking).

**Breeding & Farrowing Lifecycle**

- [ ] Heat & Estrus Tracking (heat detection logs and automated re-check alerts).
- [ ] Mating & Insemination (sire/dam pedigree links, natural service vs. artificial insemination records).
- [ ] Gestation Management (pregnancy status, expected farrowing date auto-calculations).
- [ ] Farrowing & Weaning Operations (litter registration, total born, born alive, stillborn, weaning dates, and sow recovery tracking).

**Health & Veterinary Care**

- [ ] Vaccination & Treatment Schedules (recurring preventive schedules, automated task reminders).
- [ ] Medical Logs (disease diagnosis, treatment protocol logs, withdrawal period warnings).
- [ ] Mortality Tracking (death logging, cause-of-death reporting, loss percentage metrics).

**Feed & Inventory Management**

- [ ] Rations & Consumption Tracking (stage-based feeding schedules, daily feed consumption logs).
- [ ] Inventory Management (stock levels for feeds, supplements, medications, reorder thresholds).
- [ ] Feed Conversion Ratio (FCR) (automatic calculation of feed consumed vs. weight gained).

**Financials & Analytics**

- [ ] Expense Tracking (feed, medical, labor, utility, and equipment maintenance costs).
- [ ] Revenue & Sales Management (live animal sales, carcass weight sales, breeding stock sales).
- [ ] Profitability & Yield Dashboard (cost per pig, net profit per batch/litter, high-level financial reports).

### ML Module

**Perimeter Security & Human Detection**

- [ ] human vs animal detection: object detection to flag human motion in restricted zones.
- [ ] Staff Whitelisting/ Facial recognition: distinguish between regulars and intruders in the pen.

**Livestock Identification & Tracking**

- [ ] Pig Re-Identification (Re-ID): Computer vision identification using body markings, size, and facial/snout geometry.
- [ ] Tag OCR / RFID Cross-Validation: Optical Character Recognition (OCR) on ear tags to back up visual ID model predictions.

**Behavioral & Health Monitoring**

- [ ] Lethargy & Inactivity Tracking: Track individual pig movement; alert when an animal remains motionless or isolated from the herd for abnormal periods.
- [ ] Thermal & Posture Monitoring (Optional Hardware): Detect fever symptoms or huddling behavior (cold stress / illness indicator).

**Automated Headcount**

- [ ] Pen & Chute Counting: Object tracking with line-crossing algorithms (e.g., ByteTrack / DeepSORT) to automatically count pigs moving between pens or onto transport vehicles.

**Feed Consumption & Inventory Intelligence**

- [ ] Trough Fill Estimation: Analyze camera feeds over feed troughs to gauge consumption speed and leftover feed volume.
- [ ] Predictive Silo Depletion Alerts: Combine sensor data and historical consumption trends to send automated warnings when feed stock drops below $X$ days (e.g., T-3 days).

### IoT & Hardware Module

**Video Streaming Architecture**

- [ ] Low-Latency Video Pipeline: RTSP/WebRTC video streaming embedded directly into the web app dashboard.
- [ ] Multi-Camera Support: Allow switching between pen feeds, feed store, and perimeter cameras.

**Resilient Connectivity & Failover**

- [ ] Primary Connection: Local Wi-Fi or Ethernet (PoE - Power over Ethernet).
- [ ] Network Failover: Fallback to Cellular (4G/LTE module) or broadcast a local Wi-Fi Access Point (AP) mode if internet drops out.

**Two-Way Audio & Automated Deterrents**

- [ ] Farm Intercom: WebRTC two-way audio for walkie-talkie style calls between the web app user and barn speakers/microphones.
- [ ] Automated Audio Responses: Trigger physical alarm sirens, deterrent noises, or pre-recorded instructions on motion/intruder events.

**Environmental & Storage Sensing**

- [ ] Climate Monitoring: IoT sensors for ambient temperature, humidity, and noxious gases (Ammonia $NH_3$ / Hydrogen Sulfide $H_2S$).
- [ ] Feed Silo Depth Sensor: Ultrasonic or optical distance sensors placed at top of feed bins to directly measure remaining volume.

**Alerting & Notification Gateway**

- [ ] Real-time Event Dispatcher: Integrated push, SMS (Twilio), and email (SendGrid/AWS SES) notification pipeline for urgent events (distress, security breach, low feed).

## Tech Stack

- Database: MariaDb
- Frontend: Jinja2 templates & Bootstrap
- Backend: FastAPI

## Setup
