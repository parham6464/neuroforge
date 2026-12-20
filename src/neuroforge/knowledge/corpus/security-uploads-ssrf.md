---
title: Safe file uploads and server-side request forgery
url: https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html
publisher: OWASP Cheat Sheet Series
category: security
---
## File uploads
Never trust the filename, extension or client-provided Content-Type. Validate extension against an allowlist, check the actual file signature (magic bytes) and re-encode images to strip embedded scripts and metadata. Limit file size and request body size; enforce it at the proxy and the application. Generate a new random stored filename and keep uploads outside the web root, or in an object-storage bucket. Serve user uploads from a separate origin or with a forced download Content-Disposition and a safe Content-Type. SVG and HTML files can contain active script, so do not serve them inline on your main origin.

## SSRF
Server-side requests to user-provided URLs can reach internal services, cloud metadata endpoints and localhost. Allowlist schemes and destinations where possible; block private, loopback, link-local and metadata IP ranges after DNS resolution, and re-check after redirects. Do not follow redirects blindly. Use a dedicated egress proxy or network policy for features that must fetch external URLs. Timeouts and response size limits prevent slow or huge responses from exhausting workers.

## Injection and output encoding
Use parameterized queries and ORM query builders; never concatenate user input into SQL. Template engines auto-escape HTML by default, so avoid "safe"/raw HTML filters on user content. For rich text use a maintained allowlist sanitizer. Set a Content-Security-Policy to reduce the impact of any XSS that slips through. Treat all HTTP headers, JSON fields, cookies and file contents as untrusted input.
