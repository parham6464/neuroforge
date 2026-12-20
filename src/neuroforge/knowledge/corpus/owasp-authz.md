---
title: Access control, authorization and session security
url: https://owasp.org/www-project-web-security-testing-guide/
publisher: OWASP Web Security Testing Guide
category: security
---
## Deny by default and authorize on the server
Access control must be enforced on the server for every request that touches a protected resource. Hiding a button or route in the frontend is user experience, not security. OWASP calls broken access control one of the most common and serious web risks: testers should try changing object ids and calling endpoints directly without the UI. Deny by default, use a central authorization check where practical, and verify object ownership (not only "is logged in") for every record read, changed or deleted.

## Object-level authorization (IDOR / BOLA)
Sequential database ids in URLs make horizontal privilege escalation easy to attempt: change `/orders/1042` to `/orders/1043`. The fix is a server-side check that the authenticated subject is allowed to act on that specific object, ideally through a scoped query such as filtering by owner in the same database lookup. OWASP API Security Top 10 lists Broken Object Level Authorization as API1. Tests should create two users and assert that one cannot read, modify or delete the other's object, including via export, file download and nested routes.

## Sessions, authentication and rate limiting
Use established authentication libraries instead of custom cryptography. Session cookies should be HttpOnly, Secure and SameSite where appropriate; rotate session identifiers after login and logout; expire idle sessions for sensitive back offices. Passwords are stored with a slow adaptive hash (Argon2id, bcrypt or PBKDF2 as provided by the framework). Login, verification-code and password-reset endpoints need rate limiting and generic responses that do not reveal whether an account exists. CSRF protection is required for cookie-authenticated state-changing form posts. Multi-factor authentication is appropriate for administrative and financial actions.

## Verification ideas
Send the same request with another user's token, with no token, with an expired token and with an admin-only route; all unauthorized variants must fail closed with no data leak. Test that error messages do not include stack traces or SQL. Check that logout invalidates the server-side session or token family.
