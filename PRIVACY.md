# Privacy Policy

**Last updated:** 23 November 2026

Sowcrates Farm Management is a record-keeping application for pig farms. This
policy explains what personal information the application stores, why it is
stored, and the choices available to the people who use it.

The person or organisation running a Sowcrates deployment is responsible for the
data in that deployment. This document describes the behaviour of the
application itself.

## Information we collect

### Account information

When an account is created, the application stores a username, an email
address, a hashed password, an optional profile picture, the account role
(farmer or administrator), the account status, and the date the account was
created. Passwords are hashed with a modern password-hashing algorithm and are
never stored or written to logs in plain text.

### Farm records

The application stores the records entered by its users:

- animals, including ear tag, breed, sex, dates, source, pen, status, and
  current weight;
- weight logs, including the recorded weight, date, and notes;
- animal photos;
- expenses, including date, category, amount, description, and an optional
  linked animal;
- revenues, including date, source, amount, buyer, description, and an optional
  linked animal.

These records belong to the account that created them. Farmers can see only
their own records; administrators can see records across all accounts.

### Activity history

The application keeps an audit trail of changes to farm records, account
settings, and user management. Each entry records the action performed, the
account that performed it, the farm whose data was affected, the time of the
action, and the IP address of the request. Sign-in and sign-out events are not
recorded.

### Session cookie

A single signed session cookie keeps a user signed in. It contains the user's
identifier and any one-shot flash messages queued for the next page. The cookie
is not used for advertising or cross-site tracking, and signing out clears the
session.

### Technical information

The application server may record standard request metadata in its own logs,
such as the request path, timestamp, and IP address, depending on how the
deployment is configured. The application does not include advertising or
analytics trackers.

## How we use information

Information is used to:

- provide the farm records, dashboards, and account features;
- keep each farm's records separate and enforce role-based access;
- maintain an audit trail of important changes;
- keep sessions secure and diagnose faults;
- comply with applicable legal obligations.

We do not sell personal information or use it for advertising.

## Sharing

Farm records are not shared between farmers. Administrators of the deployment
can see all accounts and records.

The application may rely on service providers for hosting, database storage,
object storage for images, email delivery, and similar infrastructure. Those
providers process data on behalf of the deployment operator.

Public pages load fonts and icons from Google Fonts, Tailwind CSS, and Bootstrap
Icons content delivery networks. Those requests disclose the visitor's IP
address and basic request information to the relevant CDN.

## Retention and deletion

Farm records remain until the account owner or an administrator deletes them.
Deleting an account removes its profile and the farm records owned by that
account. Audit entries already recorded remain, but are attributed to
"Deleted user" so the trail stays intact.

Deployment backups may retain copies of deleted data for a limited period until
the backup rotation completes.

## Security

Access is role-scoped, sessions are signed, and passwords are hashed. No system
can be guaranteed completely secure. If you believe you have found a security
issue, please follow the process described in the repository's `SECURITY.md`
file rather than opening a public issue.

## Your choices and rights

You can update your profile and password from Account Settings, and delete your
account there. Administrators can deactivate or delete accounts. Depending on
where you live, you may also have the right to request access to, correction
of, or deletion of your personal information. Contact the deployment operator
to make a request.

## Changes to this policy

This policy may be updated as the application changes. The "Last updated" date
at the top of this page will change when it does.

## Contact

Questions about this policy or a deployment's data can be sent to
[mbvgua+sowcrates@gmail.com](mailto:mbvgua+sowcrates@gmail.com).
