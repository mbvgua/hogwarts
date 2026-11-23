# Security Policy

## Reporting a vulnerability

Please do not open a public issue for a security problem. Report it privately by sending an email to the [maintainer](mailto:mbvgua+hogwarts@gmail.com).

Include as much detail as you can:

- the affected page, route, or component;
- the version or commit you tested;
- steps to reproduce, including any payloads or configuration needed;
- the impact you believe the issue has;
- a suggested fix, if you have one.

Do not include real user data, passwords, session cookies, API keys, or other
secrets in a report. Use a test account and redact sensitive values.

## What to expect

We aim to acknowledge a report within three business days and to give an initial
assessment within ten business days. Timelines depend on severity and on how
quickly the issue can be reproduced. We will keep you informed while a fix is
prepared and will credit you in the release notes if you would like.

## Scope

Reports are especially welcome for:

- authentication, session handling, and password reset flows;
- role checks and cross-farm data isolation;
- injection flaws, including SQL, template, and command injection;
- unsafe file uploads or path handling;
- exposure of secrets, credentials, or personal data;
- cross-site scripting, request forgery, and open redirects;
- dependency vulnerabilities with a demonstrated impact on this application.

The following are generally out of scope:

- findings that require a compromised device or browser;
- missing security headers or cookie flags on a local development server;
- automated scanner output without a reproducible impact;
- social engineering, spam, or physical access;
- denial-of-service reports that rely on unrealistic traffic volumes.

## Safe harbour

We will not pursue legal action against researchers who make a good-faith
effort to follow this policy, avoid privacy violations and service disruption,
and give us reasonable time to fix an issue before public disclosure.

## No bug bounty

This is a small project and does not offer a paid bug bounty. Responsible
reports are still appreciated and will be acknowledged.
