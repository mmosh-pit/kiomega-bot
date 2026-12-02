# Kimega website

Buildless public website for kimega.bot. This release keeps the existing live design and content, removes the hero’s Find your place button, and adds the account preview in the header.

Serve this directory with `python3 -m http.server 4173`. No package installation, environment variables, API keys, or build step are required. In Vercel, use the existing kimega-bot project, repository root directory `website`, framework Other, no build command, output `.`.

## Account preview

`accounts.js` owns the native account dialog, email/password login preview, and eight signup screens. `accounts.css` is scoped to this dialog and the header account buttons. `destinations.js` defines the public exit links. The existing `app.js` continues to own the original Hive Mind welcome and About previews; its historical login branch is unreachable from the new header.

All eight screens and login display the development banner. Step 7 contains fictional code XXX-YYYYY; Step 8 opens Kiduna via its official Google Play listing or kiduna.live. The fourth option links to kiduna.ai to learn more. App Store is Coming Soon and has no link.

There is no authentication, verification delivery, account creation, code resolution, membership grant, analytics or personal-data transport/storage. Blank fields allow review. User input exists only in the active form DOM, is cleared on step changes, close, login submission and page exit, and is never added to a URL. Browser extensions or a user's password manager are outside the application's control; sample data is recommended. Existing Google Fonts requests serve typography only. External destinations operate their own services and do not receive form values from this preview.

Do not connect a second Kimega identity system. A production version must use Kiduna's identity service. Envoy creation and profile setup belong inside Kiduna. Keep the development banner until the actual services have been implemented and verified. The current CSP intentionally blocks connections and form submissions (`connect-src 'none'; form-action 'none'`); production integration needs a reviewed, explicit origin allowlist.

## Assets

`assets/google-play-badge.png` is the unmodified official English Google Play badge from https://play.google.com/intl/en_us/badges/static/images/badges/en_badge_web_generic.png . Google Play and the Google Play logo are trademarks of Google LLC. Other website assets are unchanged. Fonts fall back to system fonts when unavailable.

The complete versioned engineering package contains the preserved baseline, implementation patch, screen inventory, screenshots, integration contracts, test evidence and rollback record. The bot runtime and separate infrastructure handoff are unaffected by this website release.

## Console prototype

`/console` serves the static Kimega Domain Console. The website footer links to it as “console prototype”. Assets use `/console/` paths so the clean URL works directly.

This is a sample workspace: edits stay in browser memory and reset on reload. Role previews are illustrative, chat is scripted, and no live authentication, membership, AI, or execution service is connected. Only the public prototype files are included; the engineering and infrastructure handoffs stay separate.
