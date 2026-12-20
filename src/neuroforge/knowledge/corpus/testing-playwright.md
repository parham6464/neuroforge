---
title: Real-browser end-to-end testing with Playwright
url: https://playwright.dev/docs/best-practices
publisher: Playwright documentation
category: testing
---
## Test user-visible behaviour in a real browser
Playwright drives Chromium, Firefox and WebKit. A browser test should open the actual page, interact as a person would (fill, click, press keys), and assert what the user sees. It must also watch for console errors, uncaught page errors and failed network requests, because a form that appears to work can still be broken underneath. Collect the backend state separately (for example by reading the database) to prove the UI action persisted.

## Isolation, reliability and evidence
Each test should create its own data (or use a dedicated test database) and clean up after itself, even on failure. Use role- and label-based locators to stay resilient to styling changes. Wait for user-visible state or network responses with auto-waiting assertions instead of fixed sleeps. Screenshots, traces and console logs are evidence; store them with the test run id. Run the flows at realistic mobile and desktop viewports and include at least one narrow viewport (320-390 px) to catch horizontal overflow that only occurs on small screens.

## What to simulate
Cover the happy path plus realistic failures: empty required fields, invalid values, boundary values, duplicate submissions (double click), slow responses, network failure and unauthorized access. For an order form that means: submit valid data, see confirmation, check the persisted order and stock; submit twice and verify one order; open the page in another role and verify forbidden actions are not exposed or accepted by the API.

## Limits
A single headless browser is not proof for every device or accessibility requirement. Automated accessibility scanners catch only a subset of issues; keyboard navigation and screen-reader labels still need targeted checks. Do not claim a browser flow works if the browser was not actually launched.
